import type { AdminSeance } from '@/api/dto/auth';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyButton } from '@/components/common/CopyButton';
import { DataTable } from '@/components/common/DataTable';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { formatDateTime, parseUserAgent } from '@/utils/format';
import type { ColumnDef } from '@tanstack/react-table';
import { Laptop, LogOut, RefreshCw, Smartphone } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface SeancesViewProps {
  seances: AdminSeance[];
  isLoading: boolean;
  isFetching: boolean;
  isRevoking: boolean;
  error: Error | null;
  onRetry: () => void;
  onRevoke: (sessionId: string) => Promise<boolean>;
  onRevokeAllOthers?: () => Promise<boolean>;
}

export function SeancesView({
  seances,
  isLoading,
  isFetching,
  isRevoking,
  error,
  onRetry,
  onRevoke,
  onRevokeAllOthers,
}: SeancesViewProps) {
  const { t } = useTranslation();
  const [revokingSession, setRevokingSession] = useState<AdminSeance | null>(null);
  const [revokeAllOpen, setRevokeAllOpen] = useState(false);

  const otherSessionsCount = useMemo(() => seances.filter((s) => !s.is_current).length, [seances]);

  const columns = useMemo<ColumnDef<AdminSeance, unknown>[]>(
    () => [
      {
        accessorKey: 'ip',
        header: t('seances.columns.ip'),
        cell: ({ row }) => (
          <div className="flex items-center gap-1.5">
            <span className="font-mono text-sm tabular-nums">{row.original.ip}</span>
            <CopyButton value={row.original.ip} compact />
          </div>
        ),
      },
      {
        accessorKey: 'user_agent',
        header: t('seances.columns.userAgent'),
        cell: ({ row }) => {
          const parsed = parseUserAgent(row.original.user_agent);
          const label = row.original.device_label?.trim() || parsed.label;
          const isMobile = parsed.device === 'mobile' || /ios|android|iphone|ipad/i.test(label);
          const Icon = isMobile ? Smartphone : Laptop;
          return (
            <Tooltip>
              <TooltipTrigger asChild>
                <div className="flex items-center gap-2 min-w-0 max-w-xs">
                  <Icon className="size-4 shrink-0 text-secondary" aria-hidden="true" />
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium text-primary">{label}</div>
                    {row.original.user_agent ? (
                      <div className="truncate font-mono text-xs text-muted">
                        {row.original.user_agent}
                      </div>
                    ) : null}
                  </div>
                </div>
              </TooltipTrigger>
              <TooltipContent className="max-w-md break-all font-mono text-xs space-y-1">
                <div>{row.original.user_agent ?? t('common.unknown')}</div>
                {row.original.device_id ? (
                  <div className="text-muted">
                    {t('seances.deviceId')}: {row.original.device_id}
                  </div>
                ) : null}
              </TooltipContent>
            </Tooltip>
          );
        },
      },
      {
        accessorKey: 'iat',
        header: t('seances.columns.issuedAt'),
        cell: ({ row }) => (
          <span className="text-sm text-secondary tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.iat)}
          </span>
        ),
      },
      {
        accessorKey: 'exp',
        header: t('seances.columns.expiresAt'),
        cell: ({ row }) => (
          <span className="text-sm text-secondary tabular-nums whitespace-nowrap">
            {formatDateTime(row.original.exp)}
          </span>
        ),
      },
      {
        id: 'scope',
        header: t('seances.columns.scope'),
        cell: ({ row }) => (
          <StatusBadge
            variant={row.original.is_current ? 'ok' : 'info'}
            label={
              row.original.is_current ? t('seances.currentSession') : t('seances.activeSession')
            }
          />
        ),
      },
      {
        id: 'actions',
        header: t('common.actions'),
        cell: ({ row }) =>
          row.original.is_current ? (
            <span className="text-xs text-muted">—</span>
          ) : (
            <Button
              type="button"
              variant="ghost"
              size="sm"
              className="text-secondary hover:text-status-error"
              onClick={() => setRevokingSession(row.original)}
            >
              <LogOut className="size-3.5" aria-hidden="true" />
              {t('seances.revoke')}
            </Button>
          ),
      },
    ],
    [t],
  );

  async function confirmRevoke() {
    if (!revokingSession) {
      return;
    }
    const ok = await onRevoke(revokingSession.session_id);
    if (ok) {
      setRevokingSession(null);
    }
  }

  async function confirmRevokeAll() {
    if (!onRevokeAllOthers) return;
    const ok = await onRevokeAllOthers();
    if (ok) {
      setRevokeAllOpen(false);
    }
  }

  const revokingDeviceLabel = revokingSession
    ? revokingSession.device_label?.trim() || parseUserAgent(revokingSession.user_agent).label
    : t('common.unknown');

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('seances.title')}
        description={t('seances.description')}
        actions={
          <div className="flex items-center gap-2">
            {onRevokeAllOthers && otherSessionsCount > 0 ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="border-status-error/40 text-status-error hover:bg-status-error-bg hover:text-status-error"
                disabled={isRevoking}
                onClick={() => setRevokeAllOpen(true)}
              >
                <LogOut className="size-3.5" aria-hidden="true" />
                {t('seances.revokeAllOthers')} ({otherSessionsCount})
              </Button>
            ) : null}
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={onRetry}
              disabled={isFetching}
            >
              <RefreshCw
                className={isFetching ? 'size-4 animate-spin' : 'size-4'}
                aria-hidden="true"
              />
              {t('common.refresh')}
            </Button>
          </div>
        }
      />

      {error ? (
        <ErrorState title={t('seances.errorTitle')} message={error.message} onRetry={onRetry} />
      ) : (
        <DataTable
          columns={columns}
          data={seances}
          isLoading={isLoading}
          skeletonRows={3}
          emptyTitle={t('seances.emptyTitle')}
          emptyDescription={t('seances.emptyDescription')}
          getRowId={(row) => row.session_id}
        />
      )}

      <ConfirmDialog
        open={revokingSession !== null}
        onOpenChange={(open) => (!open ? setRevokingSession(null) : undefined)}
        title={t('seances.revokeTitle')}
        description={t('seances.revokeDescription', {
          ip: revokingSession?.ip ?? '',
          ua: revokingDeviceLabel,
        })}
        confirmLabel={t('seances.revokeConfirm')}
        isPending={isRevoking}
        onConfirm={confirmRevoke}
      />

      <ConfirmDialog
        open={revokeAllOpen}
        onOpenChange={setRevokeAllOpen}
        title={t('seances.revokeAllTitle', { count: otherSessionsCount })}
        description={t('seances.revokeAllDescription')}
        confirmLabel={t('seances.revokeAllConfirm')}
        isPending={isRevoking}
        onConfirm={confirmRevokeAll}
      />
    </div>
  );
}
