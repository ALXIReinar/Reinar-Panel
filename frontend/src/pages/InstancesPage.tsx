import { useCoresList } from '@/api/cores';
import { type GlobalVNodeItem, useInstancesList, useReinitNode } from '@/api/nodes';
import { CountryFlag } from '@/components/common/CountryFlag';
import { DataTable } from '@/components/common/DataTable';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { StatusBadge } from '@/components/common/StatusBadge';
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
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/utils/cn';
import { getCountryName } from '@/utils/countries';
import type { ColumnDef } from '@tanstack/react-table';
import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  ExternalLink,
  Eye,
  EyeOff,
  RefreshCw,
  Search,
  Server,
  ShieldCheck,
  Wrench,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useSearchParams } from 'react-router';
import { toast } from 'sonner';

type InstanceFilter = 'all' | 'healthy' | 'failed' | 'pending' | 'hidden';
const PAGE_SIZES = [25, 50, 100] as const;

export default function InstancesPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const rawFilter = searchParams.get('filter') as InstanceFilter | null;
  const activeFilter: InstanceFilter =
    rawFilter && ['all', 'healthy', 'failed', 'pending', 'hidden'].includes(rawFilter)
      ? rawFilter
      : 'all';

  const [searchInput, setSearchInput] = useState(searchParams.get('q') ?? '');
  const [debouncedSearch, setDebouncedSearch] = useState(searchParams.get('q') ?? '');
  const [coreId, setCoreId] = useState<number | null>(null);
  const [pageSize, setPageSize] = useState<number>(50);
  const [page, setPage] = useState(1);
  const [reloadingId, setReloadingId] = useState<number | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const regStatusParam =
    activeFilter === 'healthy'
      ? 2
      : activeFilter === 'failed'
        ? 3
        : activeFilter === 'pending'
          ? 1
          : null;
  const userVisibleParam = activeFilter === 'hidden' ? false : null;

  const coresQuery = useCoresList();
  const instancesQuery = useInstancesList({
    limit: pageSize,
    offset: (page - 1) * pageSize,
    search: debouncedSearch,
    coreId,
    regStatus: regStatusParam,
    userVisible: userVisibleParam,
  });
  const reinitNode = useReinitNode();

  const instances = instancesQuery.data?.protocols ?? [];
  const total = instancesQuery.data?.total ?? 0;
  const summary = instancesQuery.data?.summary ?? {
    total: 0,
    healthy: 0,
    failed: 0,
    pending: 0,
    hidden: 0,
  };
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  // Major-7: не застреваем на пустой последней странице после удаления или уменьшения total
  useEffect(() => {
    if (!instancesQuery.isPending && page > totalPages) {
      setPage(totalPages);
    }
  }, [instancesQuery.isPending, page, totalPages]);

  const setFilter = useCallback(
    (next: InstanceFilter) => {
      const nextParams = new URLSearchParams(searchParams);
      if (next === 'all') nextParams.delete('filter');
      else nextParams.set('filter', next);
      setSearchParams(nextParams, { replace: true });
      setPage(1);
    },
    [searchParams, setSearchParams],
  );

  const handleQuickReload = useCallback(
    async (vn: GlobalVNodeItem) => {
      setReloadingId(vn.node_proto_id);
      try {
        await reinitNode.mutateAsync({
          nodeId: vn.node_id,
          nodeProtoIds: [vn.node_proto_id],
        });
        toast.success(t('instances.reloadSuccess', { title: vn.title }), { duration: 3500 });
      } catch (err) {
        toast.error(
          err instanceof Error ? err.message : t('instances.reloadFailed', { title: vn.title }),
          { duration: 6000 },
        );
      } finally {
        setReloadingId(null);
      }
    },
    [reinitNode, t],
  );

  const columns = useMemo<ColumnDef<GlobalVNodeItem, unknown>[]>(
    () => [
      {
        id: 'instance',
        header: t('instances.columns.instance'),
        cell: ({ row }) => {
          const vn = row.original;
          const isFailed = vn.reg_status === 3;
          const isPending = vn.reg_status === 1;
          return (
            <div className="flex items-center gap-2 min-w-0">
              <span className="font-mono text-sm text-muted tabular-nums">#{vn.node_proto_id}</span>
              <span className="truncate font-medium text-primary">{vn.title}</span>
              {vn.is_verified ? (
                <Tooltip>
                  <TooltipTrigger asChild>
                    <span
                      className="inline-flex text-status-ok shrink-0"
                      aria-label={t('vnodes.verify.verified')}
                    >
                      <ShieldCheck className="size-3.5" />
                    </span>
                  </TooltipTrigger>
                  <TooltipContent>{t('vnodes.verify.verified')}</TooltipContent>
                </Tooltip>
              ) : null}
              {isFailed ? (
                <StatusBadge
                  variant="error"
                  label={t('vnodes.regStatus.failed')}
                  icon={<AlertTriangle className="size-3" aria-hidden="true" />}
                />
              ) : isPending ? (
                <StatusBadge variant="warn" label={t('vnodes.regStatus.pending')} />
              ) : null}
            </div>
          );
        },
      },
      {
        id: 'server',
        header: t('instances.columns.server'),
        cell: ({ row }) => {
          const vn = row.original;
          const countryName = getCountryName(vn.country_code);
          return (
            <div
              className="min-w-0"
              onClick={(e) => e.stopPropagation()}
              onKeyDown={(e) => e.stopPropagation()}
            >
              <div className="flex items-center gap-1.5">
                <span className="inline-flex shrink-0" title={countryName ?? undefined}>
                  <CountryFlag code={vn.country_code} />
                </span>
                <Link
                  to={`/nodes?server=${vn.node_id}`}
                  className="inline-flex items-center gap-1 truncate text-sm text-primary hover:text-brand-primary hover:underline"
                >
                  <Server className="size-3.5 shrink-0 text-muted" aria-hidden="true" />
                  <span className="truncate">{vn.node_title ?? `#${vn.node_id}`}</span>
                </Link>
              </div>
              <div className="font-mono text-xs text-muted tabular-nums">{vn.node_ip}</div>
            </div>
          );
        },
      },
      {
        id: 'protocol',
        header: t('instances.columns.protocol'),
        cell: ({ row }) => {
          const vn = row.original;
          return (
            <div
              className="flex items-center gap-2 min-w-0"
              onClick={(e) => e.stopPropagation()}
              onKeyDown={(e) => e.stopPropagation()}
            >
              {vn.core_title ? <Badge variant="info">{vn.core_title}</Badge> : null}
              {vn.tmp_id ? (
                <Link
                  to={`/templates/${vn.tmp_id}`}
                  className="truncate font-mono text-sm text-secondary hover:text-primary hover:underline max-w-[220px]"
                  title={vn.template_title ?? `#${vn.tmp_id}`}
                >
                  {vn.template_title ?? `#${vn.tmp_id}`}
                </Link>
              ) : (
                <span className="text-sm text-muted">—</span>
              )}
            </div>
          );
        },
      },
      {
        id: 'ports',
        header: t('instances.columns.ports'),
        cell: ({ row }) => (
          <div className="space-y-0.5 font-mono text-sm tabular-nums whitespace-nowrap">
            <span className="inline-block rounded bg-elevated px-2 py-0.5 text-primary">
              :{row.original.proto_port ?? '—'}
            </span>
            {row.original.metrics_port ? (
              <div className="text-xs text-muted">
                {t('instances.metricsPort', { port: row.original.metrics_port })}
              </div>
            ) : null}
          </div>
        ),
      },
      {
        id: 'visibility',
        header: t('instances.columns.visibility'),
        cell: ({ row }) => (
          <StatusBadge
            variant={row.original.user_visible ? 'ok' : 'neutral'}
            label={row.original.user_visible ? t('nodes.drawer.visible') : t('nodes.drawer.hidden')}
            icon={
              row.original.user_visible ? (
                <Eye className="size-3.5" aria-hidden="true" />
              ) : (
                <EyeOff className="size-3.5" aria-hidden="true" />
              )
            }
          />
        ),
      },
      {
        id: 'actions',
        header: t('instances.columns.actions'),
        cell: ({ row }) => {
          const vn = row.original;
          const isReloading = reloadingId === vn.node_proto_id;
          return (
            <div
              className="flex items-center justify-end gap-1.5"
              onClick={(e) => e.stopPropagation()}
              onKeyDown={(e) => e.stopPropagation()}
            >
              <Button asChild size="sm" variant="secondary">
                <Link to={`/vnodes/${vn.node_proto_id}/config`}>
                  <Wrench className="size-3.5" aria-hidden="true" />
                  {t('nodes.drawer.editConfig')}
                </Link>
              </Button>
              <Button
                type="button"
                size="sm"
                variant="ghost"
                disabled={isReloading || !vn.node_private_ip}
                onClick={() => void handleQuickReload(vn)}
              >
                <RefreshCw
                  className={isReloading ? 'size-3.5 animate-spin' : 'size-3.5'}
                  aria-hidden="true"
                />
                {t('nodes.actions.reinit')}
              </Button>
              <Button asChild size="sm" variant="ghost">
                <Link to={`/vnodes/${vn.node_proto_id}`}>
                  <ExternalLink className="size-3.5" aria-hidden="true" />
                </Link>
              </Button>
            </div>
          );
        },
      },
    ],
    [t, reloadingId, handleQuickReload],
  );

  const summaryPills: Array<{ id: InstanceFilter; label: string; tone?: 'error' | 'warn' | 'ok' }> =
    [
      { id: 'all', label: t('instances.summary.all', { count: summary.total }) },
      {
        id: 'healthy',
        label: t('instances.summary.healthy', { count: summary.healthy }),
        tone: 'ok',
      },
      {
        id: 'failed',
        label: t('instances.summary.failed', { count: summary.failed }),
        tone: summary.failed > 0 ? 'error' : undefined,
      },
      {
        id: 'pending',
        label: t('instances.summary.pending', { count: summary.pending }),
        tone: summary.pending > 0 ? 'warn' : undefined,
      },
      { id: 'hidden', label: t('instances.summary.hidden', { count: summary.hidden }) },
    ];

  const paginationBar = (
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-secondary tabular-nums">
      <span>
        {t('instances.pagination.showing', {
          shown: instances.length,
          total,
          page,
          totalPages,
        })}
      </span>
      <div className="flex items-center gap-2">
        <Select
          value={String(pageSize)}
          onValueChange={(val) => {
            setPageSize(Number(val));
            setPage(1);
          }}
        >
          <SelectTrigger className="h-8 w-28 whitespace-nowrap text-sm">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PAGE_SIZES.map((sz) => (
              <SelectItem key={sz} value={String(sz)}>
                {t('instances.pagination.perPage', { count: sz })}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={page <= 1 || instancesQuery.isFetching}
          onClick={() => setPage((p) => Math.max(1, p - 1))}
        >
          <ChevronLeft className="size-4" aria-hidden="true" />
          {t('nodes.pagination.previous')}
        </Button>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          disabled={page >= totalPages || instancesQuery.isFetching}
          onClick={() => setPage((p) => Math.min(totalPages, p + 1))}
        >
          {t('nodes.pagination.next')}
          <ChevronRight className="size-4" aria-hidden="true" />
        </Button>
      </div>
    </div>
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('instances.title')}
        description={t('instances.description')}
        actions={
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={instancesQuery.isFetching}
            onClick={() => void instancesQuery.refetch()}
          >
            <RefreshCw
              className={instancesQuery.isFetching ? 'size-4 animate-spin' : 'size-4'}
              aria-hidden="true"
            />
            {t('common.refresh')}
          </Button>
        }
      />

      {/* Серверная Summary Strip + фильтр ядра + поиск с поддержкой wildcard * */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {summaryPills.map((pill) => {
            const active = activeFilter === pill.id;
            return (
              <button
                key={pill.id}
                type="button"
                onClick={() => setFilter(pill.id)}
                className={cn(
                  'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer tabular-nums',
                  active
                    ? 'border-brand-primary bg-brand-tint text-primary'
                    : pill.tone === 'error'
                      ? 'border-status-error/45 bg-status-error-bg/20 text-status-error hover:bg-status-error-bg/35'
                      : pill.tone === 'warn'
                        ? 'border-status-warn/45 bg-status-warn-bg/20 text-status-warn hover:bg-status-warn-bg/35'
                        : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
                )}
              >
                {pill.label}
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Select
            value={coreId === null ? 'all' : String(coreId)}
            onValueChange={(val) => {
              setCoreId(val === 'all' ? null : Number(val));
              setPage(1);
            }}
          >
            <SelectTrigger className="w-40">
              <SelectValue placeholder={t('instances.allCores')} />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('instances.allCores')}</SelectItem>
              {(coresQuery.data ?? []).map((core) => (
                <SelectItem key={core.id} value={String(core.id)}>
                  {core.title}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>

          <div className="relative w-full sm:w-72">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <Input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t('instances.searchPlaceholder')}
              className="pl-9"
            />
          </div>
        </div>
      </div>

      {total > 0 ? paginationBar : null}

      {instancesQuery.isError ? (
        <ErrorState
          title={t('vnodes.errorTitle')}
          message={instancesQuery.error.message}
          onRetry={() => void instancesQuery.refetch()}
        />
      ) : (
        <DataTable
          columns={columns}
          data={instances}
          isLoading={instancesQuery.isPending}
          emptyTitle={t('instances.emptyTitle')}
          emptyDescription={t('instances.emptyDescription')}
          onRowClick={(vn) => navigate(`/vnodes/${vn.node_proto_id}`)}
          getRowId={(vn) => String(vn.node_proto_id)}
        />
      )}

      {total > pageSize ? paginationBar : null}
    </div>
  );
}
