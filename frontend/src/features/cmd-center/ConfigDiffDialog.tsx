import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { type DiffLine, computeLineDiff } from '@/features/cmd-center/commandSafety';
import { cn } from '@/utils/cn';
import { Loader2, Save } from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface ConfigDiffDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  configPath: string;
  title?: string;
  description?: string;
  confirmLabel?: string;
  before: string;
  after: string;
  isWriting: boolean;
  onConfirmWrite: () => void;
}

const CONTEXT_RADIUS = 3;

type DiffRow = DiffLine | { kind: 'sep'; id: string; skipped: number };

function filterContextHunks(lines: DiffLine[]): DiffRow[] {
  const changedIndices: number[] = [];
  lines.forEach((l, i) => {
    if (l.kind !== 'same') changedIndices.push(i);
  });
  if (changedIndices.length === 0) return [];

  const keep = new Set<number>();
  for (const idx of changedIndices) {
    for (
      let j = Math.max(0, idx - CONTEXT_RADIUS);
      j <= Math.min(lines.length - 1, idx + CONTEXT_RADIUS);
      j++
    ) {
      keep.add(j);
    }
  }

  const out: DiffRow[] = [];
  let skipped = 0;
  for (let i = 0; i < lines.length; i++) {
    if (keep.has(i)) {
      if (skipped > 0) {
        out.push({ kind: 'sep', id: `sep-before-${i}`, skipped });
        skipped = 0;
      }
      const line = lines[i];
      if (line) out.push(line);
    } else {
      skipped += 1;
    }
  }
  if (skipped > 0) {
    out.push({ kind: 'sep', id: `sep-end-${lines.length}`, skipped });
  }
  return out;
}

export function ConfigDiffDialog({
  open,
  onOpenChange,
  configPath,
  title,
  description,
  confirmLabel,
  before,
  after,
  isWriting,
  onConfirmWrite,
}: ConfigDiffDialogProps) {
  const { t } = useTranslation();
  const [showFull, setShowFull] = useState(false);

  useEffect(() => {
    if (!open) {
      setShowFull(false);
    }
  }, [open]);

  // Не вычисляем дифф пока модалка закрыта — устраняет лаг при наборе и фриз скролла (H-02)
  const { visibleRows, addedCount, removedCount } = useMemo(() => {
    if (!open) {
      return { visibleRows: [] as DiffRow[], addedCount: 0, removedCount: 0 };
    }
    const all = computeLineDiff(before, after);
    let added = 0;
    let removed = 0;
    for (const l of all) {
      if (l.kind === 'added') added += 1;
      else if (l.kind === 'removed') removed += 1;
    }
    const rows: DiffRow[] = showFull ? all : filterContextHunks(all);
    return { visibleRows: rows, addedCount: added, removedCount: removed };
  }, [open, before, after, showFull]);

  const changedCount = addedCount + removedCount;

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl">
        <DialogHeader>
          <div className="flex flex-wrap items-center justify-between gap-2 pr-6">
            <div>
              <DialogTitle>{title ?? t('configEditor.diffDialogTitle')}</DialogTitle>
              <DialogDescription>
                {description ?? t('configEditor.diffDialogDescription', { configPath })}
              </DialogDescription>
            </div>
            {changedCount > 0 ? (
              <div className="flex items-center gap-2 text-xs font-mono tabular-nums">
                <span className="rounded bg-status-ok-bg px-2 py-0.5 text-status-ok">
                  +{addedCount}
                </span>
                <span className="rounded bg-status-error-bg px-2 py-0.5 text-status-error">
                  -{removedCount}
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setShowFull((prev) => !prev)}
                >
                  {showFull ? t('configEditor.diff.changesOnly') : t('configEditor.diff.fullFile')}
                </Button>
              </div>
            ) : null}
          </div>
        </DialogHeader>

        <div className="max-h-[58vh] overflow-auto rounded-md border border-border-subtle bg-elevated font-mono text-xs will-change-scroll">
          {changedCount === 0 ? (
            <div className="p-4 text-secondary">{t('configEditor.diffNoChanges')}</div>
          ) : (
            <div>
              {visibleRows.map((row) => {
                if (row.kind === 'sep') {
                  return (
                    <div
                      key={row.id}
                      className="border-y border-border-subtle/50 bg-surface px-4 py-1 text-center text-xs text-muted"
                    >
                      {t('configEditor.diff.hiddenLines', { count: row.skipped })}
                    </div>
                  );
                }
                return (
                  <div
                    key={`${row.kind}-${row.lineNumberOld ?? 'x'}-${row.lineNumberNew ?? 'y'}`}
                    className={cn(
                      'flex gap-3 px-3 py-0.5 whitespace-pre',
                      row.kind === 'added'
                        ? 'bg-status-ok-bg/70 text-status-ok'
                        : row.kind === 'removed'
                          ? 'bg-status-error-bg/70 text-status-error'
                          : 'text-secondary',
                    )}
                  >
                    <span className="w-8 shrink-0 select-none text-right text-muted tabular-nums">
                      {row.lineNumberOld ?? ''}
                    </span>
                    <span className="w-8 shrink-0 select-none text-right text-muted tabular-nums">
                      {row.lineNumberNew ?? ''}
                    </span>
                    <span className="w-3 shrink-0 select-none">
                      {row.kind === 'added' ? '+' : row.kind === 'removed' ? '-' : ' '}
                    </span>
                    <span className="min-w-0 flex-1">{row.text}</span>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        <DialogFooter>
          <Button
            type="button"
            variant="secondary"
            disabled={isWriting}
            onClick={() => onOpenChange(false)}
          >
            {t('common.cancel')}
          </Button>
          <Button type="button" disabled={isWriting || changedCount === 0} onClick={onConfirmWrite}>
            {isWriting ? (
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            ) : (
              <Save className="size-4" aria-hidden="true" />
            )}
            {isWriting
              ? t('configEditor.writing')
              : (confirmLabel ?? t('configEditor.diffConfirmWrite'))}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
