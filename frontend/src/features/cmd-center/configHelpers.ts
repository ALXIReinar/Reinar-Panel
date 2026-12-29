// Чистые утилиты для CoreConfigEditor: рекурсивное удаление ветки JSON и эвристика портов

export type JsonPathSegment = string | number;

interface DetectedPortEntry {
  path: string;
  key: string;
  port: number;
  kind: 'metrics' | 'proto';
}

interface PortMismatchAnalysis {
  detected: DetectedPortEntry[];
  suggestedProtoPort: number | null;
  suggestedMetricsPort: number | null;
  hasMismatch: boolean;
}

/** Удаляет узел по произвольному пути в JSON и возвращает отформатированную строку */
export function deleteJsonAtPath(rawJson: string, path: JsonPathSegment[]): string | null {
  if (path.length === 0) return null;
  let root: unknown;
  try {
    root = JSON.parse(rawJson);
  } catch {
    return null;
  }

  let cursor: unknown = root;
  for (let i = 0; i < path.length - 1; i++) {
    const seg = path[i];
    if (seg === undefined || cursor === null || typeof cursor !== 'object') {
      return null;
    }
    if (Array.isArray(cursor)) {
      if (typeof seg !== 'number' || seg < 0 || seg >= cursor.length) return null;
      cursor = cursor[seg];
    } else {
      cursor = (cursor as Record<string, unknown>)[String(seg)];
    }
  }

  const lastSeg = path[path.length - 1];
  if (lastSeg === undefined || cursor === null || typeof cursor !== 'object') {
    return null;
  }

  if (Array.isArray(cursor)) {
    if (typeof lastSeg !== 'number' || lastSeg < 0 || lastSeg >= cursor.length) return null;
    cursor.splice(lastSeg, 1);
  } else {
    const obj = cursor as Record<string, unknown>;
    if (!(String(lastSeg) in obj)) return null;
    delete obj[String(lastSeg)];
  }

  return JSON.stringify(root, null, 2);
}

function isValidPort(value: unknown): value is number {
  return typeof value === 'number' && Number.isInteger(value) && value >= 1 && value <= 65535;
}

// Словесная граница для ключей портов: пропускает port, ports, listen_port, protoPort, metrics-port,
// но отсекает transport, export, support, report, import, viewport (Major-1).
const PORT_KEY_RE = /(?:^|[_-])ports?(?:$|[_-])|[a-z]Ports?$/;
const IGNORED_TOP_SECTIONS = new Set(['outbounds', 'dns', 'routing']);

function isPortKey(key: string): boolean {
  const trimmed = key.trim();
  if (!trimmed) return false;
  if (/^(?:trans|ex|sup|re|im|view|pass|air|sea)ports?$/i.test(trimmed)) {
    return false;
  }
  return PORT_KEY_RE.test(trimmed) || /^ports?$/i.test(trimmed);
}

function classifyPortKey(path: string, key: string): 'metrics' | 'proto' {
  const combined = `${path}.${key}`.toLowerCase();
  if (
    combined.includes('metric') ||
    combined.includes('stats') ||
    combined.includes('api') ||
    combined.includes('prom')
  ) {
    return 'metrics';
  }
  return 'proto';
}

function isServiceInboundObject(obj: Record<string, unknown>): boolean {
  const protocol = typeof obj.protocol === 'string' ? obj.protocol.toLowerCase() : '';
  const tag = typeof obj.tag === 'string' ? obj.tag.toLowerCase() : '';
  return protocol === 'dokodemo-door' || tag === 'api' || tag === 'metrics' || tag === 'stats';
}

function collectJsonPorts(
  node: unknown,
  prefix: string,
  out: DetectedPortEntry[],
  forceKind?: 'metrics' | 'proto',
): void {
  if (node === null || node === undefined || typeof node !== 'object') return;
  if (Array.isArray(node)) {
    node.forEach((item, idx) => {
      const nextPrefix = `${prefix}[${idx}]`;
      const itemKind =
        forceKind ??
        (prefix.toLowerCase().endsWith('inbounds') &&
        item !== null &&
        typeof item === 'object' &&
        !Array.isArray(item) &&
        isServiceInboundObject(item as Record<string, unknown>)
          ? 'metrics'
          : undefined);
      collectJsonPorts(item, nextPrefix, out, itemKind);
    });
    return;
  }
  const record = node as Record<string, unknown>;
  for (const [k, v] of Object.entries(record)) {
    if (!prefix && IGNORED_TOP_SECTIONS.has(k.toLowerCase())) {
      continue;
    }
    const nextPath = prefix ? `${prefix}.${k}` : k;
    if (isPortKey(k)) {
      const numeric =
        typeof v === 'number'
          ? v
          : typeof v === 'string' && /^\d{1,5}$/.test(v.trim())
            ? Number(v.trim())
            : null;
      if (isValidPort(numeric)) {
        out.push({
          path: nextPath,
          key: k,
          port: numeric,
          kind: forceKind ?? classifyPortKey(prefix, k),
        });
      }
    }
    if (v && typeof v === 'object') {
      collectJsonPorts(v, nextPath, out, forceKind);
    }
  }
}

function collectTextPorts(text: string): DetectedPortEntry[] {
  const out: DetectedPortEntry[] = [];
  const lines = text.split(/\r?\n/);
  // Простой стек родительских секций YAML/INI по отступам (например metrics:\n  port: 9090)
  const parentStack: Array<{ indent: number; key: string }> = [];

  for (const rawLine of lines) {
    if (/^\s*(?:#|;|\/\/)/.test(rawLine) || !rawLine.trim()) {
      continue;
    }
    const indent = rawLine.length - rawLine.trimStart().length;
    const trimmed = rawLine.trim();

    // INI-секция [metrics]
    const iniSection = /^\[([^\]]+)\]/.exec(trimmed);
    if (iniSection?.[1]) {
      parentStack.length = 0;
      parentStack.push({ indent: -1, key: iniSection[1].trim() });
      continue;
    }

    while (parentStack.length > 0 && (parentStack.at(-1)?.indent ?? -1) >= indent) {
      parentStack.pop();
    }

    // YAML родительский ключ без значения: "metrics:"
    const yamlParent = /^([a-zA-Z0-9_-]+)\s*:\s*(?:#.*)?$/.exec(trimmed);
    if (yamlParent?.[1]) {
      parentStack.push({ indent, key: yamlParent[1] });
      continue;
    }

    // Ключ=значение или ключ: значение в начале строки (не внутри URL/строки)
    const kvMatch =
      /^(?:-\s+)?([a-zA-Z0-9_-]+)\s*[:=]\s*["']?(\d{1,5})["']?(?:\s*(?:#|;|\/\/).*)?$/.exec(
        trimmed,
      );
    if (!kvMatch?.[1] || !kvMatch[2]) {
      continue;
    }
    const key = kvMatch[1];
    const portNum = Number(kvMatch[2]);
    if (!isPortKey(key) || !isValidPort(portNum)) {
      continue;
    }
    const parentPrefix = parentStack.map((item) => item.key).join('.');
    out.push({
      path: parentPrefix ? `${parentPrefix}.${key}` : key,
      key,
      port: portNum,
      kind: classifyPortKey(parentPrefix, key),
    });
  }
  return out;
}

/** Эвристический поиск ключей с "port" в конфиге и сравнение с proto_port / metrics_port инстанса */
export function detectPortMismatches(
  configText: string,
  currentProtoPort: number | null,
  currentMetricsPort: number | null,
  preParsedJson?: { ok: true; value: unknown } | { ok: false },
): PortMismatchAnalysis {
  const detected: DetectedPortEntry[] = [];
  if (preParsedJson) {
    if (preParsedJson.ok) {
      collectJsonPorts(preParsedJson.value, '', detected);
    } else {
      detected.push(...collectTextPorts(configText));
    }
  } else {
    try {
      const parsed = JSON.parse(configText) as unknown;
      collectJsonPorts(parsed, '', detected);
    } catch {
      detected.push(...collectTextPorts(configText));
    }
  }

  const protoCandidates = detected.filter((d) => d.kind === 'proto');
  const metricsCandidates = detected.filter((d) => d.kind === 'metrics');

  const protoMatchesDb =
    currentProtoPort !== null && protoCandidates.some((d) => d.port === currentProtoPort);
  const suggestedProtoPort =
    !protoMatchesDb && protoCandidates[0] && protoCandidates[0].port !== currentProtoPort
      ? protoCandidates[0].port
      : null;

  const metricsMatchesDb =
    currentMetricsPort !== null && metricsCandidates.some((d) => d.port === currentMetricsPort);
  const suggestedMetricsPort =
    !metricsMatchesDb && metricsCandidates[0] && metricsCandidates[0].port !== currentMetricsPort
      ? metricsCandidates[0].port
      : null;

  return {
    detected,
    suggestedProtoPort,
    suggestedMetricsPort,
    hasMismatch: suggestedProtoPort !== null || suggestedMetricsPort !== null,
  };
}

/** Находит 1-based номер строки для заданного JSON-пути в исходном тексте конфига */
export function findJsonPathLine(rawJson: string, targetPath: JsonPathSegment[]): number | null {
  if (targetPath.length === 0) return 1;

  type Frame =
    | { kind: 'object'; currentKey: string | null; expectingKey: boolean }
    | { kind: 'array'; index: number; expectingItem: boolean };

  const stack: Frame[] = [];
  let line = 1;
  let i = 0;
  const len = rawJson.length;

  function matchesTarget(extraSegment: JsonPathSegment): boolean {
    if (stack.length !== targetPath.length) return false;
    for (let j = 0; j < stack.length - 1; j++) {
      const frame = stack[j];
      const expected = targetPath[j];
      if (!frame) return false;
      if (frame.kind === 'object' && frame.currentKey !== expected) return false;
      if (frame.kind === 'array' && frame.index !== expected) return false;
    }
    return targetPath[targetPath.length - 1] === extraSegment;
  }

  while (i < len) {
    const ch = rawJson[i];
    if (ch === '\n') {
      line += 1;
      i += 1;
      continue;
    }
    if (ch === ' ' || ch === '\t' || ch === '\r') {
      i += 1;
      continue;
    }

    const top = stack.at(-1);

    if (ch === '"') {
      const startLine = line;
      let str = '';
      i += 1;
      while (i < len) {
        const c = rawJson[i];
        if (c === '\\') {
          str += rawJson[i + 1] ?? '';
          i += 2;
          continue;
        }
        if (c === '"') {
          i += 1;
          break;
        }
        if (c === '\n') line += 1;
        str += c;
        i += 1;
      }

      if (top?.kind === 'object' && top.expectingKey) {
        top.currentKey = str;
        top.expectingKey = false;
        if (matchesTarget(str)) {
          return startLine;
        }
      } else if (top?.kind === 'array' && top.expectingItem) {
        top.expectingItem = false;
        if (matchesTarget(top.index)) {
          return startLine;
        }
      }
      continue;
    }

    if (ch === '{') {
      if (top?.kind === 'array' && top.expectingItem) {
        top.expectingItem = false;
        if (matchesTarget(top.index)) {
          return line;
        }
      }
      stack.push({ kind: 'object', currentKey: null, expectingKey: true });
      i += 1;
      continue;
    }

    if (ch === '[') {
      if (top?.kind === 'array' && top.expectingItem) {
        top.expectingItem = false;
        if (matchesTarget(top.index)) {
          return line;
        }
      }
      stack.push({ kind: 'array', index: 0, expectingItem: true });
      i += 1;
      continue;
    }

    if (ch === '}' || ch === ']') {
      stack.pop();
      i += 1;
      continue;
    }

    if (ch === ',') {
      if (top?.kind === 'object') {
        top.currentKey = null;
        top.expectingKey = true;
      } else if (top?.kind === 'array') {
        top.index += 1;
        top.expectingItem = true;
      }
      i += 1;
      continue;
    }

    if (ch === ':') {
      i += 1;
      continue;
    }

    // Примитивные значения (числа, true, false, null) внутри массива
    if (top?.kind === 'array' && top.expectingItem) {
      top.expectingItem = false;
      if (matchesTarget(top.index)) {
        return line;
      }
    }
    i += 1;
  }

  return null;
}
