import { useGlobalVnodes } from '@/api/nodes';
import { useExecHistory } from '@/api/ops';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { StatusBadge } from '@/components/common/StatusBadge';
import type { BadgeVariant } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { HistoryFiltersBar } from '@/features/history/HistoryFiltersBar';
import { HistoryRecordDetails } from '@/features/history/HistoryRecordDetails';
import { formatDateTime } from '@/utils/format';
import { ChevronDown, ChevronUp, Play, RefreshCw } from 'lucide-react';
import { type FormEvent, Fragment, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

const PAGE_LIMIT = 20;

function historyStatusBadge(status: number): {
  variant: BadgeVariant;
  key: 'pending' | 'success' | 'nodeError' | 'panelError' | 'unknown';
} {
  if (status === 1) return { variant: 'warn', key: 'pending' };
  if (status === 2) return { variant: 'ok', key: 'success' };
  if (status === 3) return { variant: 'error', key: 'nodeError' };
  if (status === 4) return { variant: 'error', key: 'panelError' };
  return { variant: 'neutral', key: 'unknown' };
}

export default function HistoryPage() {
  const { t } = useTranslation();
  const [sortBy, setSortBy] = useState<'asc' | 'desc'>('desc');
  const [cursorStack, setCursorStack] = useState<number[]>([]);
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const [draftCmd, setDraftCmd] = useState('');
  const [appliedCmd, setAppliedCmd] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');
  const [vnodeFilter, setVnodeFilter] = useState<string>('all');

  const lastId = cursorStack.at(-1) ?? null;
  const vnodesQuery = useGlobalVnodes();
  const query = useExecHistory({
    lastId,
    sortBy,
    limit: PAGE_LIMIT,
    command: appliedCmd || undefined,
    status: statusFilter === 'all' ? null : Number(statusFilter),
    nodeProtoId: vnodeFilter === 'all' ? null : Number(vnodeFilter),
  });

  const records = query.data ?? [];
  const lastRecord = records.at(-1);

  function resetPagination() {
    setCursorStack([]);
    setExpandedId(null);
  }

  function handleApplySearch(event: FormEvent) {
    event.preventDefault();
    setAppliedCmd(draftCmd.trim());
    resetPagination();
  }

  function handleResetFilters() {
    setDraftCmd('');
    setAppliedCmd('');
    setStatusFilter('all');
    setVnodeFilter('all');
    resetPagination();
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('history.title')}
        description={t('history.description')}
        actions={
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={query.isFetching}
            onClick={() => void query.refetch()}
          >
            <RefreshCw
              className={query.isFetching ? 'size-4 animate-spin' : 'size-4'}
              aria-hidden="true"
            />
            {t('common.refresh')}
          </Button>
        }
      />

      <HistoryFiltersBar
        draftCmd={draftCmd}
        onDraftCmdChange={setDraftCmd}
        appliedCmd={appliedCmd}
        statusFilter={statusFilter}
        onStatusFilterChange={(val) => {
          setStatusFilter(val);
          resetPagination();
        }}
        vnodeFilter={vnodeFilter}
        onVnodeFilterChange={(val) => {
          setVnodeFilter(val);
          resetPagination();
        }}
        vnodes={vnodesQuery.data ?? []}
        sortBy={sortBy}
        onSortByChange={(val) => {
          setSortBy(val);
          resetPagination();
        }}
        canPrev={cursorStack.length > 0}
        canNext={records.length >= PAGE_LIMIT && Boolean(lastRecord)}
        onPrev={() => setCursorStack((prev) => prev.slice(0, -1))}
        onNext={() => {
          if (lastRecord) {
            setCursorStack((prev) => [...prev, lastRecord.id]);
          }
        }}
        onApply={handleApplySearch}
        onReset={handleResetFilters}
      />

      {query.isError ? (
        <ErrorState
          title={t('history.errorTitle')}
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : query.isPending ? (
        <Skeleton className="h-72 w-full" />
      ) : records.length === 0 ? (
        <EmptyState title={t('history.emptyTitle')} description={t('history.emptyDescription')} />
      ) : (
        <div className="overflow-hidden rounded-lg border border-border-subtle bg-surface">
          <div className="w-full overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border-subtle bg-elevated text-xs font-semibold uppercase tracking-wide text-secondary">
                  <th className="h-10 px-4">{t('history.columns.id')}</th>
                  <th className="h-10 px-4">{t('history.columns.status')}</th>
                  <th className="h-10 px-4">{t('history.columns.command')}</th>
                  <th className="h-10 px-4">{t('history.columns.target')}</th>
                  <th className="h-10 px-4">{t('history.columns.vnodeId')}</th>
                  <th className="h-10 px-4">{t('history.columns.exitCode')}</th>
                  <th className="h-10 px-4">{t('history.columns.httpCode')}</th>
                  <th className="h-10 px-4">{t('history.columns.createdAt')}</th>
                  <th className="h-10 px-4 text-right">{t('history.columns.details')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {records.map((rec) => {
                  const badge = historyStatusBadge(rec.status);
                  const expanded = expandedId === rec.id;
                  const label =
                    badge.key === 'unknown'
                      ? t('history.statuses.unknown', { code: rec.status })
                      : t(`history.statuses.${badge.key}`);
                  const rerunHref = `/cmd-center?cmd=${encodeURIComponent(rec.command)}${
                    rec.node_proto_id ? `&vnode=${rec.node_proto_id}` : ''
                  }`;

                  return (
                    <Fragment key={rec.id}>
                      {/* Клик по всей строке раскрывает stdout/stderr (F-17, M-SRE-3) */}
                      <tr
                        tabIndex={0}
                        onClick={() => setExpandedId(expanded ? null : rec.id)}
                        onKeyDown={(e) => {
                          if (e.key === 'Enter' || e.key === ' ') {
                            e.preventDefault();
                            setExpandedId(expanded ? null : rec.id);
                          }
                        }}
                        className="h-11 cursor-pointer hover:bg-hover/60"
                      >
                        <td className="px-4 font-mono text-xs text-muted tabular-nums">
                          #{rec.id}
                        </td>
                        <td className="px-4">
                          <StatusBadge variant={badge.variant} label={label} />
                        </td>
                        <td className="max-w-xs truncate px-4 font-mono text-xs text-primary">
                          {rec.command}
                        </td>
                        <td className="px-4 font-mono text-xs text-secondary tabular-nums whitespace-nowrap">
                          {rec.private_ip ? `${rec.private_ip}:${rec.api_port ?? ''}` : '—'}
                        </td>
                        <td
                          className="px-4 font-mono text-xs tabular-nums"
                          onClick={(e) => e.stopPropagation()}
                          onKeyDown={(e) => e.stopPropagation()}
                        >
                          {rec.node_proto_id ? (
                            <Link
                              to={`/vnodes/${rec.node_proto_id}`}
                              className="text-brand-primary hover:underline"
                            >
                              #{rec.node_proto_id}
                            </Link>
                          ) : (
                            '—'
                          )}
                        </td>
                        <td className="px-4 font-mono text-xs tabular-nums">
                          {rec.exit_code ?? '—'}
                        </td>
                        <td className="px-4 font-mono text-xs tabular-nums">
                          {rec.status_code ?? '—'}
                        </td>
                        <td className="px-4 text-xs text-secondary tabular-nums whitespace-nowrap">
                          {formatDateTime(rec.created_at)}
                        </td>
                        <td
                          className="px-4 text-right whitespace-nowrap"
                          onClick={(e) => e.stopPropagation()}
                          onKeyDown={(e) => e.stopPropagation()}
                        >
                          <div className="inline-flex items-center gap-1">
                            <Button
                              asChild
                              variant="ghost"
                              size="iconSm"
                              aria-label={t('history.rerun')}
                            >
                              <Link to={rerunHref} title={t('history.rerun')}>
                                <Play className="size-3.5 text-secondary" aria-hidden="true" />
                              </Link>
                            </Button>
                            <Button
                              type="button"
                              variant="ghost"
                              size="sm"
                              onClick={() => setExpandedId(expanded ? null : rec.id)}
                            >
                              {expanded ? (
                                <>
                                  <ChevronUp className="size-3.5" aria-hidden="true" />
                                  {t('history.collapse')}
                                </>
                              ) : (
                                <>
                                  <ChevronDown className="size-3.5" aria-hidden="true" />
                                  {t('history.expand')}
                                </>
                              )}
                            </Button>
                          </div>
                        </td>
                      </tr>
                      {expanded ? (
                        <tr>
                          <td colSpan={9} className="p-0">
                            <HistoryRecordDetails recordId={rec.id} />
                          </td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
