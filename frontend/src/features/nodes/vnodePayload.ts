import type { NodeVnodeItem, PhysicalNodeListItem, VnodeDetail } from '@/api/dto/nodes';
import type { NodeUpdatePayload, VnodeUpdatePayload } from '@/api/nodes';

export interface NodeFormValues {
  title: string;
  ip: string;
  private_ip: string;
  api_port: number;
  is_active: boolean;
  country_code?: string;
}

export interface VnodeDraftValues {
  title: string;
  config_path: string;
  proto_port: number;
  metrics_port: number | null;
  sub_node_address: string;
  clear_sub_node_address: boolean;
  reload_core_command: string;
  clear_reload_core_command: boolean;
  metrics_command: string;
  clear_metrics_command: boolean;
  user_visible: boolean;
  constant_node_data_json: string;
}

export interface OccupiedPortEntry {
  port: number;
  kind: 'proto' | 'metrics';
  vnodeId: number;
  vnodeTitle: string;
}

const FORBIDDEN_NODE_DATA_KEYS = new Set(['user_uuid', 'user_sub_id']);

// Формирует безопасный diff для PUT /nodes/update/{node_id}: всегда включает node_id
// и возвращает null при отсутствии изменений, чтобы избежать 500 TypeError на бэкенде.
export function buildNodeUpdatePayload(
  initial: Pick<
    PhysicalNodeListItem,
    'id' | 'title' | 'ip' | 'private_ip' | 'api_port' | 'is_active' | 'country_code'
  >,
  next: NodeFormValues,
): NodeUpdatePayload | null {
  const payload: NodeUpdatePayload = { node_id: initial.id };
  let changed = false;

  const trimmedTitle = next.title.trim();
  if (trimmedTitle !== (initial.title ?? '')) {
    payload.title = trimmedTitle;
    changed = true;
  }
  const trimmedIp = next.ip.trim();
  if (trimmedIp !== initial.ip) {
    payload.ip = trimmedIp;
    changed = true;
  }
  const trimmedPrivateIp = next.private_ip.trim();
  if (trimmedPrivateIp !== (initial.private_ip ?? '')) {
    payload.private_ip = trimmedPrivateIp;
    changed = true;
  }
  if (next.api_port !== initial.api_port) {
    payload.api_port = next.api_port;
    changed = true;
  }
  if (next.is_active !== initial.is_active) {
    payload.is_active = next.is_active;
    changed = true;
  }
  if (next.country_code !== undefined) {
    const normalizedCountry = next.country_code.trim().toUpperCase() || null;
    const initialCountry = initial.country_code?.trim().toUpperCase() || null;
    if (normalizedCountry !== initialCountry) {
      payload.country_code = normalizedCountry ?? '';
      changed = true;
    }
  }

  return changed ? payload : null;
}

function validateConstantNodeDataJson(
  raw: string,
):
  | { ok: true; value: Record<string, unknown> }
  | { ok: false; code: 'invalid_json' | 'not_object' | 'forbidden_key'; key?: string } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: true, value: {} };
  }
  let parsed: unknown;
  try {
    parsed = JSON.parse(trimmed);
  } catch {
    return { ok: false, code: 'invalid_json' };
  }
  if (typeof parsed !== 'object' || parsed === null || Array.isArray(parsed)) {
    return { ok: false, code: 'not_object' };
  }
  const record = parsed as Record<string, unknown>;
  for (const key of Object.keys(record)) {
    if (FORBIDDEN_NODE_DATA_KEYS.has(key)) {
      return { ok: false, code: 'forbidden_key', key };
    }
  }
  return { ok: true, value: record };
}

// Формирует тело PUT /nodes/protocols/{np_id} с соблюдением сентинелов 0 vs null
// и флагом portsChanged для предложения открыть Core Config Editor.
export function buildVnodeUpdatePayload(
  initial: VnodeDetail,
  draft: VnodeDraftValues,
):
  | {
      ok: true;
      payload: VnodeUpdatePayload;
      portsChanged: boolean;
      hasChanges: boolean;
    }
  | {
      ok: false;
      errorCode:
        | 'ports_equal'
        | 'port_range'
        | 'sub_domain_length'
        | 'invalid_json'
        | 'not_object'
        | 'forbidden_key';
      forbiddenKey?: string;
    } {
  if (!Number.isInteger(draft.proto_port) || draft.proto_port < 1 || draft.proto_port > 65535) {
    return { ok: false, errorCode: 'port_range' };
  }
  if (
    draft.metrics_port !== null &&
    (!Number.isInteger(draft.metrics_port) || draft.metrics_port < 1 || draft.metrics_port > 65535)
  ) {
    return { ok: false, errorCode: 'port_range' };
  }
  if (draft.metrics_port !== null && draft.proto_port === draft.metrics_port) {
    return { ok: false, errorCode: 'ports_equal' };
  }

  const jsonCheck = validateConstantNodeDataJson(draft.constant_node_data_json);
  if (!jsonCheck.ok) {
    return { ok: false, errorCode: jsonCheck.code, forbiddenKey: jsonCheck.key };
  }

  const payload: VnodeUpdatePayload = {};
  let hasChanges = false;

  if (draft.clear_sub_node_address) {
    if (initial.sub_node_address !== null) {
      payload.sub_node_address = null;
      hasChanges = true;
    }
  } else {
    const trimmedSub = draft.sub_node_address.trim();
    if (trimmedSub !== (initial.sub_node_address ?? '')) {
      if (trimmedSub.length === 0) {
        if (initial.sub_node_address !== null) {
          payload.sub_node_address = null;
          hasChanges = true;
        }
      } else if (trimmedSub.length < 3 || trimmedSub.length > 255) {
        return { ok: false, errorCode: 'sub_domain_length' };
      } else {
        payload.sub_node_address = trimmedSub;
        hasChanges = true;
      }
    }
  }

  if (draft.clear_reload_core_command) {
    if (initial.reload_core_command !== null) {
      payload.reload_core_command = null;
      hasChanges = true;
    }
  } else {
    const trimmedReload = draft.reload_core_command.trim();
    if (trimmedReload !== (initial.reload_core_command ?? '')) {
      if (trimmedReload.length === 0) {
        if (initial.reload_core_command !== null) {
          payload.reload_core_command = null;
          hasChanges = true;
        }
      } else {
        payload.reload_core_command = trimmedReload;
        hasChanges = true;
      }
    }
  }

  if (draft.clear_metrics_command) {
    if (initial.metrics_command !== null) {
      payload.metrics_command = null;
      hasChanges = true;
    }
  } else {
    const trimmedMetrics = draft.metrics_command.trim();
    if (trimmedMetrics !== (initial.metrics_command ?? '')) {
      if (trimmedMetrics.length === 0) {
        if (initial.metrics_command !== null) {
          payload.metrics_command = null;
          hasChanges = true;
        }
      } else {
        payload.metrics_command = trimmedMetrics;
        hasChanges = true;
      }
    }
  }

  const trimmedTitle = draft.title.trim();
  if (trimmedTitle && trimmedTitle !== initial.title) {
    payload.title = trimmedTitle;
    hasChanges = true;
  }

  const trimmedConfigPath = draft.config_path.trim();
  if (trimmedConfigPath && trimmedConfigPath !== (initial.config_path ?? '')) {
    payload.config_path = trimmedConfigPath;
    hasChanges = true;
  }

  const protoChanged = draft.proto_port !== initial.proto_port;
  const metricsChanged = draft.metrics_port !== initial.metrics_port;
  if (protoChanged) {
    payload.proto_port = draft.proto_port;
    hasChanges = true;
  }
  if (metricsChanged) {
    payload.metrics_port = draft.metrics_port;
    hasChanges = true;
  }

  if (draft.user_visible !== initial.user_visible) {
    payload.user_visible = draft.user_visible;
    hasChanges = true;
  }

  const initialJsonNormalized = JSON.stringify(initial.constant_node_data_obj ?? {});
  const nextJsonNormalized = JSON.stringify(jsonCheck.value);
  if (nextJsonNormalized !== initialJsonNormalized) {
    payload.constant_node_data_obj = jsonCheck.value;
    hasChanges = true;
  }

  return {
    ok: true,
    payload,
    portsChanged: protoChanged || metricsChanged,
    hasChanges,
  };
}

export function getOccupiedSiblingPorts(
  siblings: NodeVnodeItem[],
  currentNpId: number,
): OccupiedPortEntry[] {
  const entries: OccupiedPortEntry[] = [];
  for (const item of siblings) {
    if (item.node_proto_id === currentNpId) {
      continue;
    }
    if (item.proto_port !== null) {
      entries.push({
        port: item.proto_port,
        kind: 'proto',
        vnodeId: item.node_proto_id,
        vnodeTitle: item.title,
      });
    }
    if (item.metrics_port !== null) {
      entries.push({
        port: item.metrics_port,
        kind: 'metrics',
        vnodeId: item.node_proto_id,
        vnodeTitle: item.title,
      });
    }
  }
  entries.sort((a, b) => a.port - b.port);
  return entries;
}
