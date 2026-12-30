import { useAdminProfile } from '@/api/auth';
import {
  type BulkUserAction,
  type UserSubscription,
  useBulkSubAction,
  useUpdateUserSubs,
} from '@/api/users';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyButton } from '@/components/common/CopyButton';
import { QrCodeDialog } from '@/components/common/QrCodeDialog';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { UserChangePlanDialog } from '@/features/users/UserChangePlanDialog';
import { UserSubAddDialog } from '@/features/users/UserSubAddDialog';
import { UserSubEditDialog } from '@/features/users/UserSubEditDialog';
import { buildSubscriptionUrl } from '@/features/users/userSubHelpers';
import { cn } from '@/utils/cn';
import { formatDateTime, formatTrafficMb } from '@/utils/format';
import {
  AlertTriangle,
  ArrowLeftRight,
  CalendarPlus,
  CheckCircle2,
  PauseCircle,
  Pencil,
  Plus,
  QrCode,
  RotateCcw,
  StickyNote,
  Terminal,
  Trash2,
} from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { toast } from 'sonner';

interface PlanOption {
  id: number;
  title: string;
  is_active?: boolean | null;
}

interface UserSubscriptionsCardProps {
  userId: number;
  subscriptions: UserSubscription[];
  plans: PlanOption[];
  focusedSubId?: number | null;
}

export function UserSubscriptionsCard({
  userId,
  subscriptions,
  plans,
  focusedSubId = null,
}: UserSubscriptionsCardProps) {
  const { t } = useTranslation();
  const profileQuery = useAdminProfile();
  const subDomain = profileQuery.data?.sub_domain;
  const actionMutation = useBulkSubAction(userId);
  const subsMutation = useUpdateUserSubs(userId);
  const [addOpen, setAddOpen] = useState(false);
  const [editTarget, setEditTarget] = useState<UserSubscription | null>(null);
  const [changePlanTarget, setChangePlanTarget] = useState<UserSubscription | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<UserSubscription | null>(null);
  const [qrTarget, setQrTarget] = useState<{ title: string; url: string } | null>(null);
  const [highlightedSubId, setHighlightedSubId] = useState<number | null>(null);
  const subRefs = useRef<Map<number, HTMLDivElement>>(new Map());

  useEffect(() => {
    if (focusedSubId === null) return;
    const exists = subscriptions.some((s) => s.user_sub_id === focusedSubId);
    if (!exists) return;

    const el = subRefs.current.get(focusedSubId);
    if (el && typeof el.scrollIntoView === 'function') {
      el.scrollIntoView({ behavior: 'smooth', block: 'center' });
    }
    setHighlightedSubId(focusedSubId);
    const timer = window.setTimeout(() => {
      setHighlightedSubId((curr) => (curr === focusedSubId ? null : curr));
    }, 4500);
    return () => window.clearTimeout(timer);
  }, [focusedSubId, subscriptions]);

  async function handleAction(subId: number, action: BulkUserAction) {
    try {
      await actionMutation.mutateAsync({ userSubIds: [subId], action });
      toast.success(t('users.toasts.subActionDone'));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  async function handleQuickRenew(sub: UserSubscription, days: number) {
    try {
      const baseMs = sub.expire_date
        ? Math.max(Date.now(), new Date(sub.expire_date).getTime())
        : Date.now();
      const nextIso = new Date(baseMs + days * 24 * 60 * 60 * 1000).toISOString();
      await subsMutation.mutateAsync({
        user_subs_to_update: [
          {
            user_sub_id: sub.user_sub_id,
            expire_date: nextIso,
          },
        ],
      });
      toast.success(t('users.toasts.subExtended', { id: sub.user_sub_id, days }));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  async function handleDelete() {
    if (!deleteTarget) return;
    try {
      await subsMutation.mutateAsync({ user_subs_to_delete: [deleteTarget.user_sub_id] });
      toast.success(t('users.toasts.subDeleted'));
      setDeleteTarget(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <CardTitle>
            {t('users.detail.subsTitle')} ({subscriptions.length})
          </CardTitle>
          <CardDescription>{t('users.detail.subsDescription')}</CardDescription>
        </div>
        <Button type="button" size="sm" onClick={() => setAddOpen(true)}>
          <Plus className="size-3.5" aria-hidden="true" />
          {t('users.actions.addSub')}
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {subscriptions.length === 0 ? (
          <p className="rounded-md border border-dashed border-border-strong bg-canvas/50 px-4 py-6 text-center text-sm text-muted">
            {t('users.detail.subsEmpty')}
          </p>
        ) : (
          subscriptions.map((sub) => {
            const subUrl = buildSubscriptionUrl(sub.b64_id, subDomain);
            const cmdHref = `/cmd-center?tab=user-action&user_sub_id=${sub.user_sub_id}&uuid=${encodeURIComponent(sub.uuid)}`;
            const used = sub.traffic_used_mb ?? 0;
            const limit = sub.traffic_limit_mb;
            const quotaPct =
              !sub.infinite_traffic && limit && limit > 0
                ? Math.min(100, Math.round((used / limit) * 100))
                : null;

            const isHighlighted = highlightedSubId === sub.user_sub_id;

            return (
              <div
                key={sub.user_sub_id}
                ref={(node) => {
                  if (node) subRefs.current.set(sub.user_sub_id, node);
                  else subRefs.current.delete(sub.user_sub_id);
                }}
                data-sub-id={sub.user_sub_id}
                data-highlighted={isHighlighted ? 'true' : undefined}
                className={cn(
                  'space-y-3.5 rounded-lg border border-border-subtle bg-elevated/40 p-4 transition-all',
                  isHighlighted && 'ring-2 ring-brand-primary bg-brand-primary/5',
                )}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs text-muted tabular-nums">
                      #{sub.user_sub_id}
                    </span>
                    <Link
                      to={`/plans/${sub.sub_plan_id}`}
                      className="text-sm font-semibold text-primary hover:text-brand-primary hover:underline"
                    >
                      {sub.sub_plan_title}
                    </Link>
                    <StatusBadge
                      variant={sub.is_active ? 'ok' : 'warn'}
                      label={sub.is_active ? t('users.sub.active') : t('users.sub.inactive')}
                    />
                    {sub.is_limited ? (
                      <Badge variant="error">{t('users.sub.limited')}</Badge>
                    ) : null}
                    {sub.order_id === null ? (
                      <Badge variant="neutral">{t('users.sub.manual')}</Badge>
                    ) : (
                      <Badge variant="info" className="tabular-nums">
                        {t('users.sub.orderBadge', { id: sub.order_id })}
                      </Badge>
                    )}
                  </div>
                  <div className="flex flex-wrap items-center gap-1">
                    {!sub.infinite_expire ? (
                      <Button
                        type="button"
                        variant="secondary"
                        size="sm"
                        disabled={subsMutation.isPending}
                        onClick={() => void handleQuickRenew(sub, 30)}
                      >
                        <CalendarPlus className="size-3.5 text-status-ok" aria-hidden="true" />
                        {t('users.sub.extend30d')}
                      </Button>
                    ) : null}
                    {sub.is_active ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={actionMutation.isPending}
                        onClick={() => void handleAction(sub.user_sub_id, 'deactivate')}
                      >
                        <PauseCircle className="size-3.5 text-status-warn" aria-hidden="true" />
                        {t('users.bulk.deactivate')}
                      </Button>
                    ) : (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        disabled={actionMutation.isPending}
                        onClick={() => void handleAction(sub.user_sub_id, 'activate')}
                      >
                        <CheckCircle2 className="size-3.5 text-status-ok" aria-hidden="true" />
                        {t('users.bulk.activate')}
                      </Button>
                    )}
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      disabled={actionMutation.isPending}
                      onClick={() => void handleAction(sub.user_sub_id, 'reset_traffic')}
                    >
                      <RotateCcw className="size-3.5 text-status-info" aria-hidden="true" />
                      {t('users.sub.reset')}
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setEditTarget(sub)}
                    >
                      <Pencil className="size-3.5" aria-hidden="true" />
                      {t('common.edit')}
                    </Button>
                    {plans.length > 1 ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setChangePlanTarget(sub)}
                      >
                        <ArrowLeftRight className="size-3.5" aria-hidden="true" />
                        {t('users.actions.changePlan')}
                      </Button>
                    ) : null}
                    <Button type="button" variant="ghost" size="sm" asChild>
                      <Link to={cmdHref}>
                        <Terminal className="size-3.5" aria-hidden="true" />
                        {t('users.actions.coreAction')}
                      </Link>
                    </Button>
                    <Button
                      type="button"
                      variant="ghost"
                      size="iconSm"
                      aria-label={t('common.delete')}
                      onClick={() => setDeleteTarget(sub)}
                    >
                      <Trash2 className="size-3.5 text-status-error" aria-hidden="true" />
                    </Button>
                  </div>
                </div>

                {!sub.infinite_traffic &&
                sub.traffic_limit_mb === null &&
                sub.traffic_limit_day === null ? (
                  <Alert variant="warn" className="py-2">
                    <AlertTriangle className="size-4" aria-hidden="true" />
                    <AlertDescription className="text-xs">
                      {t('users.sub.noTrafficQuotaWarning')}
                    </AlertDescription>
                  </Alert>
                ) : null}

                {sub.note ? (
                  <div className="flex items-start gap-2 rounded-md border border-border-subtle bg-surface/80 px-3 py-2 text-xs text-secondary">
                    <StickyNote
                      className="mt-0.5 size-3.5 shrink-0 text-status-warn"
                      aria-hidden="true"
                    />
                    <span className="break-words">{sub.note}</span>
                  </div>
                ) : null}

                {/* Прогресс-бар квоты трафика + метрики (F-13, B-07) */}
                <div className="grid grid-cols-1 gap-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
                  <div className="space-y-1.5">
                    <div className="flex items-center justify-between">
                      <span className="text-muted">{t('users.sub.trafficTotal')}</span>
                      {quotaPct !== null ? (
                        <span
                          className={cn(
                            'font-mono font-semibold tabular-nums',
                            quotaPct >= 95
                              ? 'text-status-error'
                              : quotaPct >= 80
                                ? 'text-status-warn'
                                : 'text-status-ok',
                          )}
                        >
                          {quotaPct}%
                        </span>
                      ) : null}
                    </div>
                    <div className="font-mono text-sm text-primary tabular-nums">
                      {formatTrafficMb(used)} /{' '}
                      {sub.infinite_traffic ? '∞' : limit === null ? '—' : formatTrafficMb(limit)}
                    </div>
                    {quotaPct !== null ? (
                      <div className="h-1.5 w-full overflow-hidden rounded-full bg-surface">
                        <div
                          className={cn(
                            'h-full rounded-full transition-all',
                            quotaPct >= 95
                              ? 'bg-status-error'
                              : quotaPct >= 80
                                ? 'bg-status-warn'
                                : 'bg-status-ok',
                          )}
                          style={{ width: `${quotaPct}%` }}
                        />
                      </div>
                    ) : null}
                  </div>
                  <div>
                    <span className="text-muted">{t('users.sub.trafficDay')}</span>
                    <div className="mt-1 font-mono text-sm text-primary tabular-nums">
                      {formatTrafficMb(sub.traffic_used_day_mb ?? 0)} /{' '}
                      {sub.infinite_traffic
                        ? '∞'
                        : sub.traffic_limit_day === null
                          ? '—'
                          : formatTrafficMb(sub.traffic_limit_day)}
                    </div>
                  </div>
                  <div>
                    <span className="text-muted">{t('users.sub.expires')}</span>
                    <div className="mt-1 font-mono text-sm text-primary tabular-nums">
                      {sub.infinite_expire ? '∞' : formatDateTime(sub.expire_date)}
                    </div>
                  </div>
                  <div>
                    <span className="text-muted">UUID</span>
                    <div className="mt-1 flex items-center gap-1 font-mono text-xs text-secondary">
                      <span className="truncate">{sub.uuid}</span>
                      <CopyButton value={sub.uuid} compact />
                    </div>
                  </div>
                </div>

                {/* Подписка + 1-click Copy + QR Code (F-13, B-02) */}
                <div className="flex items-center justify-between gap-2 rounded-md border border-border-subtle bg-canvas/60 px-3 py-2 text-xs">
                  <span className="truncate font-mono text-secondary">{subUrl}</span>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <Button
                      type="button"
                      size="sm"
                      variant="secondary"
                      onClick={() =>
                        setQrTarget({
                          title: `${sub.sub_plan_title} (#${sub.user_sub_id})`,
                          url: subUrl,
                        })
                      }
                    >
                      <QrCode className="size-3.5" aria-hidden="true" />
                      {t('users.sub.qrButton')}
                    </Button>
                    <CopyButton value={subUrl} />
                  </div>
                </div>
              </div>
            );
          })
        )}
      </CardContent>

      <QrCodeDialog
        open={Boolean(qrTarget)}
        onOpenChange={(open) => !open && setQrTarget(null)}
        title={qrTarget?.title ?? ''}
        value={qrTarget?.url ?? ''}
      />
      <UserSubAddDialog open={addOpen} onOpenChange={setAddOpen} userId={userId} plans={plans} />
      <UserSubEditDialog
        open={Boolean(editTarget)}
        onOpenChange={(open) => !open && setEditTarget(null)}
        userId={userId}
        subscription={editTarget}
      />
      <UserChangePlanDialog
        open={Boolean(changePlanTarget)}
        onOpenChange={(open) => !open && setChangePlanTarget(null)}
        userId={userId}
        subscription={changePlanTarget}
        existingPlanIds={subscriptions.map((s) => s.sub_plan_id)}
        plans={plans}
      />
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t('users.dialogs.deleteSubTitle', { id: deleteTarget?.user_sub_id ?? '' })}
        description={t('users.dialogs.deleteSubDescription')}
        isPending={subsMutation.isPending}
        onConfirm={handleDelete}
      />
    </Card>
  );
}
