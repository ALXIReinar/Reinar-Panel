import type { DashboardSummary } from '@/api/dashboard';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { formatKopecks, formatNumber, formatRelativeTime, formatTrafficMb } from '@/utils/format';
import {
  Activity,
  AlertTriangle,
  ArrowRight,
  Box,
  CreditCard,
  Layers,
  Plus,
  Server,
  Terminal,
  Users,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

interface OverviewKpiGridProps {
  summary: DashboardSummary;
}

export function OverviewKpiGrid({ summary }: OverviewKpiGridProps) {
  const { t } = useTranslation();
  const hasFailedVnodes = summary.vnodes.failed > 0;
  const hasPendingOutbox = summary.outbox.pending_count > 0;

  const onlinePct =
    summary.users.total > 0
      ? Math.min(100, Math.round((summary.users.online / summary.users.total) * 100))
      : 0;

  return (
    <div className="space-y-5">
      {/* Incident Banner (SRE-first visibility, клик -> автофильтр failed) */}
      {hasFailedVnodes || hasPendingOutbox ? (
        <Alert variant={hasFailedVnodes ? 'error' : 'warn'} className="py-3">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <div className="flex flex-1 flex-wrap items-center justify-between gap-3">
            <div className="space-y-0.5 text-sm">
              {hasFailedVnodes ? (
                <div className="font-medium text-primary">
                  {t('overview.incident.failedVnodes', { count: summary.vnodes.failed })}
                </div>
              ) : null}
              {hasPendingOutbox ? (
                <div className="text-sm text-secondary">
                  {t('overview.incident.pendingOutbox', { count: summary.outbox.pending_count })}
                </div>
              ) : null}
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {hasFailedVnodes ? (
                <Button asChild size="sm" variant="destructive">
                  <Link to="/instances?filter=failed">
                    {t('overview.incident.inspectFailed')}
                    <ArrowRight className="size-3.5" aria-hidden="true" />
                  </Link>
                </Button>
              ) : null}
              <Button asChild size="sm" variant="secondary">
                <Link to="/nodes">{t('overview.incident.viewServers')}</Link>
              </Button>
            </div>
          </div>
        </Alert>
      ) : null}

      {/* Quick Actions Strip */}
      <div className="flex flex-wrap items-center gap-2">
        <Button asChild size="sm" variant="secondary">
          <Link to="/users">
            <Plus className="size-3.5" aria-hidden="true" />
            {t('overview.quickActions.addUser')}
          </Link>
        </Button>
        <Button asChild size="sm" variant="secondary">
          <Link to="/nodes">
            <Server className="size-3.5" aria-hidden="true" />
            {t('overview.quickActions.addServer')}
          </Link>
        </Button>
        <Button asChild size="sm" variant="secondary">
          <Link to="/plans">
            <CreditCard className="size-3.5" aria-hidden="true" />
            {t('overview.quickActions.newPlan')}
          </Link>
        </Button>
        <Button asChild size="sm" variant="secondary">
          <Link to="/cmd-center">
            <Terminal className="size-3.5" aria-hidden="true" />
            {t('overview.quickActions.runCommand')}
          </Link>
        </Button>
      </div>

      {/* Вариант B: чёткое разделение на Business (Owner) и Infrastructure (SRE) */}
      <div className="grid grid-cols-1 gap-5 xl:grid-cols-2">
        {/* Левая колонка: Business & Subscribers */}
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-secondary">
              {t('overview.businessSection')}
            </h2>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Link to="/users" className="group block">
              <Card className="h-full transition-colors group-hover:border-border-strong group-hover:bg-hover/40">
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium uppercase tracking-wide text-secondary">
                      {t('overview.kpi.users')}
                    </span>
                    <Users className="size-4 text-brand-primary" aria-hidden="true" />
                  </div>
                  <div className="text-2xl font-semibold tracking-tight text-primary tabular-nums">
                    {formatNumber(summary.users.total)}
                  </div>
                  <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
                    <div
                      className="h-full rounded-full bg-status-ok transition-all"
                      style={{ width: `${onlinePct}%` }}
                    />
                  </div>
                  <p className="text-xs text-muted tabular-nums">
                    {t('overview.kpi.usersSub', {
                      online: summary.users.online,
                      activeSubs: summary.users.active_subs,
                      limitedSubs: summary.users.limited_subs,
                    })}
                  </p>
                </CardContent>
              </Card>
            </Link>

            <Link to="/users" className="group block">
              <Card className="h-full transition-colors group-hover:border-border-strong group-hover:bg-hover/40">
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium uppercase tracking-wide text-secondary">
                      {t('overview.kpi.traffic')}
                    </span>
                    <Activity className="size-4 text-status-info" aria-hidden="true" />
                  </div>
                  <div className="text-2xl font-semibold tracking-tight text-primary tabular-nums">
                    {formatTrafficMb(summary.traffic.day_used_mb)}
                  </div>
                  <p className="text-xs text-muted tabular-nums">
                    {t('overview.kpi.trafficSub', {
                      total: formatTrafficMb(summary.traffic.total_used_mb),
                    })}
                  </p>
                </CardContent>
              </Card>
            </Link>

            {/* Карточка заказов без ложной ссылки на /plans (H-05) */}
            <Card className="h-full">
              <CardContent className="p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-xs font-medium uppercase tracking-wide text-secondary">
                    {t('overview.kpi.orders24h')}
                  </span>
                  <CreditCard className="size-4 text-status-ok" aria-hidden="true" />
                </div>
                <div className="text-2xl font-semibold tracking-tight text-primary tabular-nums">
                  {formatNumber(summary.orders.paid_24h)}
                </div>
                <p className="text-xs text-muted tabular-nums">
                  {t('overview.kpi.ordersSub', {
                    revenue: formatKopecks(summary.orders.revenue_24h_kopecks),
                  })}
                </p>
              </CardContent>
            </Card>
          </div>
        </section>

        {/* Правая колонка: Infrastructure & Operations */}
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-xs font-semibold uppercase tracking-wider text-secondary">
              {t('overview.infraSection')}
            </h2>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <Link
              to={hasFailedVnodes ? '/instances?filter=failed' : '/instances'}
              className="group block"
            >
              <Card
                className={
                  hasFailedVnodes
                    ? 'h-full border-status-error/60 bg-status-error-bg/20 transition-colors group-hover:border-status-error'
                    : 'h-full transition-colors group-hover:border-border-strong group-hover:bg-hover/40'
                }
              >
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium uppercase tracking-wide text-secondary">
                      {t('overview.kpi.vnodes')}
                    </span>
                    <Box
                      className={
                        hasFailedVnodes ? 'size-4 text-status-error' : 'size-4 text-status-info'
                      }
                      aria-hidden="true"
                    />
                  </div>
                  <div className="text-2xl font-semibold tracking-tight text-primary tabular-nums">
                    {formatNumber(summary.vnodes.registered)} / {formatNumber(summary.vnodes.total)}
                  </div>
                  <p
                    className={
                      hasFailedVnodes
                        ? 'text-xs font-medium text-status-error tabular-nums'
                        : 'text-xs text-muted tabular-nums'
                    }
                  >
                    {t('overview.kpi.vnodesSub', {
                      pending: summary.vnodes.pending,
                      failed: summary.vnodes.failed,
                    })}
                  </p>
                </CardContent>
              </Card>
            </Link>

            <Link to="/nodes" className="group block">
              <Card className="h-full transition-colors group-hover:border-border-strong group-hover:bg-hover/40">
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium uppercase tracking-wide text-secondary">
                      {t('overview.kpi.nodes')}
                    </span>
                    <Server className="size-4 text-status-ok" aria-hidden="true" />
                  </div>
                  <div className="text-2xl font-semibold tracking-tight text-primary tabular-nums">
                    {formatNumber(summary.nodes.active)} / {formatNumber(summary.nodes.total)}
                  </div>
                  <p className="text-xs text-muted tabular-nums">{t('overview.kpi.nodesSub')}</p>
                </CardContent>
              </Card>
            </Link>

            <Link to="/outbox" className="group block">
              <Card
                className={
                  hasPendingOutbox
                    ? 'h-full border-status-warn/50 transition-colors group-hover:border-status-warn'
                    : 'h-full transition-colors group-hover:border-border-strong group-hover:bg-hover/40'
                }
              >
                <CardContent className="p-4 space-y-2">
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-medium uppercase tracking-wide text-secondary">
                      {t('overview.kpi.outbox')}
                    </span>
                    <Layers
                      className={
                        hasPendingOutbox ? 'size-4 text-status-warn' : 'size-4 text-status-ok'
                      }
                      aria-hidden="true"
                    />
                  </div>
                  <div className="text-2xl font-semibold tracking-tight text-primary tabular-nums">
                    {formatNumber(summary.outbox.pending_count)}
                  </div>
                  <p className="truncate text-xs text-muted tabular-nums">
                    {summary.outbox.oldest_pending_at
                      ? t('overview.kpi.outboxOldest', {
                          date: formatRelativeTime(summary.outbox.oldest_pending_at),
                        })
                      : t('overview.kpi.outboxClear')}
                  </p>
                </CardContent>
              </Card>
            </Link>
          </div>
        </section>
      </div>
    </div>
  );
}
