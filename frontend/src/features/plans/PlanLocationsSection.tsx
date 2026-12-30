import { type GlobalVNodeItem, useGlobalVnodes } from '@/api/nodes';
import { CountryFlag } from '@/components/common/CountryFlag';
import { ErrorState } from '@/components/common/ErrorState';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import { getCountryName } from '@/utils/countries';
import { CheckCircle2, Info, Search } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

interface PlanLocationsSectionProps {
  selected: Set<number>;
  diffAdded: number;
  diffRemoved: number;
  lastJobs: { attachJobId: string | null; detachJobId: string | null } | null;
  onToggle: (id: number, checked: boolean) => void;
}

function groupByNode(
  vnodes: GlobalVNodeItem[],
  serverFallback: (id: number) => string,
): Array<{
  nodeId: number;
  label: string;
  ip: string;
  countryCode: string | null;
  items: GlobalVNodeItem[];
}> {
  const map = new Map<
    number,
    {
      nodeId: number;
      label: string;
      ip: string;
      countryCode: string | null;
      items: GlobalVNodeItem[];
    }
  >();
  for (const v of vnodes) {
    const existing = map.get(v.node_id);
    if (existing) {
      existing.items.push(v);
    } else {
      map.set(v.node_id, {
        nodeId: v.node_id,
        label: v.node_title ?? serverFallback(v.node_id),
        ip: v.node_ip,
        countryCode: v.country_code ?? null,
        items: [v],
      });
    }
  }
  return Array.from(map.values()).sort((a, b) => a.label.localeCompare(b.label));
}

export function PlanLocationsSection({
  selected,
  diffAdded,
  diffRemoved,
  lastJobs,
  onToggle,
}: PlanLocationsSectionProps) {
  const { t } = useTranslation();
  const vnodesQuery = useGlobalVnodes();
  const [search, setSearch] = useState('');

  const dirty = diffAdded > 0 || diffRemoved > 0;
  const groups = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = (vnodesQuery.data ?? []).filter((v) => {
      if (!q) return true;
      return (
        v.title.toLowerCase().includes(q) ||
        (v.node_title?.toLowerCase().includes(q) ?? false) ||
        v.node_ip.toLowerCase().includes(q) ||
        (v.template_title?.toLowerCase().includes(q) ?? false) ||
        (v.country_code?.toLowerCase().includes(q) ?? false) ||
        (getCountryName(v.country_code)?.toLowerCase().includes(q) ?? false)
      );
    });
    return groupByNode(list, (id) => t('plans.locations.serverFallback', { id }));
  }, [vnodesQuery.data, search, t]);

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <CardTitle>
              {t('plans.detail.locationsTitle')} ({selected.size})
            </CardTitle>
            {dirty ? (
              <Badge variant="warn" className="tabular-nums">
                +{diffAdded} / -{diffRemoved}
              </Badge>
            ) : null}
          </div>
          <CardDescription>{t('plans.detail.locationsDescription')}</CardDescription>
        </div>

        {/* Поиск по локациям, странам и серверам (H-05) */}
        <div className="relative w-full sm:w-64">
          <Search
            className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
            aria-hidden="true"
          />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder={t('plans.locations.filterPlaceholder')}
            className="pl-9"
          />
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <Alert variant="info">
          <Info className="size-4" aria-hidden="true" />
          <AlertDescription className="text-sm">{t('plans.locations.b19Note')}</AlertDescription>
        </Alert>

        {lastJobs ? (
          <Alert variant="ok">
            <CheckCircle2 className="size-4" aria-hidden="true" />
            <div className="text-sm">
              <AlertTitle>{t('plans.locations.jobsQueuedTitle')}</AlertTitle>
              <AlertDescription className="font-mono text-xs">
                {t('plans.locations.jobsSummary', {
                  attach: lastJobs.attachJobId ?? '—',
                  detach: lastJobs.detachJobId ?? '—',
                })}
              </AlertDescription>
            </div>
          </Alert>
        ) : null}

        {vnodesQuery.isError ? (
          <ErrorState
            title={t('plans.errors.loadVnodes')}
            message={vnodesQuery.error.message}
            onRetry={() => void vnodesQuery.refetch()}
          />
        ) : vnodesQuery.isPending ? (
          <Skeleton className="h-40 w-full" />
        ) : groups.length === 0 ? (
          <p className="text-sm text-muted">{t('plans.locations.empty')}</p>
        ) : (
          <div className="space-y-3">
            {groups.map((group) => (
              <div
                key={group.nodeId}
                className="rounded-lg border border-border-subtle bg-elevated/40 p-3.5"
              >
                <div className="mb-2.5 flex items-center gap-2 text-sm font-semibold text-primary">
                  <CountryFlag code={group.countryCode} />
                  <span>{group.label}</span>
                  <span className="font-mono text-xs font-normal text-muted tabular-nums">
                    {group.ip}
                  </span>
                </div>
                <div className="grid grid-cols-1 gap-2 md:grid-cols-2 xl:grid-cols-3">
                  {group.items.map((v) => (
                    <div
                      key={v.node_proto_id}
                      className="flex items-start justify-between gap-2 rounded-md border border-border-subtle bg-surface px-3 py-2.5"
                    >
                      <div className="flex items-start gap-2.5 min-w-0">
                        <Checkbox
                          id={`plan-loc-${v.node_proto_id}`}
                          className="mt-0.5"
                          checked={selected.has(v.node_proto_id)}
                          onCheckedChange={(checked) => onToggle(v.node_proto_id, Boolean(checked))}
                        />
                        <div className="min-w-0">
                          <label
                            htmlFor={`plan-loc-${v.node_proto_id}`}
                            className="block truncate text-sm font-medium text-primary cursor-pointer"
                          >
                            #{v.node_proto_id} {v.title}
                          </label>
                          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                            <span className="font-mono">{v.template_title ?? '—'}</span>
                            <Link
                              to={`/vnodes/${v.node_proto_id}`}
                              className="text-brand-primary hover:underline"
                            >
                              {t('templates.actions.open')}
                            </Link>
                          </div>
                        </div>
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1">
                        <Badge variant={v.has_config_link ? 'ok' : 'warn'}>
                          {v.has_config_link
                            ? t('plans.locations.configReady')
                            : t('plans.locations.configMissing')}
                        </Badge>
                        {v.user_visible ? (
                          <Badge variant="info">{t('plans.locations.visible')}</Badge>
                        ) : (
                          <Badge variant="neutral">{t('plans.locations.hidden')}</Badge>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
