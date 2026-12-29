import { CodeEditor } from '@/components/common/CodeEditor';
import { CopyButton } from '@/components/common/CopyButton';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { cn } from '@/utils/cn';
import {
  ChevronDown,
  ChevronRight,
  FileUp,
  FolderTree,
  GripVertical,
  Pencil,
  Sparkles,
  Trash2,
} from 'lucide-react';
import { type ChangeEvent, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

const SAMPLE_XRAY_CONFIG = `{
  "inbounds": [
    {
      "tag": "vless-reality-tcp",
      "listen": "0.0.0.0",
      "port": 443,
      "protocol": "vless",
      "streamSettings": {
        "network": "tcp",
        "security": "reality",
        "realitySettings": {
          "serverNames": ["example.com"],
          "shortIds": ["1a2b3c4d"]
        }
      }
    }
  ]
}`;

const RUNTIME_TOKENS = [
  { token: '{user_uuid}', sample: '550e8400-e29b-41d4-a716-446655440000' },
  { token: '{n_address}', sample: 'de1.vpn.example.com' },
  { token: '{n_title}', sample: 'DE%20Frankfurt%20VLESS' },
  { token: '{flow}', sample: 'xtls-rprx-vision' },
  { token: '{fp}', sample: 'chrome' },
  { token: '{public_key}', sample: 'AQIDBAUGBwgJCgsMDQ4PEBES' },
];

type PickerViewMode = 'text' | 'tree' | 'edit';

interface JsonKeyTreeBuilderProps {
  urlTemplate: string;
  readOnly: boolean;
  onInsertToken: (token: string) => void;
}

function resolvePath(obj: unknown, triplePath: string): string | null {
  const parts = triplePath.split('___');
  let cur: unknown = obj;
  for (const part of parts) {
    if (cur === null || cur === undefined) return null;
    if (Array.isArray(cur)) {
      const idx = Number(part);
      if (!Number.isInteger(idx) || idx < 0 || idx >= cur.length) return null;
      cur = cur[idx];
    } else if (typeof cur === 'object') {
      cur = (cur as Record<string, unknown>)[part];
    } else {
      return null;
    }
  }
  if (cur === null || cur === undefined) return null;
  if (typeof cur === 'object') return JSON.stringify(cur);
  return String(cur);
}

function renderLivePreview(
  template: string,
  parsedJson: unknown,
): {
  rendered: string;
  unresolved: string[];
} {
  if (!template.trim()) {
    return { rendered: '', unresolved: [] };
  }
  const unresolved: string[] = [];
  let out = template.replace(/\{\{([^}]+)\}\}/g, (match, rawPath: string) => {
    const val = parsedJson ? resolvePath(parsedJson, rawPath.trim()) : null;
    if (val === null) {
      unresolved.push(match);
      return match;
    }
    return val;
  });

  const runtimeMap = new Map(RUNTIME_TOKENS.map((r) => [r.token, r.sample]));
  out = out.replace(/\{([^{}]+)\}/g, (match) => {
    const sample = runtimeMap.get(match);
    if (sample !== undefined) return sample;
    unresolved.push(match);
    return match;
  });

  return { rendered: out, unresolved };
}

interface TreeNodeProps {
  label: string;
  value: unknown;
  pathParts: string[];
  depth: number;
  readOnly: boolean;
  onInsertToken: (token: string) => void;
}

function JsonTreeNode({ label, value, pathParts, depth, readOnly, onInsertToken }: TreeNodeProps) {
  const { t } = useTranslation();
  const [expanded, setExpanded] = useState(depth < 3);
  const isContainer = value !== null && typeof value === 'object';
  const placeholder = `{{${pathParts.join('___')}}}`;

  function handleDragStart(e: React.DragEvent) {
    e.dataTransfer.setData('text/plain', placeholder);
    e.dataTransfer.effectAllowed = 'copy';
  }

  if (!isContainer) {
    return (
      <button
        type="button"
        draggable={!readOnly}
        onDragStart={handleDragStart}
        disabled={readOnly}
        onClick={() => onInsertToken(placeholder)}
        title={readOnly ? placeholder : t('templates.urlBuilder.insertTooltip', { placeholder })}
        className={cn(
          'group flex w-full items-center justify-between gap-2 rounded-md border border-transparent px-2 py-1 text-left text-xs transition-colors',
          !readOnly
            ? 'cursor-grab hover:border-status-info/40 hover:bg-status-info-bg/20 active:cursor-grabbing'
            : 'opacity-80',
        )}
        style={{ paddingLeft: `${depth * 14 + 8}px` }}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          {!readOnly ? (
            <GripVertical className="size-3 shrink-0 text-muted group-hover:text-status-info" />
          ) : null}
          <span className="font-mono font-medium text-status-info">{label}</span>
          <span className="text-muted">:</span>
          <span className="truncate font-mono text-status-ok">{JSON.stringify(value)}</span>
        </span>
        <span className="hidden shrink-0 rounded bg-elevated px-1.5 py-0.5 font-mono text-xs text-secondary group-hover:inline">
          {t('templates.urlBuilder.insertHint')}
        </span>
      </button>
    );
  }

  const entries: Array<[string, unknown]> = Array.isArray(value)
    ? value.map((item, idx) => [String(idx), item])
    : Object.entries(value as Record<string, unknown>);

  return (
    <div>
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="flex w-full items-center gap-1.5 rounded px-2 py-1 text-left text-xs text-primary hover:bg-hover/60 cursor-pointer"
        style={{ paddingLeft: `${depth * 14 + 6}px` }}
      >
        {expanded ? (
          <ChevronDown className="size-3.5 shrink-0 text-muted" />
        ) : (
          <ChevronRight className="size-3.5 shrink-0 text-muted" />
        )}
        <span className="font-mono font-semibold text-primary">{label}</span>
        <span className="font-mono text-xs text-muted">
          {Array.isArray(value) ? `[${entries.length}]` : `{${entries.length}}`}
        </span>
      </button>
      {expanded
        ? entries.map(([k, v]) => (
            <JsonTreeNode
              key={`${pathParts.join('_')}_${k}`}
              label={k}
              value={v}
              pathParts={[...pathParts, k]}
              depth={depth + 1}
              readOnly={readOnly}
              onInsertToken={onInsertToken}
            />
          ))
        : null}
    </div>
  );
}

export function JsonKeyTreeBuilder({
  urlTemplate,
  readOnly,
  onInsertToken,
}: JsonKeyTreeBuilderProps) {
  const { t } = useTranslation();
  const [sampleRaw, setSampleRaw] = useState(SAMPLE_XRAY_CONFIG);
  // P2 #14: по умолчанию показываем в read-only текстовом режиме с переключателем на дерево
  const [viewMode, setViewMode] = useState<PickerViewMode>('text');
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  const parsed = useMemo(() => {
    if (!sampleRaw.trim()) return { ok: false as const, error: null, data: null };
    try {
      return { ok: true as const, error: null, data: JSON.parse(sampleRaw) as unknown };
    } catch (err) {
      return {
        ok: false as const,
        error: err instanceof Error ? err.message : t('templates.validation.invalidJson'),
        data: null,
      };
    }
  }, [sampleRaw, t]);

  const preview = useMemo(
    () => renderLivePreview(urlTemplate, parsed.data),
    [urlTemplate, parsed.data],
  );

  function handleFileUpload(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === 'string') {
        setSampleRaw(reader.result);
        setViewMode('tree');
      }
    };
    reader.readAsText(file);
    e.target.value = '';
  }

  const rootEntries: Array<[string, unknown]> =
    parsed.ok && parsed.data && typeof parsed.data === 'object'
      ? Array.isArray(parsed.data)
        ? parsed.data.map((item, idx) => [String(idx), item])
        : Object.entries(parsed.data as Record<string, unknown>)
      : [];

  return (
    <div className="space-y-3">
      {/* Runtime token pills (drag or click) */}
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs font-medium text-secondary mr-1">
          {t('templates.urlBuilder.runtimeTokens')}
        </span>
        {RUNTIME_TOKENS.map((rt) => (
          <button
            key={rt.token}
            type="button"
            draggable={!readOnly}
            onDragStart={(e) => e.dataTransfer.setData('text/plain', rt.token)}
            disabled={readOnly}
            onClick={() => onInsertToken(rt.token)}
            className="inline-flex items-center gap-1 rounded-md border border-status-warn/35 bg-status-warn-bg/30 px-2 py-0.5 font-mono text-xs font-medium text-status-warn transition-colors hover:bg-status-warn-bg/60 disabled:opacity-50 cursor-pointer"
          >
            {rt.token}
          </button>
        ))}
      </div>

      {/* Config JSON Key Picker: текстовый режим (read-only) по умолчанию + переключатель на дерево */}
      <div className="rounded-lg border border-border-subtle bg-elevated/35 p-3 space-y-2.5">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-secondary">
              {t('templates.urlBuilder.title')}
            </span>
            <Badge variant="info">{t('templates.urlBuilder.dragHint')}</Badge>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            <input
              ref={fileInputRef}
              type="file"
              accept=".json,application/json"
              className="hidden"
              onChange={handleFileUpload}
            />
            <Button
              type="button"
              size="sm"
              variant="secondary"
              onClick={() => fileInputRef.current?.click()}
            >
              <FileUp className="size-3.5" aria-hidden="true" />
              {t('templates.urlBuilder.loadFile')}
            </Button>
            <Button
              type="button"
              size="sm"
              variant={viewMode === 'tree' ? 'secondary' : 'ghost'}
              onClick={() => setViewMode((prev) => (prev === 'tree' ? 'text' : 'tree'))}
            >
              <FolderTree className="size-3.5" aria-hidden="true" />
              {viewMode === 'tree'
                ? t('templates.urlBuilder.showText')
                : t('templates.urlBuilder.showTree')}
            </Button>
            <Button
              type="button"
              size="sm"
              variant={viewMode === 'edit' ? 'secondary' : 'ghost'}
              onClick={() => setViewMode((prev) => (prev === 'edit' ? 'text' : 'edit'))}
            >
              <Pencil className="size-3.5" aria-hidden="true" />
              {t('templates.urlBuilder.editJson')}
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                setSampleRaw(SAMPLE_XRAY_CONFIG);
                setViewMode('text');
              }}
            >
              <Sparkles className="size-3.5" aria-hidden="true" />
              {t('templates.urlBuilder.xraySample')}
            </Button>
            {sampleRaw ? (
              <Button
                type="button"
                size="iconSm"
                variant="ghost"
                aria-label={t('templates.urlBuilder.clearSample')}
                onClick={() => setSampleRaw('')}
              >
                <Trash2 className="size-3.5 text-muted" aria-hidden="true" />
              </Button>
            ) : null}
          </div>
        </div>

        {viewMode === 'edit' ? (
          <textarea
            value={sampleRaw}
            onChange={(e) => setSampleRaw(e.target.value)}
            rows={8}
            placeholder={t('templates.urlBuilder.pastePlaceholder')}
            className="w-full rounded-md border border-border-strong bg-surface p-2.5 font-mono text-xs text-primary focus:outline-none focus:ring-2 focus:ring-brand-primary/40"
          />
        ) : viewMode === 'text' ? (
          sampleRaw.trim() ? (
            <CodeEditor
              value={sampleRaw}
              language="json"
              readOnly
              minHeight="160px"
              ariaLabel={t('templates.urlBuilder.title')}
            />
          ) : (
            <div className="py-4 text-center text-sm text-muted">
              {t('templates.urlBuilder.emptyHint')}
            </div>
          )
        ) : parsed.error ? (
          <div className="rounded-md border border-status-error/40 bg-status-error-bg/20 p-2.5 font-mono text-xs text-status-error">
            {t('templates.urlBuilder.parseError', { error: parsed.error })}
          </div>
        ) : rootEntries.length === 0 ? (
          <div className="py-4 text-center text-sm text-muted">
            {t('templates.urlBuilder.emptyHint')}
          </div>
        ) : (
          <div className="max-h-56 overflow-y-auto rounded-md border border-border-subtle bg-surface p-1.5">
            {rootEntries.map(([k, v]) => (
              <JsonTreeNode
                key={k}
                label={k}
                value={v}
                pathParts={[k]}
                depth={0}
                readOnly={readOnly}
                onInsertToken={onInsertToken}
              />
            ))}
          </div>
        )}
      </div>

      {/* Live pre-rendered subscription URL preview */}
      <div className="rounded-lg border border-border-subtle bg-surface p-3 space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-secondary">
              {t('templates.urlBuilder.livePreviewTitle')}
            </span>
            {preview.unresolved.length > 0 ? (
              <Badge variant="warn">
                {t('templates.urlBuilder.unresolvedCount', { count: preview.unresolved.length })}
              </Badge>
            ) : preview.rendered ? (
              <Badge variant="ok">{t('templates.urlBuilder.resolved')}</Badge>
            ) : null}
          </div>
          {preview.rendered ? <CopyButton value={preview.rendered} compact /> : null}
        </div>
        <div className="rounded border border-border-subtle/70 bg-elevated px-3 py-2 font-mono text-xs text-primary break-all">
          {preview.rendered || '—'}
        </div>
      </div>
    </div>
  );
}
