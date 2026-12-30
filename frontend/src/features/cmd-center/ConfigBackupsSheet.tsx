import type { ConfigBackupItem, ConfigRollbackResult } from '@/api/dto/ops';
import { fetchConfigBackupContent, useConfigBackups, useConfigRollback } from '@/api/ops';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetBody,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { ConfigDiffDialog } from '@/features/cmd-center/ConfigDiffDialog';
import { formatDateTime } from '@/utils/format';
import { Diff, History, Loader2, RefreshCw, RotateCcw } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface ConfigBackupsSheetProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  npId: number;
  configPath: string;
  serverContent: string;
  isDirty?: boolean;
  transferUsers: boolean;
  onRolledBack: (result: ConfigRollbackResult) => void;
}

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function ConfigBackupsSheet({
  open,
  onOpenChange,
  npId,
  configPath,
  serverContent,
  isDirty = false,
  transferUsers,
  onRolledBack,
}: ConfigBackupsSheetProps) {
  const { t } = useTranslation();
  const backupsQuery = useConfigBackups(npId, open);
  const rollbackMutation = useConfigRollback(npId);

  const [loadingVersionId, setLoadingVersionId] = useState<string | null>(null);
  const [diffState, setDiffState] = useState<{
    backup: ConfigBackupItem;
    content: string;
  } | null>(null);
  const [rollbackTarget, setRollbackTarget] = useState<ConfigBackupItem | null>(null);

  const backups = backupsQuery.data ?? [];

  async function handleInspectDiff(backup: ConfigBackupItem) {
    if (loadingVersionId !== null) return;
    setLoadingVersionId(backup.version_id);
    try {
      const content = await fetchConfigBackupContent(npId, backup.version_id, transferUsers);
      setDiffState({ backup, content });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('configEditor.backups.readErrorToast'));
    } finally {
      setLoadingVersionId(null);
    }
  }

  async function executeRollback(backup: ConfigBackupItem) {
    try {
      const res = await rollbackMutation.mutateAsync({
        versionId: backup.version_id,
        transferUsers,
      });
      toast.success(t('configEditor.backups.rollbackSuccessToast', { version: backup.version_id }));
      setDiffState(null);
      setRollbackTarget(null);
      onRolledBack(res);
      onOpenChange(false);
    } catch (err) {
      toast.error(
        err instanceof Error ? err.message : t('configEditor.backups.rollbackErrorToast'),
      );
    }
  }

  const baseRollbackDesc = transferUsers
    ? t('configEditor.backups.rollbackSafeDescription')
    : t('configEditor.backups.rollbackRawDescription');
  const rollbackDescription = isDirty
    ? `${baseRollbackDesc}${t('configEditor.backups.rollbackDirtyWarning')}`
    : baseRollbackDesc;

  return (
    <>
      <Sheet open={open} onOpenChange={onOpenChange}>
        <SheetContent>
          <SheetHeader>
            <div className="flex items-center justify-between gap-2 pr-6">
              <div>
                <SheetTitle className="flex items-center gap-2">
                  <History className="size-4 text-brand-primary" aria-hidden="true" />
                  {t('configEditor.backups.title')}
                </SheetTitle>
                <SheetDescription className="font-mono text-xs">{configPath}</SheetDescription>
              </div>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                aria-label={t('common.refresh')}
                disabled={backupsQuery.isFetching}
                onClick={() => void backupsQuery.refetch()}
              >
                <RefreshCw
                  className={backupsQuery.isFetching ? 'size-3.5 animate-spin' : 'size-3.5'}
                  aria-hidden="true"
                />
              </Button>
            </div>
          </SheetHeader>

          <SheetBody className="space-y-3">
            {backupsQuery.isPending ? (
              <div className="space-y-2.5">
                <Skeleton className="h-20 w-full" />
                <Skeleton className="h-20 w-full" />
              </div>
            ) : backupsQuery.isError ? (
              <ErrorState
                title={t('configEditor.backups.loadErrorTitle')}
                message={backupsQuery.error.message}
                onRetry={() => void backupsQuery.refetch()}
              />
            ) : backups.length === 0 ? (
              <EmptyState
                title={t('configEditor.backups.emptyTitle')}
                description={t('configEditor.backups.emptyDescription')}
              />
            ) : (
              backups.map((b) => {
                const isLoading = loadingVersionId === b.version_id;
                return (
                  <div
                    key={b.version_id}
                    className="rounded-lg border border-border-subtle bg-elevated/40 p-3.5 space-y-2.5"
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <div className="truncate font-mono text-sm font-semibold text-primary">
                          {b.filename}
                        </div>
                        <div className="mt-0.5 text-xs text-muted tabular-nums">
                          {formatDateTime(b.created_at)} · {formatBytes(b.size_bytes)}
                        </div>
                      </div>
                    </div>

                    <div className="flex items-center justify-end gap-2">
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        disabled={loadingVersionId !== null || rollbackMutation.isPending}
                        onClick={() => void handleInspectDiff(b)}
                      >
                        {isLoading ? (
                          <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                        ) : (
                          <Diff className="size-3.5" aria-hidden="true" />
                        )}
                        {t('configEditor.backups.diffButton')}
                      </Button>
                      <Button
                        type="button"
                        size="sm"
                        variant="outline"
                        disabled={rollbackMutation.isPending}
                        onClick={() => setRollbackTarget(b)}
                      >
                        <RotateCcw className="size-3.5" aria-hidden="true" />
                        {t('configEditor.backups.rollbackButton')}
                      </Button>
                    </div>
                  </div>
                );
              })
            )}
          </SheetBody>
        </SheetContent>
      </Sheet>

      <ConfigDiffDialog
        open={Boolean(diffState)}
        onOpenChange={(next) => !next && setDiffState(null)}
        configPath={configPath}
        title={
          diffState
            ? t('configEditor.backups.diffTitle', { version: diffState.backup.version_id })
            : undefined
        }
        description={t('configEditor.backups.diffDescription')}
        confirmLabel={t('configEditor.backups.diffConfirm')}
        before={serverContent}
        after={diffState?.content ?? ''}
        isWriting={rollbackMutation.isPending}
        onConfirmWrite={() => {
          if (diffState) {
            setRollbackTarget(diffState.backup);
            setDiffState(null);
          }
        }}
      />

      <ConfirmDialog
        open={Boolean(rollbackTarget)}
        onOpenChange={(next) => !next && setRollbackTarget(null)}
        title={t('configEditor.backups.rollbackTitle', {
          version: rollbackTarget?.version_id ?? '',
        })}
        description={rollbackDescription}
        confirmLabel={t('configEditor.backups.rollbackConfirm')}
        variant={transferUsers ? 'default' : 'destructive'}
        isPending={rollbackMutation.isPending}
        onConfirm={() => (rollbackTarget ? executeRollback(rollbackTarget) : undefined)}
      />
    </>
  );
}
