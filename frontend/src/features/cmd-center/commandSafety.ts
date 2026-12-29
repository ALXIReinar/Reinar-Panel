import type { WhitelistCommand } from '@/api/dto/ops';
import type { CodeLanguage } from '@/components/common/CodeEditor';

type CommandValidationError = 'length' | 'newlines' | 'forbidden_chars' | 'dangerous_pattern';

const FORBIDDEN_CHARS_RE = /[;&|`$(){}]/;
const DANGEROUS_PATTERNS: RegExp[] = [
  /\$\(/,
  />+\s*\/dev\//i,
  />+\s*\/etc\//i,
  /rm\s+-rf\s+\//i,
  /\\x[0-9a-f]{2}/i,
  /\$IFS\b/i,
  /curl\b[^|]*\|\s*sh\b/i,
  /wget\b[^|]*\|\s*sh\b/i,
];

function stripLeadingSudo(raw: string): string {
  return raw
    .trim()
    .replace(/^sudo\s+/i, '')
    .trim();
}

function extractBaseCommand(raw: string): string {
  const withoutSudo = stripLeadingSudo(raw);
  const firstToken = withoutSudo.split(/\s+/)[0] ?? '';
  return firstToken;
}

// Зеркалит клиентские ограничения безопасности ExecCMDNodeSchema (см. 01-web-domains.md §7.1)
export function validateRemoteCommand(
  raw: string,
): { ok: true; normalized: string } | { ok: false; code: CommandValidationError } {
  if (/[\r\n]/.test(raw)) {
    return { ok: false, code: 'newlines' };
  }
  const trimmed = raw.trim();
  if (trimmed.length < 2 || trimmed.length > 100) {
    return { ok: false, code: 'length' };
  }
  const effective = stripLeadingSudo(trimmed);
  if (effective.length < 2) {
    return { ok: false, code: 'length' };
  }
  for (const pattern of DANGEROUS_PATTERNS) {
    if (pattern.test(effective)) {
      return { ok: false, code: 'dangerous_pattern' };
    }
  }
  if (FORBIDDEN_CHARS_RE.test(effective)) {
    return { ok: false, code: 'forbidden_chars' };
  }
  return { ok: true, normalized: trimmed };
}

export function isCommandAllowedByWhitelist(
  raw: string,
  commands: WhitelistCommand[],
): { whitelistActive: boolean; allowed: boolean; baseCmd: string } {
  const baseCmd = extractBaseCommand(raw);
  if (commands.length === 0) {
    return { whitelistActive: false, allowed: true, baseCmd };
  }
  const activeSet = new Set(commands.filter((c) => c.is_active).map((c) => c.command.trim()));
  return {
    whitelistActive: true,
    allowed: activeSet.has(baseCmd),
    baseCmd,
  };
}

export function parseWhitelistBulkInput(raw: string): string[] {
  const seen = new Set<string>();
  const result: string[] = [];
  for (const token of raw.split(/[\n,]+/)) {
    const cleaned = token.trim();
    if (cleaned.length > 0 && !seen.has(cleaned)) {
      seen.add(cleaned);
      result.push(cleaned);
    }
  }
  return result;
}

export function detectConfigLanguage(configPath: string | null | undefined): CodeLanguage {
  const lower = (configPath ?? '').toLowerCase();
  if (lower.endsWith('.json')) {
    return 'json';
  }
  if (lower.endsWith('.yaml') || lower.endsWith('.yml')) {
    return 'yaml';
  }
  return 'plain';
}

export interface DiffLine {
  kind: 'same' | 'added' | 'removed';
  lineNumberOld: number | null;
  lineNumberNew: number | null;
  text: string;
}

// Компактный построчный diff (LCS) для превью перед PUT /cmd_center/config_file/write
export function computeLineDiff(before: string, after: string): DiffLine[] {
  const oldLines = before.split('\n');
  const newLines = after.split('\n');
  const m = oldLines.length;
  const n = newLines.length;

  // Защита от квадратичной памяти на очень больших файлах
  if (m * n > 250_000) {
    return [
      ...oldLines.map((text, idx) => ({
        kind: 'removed' as const,
        lineNumberOld: idx + 1,
        lineNumberNew: null,
        text,
      })),
      ...newLines.map((text, idx) => ({
        kind: 'added' as const,
        lineNumberOld: null,
        lineNumberNew: idx + 1,
        text,
      })),
    ];
  }

  const dp: number[][] = Array.from({ length: m + 1 }, () => new Array<number>(n + 1).fill(0));
  for (let i = m - 1; i >= 0; i -= 1) {
    const row = dp[i];
    const nextRow = dp[i + 1];
    if (!row || !nextRow) continue;
    for (let j = n - 1; j >= 0; j -= 1) {
      if (oldLines[i] === newLines[j]) {
        row[j] = (nextRow[j + 1] ?? 0) + 1;
      } else {
        row[j] = Math.max(nextRow[j] ?? 0, row[j + 1] ?? 0);
      }
    }
  }

  const out: DiffLine[] = [];
  let i = 0;
  let j = 0;
  while (i < m && j < n) {
    const oldText = oldLines[i] ?? '';
    const newText = newLines[j] ?? '';
    if (oldText === newText) {
      out.push({ kind: 'same', lineNumberOld: i + 1, lineNumberNew: j + 1, text: oldText });
      i += 1;
      j += 1;
    } else if ((dp[i + 1]?.[j] ?? 0) >= (dp[i]?.[j + 1] ?? 0)) {
      out.push({ kind: 'removed', lineNumberOld: i + 1, lineNumberNew: null, text: oldText });
      i += 1;
    } else {
      out.push({ kind: 'added', lineNumberOld: null, lineNumberNew: j + 1, text: newText });
      j += 1;
    }
  }
  while (i < m) {
    out.push({
      kind: 'removed',
      lineNumberOld: i + 1,
      lineNumberNew: null,
      text: oldLines[i] ?? '',
    });
    i += 1;
  }
  while (j < n) {
    out.push({ kind: 'added', lineNumberOld: null, lineNumberNew: j + 1, text: newLines[j] ?? '' });
    j += 1;
  }
  return out;
}
