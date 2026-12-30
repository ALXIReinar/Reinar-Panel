import { type OutboxSortDir, useOutboxEvents } from '@/api/dashboard';
import { useGlobalVnodes } from '@/api/nodes';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { formatDateTime, formatRelativeTime } from '@/utils/format';
import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  ChevronLeft,
  ChevronRight,
  Layers,
  Minus,
  Plus,
  RefreshCw,
  RotateCcw,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

const PAGE_LIMIT = 50;

function parsePositiveInt(raw: string): number | null {
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const num = Number(trimmed);
  return Number.isSafeInteger(num) && num > 0 ? num : null;
}

export default function OutboxPage() {
  const { t } = useTranslation();
  const [cursorStack, setCursorStack] = useState<number[]>([]);
  const [subIdInput, setSubIdInput] = useState('');
  const [userSubId, setUserSubId] = useState<number | null>(null);
  const [nodeProtoId, setNodeProtoId] = useState<number | null>(null);
  const [opFilter, setOpFilter] = useState<'all' | '1' | '2'>('all');
  const [retryFilter, setRetryFilter] = useState<'all' | 'pending' | 'retried'>('all');
  const [sortDir, setSortDir] = useState<OutboxSortDir>('asc');

  const vnodesQuery = useGlobalVnodes();
  const vnodes = vnodesQuery.data ?? [];

  // Debounce ввода user_sub_id со сбросом курсора пагинации
  useEffect(() => {
    const timer = window.setTimeout(() => {
      const parsed = parsePositiveInt(subIdInput);
      setUserSubId((prev) => {
        if (prev !== parsed) setCursorStack([]);
        return parsed;
      });
    }, 300);
    return () => window.clearTimeout(timer);
  }, [subIdInput]);

  const lastId = cursorStack.at(-1) ?? null;
  const operation: 1 | 2 | null = opFilter === '1' ? 1 : opFilter === '2' ? 2 : null;
  const isRetried: boolean | null =
    retryFilter === 'retried' ? true : retryFilter === 'pending' ? false : null;

  const query = useOutboxEvents({
    lastId,
    limit: PAGE_LIMIT,
    userSubId,
    nodeProtoId,
    operation,
    isRetried,
    sortDir,
  });
  const events = query.data ?? [];
  const lastEvent = events.at(-1);

  const hasFilters =
    userSubId !== null || nodeProtoId !== null || opFilter !== 'all' || retryFilter !== 'all';

  function resetFilters() {
    setSubIdInput('');
    setUserSubId(null);
    setNodeProtoId(null);
    setOpFilter('all');
    setRetryFilter('all');
    setCursorStack([]);
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('outbox.title')}
        description={t('outbox.description')}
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

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface p-3">
        <div className="flex flex-wrap items-center gap-2.5">
          <Input
            type="text"
            inputMode="numeric"
            value={subIdInput}
            aria-label={t('outbox.filters.subIdAria')}
            onChange={(e) => setSubIdInput(e.target.value.replace(/[^\d]/g, ''))}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                const parsed = parsePositiveInt(subIdInput);
                if (parsed !== userSubId) {
                  setUserSubId(parsed);
                  setCursorStack([]);
                }
              }
            }}
            placeholder={t('outbox.filters.subIdPlaceholder')}
            className="h-9 w-32 font-mono text-sm tabular-nums"
          />

          <Select
            value={nodeProtoId === null ? 'all' : String(nodeProtoId)}
            onValueChange={(v) => {
              setNodeProtoId(v === 'all' ? null : Number(v));
              setCursorStack([]);
            }}
          >
            <SelectTrigger className="h-9 w-48 text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('outbox.filters.allInstances')}</SelectItem>
              {vnodes.map((vn) => (
                <SelectItem key={vn.node_proto_id} value={String(vn.node_proto_id)}>
                  #{vn.node_proto_id} · {vn.title}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <Select
            value={opFilter}
            onValueChange={(v) => {
              setOpFilter(v as 'all' | '1' | '2');
              setCursorStack([]);
            }}
          >
            <SelectTrigger className="h-9 w-40 text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('outbox.filters.allOperations')}</SelectItem>
              <SelectItem value="1">{t('outbox.operations.add')}</SelectItem>
              <SelectItem value="2">{t('outbox.operations.delete')}</SelectItem>
            </SelectContent>
          </Select>

          <Select
            value={retryFilter}
            onValueChange={(v) => {
              setRetryFilter(v as 'all' | 'pending' | 'retried');
              setCursorStack([]);
            }}
          >
            <SelectTrigger className="h-9 w-36 text-sm">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('outbox.filters.allStatuses')}</SelectItem>
              <SelectItem value="pending">{t('outbox.filters.pending')}</SelectItem>
              <SelectItem value="retried">{t('outbox.filters.retried')}</SelectItem>
            </SelectContent>
          </Select>

          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() => {
              setSortDir((prev) => (prev === 'asc' ? 'desc' : 'asc'));
              setCursorStack([]);
            }}
          >
            {sortDir === 'asc' ? (
              <ArrowUpNarrowWide className="size-3.5" aria-hidden="true" />
            ) : (
              <ArrowDownWideNarrow className="size-3.5" aria-hidden="true" />
            )}
            {sortDir === 'asc' ? t('outbox.filters.sortOldest') : t('outbox.filters.sortNewest')}
          </Button>

          {hasFilters ? (
            <Button type="button" variant="ghost" size="sm" onClick={resetFilters}>
              <RotateCcw className="size-3.5" aria-hidden="true" />
              {t('outbox.filters.clear')}
            </Button>
          ) : null}
        </div>

        <div className="flex items-center gap-2">
          <span className="text-sm text-secondary tabular-nums">
            {t('outbox.pagination.showing', { count: events.length })}
          </span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={cursorStack.length === 0 || query.isFetching}
            onClick={() => setCursorStack((prev) => prev.slice(0, -1))}
          >
            <ChevronLeft className="size-4" aria-hidden="true" />
            {t('outbox.pagination.prev')}
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={events.length < PAGE_LIMIT || !lastEvent || query.isFetching}
            onClick={() => {
              if (lastEvent) {
                setCursorStack((prev) => [...prev, lastEvent.id]);
              }
            }}
          >
            {t('outbox.pagination.next')}
            <ChevronRight className="size-4" aria-hidden="true" />
          </Button>
        </div>
      </div>

      {query.isError ? (
        <ErrorState
          title={t('outbox.errorTitle')}
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : query.isPending ? (
        <Skeleton className="h-72 w-full" />
      ) : events.length === 0 ? (
        <EmptyState
          icon={<Layers className="size-6" />}
          title={t('outbox.emptyTitle')}
          description={t('outbox.emptyDescription')}
        />
      ) : (
        <div className="overflow-hidden rounded-lg border border-border-subtle bg-surface">
          <div className="w-full overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border-subtle bg-elevated text-xs font-semibold uppercase tracking-wide text-secondary">
                  <th className="h-10 px-4">{t('outbox.columns.id')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.operation')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.subscription')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.instance')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.state')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.retries')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.lastError')}</th>
                  <th className="h-10 px-4">{t('outbox.columns.createdAt')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {events.map((ev) => {
                  const opLabel =
                    ev.operation === 1
                      ? t('outbox.operations.add')
                      : ev.operation === 2
                        ? t('outbox.operations.delete')
                        : t('outbox.operations.unknown', { op: ev.operation });
                  // Нейтрально-различающие бейджи операций (без зелёного/красного, т.к. все события в очереди)
                  const opVariant = ev.operation === 1 ? 'info' : 'neutral';
                  return (
                    <tr key={ev.id} className="hover:bg-hover/40">
                      <td className="px-4 py-3 font-mono text-sm text-secondary tabular-nums">
                        #{ev.id}
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={opVariant} className="inline-flex items-center gap-1">
                          {ev.operation === 1 ? (
                            <Plus className="size-3" aria-hidden="true" />
                          ) : ev.operation === 2 ? (
                            <Minus className="size-3" aria-hidden="true" />
                          ) : null}
                          {opLabel}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 font-mono text-sm tabular-nums">
                        {ev.user_id != null ? (
                          <Link
                            to={`/users/${ev.user_id}?fsub=${ev.user_sub_id}`}
                            className="font-medium text-primary hover:text-brand-primary hover:underline"
                          >
                            {t('outbox.subLabel', { id: ev.user_sub_id })}
                          </Link>
                        ) : (
                          <span className="text-muted">
                            {t('outbox.subLabel', { id: ev.user_sub_id })}
                          </span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-sm tabular-nums">
                        <Link
                          to={`/vnodes/${ev.node_proto_id}`}
                          className="font-mono font-medium text-primary hover:text-brand-primary hover:underline"
                        >
                          {t('outbox.instanceLabel', { id: ev.node_proto_id })}
                        </Link>
                      </td>
                      <td className="px-4 py-3">
                        <Badge variant={ev.is_retried ? 'warn' : 'info'}>
                          {ev.is_retried
                            ? t('outbox.filters.retried')
                            : t('outbox.filters.pending')}
                        </Badge>
                      </td>
                      <td className="px-4 py-3 text-sm tabular-nums">
                        <div className="font-mono text-primary">{ev.retry_count ?? 0}</div>
                        {ev.next_retry_at ? (
                          <div className="text-xs text-muted">
                            {t('outbox.nextRetry', {
                              time: formatRelativeTime(ev.next_retry_at),
                            })}
                          </div>
                        ) : null}
                      </td>
                      <td className="max-w-[260px] px-4 py-3 text-xs">
                        {ev.last_error ? (
                          <Tooltip>
                            <TooltipTrigger asChild>
                              <div className="truncate font-mono text-status-error">
                                {ev.last_error}
                              </div>
                            </TooltipTrigger>
                            <TooltipContent className="max-w-md break-all font-mono text-xs">
                              {ev.last_error}
                            </TooltipContent>
                          </Tooltip>
                        ) : (
                          <span className="text-muted">—</span>
                        )}
                      </td>
                      <td className="px-4 py-3 text-sm text-secondary tabular-nums">
                        <div>{formatRelativeTime(ev.created_at)}</div>
                        <div className="font-mono text-xs text-muted">
                          {formatDateTime(ev.created_at)}
                        </div>
                      </td>
                    </tr>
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
