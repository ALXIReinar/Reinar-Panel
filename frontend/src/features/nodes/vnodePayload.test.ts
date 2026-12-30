import type { VnodeDetail } from '@/api/dto/nodes';
import {
  buildNodeUpdatePayload,
  buildVnodeUpdatePayload,
  getOccupiedSiblingPorts,
} from '@/features/nodes/vnodePayload';
import { describe, expect, it } from 'vitest';

const sampleVnode: VnodeDetail = {
  node_proto_id: 1,
  tmp_id: 1,
  template_title: 'xray-vless-reality-tcp',
  node_id: 1,
  ip: '198.51.100.10',
  private_ip: '127.0.0.1',
  api_port: 18495,
  sub_node_address: 'eu.example.com',
  proto_port: 443,
  metrics_port: 10085,
  is_active: true,
  user_visible: true,
  is_verified: false,
  active_subs_count: 0,
  title: 'DE Frankfurt VLESS',
  reg_status: 2,
  config_link: 'vless://demo',
  config_path: '/etc/xray/vless-demo.json',
  node_title: 'mock-eu-1',
  created_at: '2026-12-13T10:00:00Z',
  updated_at: '2026-12-13T10:00:00Z',
  constant_node_data_obj: { sub_link_fp: 'chrome' },
  reload_core_command: 'systemctl restart xray',
  metrics_command: 'xray api statsquery',
  service_name: 'xray',
};

describe('buildNodeUpdatePayload', () => {
  // Ловит отправку пустого PUT на /nodes/update/{id}, вызывающего 500 TypeError на бэкенде
  it('returns null when no physical node fields changed', () => {
    const initial = {
      id: 7,
      title: 'eu-1',
      ip: '198.51.100.10',
      private_ip: '10.0.0.2',
      api_port: 8443,
      is_active: true,
    };
    const res = buildNodeUpdatePayload(initial, {
      title: 'eu-1',
      ip: '198.51.100.10',
      private_ip: '10.0.0.2',
      api_port: 8443,
      is_active: true,
    });
    expect(res).toBeNull();
  });

  // Ловит пропуск обязательного body.node_id при обновлении ноды
  it('includes node_id and only changed fields', () => {
    const res = buildNodeUpdatePayload(
      {
        id: 7,
        title: 'eu-1',
        ip: '198.51.100.10',
        private_ip: '10.0.0.2',
        api_port: 8443,
        is_active: true,
      },
      {
        title: 'eu-1-renamed',
        ip: '198.51.100.10',
        private_ip: '10.0.0.2',
        api_port: 8444,
        is_active: false,
      },
    );
    expect(res).toEqual({
      node_id: 7,
      title: 'eu-1-renamed',
      api_port: 8444,
      is_active: false,
    });
  });

  // Ловит очистку country_code ('DE' -> '') и отсутствие ложного diff при null vs ''
  it('handles country_code clearing and avoids false diff between null and empty string', () => {
    const base = {
      id: 7,
      title: 'eu-1',
      ip: '198.51.100.10',
      private_ip: '10.0.0.2',
      api_port: 8443,
      is_active: true,
      country_code: null,
    };
    expect(
      buildNodeUpdatePayload(base, {
        title: 'eu-1',
        ip: '198.51.100.10',
        private_ip: '10.0.0.2',
        api_port: 8443,
        is_active: true,
        country_code: '',
      }),
    ).toBeNull();

    expect(
      buildNodeUpdatePayload(
        { ...base, country_code: 'DE' },
        {
          title: 'eu-1',
          ip: '198.51.100.10',
          private_ip: '10.0.0.2',
          api_port: 8443,
          is_active: true,
          country_code: '',
        },
      ),
    ).toEqual({ node_id: 7, country_code: '' });
  });
});

describe('buildVnodeUpdatePayload', () => {
  // Ловит перепутывание неизменённого сентинела (опускается, чтобы Pydantic использовал default=0 без TypeError) и null (очистить в SQL NULL)
  it('omits unchanged sentinels and sends null when explicitly cleared', () => {
    const unchanged = buildVnodeUpdatePayload(sampleVnode, {
      title: sampleVnode.title,
      config_path: sampleVnode.config_path ?? '',
      proto_port: 443,
      metrics_port: 10085,
      sub_node_address: 'eu.example.com',
      clear_sub_node_address: false,
      reload_core_command: 'systemctl restart xray',
      clear_reload_core_command: false,
      metrics_command: 'xray api statsquery',
      clear_metrics_command: false,
      user_visible: true,
      constant_node_data_json: '{"sub_link_fp":"chrome"}',
    });
    expect(unchanged).toEqual({
      ok: true,
      payload: {},
      portsChanged: false,
      hasChanges: false,
    });

    const cleared = buildVnodeUpdatePayload(sampleVnode, {
      title: sampleVnode.title,
      config_path: sampleVnode.config_path ?? '',
      proto_port: 8443,
      metrics_port: 10085,
      sub_node_address: '',
      clear_sub_node_address: true,
      reload_core_command: '',
      clear_reload_core_command: true,
      metrics_command: '',
      clear_metrics_command: true,
      user_visible: true,
      constant_node_data_json: '{"sub_link_fp":"chrome"}',
    });
    expect(cleared).toEqual({
      ok: true,
      payload: {
        sub_node_address: null,
        reload_core_command: null,
        metrics_command: null,
        proto_port: 8443,
      },
      portsChanged: true,
      hasChanges: true,
    });
  });

  // Ловит отсутствие клиентской проверки совпадения proto_port и metrics_port
  it('rejects equal proto_port and metrics_port', () => {
    const res = buildVnodeUpdatePayload(sampleVnode, {
      title: sampleVnode.title,
      config_path: sampleVnode.config_path ?? '',
      proto_port: 443,
      metrics_port: 443,
      sub_node_address: 'eu.example.com',
      clear_sub_node_address: false,
      reload_core_command: 'systemctl restart xray',
      clear_reload_core_command: false,
      metrics_command: 'xray api statsquery',
      clear_metrics_command: false,
      user_visible: true,
      constant_node_data_json: '{}',
    });
    expect(res).toEqual({ ok: false, errorCode: 'ports_equal' });
  });

  // Ловит отправку запрещённых ключей user_uuid / user_sub_id в constant_node_data_obj
  it('rejects forbidden keys in constant_node_data_obj', () => {
    const res = buildVnodeUpdatePayload(sampleVnode, {
      title: sampleVnode.title,
      config_path: sampleVnode.config_path ?? '',
      proto_port: 443,
      metrics_port: 10085,
      sub_node_address: 'eu.example.com',
      clear_sub_node_address: false,
      reload_core_command: 'systemctl restart xray',
      clear_reload_core_command: false,
      metrics_command: 'xray api statsquery',
      clear_metrics_command: false,
      user_visible: true,
      constant_node_data_json: '{"user_uuid":"bad"}',
    });
    expect(res).toEqual({
      ok: false,
      errorCode: 'forbidden_key',
      forbiddenKey: 'user_uuid',
    });
  });

  // Ловит отправку 0 или NaN при очистке proto_port в форме
  it('rejects out-of-range or NaN ports with port_range', () => {
    const baseDraft = {
      title: sampleVnode.title,
      config_path: sampleVnode.config_path ?? '',
      proto_port: 0,
      metrics_port: 10085,
      sub_node_address: 'eu.example.com',
      clear_sub_node_address: false,
      reload_core_command: 'systemctl restart xray',
      clear_reload_core_command: false,
      metrics_command: 'xray api statsquery',
      clear_metrics_command: false,
      user_visible: true,
      constant_node_data_json: '{}',
    };
    expect(buildVnodeUpdatePayload(sampleVnode, baseDraft)).toEqual({
      ok: false,
      errorCode: 'port_range',
    });
    expect(buildVnodeUpdatePayload(sampleVnode, { ...baseDraft, proto_port: Number.NaN })).toEqual({
      ok: false,
      errorCode: 'port_range',
    });
  });
});

describe('getOccupiedSiblingPorts', () => {
  // Ловит включение собственной виртуальной ноды в список конфликтующих портов соседей
  it('excludes current virtual node and sorts sibling ports ascending', () => {
    const result = getOccupiedSiblingPorts(
      [
        {
          node_proto_id: 1,
          tmp_id: 1,
          sub_node_address: null,
          proto_port: 443,
          metrics_port: 10085,
          user_visible: true,
          is_verified: false,
          title: 'VLESS',
        },
        {
          node_proto_id: 2,
          tmp_id: 24,
          sub_node_address: null,
          proto_port: 51820,
          metrics_port: 10086,
          user_visible: true,
          is_verified: false,
          title: 'AWG',
        },
      ],
      1,
    );
    expect(result).toEqual([
      { port: 10086, kind: 'metrics', vnodeId: 2, vnodeTitle: 'AWG' },
      { port: 51820, kind: 'proto', vnodeId: 2, vnodeTitle: 'AWG' },
    ]);
  });
});
