import { useAdminProfile } from '@/api/auth';
import { usePlansList } from '@/api/plans';
import {
  type BulkUserAction,
  type UserOrderBy,
  fetchUserDetail,
  useBulkDeleteUsers,
  useBulkUpdateUsers,
  useUsersList,
} from '@/api/users';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Skeleton } from '@/components/ui/skeleton';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { UserOnlineBadge } from '@/features/users/UserOnlineBadge';
import { UsersBulkAddDialog } from '@/features/users/UsersBulkAddDialog';
import { UsersBulkAssignPlanDialog } from '@/features/users/UsersBulkAssignPlanDialog';
import { UsersToolbar } from '@/features/users/UsersToolbar';
import { buildSubscriptionUrl } from '@/features/users/userSubHelpers';
import { formatDate, formatRelativeTime, formatTrafficMb } from '@/utils/format';
import { useQueryClient } from '@tanstack/react-query';
import {
  ArrowUpDown,
  Check,
  ExternalLink,
  Link2,
  Loader2,
  Plus,
  RefreshCw,
  StickyNote,
} from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { toast } from 'sonner';

export default function UsersPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [sortBy, setSortBy] = useState<'asc' | 'desc'>('desc');
  const [orderBy, setOrderBy] = useState<UserOrderBy>('id');
  const [pageSize, setPageSize] = useState(20);
  const [page, setPage] = useState(1);
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [onlineStatus, setOnlineStatus] = useState('all');
  const [planId, setPlanId] = useState('all');
  const [activeFilter, setActiveFilter] = useState('all');
  const [limitedFilter, setLimitedFilter] = useState('all');
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [addOpen, setAddOpen] = useState(false);
  const [assignPlanOpen, setAssignPlanOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [copyingUserId, setCopyingUserId] = useState<number | null>(null);
  const [copiedUserId, setCopiedUserId] = useState<number | null>(null);

  // Debounced instant search (300ms) с поддержкой wildcard * на бэке + сброс выделения (Major-8)
  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setPage(1);
      setSelectedIds(new Set());
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  const plansQuery = usePlansList({ limit: 50, offset: 0, staleTime: 60_000 });
  const query = useUsersList({
    offset: (page - 1) * pageSize,
    sortBy,
    orderBy,
    limit: pageSize,
    search: debouncedSearch || undefined,
    onlineStatus: onlineStatus === 'all' ? null : Number(onlineStatus),
    subPlanId: planId === 'all' ? null : Number(planId),
    isActive: activeFilter === 'all' ? null : activeFilter === 'true',
    isLimited: limitedFilter === 'all' ? null : limitedFilter === 'true',
  });
  const bulkUpdate = useBulkUpdateUsers();
  const bulkDelete = useBulkDeleteUsers();
  const profileQuery = useAdminProfile();

  const users = query.data?.users ?? [];
  const total = query.data?.total ?? 0;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  // Major-7: не застреваем на пустой последней странице после удаления или уменьшения total
  useEffect(() => {
    if (!query.isPending && page > totalPages) {
      setPage(totalPages);
    }
  }, [query.isPending, page, totalPages]);

  async function handleQuickCopySubLink(userId: number) {
    setCopyingUserId(userId);
    try {
      const detail = await queryClient.fetchQuery({
        queryKey: ['users', 'detail', userId] as const,
        queryFn: () => fetchUserDetail(userId),
        staleTime: 30_000,
      });
      const targetSub = detail.subscriptions.find((s) => s.is_active) ?? detail.subscriptions[0];
      if (!targetSub) {
        toast.error(t('common.copyFailed'));
        return;
      }
      const url = buildSubscriptionUrl(targetSub.b64_id, profileQuery.data?.sub_domain);
      await navigator.clipboard.writeText(url);
      setCopiedUserId(userId);
      toast.success(t('users.toasts.subLinkCopied', { plan: targetSub.sub_plan_title }), {
        duration: 2500,
      });
      window.setTimeout(() => {
        setCopiedUserId((prev) => (prev === userId ? null : prev));
      }, 2000);
    } catch {
      toast.error(t('common.copyFailed'));
    } finally {
      setCopyingUserId(null);
    }
  }

  const allSelected = users.length > 0 && users.every((u) => selectedIds.has(u.user_id));

  function toggleSort(col: UserOrderBy) {
    if (orderBy === col) {
      setSortBy((prev) => (prev === 'desc' ? 'asc' : 'desc'));
    } else {
      setOrderBy(col);
      setSortBy('desc');
    }
    setPage(1);
    setSelectedIds(new Set());
  }

  function resetPage() {
    setPage(1);
    setSelectedIds(new Set());
  }

  function handleReset() {
    setSearchInput('');
    setDebouncedSearch('');
    setOnlineStatus('all');
    setPlanId('all');
    setActiveFilter('all');
    setLimitedFilter('all');
    resetPage();
  }

  function toggleAll(checked: boolean) {
    setSelectedIds(checked ? new Set(users.map((u) => u.user_id)) : new Set());
  }

  function toggleOne(id: number, checked: boolean) {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  async function handleBulkAction(action: BulkUserAction) {
    const ids = Array.from(selectedIds);
    if (ids.length === 0) return;
    try {
      const res = await bulkUpdate.mutateAsync({ userIds: ids, action });
      toast.success(res.message || t('users.toasts.bulkActionDone', { count: ids.length }));
      setSelectedIds(new Set());
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  async function handleConfirmDelete() {
    const ids = Array.from(selectedIds);
    if (ids.length === 0) return;
    try {
      const res = await bulkDelete.mutateAsync(ids);
      toast.success(t('users.toasts.bulkDeleted', { count: res.deleted_count }));
      setSelectedIds(new Set());
      setDeleteOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  const canPrev = page > 1;
  const canNext = page < totalPages;
  const handlePrev = () => {
    setPage((prev) => Math.max(1, prev - 1));
    setSelectedIds(new Set());
  };
  const handleNext = () => {
    setPage((prev) => Math.min(totalPages, prev + 1));
    setSelectedIds(new Set());
  };

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('users.title')}
        description={t('users.description')}
        actions={
          <div className="flex items-center gap-2">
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
            <Button type="button" size="sm" onClick={() => setAddOpen(true)}>
              <Plus className="size-4" aria-hidden="true" />
              {t('users.actions.addUsers')}
            </Button>
          </div>
        }
      />

      <UsersToolbar
        total={total}
        search={searchInput}
        onSearchChange={setSearchInput}
        onlineStatus={onlineStatus}
        onOnlineStatusChange={(val) => {
          setOnlineStatus(val);
          resetPage();
        }}
        planId={planId}
        onPlanIdChange={(val) => {
          setPlanId(val);
          resetPage();
        }}
        activeFilter={activeFilter}
        onActiveFilterChange={(val) => {
          setActiveFilter(val);
          resetPage();
        }}
        limitedFilter={limitedFilter}
        onLimitedFilterChange={(val) => {
          setLimitedFilter(val);
          resetPage();
        }}
        plans={plansQuery.data ?? []}
        pageSize={pageSize}
        onPageSizeChange={(sz) => {
          setPageSize(sz);
          resetPage();
        }}
        pageNumber={page}
        canPrev={canPrev}
        canNext={canNext}
        onPrev={handlePrev}
        onNext={handleNext}
        onReset={handleReset}
        selectedCount={selectedIds.size}
        bulkBusy={bulkUpdate.isPending || bulkDelete.isPending}
        onBulkAction={(action) => void handleBulkAction(action)}
        onBulkAssignPlan={() => setAssignPlanOpen(true)}
        onBulkDelete={() => setDeleteOpen(true)}
      />

      {query.isError ? (
        <ErrorState
          title={t('users.errors.loadList')}
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : query.isPending ? (
        <Skeleton className="h-72 w-full" />
      ) : users.length === 0 ? (
        <EmptyState title={t('users.emptyTitle')} description={t('users.emptyDescription')} />
      ) : (
        <div className="space-y-3">
          <div className="overflow-hidden rounded-lg border border-border-subtle bg-surface">
            <div className="w-full overflow-x-auto">
              <table className="w-full border-collapse text-left text-sm">
                <thead>
                  <tr className="border-b border-border-subtle bg-elevated text-[13px] font-semibold uppercase tracking-wide text-secondary">
                    <th className="h-10 w-10 px-4">
                      <Checkbox
                        aria-label={t('users.selectAll')}
                        checked={allSelected}
                        onCheckedChange={(v) => toggleAll(Boolean(v))}
                      />
                    </th>
                    <th className="h-10 px-4">
                      <button
                        type="button"
                        onClick={() => toggleSort('id')}
                        className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                      >
                        {t('users.fields.tgUsername')}
                        <ArrowUpDown
                          className={orderBy === 'id' ? 'size-3 text-brand-primary' : 'size-3'}
                        />
                      </button>
                    </th>
                    <th className="h-10 px-4">{t('users.fields.onlineStatus')}</th>
                    <th className="h-10 px-4">{t('users.columns.subscriptions')}</th>
                    <th className="h-10 px-4">
                      <button
                        type="button"
                        onClick={() => toggleSort('traffic')}
                        className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                      >
                        {t('users.columns.traffic')}
                        <ArrowUpDown
                          className={orderBy === 'traffic' ? 'size-3 text-brand-primary' : 'size-3'}
                        />
                      </button>
                    </th>
                    <th className="h-10 px-4">
                      <button
                        type="button"
                        onClick={() => toggleSort('expire_date')}
                        className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                      >
                        {t('users.sub.expires')}
                        <ArrowUpDown
                          className={
                            orderBy === 'expire_date' ? 'size-3 text-brand-primary' : 'size-3'
                          }
                        />
                      </button>
                    </th>
                    <th className="h-10 px-4">
                      <button
                        type="button"
                        onClick={() => toggleSort('registered_at')}
                        className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                      >
                        {t('users.fields.registeredAt')}
                        <ArrowUpDown
                          className={
                            orderBy === 'registered_at' ? 'size-3 text-brand-primary' : 'size-3'
                          }
                        />
                      </button>
                    </th>
                    <th className="h-10 px-4 text-right">{t('common.actions')}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-border-subtle">
                  {users.map((user) => {
                    const totalUsed = user.subscriptions.reduce(
                      (sum, s) => sum + (s.traffic_used_total ?? 0),
                      0,
                    );
                    const dayUsed = user.subscriptions.reduce(
                      (sum, s) => sum + (s.traffic_used_today ?? 0),
                      0,
                    );
                    const primarySub =
                      user.subscriptions.find((s) => s.is_active) ?? user.subscriptions[0];
                    const firstNote = user.subscriptions.find((s) => s.note)?.note ?? null;
                    const expMs = primarySub?.expire_date
                      ? new Date(primarySub.expire_date).getTime()
                      : null;
                    const daysLeft =
                      expMs !== null
                        ? Math.ceil((expMs - Date.now()) / (1000 * 60 * 60 * 24))
                        : null;
                    const copyTooltip =
                      user.subscriptions.length > 1 && primarySub
                        ? t('users.actions.copySubLinkMulti', {
                            plan: primarySub.sub_plan_title,
                            count: user.subscriptions.length,
                          })
                        : t('users.actions.copySubLink');

                    return (
                      <tr key={user.user_id} className="h-12 hover:bg-hover/60">
                        <td className="px-4">
                          <Checkbox
                            aria-label={
                              user.tg_username ?? t('users.fallbackAria', { id: user.user_id })
                            }
                            checked={selectedIds.has(user.user_id)}
                            onCheckedChange={(v) => toggleOne(user.user_id, Boolean(v))}
                          />
                        </td>
                        <td className="px-4 whitespace-nowrap">
                          <div className="flex items-center gap-1.5">
                            <Link
                              to={`/users/${user.user_id}`}
                              className="font-medium text-primary hover:text-brand-primary hover:underline"
                            >
                              {user.tg_username
                                ? `@${user.tg_username}`
                                : t('users.fallbackName', { id: user.user_id })}
                            </Link>
                            <span className="font-mono text-[13px] text-muted tabular-nums">
                              #{user.user_id}
                            </span>
                            {firstNote ? (
                              <Tooltip>
                                <TooltipTrigger asChild>
                                  <span
                                    className="inline-flex text-status-warn cursor-help"
                                    aria-label={t('users.sub.noteAria')}
                                  >
                                    <StickyNote className="size-3.5" />
                                  </span>
                                </TooltipTrigger>
                                <TooltipContent className="max-w-xs">{firstNote}</TooltipContent>
                              </Tooltip>
                            ) : null}
                          </div>
                        </td>
                        <td className="px-4">
                          <UserOnlineBadge status={user.online_status} />
                        </td>
                        <td className="px-4">
                          <div className="flex flex-wrap gap-1">
                            {user.subscriptions.length === 0 ? (
                              <span className="text-sm text-muted">—</span>
                            ) : (
                              user.subscriptions.map((s) => (
                                <Badge
                                  key={s.sub_id}
                                  variant={s.is_limited ? 'error' : s.is_active ? 'ok' : 'neutral'}
                                >
                                  {s.sub_plan_title}
                                </Badge>
                              ))
                            )}
                          </div>
                        </td>
                        <td className="px-4 font-mono text-sm tabular-nums whitespace-nowrap">
                          <div className="text-primary">{formatTrafficMb(totalUsed)}</div>
                          {dayUsed > 0 ? (
                            <div className="text-xs text-muted">
                              {t('users.sub.todayTraffic', { value: formatTrafficMb(dayUsed) })}
                            </div>
                          ) : null}
                        </td>
                        <td className="px-4 text-sm tabular-nums whitespace-nowrap">
                          {!primarySub ? (
                            <span className="text-muted">—</span>
                          ) : primarySub.infinite_expire ? (
                            <Badge variant="info">∞</Badge>
                          ) : daysLeft !== null && daysLeft <= 0 ? (
                            <Badge variant="error">{t('users.sub.expired')}</Badge>
                          ) : daysLeft !== null && daysLeft <= 3 ? (
                            <Badge variant="warn">
                              {t('users.sub.daysLeft', { days: daysLeft })}
                            </Badge>
                          ) : (
                            <span className="text-secondary">
                              {formatDate(primarySub.expire_date)}
                            </span>
                          )}
                        </td>
                        <td className="px-4 text-sm text-secondary tabular-nums whitespace-nowrap">
                          {formatRelativeTime(user.registered_at)}
                        </td>
                        <td className="px-4 text-right whitespace-nowrap">
                          <div className="inline-flex items-center gap-1">
                            {user.subscriptions.length > 0 ? (
                              <Tooltip>
                                <TooltipTrigger asChild>
                                  <Button
                                    type="button"
                                    variant="ghost"
                                    size="iconSm"
                                    aria-label={copyTooltip}
                                    disabled={copyingUserId === user.user_id}
                                    onClick={() => void handleQuickCopySubLink(user.user_id)}
                                  >
                                    {copyingUserId === user.user_id ? (
                                      <Loader2
                                        className="size-3.5 animate-spin"
                                        aria-hidden="true"
                                      />
                                    ) : copiedUserId === user.user_id ? (
                                      <Check
                                        className="size-3.5 text-status-ok"
                                        aria-hidden="true"
                                      />
                                    ) : (
                                      <Link2 className="size-3.5" aria-hidden="true" />
                                    )}
                                  </Button>
                                </TooltipTrigger>
                                <TooltipContent>{copyTooltip}</TooltipContent>
                              </Tooltip>
                            ) : null}
                            <Button type="button" variant="ghost" size="sm" asChild>
                              <Link to={`/users/${user.user_id}`}>
                                <ExternalLink className="size-3.5" aria-hidden="true" />
                                {t('templates.actions.open')}
                              </Link>
                            </Button>
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          {/* Нижняя пагинация */}
          <div className="flex items-center justify-between gap-2 text-sm text-secondary tabular-nums">
            <span>
              {t('users.pagination.pageOf', { page, totalPages })} ·{' '}
              {t('users.totalCount', { count: total })}
            </span>
            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!canPrev}
                onClick={handlePrev}
              >
                {t('history.previousPage')}
              </Button>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!canNext}
                onClick={handleNext}
              >
                {t('history.nextPage')}
              </Button>
            </div>
          </div>
        </div>
      )}

      <UsersBulkAddDialog open={addOpen} onOpenChange={setAddOpen} plans={plansQuery.data ?? []} />
      <UsersBulkAssignPlanDialog
        open={assignPlanOpen}
        onOpenChange={setAssignPlanOpen}
        userIds={Array.from(selectedIds)}
        plans={plansQuery.data ?? []}
        onAssigned={() => setSelectedIds(new Set())}
      />
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t('users.dialogs.bulkDeleteTitle', { count: selectedIds.size })}
        description={t('users.dialogs.bulkDeleteDescription')}
        isPending={bulkDelete.isPending}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
