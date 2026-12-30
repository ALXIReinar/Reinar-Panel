import { useNodeVitals } from '@/api/nodes';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { cn } from '@/utils/cn';
import { Activity, Clock, Cpu, HardDrive, RefreshCw, Users } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface NodeVitalsCardProps {
  nodeId: number | null;
  enabled: boolean;
}

function pctTone(pct: number): string {
  if (pct >= 85) return 'bg-status-error';
  if (pct >= 65) return 'bg-status-warn';
  return 'bg-status-ok';
}

export function NodeVitalsCard({ nodeId, enabled }: NodeVitalsCardProps) {
  const { t } = useTranslation();
  const vitalsQuery = useNodeVitals(nodeId, enabled);

  function formatUptime(sec: number): string {
    if (!Number.isFinite(sec) || sec < 0) return '—';
    const days = Math.floor(sec / 86400);
    const hours = Math.floor((sec % 86400) / 3600);
    const mins = Math.floor((sec % 3600) / 60);
    if (days > 0) return t('nodes.vitals.uptimeDaysHours', { days, hours });
    if (hours > 0) return t('nodes.vitals.uptimeHoursMins', { hours, mins });
    return t('nodes.vitals.uptimeMins', { mins });
  }

  if (!enabled) return null;

  if (vitalsQuery.isPending) {
    return <Skeleton className="h-24 w-full" />;
  }

  if (vitalsQuery.isError || !vitalsQuery.data) {
    return (
      <div className="flex items-center justify-between gap-3 rounded-lg border border-border-subtle bg-elevated/30 px-3.5 py-2.5 text-xs text-muted">
        <span className="min-w-0 truncate">
          {t('nodes.vitals.unavailable', {
            reason: vitalsQuery.error?.message ?? t('nodes.vitals.noResponse'),
          })}
        </span>
        <Button
          type="button"
          size="sm"
          variant="secondary"
          disabled={vitalsQuery.isFetching}
          onClick={() => void vitalsQuery.refetch()}
        >
          <RefreshCw
            className={vitalsQuery.isFetching ? 'size-3.5 animate-spin' : 'size-3.5'}
            aria-hidden="true"
          />
          {t('common.retry')}
        </Button>
      </div>
    );
  }

  const v = vitalsQuery.data;
  const cpuClamped = Math.max(0, Math.min(100, Math.round(v.cpu_pct)));
  const ramClamped = Math.max(0, Math.min(100, Math.round(v.ram_pct)));

  return (
    <div className="rounded-lg border border-border-subtle bg-elevated/40 p-3.5 space-y-3">
      <div className="flex items-center justify-between text-xs">
        <span className="inline-flex items-center gap-1.5 font-semibold text-primary">
          <Activity className="size-3.5 text-status-ok" aria-hidden="true" />
          {t('nodes.vitals.title')}
        </span>
        <span className="text-muted tabular-nums">{t('nodes.vitals.autoRefresh')}</span>
      </div>

      <div className="grid grid-cols-2 gap-3 text-xs tabular-nums">
        <div className="space-y-1">
          <div className="flex items-center justify-between text-secondary">
            <span className="inline-flex items-center gap-1">
              <Cpu className="size-3 text-muted" aria-hidden="true" />
              {t('nodes.vitals.cpu')}
            </span>
            <span className="font-mono font-semibold text-primary">{v.cpu_pct.toFixed(1)}%</span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface">
            <div
              className={cn('h-full rounded-full transition-all', pctTone(cpuClamped))}
              style={{ width: `${cpuClamped}%` }}
            />
          </div>
        </div>

        <div className="space-y-1">
          <div className="flex items-center justify-between text-secondary">
            <span className="inline-flex items-center gap-1">
              <HardDrive className="size-3 text-muted" aria-hidden="true" />
              {t('nodes.vitals.ram')}
            </span>
            <span className="font-mono font-semibold text-primary">
              {v.ram_pct.toFixed(1)}% ({Math.round(v.ram_used_mb)}/{Math.round(v.ram_total_mb)}{' '}
              {t('nodes.vitals.mbUnit')})
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface">
            <div
              className={cn('h-full rounded-full transition-all', pctTone(ramClamped))}
              style={{ width: `${ramClamped}%` }}
            />
          </div>
        </div>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-border-subtle/70 pt-2 text-xs text-secondary tabular-nums">
        <span className="inline-flex items-center gap-1">
          <Clock className="size-3 text-muted" aria-hidden="true" />
          {t('nodes.vitals.uptime')}{' '}
          <strong className="font-mono text-primary">{formatUptime(v.uptime_sec)}</strong>
        </span>
        <span>
          {t('nodes.vitals.load')}{' '}
          <strong className="font-mono text-primary">
            {v.load_avg.length > 0 ? v.load_avg.map((n) => n.toFixed(2)).join(' / ') : '—'}
          </strong>
        </span>
        <span className="inline-flex items-center gap-1">
          <Users className="size-3 text-muted" aria-hidden="true" />
          {t('nodes.vitals.peers')}{' '}
          <strong className="font-mono text-primary">{v.online_peers}</strong>
        </span>
      </div>
    </div>
  );
}
