import { type PlanOrderBy, type PlanOrderDir, useDeletePlan, usePlansList } from '@/api/plans';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CountryFlag } from '@/components/common/CountryFlag';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { PlanCreateDialog } from '@/features/plans/PlanCreateDialog';
import { cn } from '@/utils/cn';
import { formatKopecks, formatTrafficMb } from '@/utils/format';
import {
  ArrowDownWideNarrow,
  ArrowUpNarrowWide,
  ExternalLink,
  EyeOff,
  Globe,
  Palette,
  Plus,
  RefreshCw,
  Tag,
  Trash2,
  Users,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { toast } from 'sonner';

const PLAN_COLORS_STORAGE_KEY = 'reinar-plan-card-colors';
const PLAN_COLOR_BORDERS_STORAGE_KEY = 'reinar-plan-color-borders';

// Набор спокойных пресетов для добровольного цветового акцента активных карточек тарифов
const PLAN_COLOR_PRESETS = [
  '#e3203a',
  '#3b82f6',
  '#10b981',
  '#f59e0b',
  '#8b5cf6',
  '#06b6d4',
  '#ec4899',
  '#64748b',
] as const;

function readJsonStorage<T>(key: string, fallback: T): T {
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

function writeJsonStorage(key: string, value: unknown): void {
  try {
    window.localStorage.setItem(key, JSON.stringify(value));
  } catch {
    // localStorage недоступен (например, private mode)
  }
}

export default function PlansPage() {
  const { t } = useTranslation();
  const [orderBy, setOrderBy] = useState<PlanOrderBy>('position');
  const [orderDir, setOrderDir] = useState<PlanOrderDir>('asc');
  const query = usePlansList({ limit: 50, offset: 0, orderBy, orderDir });
  const deleteMutation = useDeletePlan();
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<{ id: number; title: string } | null>(null);

  // Режим цветных границ выключен по умолчанию, чтобы карточки не давили красками
  const [showColorBorders, setShowColorBorders] = useState<boolean>(() =>
    readJsonStorage<boolean>(PLAN_COLOR_BORDERS_STORAGE_KEY, false),
  );
  const [customColors, setCustomColors] = useState<Record<string, string>>(() =>
    readJsonStorage<Record<string, string>>(PLAN_COLORS_STORAGE_KEY, {}),
  );
  const [colorPickerPlanId, setColorPickerPlanId] = useState<number | null>(null);

  useEffect(() => {
    if (colorPickerPlanId === null) return;
    function onDocClick() {
      setColorPickerPlanId(null);
    }
    document.addEventListener('click', onDocClick);
    return () => document.removeEventListener('click', onDocClick);
  }, [colorPickerPlanId]);

  const plans = query.data ?? [];

  function toggleColorBorders() {
    setShowColorBorders((prev) => {
      const next = !prev;
      writeJsonStorage(PLAN_COLOR_BORDERS_STORAGE_KEY, next);
      if (!next) setColorPickerPlanId(null);
      return next;
    });
  }

  function setPlanColor(planId: number, hex: string | null) {
    setCustomColors((prev) => {
      const next = { ...prev };
      if (hex === null) delete next[String(planId)];
      else next[String(planId)] = hex;
      writeJsonStorage(PLAN_COLORS_STORAGE_KEY, next);
      return next;
    });
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    try {
      await deleteMutation.mutateAsync(deleteTarget.id);
      toast.success(t('plans.toasts.deleted', { title: deleteTarget.title }));
      setDeleteTarget(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title={t('plans.title')}
        description={t('plans.description')}
        actions={
          <div className="flex flex-wrap items-center gap-2">
            <Select
              value={orderBy}
              onValueChange={(v) => {
                const next = v as PlanOrderBy;
                setOrderBy(next);
                setOrderDir(next === 'is_active' ? 'desc' : 'asc');
              }}
            >
              <SelectTrigger className="h-8 w-40 text-xs">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="position">{t('plans.sort.byPosition')}</SelectItem>
                <SelectItem value="is_active">{t('plans.sort.byStatus')}</SelectItem>
              </SelectContent>
            </Select>

            <Button
              type="button"
              variant="secondary"
              size="sm"
              aria-label={t('plans.sort.dirAria')}
              onClick={() => setOrderDir((prev) => (prev === 'asc' ? 'desc' : 'asc'))}
            >
              {orderDir === 'asc' ? (
                <ArrowUpNarrowWide className="size-3.5" aria-hidden="true" />
              ) : (
                <ArrowDownWideNarrow className="size-3.5" aria-hidden="true" />
              )}
              {orderDir === 'asc' ? t('plans.sort.asc') : t('plans.sort.desc')}
            </Button>

            <Button
              type="button"
              variant={showColorBorders ? 'secondary' : 'ghost'}
              size="sm"
              aria-pressed={showColorBorders}
              onClick={toggleColorBorders}
              className={cn(showColorBorders && 'border border-brand-primary/50 text-primary')}
            >
              <Palette className="size-3.5" aria-hidden="true" />
              {t('plans.list.colorBordersToggle')}
            </Button>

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
            <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="size-4" aria-hidden="true" />
              {t('plans.actions.create')}
            </Button>
          </div>
        }
      />

      {query.isError ? (
        <ErrorState
          title={t('plans.errors.loadList')}
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : query.isPending ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {['1', '2', '3'].map((k) => (
            <Skeleton key={k} className="h-64 w-full" />
          ))}
        </div>
      ) : plans.length === 0 ? (
        <EmptyState title={t('plans.emptyTitle')} description={t('plans.emptyDescription')} />
      ) : (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2 xl:grid-cols-3">
          {plans.map((plan) => {
            const offers = plan.offers ?? [];
            const locations = plan.locations ?? [];
            const activeOffers = offers.filter((o) => o.is_active);
            const displayOffers = activeOffers.length > 0 ? activeOffers : offers;
            const customColor = customColors[String(plan.id)] ?? null;
            const allowColorBorder = showColorBorders && Boolean(plan.is_active);
            const accentColor = allowColorBorder ? customColor : null;
            const pickerOpen = allowColorBorder && colorPickerPlanId === plan.id;

            return (
              <Card
                key={plan.id}
                style={accentColor ? { borderLeftColor: accentColor } : undefined}
                className={cn(
                  'group relative flex flex-col justify-between transition-colors hover:border-border-strong',
                  allowColorBorder && 'border-l-4',
                  allowColorBorder && !accentColor && 'border-l-border-strong',
                  !plan.is_active && 'opacity-75',
                )}
              >
                {/* Выбор цвета доступен только при включённом режиме и только для активных планов */}
                {allowColorBorder ? (
                  <div
                    className="absolute left-1.5 top-3 z-10"
                    onClick={(e) => e.stopPropagation()}
                    onKeyDown={(e) => e.stopPropagation()}
                  >
                    <button
                      type="button"
                      aria-label={t('plans.list.colorAria', { title: plan.title })}
                      onClick={() =>
                        setColorPickerPlanId((prev) => (prev === plan.id ? null : plan.id))
                      }
                      className={cn(
                        'flex size-6 items-center justify-center rounded-full border border-border-subtle bg-surface text-secondary shadow-sm transition-opacity hover:text-primary cursor-pointer',
                        pickerOpen
                          ? 'opacity-100'
                          : 'opacity-0 group-hover:opacity-100 focus:opacity-100',
                      )}
                    >
                      <Palette className="size-3.5" aria-hidden="true" />
                    </button>

                    {pickerOpen ? (
                      <div className="mt-1.5 flex items-center gap-1.5 rounded-lg border border-border-strong bg-surface p-2 shadow-lg">
                        {PLAN_COLOR_PRESETS.map((hex) => (
                          <button
                            key={hex}
                            type="button"
                            aria-label={hex}
                            style={{ backgroundColor: hex }}
                            onClick={() => {
                              setPlanColor(plan.id, hex);
                              setColorPickerPlanId(null);
                            }}
                            className={cn(
                              'size-5 rounded-full ring-offset-1 ring-offset-surface transition-transform hover:scale-110 cursor-pointer',
                              accentColor?.toLowerCase() === hex && 'ring-2 ring-primary',
                            )}
                          />
                        ))}
                        <input
                          type="color"
                          aria-label={t('plans.list.customColorAria')}
                          value={accentColor ?? '#3b82f6'}
                          onChange={(e) => setPlanColor(plan.id, e.target.value)}
                          className="size-5 cursor-pointer rounded border-0 bg-transparent p-0"
                        />
                        {customColor ? (
                          <button
                            type="button"
                            onClick={() => {
                              setPlanColor(plan.id, null);
                              setColorPickerPlanId(null);
                            }}
                            className="ml-1 text-xs text-muted hover:text-primary cursor-pointer"
                          >
                            {t('plans.list.resetColor')}
                          </button>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                ) : null}

                <CardContent className="p-5 space-y-4">
                  <div className="flex items-start justify-between gap-3">
                    <div className={cn('min-w-0', allowColorBorder && 'pl-4')}>
                      <div className="flex flex-wrap items-center gap-2">
                        {plan.position !== null ? (
                          <Badge variant="neutral" className="font-mono tabular-nums">
                            {t('plans.list.positionBadge', { pos: plan.position })}
                          </Badge>
                        ) : null}
                        <span className="font-mono text-[13px] text-muted tabular-nums">
                          #{plan.id}
                        </span>
                        <Link
                          to={`/plans/${plan.id}`}
                          className="truncate text-base font-semibold text-primary hover:text-brand-primary hover:underline"
                        >
                          {plan.title}
                        </Link>
                      </div>
                      <p className="mt-1 line-clamp-2 text-sm text-secondary">
                        {plan.description || t('plans.list.noDescription')}
                      </p>
                    </div>
                    <div className="flex shrink-0 flex-col items-end gap-1.5">
                      <StatusBadge
                        variant={plan.is_active ? 'ok' : 'neutral'}
                        label={plan.is_active ? t('users.sub.active') : t('users.sub.inactive')}
                      />
                      {plan.hide_config_settings ? (
                        <Badge variant="warn" className="gap-1">
                          <EyeOff className="size-3" aria-hidden="true" />
                          {t('plans.list.configHidden')}
                        </Badge>
                      ) : null}
                    </div>
                  </div>

                  {/* Активные подписчики */}
                  <div className="flex items-center gap-2 text-sm text-secondary tabular-nums">
                    <Users className="size-3.5 text-brand-primary" aria-hidden="true" />
                    <span>
                      {t('plans.list.activeSubscribers', { count: plan.active_subs_count })}
                    </span>
                  </div>

                  {/* Офферы и цены */}
                  <div className="space-y-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-secondary">
                      <Tag className="size-3.5 text-brand-primary" aria-hidden="true" />
                      {t('plans.columns.offers')} ({plan.offers_count})
                    </div>
                    {displayOffers.length === 0 ? (
                      <p className="text-sm text-muted">{t('plans.list.noOffers')}</p>
                    ) : (
                      <div className="grid grid-cols-1 gap-1.5 sm:grid-cols-2">
                        {displayOffers.slice(0, 4).map((o) => (
                          <div
                            key={o.offer_id}
                            className="flex items-center justify-between gap-2 rounded-md border border-border-subtle bg-elevated/50 px-2.5 py-1.5 text-sm tabular-nums"
                          >
                            <span className="font-semibold text-primary">
                              {formatKopecks(o.cost)}
                            </span>
                            <span className="text-[13px] text-muted">
                              {o.infinite_expire
                                ? '∞'
                                : t('overview.tables.daysShort', { days: o.ttl_days })}{' '}
                              ·{' '}
                              {o.infinite_traffic
                                ? '∞'
                                : o.traffic_limit_mb
                                  ? formatTrafficMb(o.traffic_limit_mb)
                                  : '∞'}
                            </span>
                          </div>
                        ))}
                      </div>
                    )}
                  </div>

                  {/* Привязанные локации с SVG-флагами стран */}
                  <div className="space-y-2">
                    <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-secondary">
                      <Globe className="size-3.5 text-status-info" aria-hidden="true" />
                      {t('plans.columns.locations')} ({plan.sub_nodes_count})
                    </div>
                    {locations.length === 0 ? (
                      <p className="text-sm text-muted">{t('plans.list.noLocations')}</p>
                    ) : (
                      <div className="flex flex-wrap gap-1.5">
                        {locations.slice(0, 6).map((loc) => (
                          <Badge
                            key={loc.node_proto_id}
                            variant="neutral"
                            className="inline-flex items-center gap-1.5"
                          >
                            <CountryFlag code={loc.country_code} />
                            <span>{loc.title}</span>
                          </Badge>
                        ))}
                        {locations.length > 6 ? (
                          <Badge variant="info">+{locations.length - 6}</Badge>
                        ) : null}
                      </div>
                    )}
                  </div>
                </CardContent>

                <div className="flex items-center justify-between gap-2 border-t border-border-subtle bg-elevated/30 px-5 py-3">
                  <Button type="button" variant="secondary" size="sm" asChild>
                    <Link to={`/plans/${plan.id}`}>
                      <ExternalLink className="size-3.5" aria-hidden="true" />
                      {t('plans.actions.configure')}
                    </Link>
                  </Button>
                  <Button
                    type="button"
                    variant="ghost"
                    size="iconSm"
                    aria-label={t('common.delete')}
                    onClick={() => setDeleteTarget({ id: plan.id, title: plan.title })}
                  >
                    <Trash2 className="size-4 text-status-error" aria-hidden="true" />
                  </Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}

      <PlanCreateDialog open={createOpen} onOpenChange={setCreateOpen} />
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t('plans.dialogs.deleteTitle', { title: deleteTarget?.title ?? '' })}
        description={t('plans.dialogs.deleteDescription')}
        isPending={deleteMutation.isPending}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
