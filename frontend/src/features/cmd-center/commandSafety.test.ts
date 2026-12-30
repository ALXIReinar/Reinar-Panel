import {
  computeLineDiff,
  detectConfigLanguage,
  isCommandAllowedByWhitelist,
  parseWhitelistBulkInput,
  validateRemoteCommand,
} from '@/features/cmd-center/commandSafety';
import { describe, expect, it } from 'vitest';

describe('validateRemoteCommand', () => {
  // Ловит пропуск запрещённых shell-операторов до отправки в POST /cmd_center/remote_execute
  it('blocks shell metacharacters, subshells, and dangerous patterns', () => {
    expect(validateRemoteCommand('systemctl status xray; id')).toEqual({
      ok: false,
      code: 'forbidden_chars',
    });
    expect(validateRemoteCommand('echo $(whoami)')).toEqual({
      ok: false,
      code: 'dangerous_pattern',
    });
    expect(validateRemoteCommand('sudo rm -rf /')).toEqual({
      ok: false,
      code: 'dangerous_pattern',
    });
    expect(validateRemoteCommand('ls\nid')).toEqual({
      ok: false,
      code: 'newlines',
    });
    expect(validateRemoteCommand('a')).toEqual({
      ok: false,
      code: 'length',
    });
  });

  // Ловит ложное срабатывание на легитимных командах админки с sudo
  it('accepts safe operational commands with or without sudo', () => {
    expect(validateRemoteCommand('sudo systemctl restart xray')).toEqual({
      ok: true,
      normalized: 'sudo systemctl restart xray',
    });
    expect(validateRemoteCommand('wg show')).toEqual({
      ok: true,
      normalized: 'wg show',
    });
  });
});

describe('isCommandAllowedByWhitelist', () => {
  // Ловит некорректное определение отключения whitelist при пустом списке
  it('reports whitelist inactive when list is empty and checks active commands otherwise', () => {
    expect(isCommandAllowedByWhitelist('anycmd -v', [])).toEqual({
      whitelistActive: false,
      allowed: true,
      baseCmd: 'anycmd',
    });

    const list = [
      { id: 1, command: 'systemctl', is_active: true, category: 'services' },
      { id: 2, command: 'reboot', is_active: false, category: 'general' },
    ];
    expect(isCommandAllowedByWhitelist('sudo systemctl restart xray', list)).toEqual({
      whitelistActive: true,
      allowed: true,
      baseCmd: 'systemctl',
    });
    expect(isCommandAllowedByWhitelist('reboot now', list)).toEqual({
      whitelistActive: true,
      allowed: false,
      baseCmd: 'reboot',
    });
  });
});

describe('parseWhitelistBulkInput & detectConfigLanguage & computeLineDiff', () => {
  // Ловит дубли и пустые строки при пакетном вводе команд
  it('splits newline and comma separated commands deduplicating entries', () => {
    expect(parseWhitelistBulkInput('systemctl, wg\njournalctl, wg\n  ')).toEqual([
      'systemctl',
      'wg',
      'journalctl',
    ]);
  });

  // Ловит неверный выбор языка подсветки CodeMirror по пути файла
  it('detects json, yaml, and plain languages from config path', () => {
    expect(detectConfigLanguage('/etc/xray/config.json')).toBe('json');
    expect(detectConfigLanguage('/etc/hysteria/config.yaml')).toBe('yaml');
    expect(detectConfigLanguage('/etc/amnezia/awg0.conf')).toBe('plain');
  });

  // Ловит ошибку построчного diff для превью записи конфига
  it('computes added, removed, and unchanged lines accurately', () => {
    const diff = computeLineDiff('{\n  "port": 443\n}', '{\n  "port": 8443\n}');
    expect(diff).toEqual([
      { kind: 'same', lineNumberOld: 1, lineNumberNew: 1, text: '{' },
      { kind: 'removed', lineNumberOld: 2, lineNumberNew: null, text: '  "port": 443' },
      { kind: 'added', lineNumberOld: null, lineNumberNew: 2, text: '  "port": 8443' },
      { kind: 'same', lineNumberOld: 3, lineNumberNew: 3, text: '}' },
    ]);
  });
});
