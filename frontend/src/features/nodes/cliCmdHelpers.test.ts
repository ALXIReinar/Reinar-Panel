import { resolveCliCommand } from '@/features/nodes/cliCmdHelpers';
import { describe, expect, it } from 'vitest';

describe('resolveCliCommand', () => {
  it('подставляет все известные системные поля инстанса', () => {
    const res = resolveCliCommand(
      'systemctl status {service_name} && xray test -c {config_path} --port {proto_port} --metrics {metrics_port}',
      {
        service_name: 'xray-vless-1',
        config_path: '/etc/xray/vless.json',
        proto_port: 443,
        metrics_port: 10085,
      },
    );
    expect(res).toEqual({
      resolved:
        'systemctl status xray-vless-1 && xray test -c /etc/xray/vless.json --port 443 --metrics 10085',
      unresolvedTokens: [],
      hasUnresolved: false,
    });
  });

  it('помечает неразрешённым пустой или отсутствующий service_name', () => {
    const res = resolveCliCommand('systemctl restart {service_name}', {
      service_name: '   ',
      config_path: '/etc/xray/config.json',
    });
    expect(res).toEqual({
      resolved: 'systemctl restart {service_name}',
      unresolvedTokens: ['service_name'],
      hasUnresolved: true,
    });
  });

  it('помечает неизвестный плейсхолдер и оставляет его в строке', () => {
    const res = resolveCliCommand('cat {config_path} | grep {unknown_var}', {
      config_path: '/etc/xray/c.json',
    });
    expect(res).toEqual({
      resolved: 'cat /etc/xray/c.json | grep {unknown_var}',
      unresolvedTokens: ['unknown_var'],
      hasUnresolved: true,
    });
  });

  it('пропускает команду без скобок без изменений', () => {
    const res = resolveCliCommand('uptime -p', {});
    expect(res).toEqual({
      resolved: 'uptime -p',
      unresolvedTokens: [],
      hasUnresolved: false,
    });
  });

  it('блокирует команду с одиночными фигурными скобками', () => {
    const res = resolveCliCommand("awk '{print $1}' /proc/uptime", {});
    expect(res.hasUnresolved).toBe(true);
    expect(res.unresolvedTokens).toEqual([]);
  });
});
