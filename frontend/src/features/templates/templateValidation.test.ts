import type { TemplateDetail } from '@/api/templates';
import {
  buildDuplicatePayload,
  buildTemplateUpdatePayload,
  normalizeCliCommands,
  toTemplateFormState,
  validateConstantUserData,
  validateRequiredUserData,
} from '@/features/templates/templateValidation';
import { describe, expect, it } from 'vitest';

const baseTemplate: TemplateDetail = {
  id: 1,
  title: 'xray-vless',
  core_id: 1,
  core_title: 'Xray',
  description: 'Base VLESS',
  probe_data: null,
  url_tmp: 'vless://{user_uuid}@{n_address}:{{port}}#{{tag}}',
  status: 2,
  is_accepted: false,
  proto_python_lib: 'grpcio',
  check_status: 'ok',
  required_user_data_obj: { user_uuid: '{USER_UUID}', user_sub_id: '{USER_SUB_ID}' },
  constant_user_data_obj: { flow: 'xtls-rprx-vision' },
  sub_prepare_script: 'def prepare_sub(items): return items',
  sub_required_libs: 'base64',
  api_bulk_add_user_script: null,
  api_bulk_delete_user_script: null,
  api_metrics_script: null,
  bulk_add_script_custom_params: null,
  bulk_delete_script_custom_params: null,
  metrics_command: null,
  metrics_parser_code: null,
  config2json_script: null,
  json2config_script: null,
  conf_converter_libs: null,
  cli_cmds: { commands: [{ title: 'Status', command: 'systemctl status xray' }, 'ls'] },
  user_injectors: [],
};

describe('templateValidation', () => {
  it('validates required_user_data_obj markers and string values', () => {
    expect(
      validateRequiredUserData({ user_uuid: '{USER_UUID}', user_sub_id: '{USER_SUB_ID}' }),
    ).toBeNull();
    expect(validateRequiredUserData({ user_uuid: '{USER_UUID}' })).toContain('user_sub_id');
    expect(
      validateRequiredUserData({ user_uuid: '{USER_UUID}', user_sub_id: '{USER_SUB_ID}', port: 1 }),
    ).toContain('string');
  });

  it('rejects reserved keys in constant_user_data_obj', () => {
    expect(validateConstantUserData({ flow: 'vision' })).toBeNull();
    expect(validateConstantUserData({ user_uuid: 'x' })).toContain('user_uuid');
  });

  it('normalizes mixed cli_cmds items', () => {
    expect(
      normalizeCliCommands(baseTemplate.cli_cmds).map(({ title, command }) => ({ title, command })),
    ).toEqual([
      { title: 'Status', command: 'systemctl status xray' },
      { title: 'ls', command: 'ls' },
    ]);
  });

  it('omits unchanged sentinel fields and sends null on clear', () => {
    const initial = toTemplateFormState(baseTemplate);
    const current = {
      ...initial,
      description: 'Updated',
      sub_required_libs: null,
      proto_python_lib: '   ',
    };
    const res = buildTemplateUpdatePayload(initial, current);
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.payload).toEqual({
        description: 'Updated',
        sub_required_libs: null,
        proto_python_lib: null,
      });
      expect('sub_prepare_script' in res.payload).toBe(false);
      expect(res.changedScripts).toBe(true);
      expect(res.changedUrlTmp).toBe(false);
    }
  });

  it('returns empty flag when nothing changed', () => {
    const initial = toTemplateFormState(baseTemplate);
    const res = buildTemplateUpdatePayload(initial, { ...initial });
    expect(res.ok).toBe(true);
    if (res.ok) {
      expect(res.isEmpty).toBe(true);
    }
  });

  it('builds duplicate payload without title or null fields', () => {
    const dup = buildDuplicatePayload(baseTemplate);
    expect('title' in dup).toBe(false);
    expect('api_metrics_script' in dup).toBe(false);
    expect(dup.proto_python_lib).toBe('grpcio');
    expect(dup.cli_cmds).toHaveLength(2);
  });
});
