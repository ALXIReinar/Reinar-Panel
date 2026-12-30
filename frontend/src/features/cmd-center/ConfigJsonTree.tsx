import { Button } from '@/components/ui/button';
import type { JsonPathSegment } from '@/features/cmd-center/configHelpers';
import { AlertTriangle, ChevronDown, ChevronRight, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';

interface ConfigJsonTreeProps {
  data: unknown;
  isStaleInvalid?: boolean;
  onSelectPath?: (path: JsonPathSegment[]) => void;
  onDeletePath: (path: JsonPathSegment[]) => void;
}

interface TreeNodeProps {
  label: string;
  value: unknown;
  path: JsonPathSegment[];
  depth: number;
  expandedSet: Set<string>;
  onToggle: (key: string) => void;
  onSelectPath?: (path: JsonPathSegment[]) => void;
  onDeletePath: (path: JsonPathSegment[]) => void;
}

function pathKey(path: JsonPathSegment[]): string {
  return path.map((seg) => (typeof seg === 'number' ? `[${seg}]` : seg)).join('.');
}

/** Переиндексирует раскрытые пути при удалении элемента массива, чтобы состояние [0] не переехало на [1] */
function remapExpandedAfterDelete(prev: Set<string>, deletedPath: JsonPathSegment[]): Set<string> {
  const deletedKey = pathKey(deletedPath);
  const lastSeg = deletedPath[deletedPath.length - 1];
  const parentPrefix = deletedPath.length > 1 ? pathKey(deletedPath.slice(0, -1)) : '';
  const next = new Set<string>();

  for (const key of prev) {
    if (key === deletedKey || key.startsWith(`${deletedKey}.`)) {
      continue;
    }
    if (typeof lastSeg === 'number') {
      const prefix = parentPrefix ? `${parentPrefix}.` : '';
      if (key.startsWith(`${prefix}[`)) {
        const rest = key.slice(prefix.length);
        const match = /^\[(\d+)\](.*)$/.exec(rest);
        if (match?.[1]) {
          const idx = Number(match[1]);
          if (idx > lastSeg) {
            next.add(`${prefix}[${idx - 1}]${match[2] ?? ''}`);
            continue;
          }
        }
      }
    }
    next.add(key);
  }
  return next;
}

function summarizeValue(val: unknown): string {
  if (val === null) return 'null';
  if (Array.isArray(val)) return `[${val.length}]`;
  if (typeof val === 'object') return `{${Object.keys(val as Record<string, unknown>).length}}`;
  if (typeof val === 'string') return val.length > 24 ? `"${val.slice(0, 24)}…"` : `"${val}"`;
  return String(val);
}

function JsonTreeNode({
  label,
  value,
  path,
  depth,
  expandedSet,
  onToggle,
  onSelectPath,
  onDeletePath,
}: TreeNodeProps) {
  const { t } = useTranslation();
  const isContainer = value !== null && typeof value === 'object';
  const key = pathKey(path);
  const expanded = expandedSet.has(key);

  const children: Array<{ key: JsonPathSegment; label: string; val: unknown }> = isContainer
    ? Array.isArray(value)
      ? value.map((item, idx) => ({ key: idx, label: `[${idx}]`, val: item }))
      : Object.entries(value as Record<string, unknown>).map(([k, v]) => ({
          key: k,
          label: k,
          val: v,
        }))
    : [];

  return (
    <div className="select-none">
      <div
        className="group flex items-center justify-between gap-1 rounded px-1.5 py-1 text-xs hover:bg-hover/70"
        style={{ paddingLeft: `${Math.min(depth, 10) * 12 + 6}px` }}
      >
        <div className="flex min-w-0 flex-1 items-center gap-1">
          {isContainer && children.length > 0 ? (
            <button
              type="button"
              onClick={() => onToggle(key)}
              aria-label={
                expanded
                  ? t('configEditor.tree.collapseAria', { label })
                  : t('configEditor.tree.expandAria', { label })
              }
              className="rounded p-0.5 text-muted hover:text-primary cursor-pointer"
            >
              {expanded ? (
                <ChevronDown className="size-3.5" aria-hidden="true" />
              ) : (
                <ChevronRight className="size-3.5" aria-hidden="true" />
              )}
            </button>
          ) : (
            <span className="inline-block w-4 shrink-0" />
          )}
          <button
            type="button"
            onClick={() => onSelectPath?.(path)}
            className="flex min-w-0 flex-1 items-center gap-1.5 text-left cursor-pointer"
          >
            <span className="truncate font-mono font-medium text-status-info">{label}</span>
            <span className="truncate font-mono text-xs text-muted">{summarizeValue(value)}</span>
          </button>
        </div>

        <Button
          type="button"
          size="iconSm"
          variant="ghost"
          aria-label={t('configEditor.tree.removeAria', { path: path.join('.') })}
          className="size-6 shrink-0 opacity-70 group-hover:opacity-100"
          onClick={() => onDeletePath(path)}
        >
          <Trash2 className="size-3 text-status-error" aria-hidden="true" />
        </Button>
      </div>

      {isContainer && expanded && children.length > 0 ? (
        <div>
          {children.map((child) => (
            <JsonTreeNode
              key={pathKey([...path, child.key])}
              label={child.label}
              value={child.val}
              path={[...path, child.key]}
              depth={depth + 1}
              expandedSet={expandedSet}
              onToggle={onToggle}
              onSelectPath={onSelectPath}
              onDeletePath={onDeletePath}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function ConfigJsonTree({
  data,
  isStaleInvalid = false,
  onSelectPath,
  onDeletePath,
}: ConfigJsonTreeProps) {
  const { t } = useTranslation();

  // Раскрываем корневые ключи первого уровня по умолчанию
  const [expandedSet, setExpandedSet] = useState<Set<string>>(() => {
    const initial = new Set<string>();
    if (data && typeof data === 'object') {
      if (Array.isArray(data)) {
        data.forEach((_, idx) => initial.add(`[${idx}]`));
      } else {
        for (const k of Object.keys(data as Record<string, unknown>)) {
          initial.add(k);
        }
      }
    }
    return initial;
  });

  function handleToggle(key: string) {
    setExpandedSet((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  function handleDelete(path: JsonPathSegment[]) {
    setExpandedSet((prev) => remapExpandedAfterDelete(prev, path));
    onDeletePath(path);
  }

  if (data === null || typeof data !== 'object') {
    return (
      <div className="rounded-md border border-border-subtle bg-elevated/40 p-3 text-sm text-muted">
        {t('configEditor.tree.invalidOrPrimitive')}
      </div>
    );
  }

  const rootEntries: Array<{ key: JsonPathSegment; label: string; val: unknown }> = Array.isArray(
    data,
  )
    ? data.map((item, idx) => ({ key: idx, label: `[${idx}]`, val: item }))
    : Object.entries(data as Record<string, unknown>).map(([k, v]) => ({
        key: k,
        label: k,
        val: v,
      }));

  return (
    <div className="flex max-h-[520px] flex-col rounded-md border border-border-subtle bg-elevated/40 p-2.5">
      <div className="mb-2 flex items-center justify-between px-1.5 text-xs font-semibold uppercase tracking-wide text-secondary">
        <span>{t('configEditor.tree.title')}</span>
        <span className="font-mono text-muted">{rootEntries.length}</span>
      </div>

      {isStaleInvalid ? (
        <div className="mb-2 flex items-center gap-1.5 rounded border border-status-warn/40 bg-status-warn-bg/40 px-2 py-1 text-xs text-status-warn">
          <AlertTriangle className="size-3.5 shrink-0" aria-hidden="true" />
          <span>{t('configEditor.tree.invalidHint')}</span>
        </div>
      ) : null}

      <div className="overflow-auto pr-0.5 space-y-0.5">
        {rootEntries.map((entry) => (
          <JsonTreeNode
            key={pathKey([entry.key])}
            label={entry.label}
            value={entry.val}
            path={[entry.key]}
            depth={0}
            expandedSet={expandedSet}
            onToggle={handleToggle}
            onSelectPath={onSelectPath}
            onDeletePath={handleDelete}
          />
        ))}
      </div>
    </div>
  );
}
