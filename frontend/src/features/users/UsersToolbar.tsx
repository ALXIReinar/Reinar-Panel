import type { BulkUserAction } from '@/api/users';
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
import { cn } from '@/utils/cn';
import { CheckCircle2, CreditCard, PauseCircle, RotateCcw, Search, Trash2, X } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface PlanOption {
  id: number;
  title: string;
}

interface UsersToolbarProps {
  total: number;
  search: string;
  onSearchChange: (val: string) => void;
  onlineStatus: string;
  onOnlineStatusChange: (val: string) => void;
  planId: string;
  onPlanIdChange: (val: string) => void;
  activeFilter: string;
  onActiveFilterChange: (val: string) => void;
  limitedFilter: string;
  onLimitedFilterChange: (val: string) => void;
  plans: PlanOption[];
  pageSize: number;
  onPageSizeChange: (size: number) => void;
  pageNumber: number;
  canPrev: boolean;
  canNext: boolean;
  onPrev: () => void;
  onNext: () => void;
  onReset: () => void;
  selectedCount: number;
  bulkBusy: boolean;
  onBulkAction: (action: BulkUserAction) => void;
  onBulkAssignPlan: () => void;
  onBulkDelete: () => void;
}

export function UsersToolbar({
  total,
  search,
  onSearchChange,
  onlineStatus,
  onOnlineStatusChange,
  planId,
  onPlanIdChange,
  activeFilter,
  onActiveFilterChange,
  limitedFilter,
  onLimitedFilterChange,
  plans,
  pageSize,
  onPageSizeChange,
  pageNumber,
  canPrev,
  canNext,
  onPrev,
  onNext,
  onReset,
  selectedCount,
  bulkBusy,
  onBulkAction,
  onBulkAssignPlan,
  onBulkDelete,
}: UsersToolbarProps) {
  const { t } = useTranslation();
  const hasFilters =
    Boolean(search.trim()) ||
    onlineStatus !== 'all' ||
    planId !== 'all' ||
    activeFilter !== 'all' ||
    limitedFilter !== 'all';

  return (
    <div className="space-y-3">
      {/* Быстрые чипы-фильтры саппорта + instant search без кнопки Apply (F-12) */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="relative w-64">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <Input
              className="pl-9 pr-8 text-sm"
              placeholder={t('users.filters.searchPlaceholder')}
              value={search}
              onChange={(e) => onSearchChange(e.target.value)}
            />
            {search ? (
              <button
                type="button"
                aria-label={t('users.filters.clearSearch')}
                onClick={() => onSearchChange('')}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-muted hover:text-primary cursor-pointer"
              >
                <X className="size-3.5" />
              </button>
            ) : null}
          </div>

          <button
            type="button"
            onClick={() => onOnlineStatusChange(onlineStatus === '3' ? 'all' : '3')}
            className={cn(
              'rounded-md border px-2.5 py-1.5 text-sm font-medium transition-colors cursor-pointer',
              onlineStatus === '3'
                ? 'border-status-ok bg-status-ok-bg/30 text-status-ok'
                : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
            )}
          >
            ● {t('users.online.online')}
          </button>

          <button
            type="button"
            onClick={() => onLimitedFilterChange(limitedFilter === 'true' ? 'all' : 'true')}
            className={cn(
              'rounded-md border px-2.5 py-1.5 text-sm font-medium transition-colors cursor-pointer',
              limitedFilter === 'true'
                ? 'border-status-error bg-status-error-bg/30 text-status-error'
                : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
            )}
          >
            {t('users.sub.limited')}
          </button>

          <div className="w-36">
            <Select value={onlineStatus} onValueChange={onOnlineStatusChange}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t('users.filters.allOnline')}</SelectItem>
                <SelectItem value="3">{t('users.online.online')}</SelectItem>
                <SelectItem value="2">{t('users.online.offline')}</SelectItem>
                <SelectItem value="1">{t('users.online.never')}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <div className="w-40">
            <Select value={planId} onValueChange={onPlanIdChange}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t('users.filters.allPlans')}</SelectItem>
                {plans.map((p) => (
                  <SelectItem key={p.id} value={String(p.id)}>
                    {p.title}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <div className="w-32">
            <Select value={activeFilter} onValueChange={onActiveFilterChange}>
              <SelectTrigger>
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="all">{t('users.filters.allActive')}</SelectItem>
                <SelectItem value="true">{t('users.sub.active')}</SelectItem>
                <SelectItem value="false">{t('users.sub.inactive')}</SelectItem>
              </SelectContent>
            </Select>
          </div>

          {hasFilters ? (
            <Button type="button" variant="ghost" size="sm" onClick={onReset}>
              {t('history.filterReset')}
            </Button>
          ) : null}
        </div>

        {/* Верхняя пагинация + размер страницы (H-03) */}
        <div className="flex items-center gap-2">
          <Badge variant="neutral" className="tabular-nums">
            {t('users.totalCount', { count: total })}
          </Badge>
          <div className="w-28">
            <Select value={String(pageSize)} onValueChange={(v) => onPageSizeChange(Number(v))}>
              <SelectTrigger
                aria-label={t('users.pagination.rowsPerPage')}
                className="h-8 whitespace-nowrap text-sm"
              >
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                <SelectItem value="20">{t('users.pagination.perPage', { count: 20 })}</SelectItem>
                <SelectItem value="50">{t('users.pagination.perPage', { count: 50 })}</SelectItem>
                <SelectItem value="100">{t('users.pagination.perPage', { count: 100 })}</SelectItem>
              </SelectContent>
            </Select>
          </div>
          <span className="text-sm text-muted tabular-nums">
            {t('users.pagination.pageShort', { page: pageNumber })}
          </span>
          <Button type="button" variant="secondary" size="sm" disabled={!canPrev} onClick={onPrev}>
            {t('history.previousPage')}
          </Button>
          <Button type="button" variant="secondary" size="sm" disabled={!canNext} onClick={onNext}>
            {t('history.nextPage')}
          </Button>
        </div>
      </div>

      {selectedCount > 0 ? (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-border-strong bg-elevated px-3.5 py-2">
          <span className="text-xs font-medium text-primary tabular-nums">
            {t('users.bulk.selected', { count: selectedCount })}
          </span>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={bulkBusy}
              onClick={onBulkAssignPlan}
            >
              <CreditCard className="size-3.5 text-brand-primary" aria-hidden="true" />
              {t('users.bulk.assignPlan')}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={bulkBusy}
              className="border-status-ok/40 text-status-ok hover:bg-status-ok-bg hover:text-status-ok"
              onClick={() => onBulkAction('activate')}
            >
              <CheckCircle2 className="size-3.5" aria-hidden="true" />
              {t('users.bulk.activate')}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={bulkBusy}
              className="border-status-warn/40 text-status-warn hover:bg-status-warn-bg hover:text-status-warn"
              onClick={() => onBulkAction('deactivate')}
            >
              <PauseCircle className="size-3.5" aria-hidden="true" />
              {t('users.bulk.deactivate')}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={bulkBusy}
              className="border-status-info/40 text-status-info hover:bg-status-info-bg hover:text-status-info"
              onClick={() => onBulkAction('reset_traffic')}
            >
              <RotateCcw className="size-3.5" aria-hidden="true" />
              {t('users.bulk.resetTraffic')}
            </Button>
            <Button
              type="button"
              variant="outline"
              size="sm"
              disabled={bulkBusy}
              className="border-status-error/40 text-status-error hover:bg-status-error-bg hover:text-status-error"
              onClick={onBulkDelete}
            >
              <Trash2 className="size-3.5" aria-hidden="true" />
              {t('common.delete')}
            </Button>
          </div>
        </div>
      ) : null}
    </div>
  );
}
