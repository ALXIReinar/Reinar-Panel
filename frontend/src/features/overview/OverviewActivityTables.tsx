import { useRecentOrders, useRecentOutbox } from '@/api/dashboard';
import { useNodesList } from '@/api/nodes';
import { useExecHistory } from '@/api/ops';
import { useUsersList } from '@/api/users';
import { CountryFlag } from '@/components/common/CountryFlag';
import { ErrorState } from '@/components/common/ErrorState';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { UserOnlineBadge } from '@/features/users/UserOnlineBadge';
import { cn } from '@/utils/cn';
import { formatKopecks, formatRelativeTime } from '@/utils/format';
import { ArrowRight, Server } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

const STALE_MS = 30_000;

function historyVariant(status: number): 'ok' | 'warn' | 'error' | 'neutral' {
  if (status === 2) return 'ok';
  if (status === 1) return 'warn';
  if (status === 3 || status === 4) return 'error';
  return 'neutral';
}

export function OverviewActivityTables() {
  const { t } = useTranslation();
  const usersQuery = useUsersList({ limit: 5, sortBy: 'desc', staleTime: STALE_MS });
  const historyQuery = useExecHistory({
    lastId: null,
    sortBy: 'desc',
    limit: 5,
    staleTime: STALE_MS,
  });
  const ordersQuery = useRecentOrders(5);
  const outboxQuery = useRecentOutbox(5);
  const nodesQuery = useNodesList({ limit: 50, offset: 0, isActive: null });

  const fleetHealth = (nodesQuery.data ?? []).map((n) => {
    const s = n.vnodes_summary;
    return {
      node: n,
      stats: {
        ok: s?.ok ?? 0,
        failed: s?.failed ?? 0,
        pending: s?.pending ?? 0,
        total: s?.total ?? n.binded_vnodes_count,
      },
    };
  });

  return (
    <div className="space-y-5">
      {/* Fleet Health Matrix — мгновенный обзор здоровья всех серверов */}
      <Card>
        <CardHeader className="flex flex-row items-center justify-between py-3.5">
          <CardTitle className="text-sm font-semibold">{t('overview.fleetTitle')}</CardTitle>
          <Link
            to="/instances"
            className="inline-flex items-center gap-1 text-sm text-secondary hover:text-brand-primary"
          >
            {t('overview.tables.viewAll')}
            <ArrowRight className="size-3.5" aria-hidden="true" />
          </Link>
        </CardHeader>
        <CardContent className="pt-0">
          {nodesQuery.isError ? (
            <ErrorState
              title={t('overview.fleet.errorTitle')}
              message={nodesQuery.error.message}
              onRetry={() => void nodesQuery.refetch()}
            />
          ) : nodesQuery.isPending ? (
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-4">
              {['1', '2', '3', '4'].map((k) => (
                <Skeleton key={k} className="h-18 w-full" />
              ))}
            </div>
          ) : fleetHealth.length === 0 ? (
            <p className="py-4 text-center text-sm text-muted">{t('overview.fleetEmpty')}</p>
          ) : (
            <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
              {fleetHealth.map(({ node, stats }) => {
                const hasError = stats.failed > 0;
                const hasPending = !hasError && stats.pending > 0;
                const inactive = !node.is_active;
                return (
                  <Link
                    key={node.id}
                    to={`/nodes?server=${node.id}`}
                    className={cn(
                      'flex items-center justify-between gap-3 rounded-lg border px-3.5 py-3 transition-colors hover:bg-hover/60',
                      hasError
                        ? 'border-status-error/55 bg-status-error-bg/15'
                        : hasPending
                          ? 'border-status-warn/45 bg-status-warn-bg/10'
                          : inactive
                            ? 'border-border-subtle bg-elevated/30 opacity-70'
                            : 'border-border-subtle bg-elevated/40',
                    )}
                  >
                    <div className="min-w-0">
                      <div className="flex items-center gap-2">
                        <span
                          className={cn(
                            'size-2 shrink-0 rounded-full',
                            hasError
                              ? 'bg-status-error'
                              : hasPending
                                ? 'bg-status-warn'
                                : inactive
                                  ? 'bg-muted'
                                  : 'bg-status-ok',
                          )}
                        />
                        <CountryFlag code={node.country_code} />
                        <span className="truncate text-sm font-medium text-primary">
                          {node.title ?? t('overview.fleet.serverFallback', { id: node.id })}
                        </span>
                      </div>
                      <div className="mt-0.5 flex items-center gap-1.5 font-mono text-xs text-muted tabular-nums">
                        <Server className="size-3 shrink-0" aria-hidden="true" />
                        <span className="truncate">{node.ip}</span>
                      </div>
                    </div>
                    <div className="shrink-0 text-right tabular-nums">
                      {hasError ? (
                        <Badge variant="error">
                          {t('overview.fleet.failedCount', { count: stats.failed })}
                        </Badge>
                      ) : hasPending ? (
                        <Badge variant="warn">
                          {t('overview.fleet.pendingCount', { count: stats.pending })}
                        </Badge>
                      ) : inactive ? (
                        <Badge variant="neutral">{t('overview.fleet.off')}</Badge>
                      ) : (
                        <Badge variant="ok">
                          {stats.ok}/{stats.total}
                        </Badge>
                      )}
                    </div>
                  </Link>
                );
              })}
            </div>
          )}
        </CardContent>
      </Card>

      {/* Два столбца: слева Business (Users + Orders), справа Operations (Commands + Sync Queue) */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        <div className="space-y-5">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between py-3.5">
              <CardTitle className="text-sm font-semibold">
                {t('overview.tables.recentUsers')}
              </CardTitle>
              <Link
                to="/users"
                className="inline-flex items-center gap-1 text-xs text-secondary hover:text-brand-primary"
              >
                {t('overview.tables.viewAll')}
                <ArrowRight className="size-3.5" aria-hidden="true" />
              </Link>
            </CardHeader>
            <CardContent className="pt-0">
              {usersQuery.isError ? (
                <ErrorState
                  title={t('users.errors.loadList')}
                  message={usersQuery.error.message}
                  onRetry={() => void usersQuery.refetch()}
                />
              ) : usersQuery.isPending ? (
                <Skeleton className="h-40 w-full" />
              ) : (usersQuery.data?.users.length ?? 0) === 0 ? (
                <p className="py-6 text-center text-sm text-muted">{t('common.noData')}</p>
              ) : (
                <div className="divide-y divide-border-subtle text-sm">
                  {usersQuery.data?.users.map((u) => (
                    <div key={u.user_id} className="flex items-center justify-between gap-2 py-2.5">
                      <div className="flex min-w-0 items-center gap-2.5">
                        <span className="font-mono text-xs text-muted tabular-nums">
                          #{u.user_id}
                        </span>
                        <Link
                          to={`/users/${u.user_id}`}
                          className="truncate font-medium text-primary hover:text-brand-primary hover:underline"
                        >
                          {u.tg_username
                            ? `@${u.tg_username}`
                            : t('overview.tables.userFallback', { id: u.user_id })}
                        </Link>
                      </div>
                      <div className="flex shrink-0 items-center gap-2.5">
                        <UserOnlineBadge status={u.online_status} />
                        <span className="font-mono text-xs text-muted tabular-nums">
                          {formatRelativeTime(u.registered_at)}
                        </span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="py-3.5">
              <CardTitle className="text-sm font-semibold">
                {t('overview.tables.recentOrders')}
              </CardTitle>
            </CardHeader>
            <CardContent className="pt-0">
              {ordersQuery.isError ? (
                <ErrorState
                  title={t('overview.errors.orders')}
                  message={ordersQuery.error.message}
                  onRetry={() => void ordersQuery.refetch()}
                />
              ) : ordersQuery.isPending ? (
                <Skeleton className="h-28 w-full" />
              ) : (ordersQuery.data?.length ?? 0) === 0 ? (
                <p className="py-6 text-center text-sm text-muted">{t('common.noData')}</p>
              ) : (
                <div className="divide-y divide-border-subtle text-sm">
                  {ordersQuery.data?.map((ord) => (
                    <div key={ord.id} className="flex items-center justify-between gap-2 py-2.5">
                      <div className="flex min-w-0 items-center gap-2">
                        <span className="font-mono text-xs text-muted tabular-nums">#{ord.id}</span>
                        <Link
                          to={`/users/${ord.user_id}`}
                          className="font-medium text-primary hover:text-brand-primary hover:underline tabular-nums"
                        >
                          {t('overview.tables.userFallback', { id: ord.user_id })}
                        </Link>
                        <Badge variant="neutral" className="tabular-nums">
                          {ord.infinite_expire
                            ? '∞'
                            : t('overview.tables.daysShort', { days: ord.ttl_days ?? 0 })}
                        </Badge>
                      </div>
                      <div className="flex shrink-0 items-center gap-2.5 font-mono text-xs tabular-nums">
                        <span className="font-semibold text-primary">
                          {formatKopecks(ord.cost)}
                        </span>
                        <span className="text-muted">{formatRelativeTime(ord.timestamp)}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>

        <div className="space-y-5">
          <Card>
            <CardHeader className="flex flex-row items-center justify-between py-3.5">
              <CardTitle className="text-sm font-semibold">
                {t('overview.tables.recentHistory')}
              </CardTitle>
              <Link
                to="/history"
                className="inline-flex items-center gap-1 text-xs text-secondary hover:text-brand-primary"
              >
                {t('overview.tables.viewAll')}
                <ArrowRight className="size-3.5" aria-hidden="true" />
              </Link>
            </CardHeader>
            <CardContent className="pt-0">
              {historyQuery.isError ? (
                <ErrorState
                  title={t('history.errorTitle')}
                  message={historyQuery.error.message}
                  onRetry={() => void historyQuery.refetch()}
                />
              ) : historyQuery.isPending ? (
                <Skeleton className="h-40 w-full" />
              ) : (historyQuery.data?.length ?? 0) === 0 ? (
                <p className="py-6 text-center text-sm text-muted">{t('common.noData')}</p>
              ) : (
                <div className="divide-y divide-border-subtle text-sm">
                  {historyQuery.data?.map((rec) => (
                    <div key={rec.id} className="flex items-center justify-between gap-2 py-2.5">
                      <div className="flex min-w-0 items-center gap-2">
                        <StatusBadge variant={historyVariant(rec.status)} label={`#${rec.id}`} />
                        <span className="truncate font-mono text-sm text-primary">
                          {rec.command}
                        </span>
                      </div>
                      <span className="shrink-0 font-mono text-xs text-muted tabular-nums">
                        {formatRelativeTime(rec.created_at)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>

          <Card>
            <CardHeader className="flex flex-row items-center justify-between py-3.5">
              <CardTitle className="text-sm font-semibold">
                {t('overview.tables.recentOutbox')}
              </CardTitle>
              <Link
                to="/outbox"
                className="inline-flex items-center gap-1 text-sm text-secondary hover:text-brand-primary"
              >
                {t('overview.tables.viewAll')}
                <ArrowRight className="size-3.5" aria-hidden="true" />
              </Link>
            </CardHeader>
            <CardContent className="pt-0">
              {outboxQuery.isError ? (
                <ErrorState
                  title={t('overview.errors.outbox')}
                  message={outboxQuery.error.message}
                  onRetry={() => void outboxQuery.refetch()}
                />
              ) : outboxQuery.isPending ? (
                <Skeleton className="h-28 w-full" />
              ) : (outboxQuery.data?.length ?? 0) === 0 ? (
                <p className="py-6 text-center text-sm text-muted">
                  {t('overview.tables.outboxEmpty')}
                </p>
              ) : (
                <div className="divide-y divide-border-subtle text-sm">
                  {outboxQuery.data?.map((ev) => (
                    <div key={ev.id} className="flex items-center justify-between gap-2 py-2.5">
                      <div className="flex items-center gap-2 font-mono text-sm tabular-nums">
                        <span className="text-xs text-muted">#{ev.id}</span>
                        <Badge variant={ev.is_retried ? 'warn' : 'info'}>
                          {t('overview.tables.outboxOp', { op: ev.operation })}
                        </Badge>
                        <Link
                          to={`/vnodes/${ev.node_proto_id}`}
                          className="text-primary hover:text-brand-primary hover:underline"
                        >
                          {t('overview.tables.outboxTarget', {
                            subId: ev.user_sub_id,
                            vnodeId: ev.node_proto_id,
                          })}
                        </Link>
                      </div>
                      <span className="shrink-0 font-mono text-xs text-muted tabular-nums">
                        {formatRelativeTime(ev.created_at)}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  );
}
