import {
  deleteJsonAtPath,
  detectPortMismatches,
  findJsonPathLine,
} from '@/features/cmd-center/configHelpers';
import { describe, expect, it } from 'vitest';

describe('deleteJsonAtPath', () => {
  it('removes deeply nested object key while keeping siblings intact', () => {
    const raw = JSON.stringify({
      inbounds: [{ tag: 'vless', port: 443, settings: { clients: [], decryption: 'none' } }],
      outbounds: [{ protocol: 'freedom' }],
    });
    const result = deleteJsonAtPath(raw, ['inbounds', 0, 'settings', 'decryption']);
    expect(result).not.toBeNull();
    const parsed = JSON.parse(result as string);
    expect(parsed.inbounds[0].settings).toEqual({ clients: [] });
    expect(parsed.outbounds).toEqual([{ protocol: 'freedom' }]);
  });

  it('removes an array element by numeric index', () => {
    const raw = JSON.stringify({ inbounds: [{ port: 443 }, { port: 8443 }] });
    const result = deleteJsonAtPath(raw, ['inbounds', 0]);
    expect(result).not.toBeNull();
    expect(JSON.parse(result as string)).toEqual({ inbounds: [{ port: 8443 }] });
  });

  it('returns null for invalid json or missing path', () => {
    expect(deleteJsonAtPath('{bad json', ['a'])).toBeNull();
    expect(deleteJsonAtPath('{"a": 1}', ['missing'])).toBeNull();
  });
});

describe('detectPortMismatches', () => {
  it('detects changed proto and metrics ports in nested JSON config', () => {
    const cfg = JSON.stringify({
      inbounds: [{ listen: '0.0.0.0', port: 8443 }],
      metrics: { api_port: 10086 },
    });
    const res = detectPortMismatches(cfg, 443, 10085);
    expect(res.hasMismatch).toBe(true);
    expect(res.suggestedProtoPort).toBe(8443);
    expect(res.suggestedMetricsPort).toBe(10086);
  });

  it('reports no mismatch when DB ports match config ports', () => {
    const cfg = JSON.stringify({ inbounds: [{ port: 443 }], stats: { metrics_port: 9090 } });
    const res = detectPortMismatches(cfg, 443, 9090);
    expect(res.hasMismatch).toBe(false);
    expect(res.suggestedProtoPort).toBeNull();
    expect(res.suggestedMetricsPort).toBeNull();
  });

  it('falls back to regex detection for YAML / INI configs', () => {
    const cfg = 'listen_port: 51820\nmetrics_port: 9100\n';
    const res = detectPortMismatches(cfg, 51821, 9100);
    expect(res.hasMismatch).toBe(true);
    expect(res.suggestedProtoPort).toBe(51820);
    expect(res.suggestedMetricsPort).toBeNull();
  });

  // Ловит ложные срабатывания эвристики портов на transport/export/report, комментариях, outbounds/dns и dokodemo-door (Major-1)
  it('ignores non-port words, comments, outbounds/dns, and classifies dokodemo-door & YAML metrics properly', () => {
    const jsonCfg = JSON.stringify({
      inbounds: [
        { tag: 'api', protocol: 'dokodemo-door', port: 10085 },
        { tag: 'vless', protocol: 'vless', port: 443, transport: 9999, export: 8888, report: 7777 },
      ],
      outbounds: [{ protocol: 'freedom', port: 1234 }],
      dns: { port: 53 },
    });
    const jsonRes = detectPortMismatches(jsonCfg, 443, 10085);
    expect(jsonRes.hasMismatch).toBe(false);
    expect(jsonRes.detected).toEqual([
      { path: 'inbounds[0].port', key: 'port', port: 10085, kind: 'metrics' },
      { path: 'inbounds[1].port', key: 'port', port: 443, kind: 'proto' },
    ]);

    const yamlCfg = [
      '# port: 8080',
      'transport: 1111',
      'export: 2222',
      'metrics:',
      '  port: 9090',
      'listen_port: 51820',
    ].join('\n');
    const yamlRes = detectPortMismatches(yamlCfg, 51820, 9091);
    expect(yamlRes.suggestedProtoPort).toBeNull();
    expect(yamlRes.suggestedMetricsPort).toBe(9090);
  });
});

describe('findJsonPathLine', () => {
  it('returns exact 1-based line number for nested object and array paths', () => {
    const raw = JSON.stringify(
      {
        inbounds: [
          { tag: 'api', port: 10085 },
          { tag: 'vless', port: 443 },
        ],
      },
      null,
      2,
    );
    const lines = raw.split('\n');
    const secondPortLine = findJsonPathLine(raw, ['inbounds', 1, 'port']);
    expect(secondPortLine).not.toBeNull();
    expect(lines[(secondPortLine as number) - 1]).toContain('"port": 443');
  });
});
