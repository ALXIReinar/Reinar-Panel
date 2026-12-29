import type { TemplateDetail, UpdateTmpPayload } from '@/api/templates';
import i18n from 'i18next';

export const SYSTEM_TEMPLATE_STATUS = 1;

type SentinelFieldKey =
  | 'proto_python_lib'
  | 'sub_prepare_script'
  | 'sub_required_libs'
  | 'api_bulk_delete_user_script'
  | 'api_bulk_add_user_script'
  | 'api_metrics_script'
  | 'config2json_script'
  | 'json2config_script'
  | 'conf_converter_libs';

const SENTINEL_FIELDS: readonly SentinelFieldKey[] = [
  'proto_python_lib',
  'sub_prepare_script',
  'sub_required_libs',
  'api_bulk_delete_user_script',
  'api_bulk_add_user_script',
  'api_metrics_script',
  'config2json_script',
  'json2config_script',
  'conf_converter_libs',
];

const SCRIPT_REMINDER_FIELDS = new Set<string>([
  'proto_python_lib',
  'sub_prepare_script',
  'sub_required_libs',
  'api_bulk_delete_user_script',
  'api_bulk_add_user_script',
  'api_metrics_script',
  'config2json_script',
  'json2config_script',
  'conf_converter_libs',
  'metrics_parser_code',
  'metrics_command',
]);

let nextRowCounter = 1;

export function createRowId(prefix = 'row'): string {
  nextRowCounter += 1;
  return `${prefix}-${nextRowCounter}`;
}

export interface TemplateCliCmd {
  id: string;
  title: string;
  command: string;
}

export interface TemplateFormState {
  title: string;
  core_id: number;
  description: string;
  url_tmp: string;
  is_accepted: boolean;
  required_user_data_obj: string;
  constant_user_data_obj: string;
  bulk_add_script_custom_params: string;
  bulk_delete_script_custom_params: string;
  metrics_command: string;
  metrics_parser_code: string;
  proto_python_lib: string | null;
  sub_prepare_script: string | null;
  sub_required_libs: string | null;
  api_bulk_add_user_script: string | null;
  api_bulk_delete_user_script: string | null;
  api_metrics_script: string | null;
  config2json_script: string | null;
  json2config_script: string | null;
  conf_converter_libs: string | null;
  cli_cmds: TemplateCliCmd[];
}

export interface TemplateProbeInput {
  testConfigLink: string;
  testNodeConstants: string;
}

function isPlainObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function toPlainObject(raw: unknown): Record<string, unknown> | null {
  if (isPlainObject(raw)) {
    return raw;
  }
  if (typeof raw === 'string' && raw.trim()) {
    try {
      const parsed: unknown = JSON.parse(raw);
      return isPlainObject(parsed) ? parsed : null;
    } catch {
      return null;
    }
  }
  return null;
}

function formatJsonField(raw: unknown): string {
  if (raw === null || raw === undefined) {
    return '{}';
  }
  if (typeof raw === 'string') {
    const trimmed = raw.trim();
    if (!trimmed) {
      return '{}';
    }
    try {
      const parsed: unknown = JSON.parse(trimmed);
      return JSON.stringify(parsed, null, 2);
    } catch {
      return raw;
    }
  }
  return JSON.stringify(raw, null, 2);
}

export function parseJsonObject(
  raw: string,
): { ok: true; value: Record<string, unknown> } | { ok: false; error: string } {
  const trimmed = raw.trim();
  if (!trimmed) {
    return { ok: true, value: {} };
  }
  try {
    const parsed: unknown = JSON.parse(trimmed);
    if (!isPlainObject(parsed)) {
      return { ok: false, error: i18n.t('templates.validation.mustBeObject') };
    }
    return { ok: true, value: parsed };
  } catch (err) {
    return {
      ok: false,
      error: err instanceof Error ? err.message : i18n.t('templates.validation.invalidJson'),
    };
  }
}

export function validateRequiredUserData(obj: Record<string, unknown>): string | null {
  for (const [key, value] of Object.entries(obj)) {
    if (typeof value !== 'string') {
      return i18n.t('templates.validation.fieldMustBeString', { key });
    }
  }
  if (obj.user_uuid !== '{USER_UUID}') {
    return i18n.t('templates.validation.userUuidRequired');
  }
  if (obj.user_sub_id !== '{USER_SUB_ID}') {
    return i18n.t('templates.validation.userSubIdRequired');
  }
  return null;
}

export function validateConstantUserData(obj: Record<string, unknown>): string | null {
  if ('user_uuid' in obj || 'user_sub_id' in obj) {
    return i18n.t('templates.validation.constantOverrideForbidden');
  }
  return null;
}

export function normalizeCliCommands(cliCmds: TemplateDetail['cli_cmds']): TemplateCliCmd[] {
  if (!cliCmds || !Array.isArray(cliCmds.commands)) {
    return [];
  }
  return cliCmds.commands.map((item) => {
    if (typeof item === 'string') {
      return { id: createRowId('cli'), title: item.slice(0, 64), command: item };
    }
    return { id: createRowId('cli'), title: item.title, command: item.command };
  });
}

export function toTemplateFormState(tpl: TemplateDetail): TemplateFormState {
  return {
    title: tpl.title,
    core_id: tpl.core_id,
    description: tpl.description ?? '',
    url_tmp: tpl.url_tmp ?? '',
    is_accepted: Boolean(tpl.is_accepted),
    required_user_data_obj: formatJsonField(tpl.required_user_data_obj),
    constant_user_data_obj: formatJsonField(tpl.constant_user_data_obj),
    bulk_add_script_custom_params: formatJsonField(tpl.bulk_add_script_custom_params),
    bulk_delete_script_custom_params: formatJsonField(tpl.bulk_delete_script_custom_params),
    metrics_command: tpl.metrics_command ?? '',
    metrics_parser_code: tpl.metrics_parser_code ?? '',
    proto_python_lib: tpl.proto_python_lib,
    sub_prepare_script: tpl.sub_prepare_script,
    sub_required_libs: tpl.sub_required_libs,
    api_bulk_add_user_script: tpl.api_bulk_add_user_script,
    api_bulk_delete_user_script: tpl.api_bulk_delete_user_script,
    api_metrics_script: tpl.api_metrics_script,
    config2json_script: tpl.config2json_script,
    json2config_script: tpl.json2config_script,
    conf_converter_libs: tpl.conf_converter_libs,
    cli_cmds: normalizeCliCommands(tpl.cli_cmds),
  };
}

function cliCommandsEqual(a: TemplateCliCmd[], b: TemplateCliCmd[]): boolean {
  if (a.length !== b.length) {
    return false;
  }
  return a.every((item, idx) => item.title === b[idx]?.title && item.command === b[idx]?.command);
}

export function isTemplateFormDirty(
  initial: TemplateFormState,
  current: TemplateFormState,
): boolean {
  if (
    initial.title !== current.title ||
    initial.core_id !== current.core_id ||
    initial.description !== current.description ||
    initial.url_tmp !== current.url_tmp ||
    initial.is_accepted !== current.is_accepted ||
    initial.required_user_data_obj !== current.required_user_data_obj ||
    initial.constant_user_data_obj !== current.constant_user_data_obj ||
    initial.bulk_add_script_custom_params !== current.bulk_add_script_custom_params ||
    initial.bulk_delete_script_custom_params !== current.bulk_delete_script_custom_params ||
    initial.metrics_command !== current.metrics_command ||
    initial.metrics_parser_code !== current.metrics_parser_code
  ) {
    return true;
  }
  for (const key of SENTINEL_FIELDS) {
    if (initial[key] !== current[key]) {
      return true;
    }
  }
  return !cliCommandsEqual(initial.cli_cmds, current.cli_cmds);
}

type BuildPayloadResult =
  | {
      ok: true;
      payload: UpdateTmpPayload;
      changedScripts: boolean;
      changedUrlTmp: boolean;
      isEmpty: boolean;
    }
  | { ok: false; fieldErrors: Record<string, string>; summary: string };

export function buildTemplateUpdatePayload(
  initial: TemplateFormState,
  current: TemplateFormState,
  probe?: TemplateProbeInput,
): BuildPayloadResult {
  const payload: UpdateTmpPayload = {};
  const fieldErrors: Record<string, string> = {};
  let changedScripts = false;
  let changedUrlTmp = false;

  if (current.title !== initial.title) {
    const trimmed = current.title.trim();
    if (trimmed.length < 1 || trimmed.length > 32) {
      fieldErrors.title = i18n.t('templates.validation.titleLength');
    } else {
      payload.title = trimmed;
    }
  }

  if (current.core_id !== initial.core_id) {
    payload.core_id = current.core_id;
  }

  if (current.description !== initial.description) {
    payload.description = current.description.trim() ? current.description : null;
  }

  if (current.url_tmp !== initial.url_tmp) {
    if (current.url_tmp.trim().length < 1) {
      fieldErrors.url_tmp = i18n.t('templates.validation.urlTmpEmpty');
    } else {
      payload.url_tmp = current.url_tmp;
      changedUrlTmp = true;
    }
  }

  if (current.is_accepted !== initial.is_accepted) {
    payload.is_accepted = current.is_accepted;
  }

  if (current.required_user_data_obj !== initial.required_user_data_obj) {
    const parsed = parseJsonObject(current.required_user_data_obj);
    if (!parsed.ok) {
      fieldErrors.required_user_data_obj = parsed.error;
    } else {
      const err = validateRequiredUserData(parsed.value);
      if (err) {
        fieldErrors.required_user_data_obj = err;
      } else {
        payload.required_user_data_obj = parsed.value;
      }
    }
  }

  if (current.constant_user_data_obj !== initial.constant_user_data_obj) {
    const parsed = parseJsonObject(current.constant_user_data_obj);
    if (!parsed.ok) {
      fieldErrors.constant_user_data_obj = parsed.error;
    } else {
      const err = validateConstantUserData(parsed.value);
      if (err) {
        fieldErrors.constant_user_data_obj = err;
      } else {
        payload.constant_user_data_obj = parsed.value;
      }
    }
  }

  if (current.bulk_add_script_custom_params !== initial.bulk_add_script_custom_params) {
    const parsed = parseJsonObject(current.bulk_add_script_custom_params);
    if (!parsed.ok) {
      fieldErrors.bulk_add_script_custom_params = parsed.error;
    } else {
      payload.bulk_add_script_custom_params = parsed.value;
    }
  }

  if (current.bulk_delete_script_custom_params !== initial.bulk_delete_script_custom_params) {
    const parsed = parseJsonObject(current.bulk_delete_script_custom_params);
    if (!parsed.ok) {
      fieldErrors.bulk_delete_script_custom_params = parsed.error;
    } else {
      payload.bulk_delete_script_custom_params = parsed.value;
    }
  }

  if (current.metrics_command !== initial.metrics_command) {
    payload.metrics_command = current.metrics_command.trim() ? current.metrics_command : null;
    changedScripts = true;
  }

  if (current.metrics_parser_code !== initial.metrics_parser_code) {
    payload.metrics_parser_code = current.metrics_parser_code.trim()
      ? current.metrics_parser_code
      : null;
    changedScripts = true;
  }

  for (const key of SENTINEL_FIELDS) {
    const nextVal = current[key];
    if (nextVal !== initial[key]) {
      // Пустая строка в sentinel-поле трактуется как явный сброс в NULL
      const normalized = nextVal === null || nextVal.trim() === '' ? null : nextVal;
      payload[key] = normalized;
      if (SCRIPT_REMINDER_FIELDS.has(key)) {
        changedScripts = true;
      }
    }
  }

  if (!cliCommandsEqual(initial.cli_cmds, current.cli_cmds)) {
    const normalized: Array<{ title: string; command: string }> = [];
    for (let i = 0; i < current.cli_cmds.length; i++) {
      const row = current.cli_cmds[i];
      if (!row) continue;
      const title = row.title.trim();
      const command = row.command.trim();
      if (!title || title.length > 256 || !command) {
        fieldErrors.cli_cmds = i18n.t('templates.validation.cliRowInvalid', { index: i + 1 });
        break;
      }
      normalized.push({ title, command });
    }
    if (!fieldErrors.cli_cmds) {
      payload.cli_cmds = normalized;
    }
  }

  if (probe?.testConfigLink.trim()) {
    payload.test_config_link = probe.testConfigLink.trim();
  }
  if (probe?.testNodeConstants.trim()) {
    const parsed = parseJsonObject(probe.testNodeConstants);
    if (!parsed.ok) {
      fieldErrors.test_constant_node_data_obj = parsed.error;
    } else {
      payload.test_constant_node_data_obj = parsed.value;
    }
  }

  const errorList = Object.values(fieldErrors);
  if (errorList.length > 0) {
    return { ok: false, fieldErrors, summary: errorList.join(' ') };
  }

  return {
    ok: true,
    payload,
    changedScripts,
    changedUrlTmp,
    isEmpty: Object.keys(payload).length === 0,
  };
}

export function buildDuplicatePayload(source: TemplateDetail): UpdateTmpPayload {
  const payload: UpdateTmpPayload = {};
  if (source.description) payload.description = source.description;
  if (source.url_tmp) payload.url_tmp = source.url_tmp;
  const reqObj = toPlainObject(source.required_user_data_obj);
  if (reqObj && validateRequiredUserData(reqObj) === null) {
    payload.required_user_data_obj = reqObj;
  }
  const constObj = toPlainObject(source.constant_user_data_obj);
  if (constObj) {
    payload.constant_user_data_obj = constObj;
  }
  const addParams = toPlainObject(source.bulk_add_script_custom_params);
  if (addParams) {
    payload.bulk_add_script_custom_params = addParams;
  }
  const delParams = toPlainObject(source.bulk_delete_script_custom_params);
  if (delParams) {
    payload.bulk_delete_script_custom_params = delParams;
  }
  if (source.metrics_command) payload.metrics_command = source.metrics_command;
  if (source.metrics_parser_code) payload.metrics_parser_code = source.metrics_parser_code;
  for (const key of SENTINEL_FIELDS) {
    const val = source[key];
    if (typeof val === 'string' && val.length > 0) {
      payload[key] = val;
    }
  }
  const cmds = normalizeCliCommands(source.cli_cmds)
    .filter((c) => c.title && c.command)
    .map(({ title, command }) => ({ title, command }));
  if (cmds.length > 0) {
    payload.cli_cmds = cmds;
  }
  return payload;
}
