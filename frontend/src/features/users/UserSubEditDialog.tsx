import { type UserSubscription, useUpdateUserSubs } from '@/api/users';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import {
  type UserSubEditDraft,
  buildUserSubUpdateItem,
  toDatetimeLocalValue,
} from '@/features/users/userSubHelpers';
import { AlertCircle } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface UserSubEditDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  userId: number;
  subscription: UserSubscription | null;
}

function toDraft(sub: UserSubscription): UserSubEditDraft {
  return {
    b64Id: sub.b64_id,
    orderId: sub.order_id === null ? '' : String(sub.order_id),
    orderIdCleared: false,
    trafficUsedMb: String(sub.traffic_used_mb ?? 0),
    trafficUsedDayMb: String(sub.traffic_used_day_mb ?? 0),
    trafficLimitMb: sub.traffic_limit_mb === null ? '' : String(sub.traffic_limit_mb),
    trafficLimitCleared: false,
    trafficLimitDayMb: sub.traffic_limit_day === null ? '' : String(sub.traffic_limit_day),
    trafficLimitDayCleared: false,
    infiniteTraffic: sub.infinite_traffic,
    expireDate: toDatetimeLocalValue(sub.expire_date),
    infiniteExpire: sub.infinite_expire,
    note: sub.note ?? '',
  };
}

export function UserSubEditDialog({
  open,
  onOpenChange,
  userId,
  subscription,
}: UserSubEditDialogProps) {
  const { t } = useTranslation();
  const mutation = useUpdateUserSubs(userId);
  const [draft, setDraft] = useState<UserSubEditDraft | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open && subscription) {
      setDraft(toDraft(subscription));
      setErrorMsg(null);
    }
  }, [open, subscription]);

  if (!subscription || !draft) {
    return null;
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!subscription || !draft) return;
    setErrorMsg(null);
    const built = buildUserSubUpdateItem(subscription, draft);
    if (!built.ok) {
      setErrorMsg(built.error);
      return;
    }
    if (built.isEmpty) {
      onOpenChange(false);
      return;
    }
    try {
      await mutation.mutateAsync({ user_subs_to_update: [built.item] });
      toast.success(t('users.toasts.subUpdated'));
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>
            {t('users.dialogs.editSubTitle', { id: subscription.user_sub_id })}
          </DialogTitle>
          <DialogDescription>{subscription.sub_plan_title}</DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5">
          <div className="space-y-1">
            <Label>{t('users.sub.tokenLabel')}</Label>
            <Input
              className="font-mono text-xs"
              value={draft.b64Id}
              onChange={(e) => setDraft({ ...draft, b64Id: e.target.value })}
            />
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label>{t('users.sub.usedTotalMb')}</Label>
              <Input
                type="number"
                min={0}
                value={draft.trafficUsedMb}
                onChange={(e) => setDraft({ ...draft, trafficUsedMb: e.target.value })}
              />
            </div>
            <div className="space-y-1">
              <Label>{t('users.sub.usedDayMb')}</Label>
              <Input
                type="number"
                min={0}
                value={draft.trafficUsedDayMb}
                onChange={(e) => setDraft({ ...draft, trafficUsedDayMb: e.target.value })}
              />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <Label>{t('users.sub.orderId')}</Label>
                {subscription.order_id !== null ? (
                  <button
                    type="button"
                    className="text-xs text-status-error hover:underline"
                    onClick={() => setDraft({ ...draft, orderId: '', orderIdCleared: true })}
                  >
                    {t('users.sub.clear')}
                  </button>
                ) : null}
              </div>
              <Input
                type="number"
                min={1}
                disabled={draft.orderIdCleared}
                value={draft.orderId}
                placeholder={
                  draft.orderIdCleared ? t('users.sub.willClearNull') : t('users.sub.unchanged')
                }
                onChange={(e) =>
                  setDraft({ ...draft, orderId: e.target.value, orderIdCleared: false })
                }
              />
            </div>
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <Label>{t('users.sub.limitTotalMb')}</Label>
                {subscription.traffic_limit_mb !== null ? (
                  <button
                    type="button"
                    className="text-xs text-status-error hover:underline"
                    onClick={() =>
                      setDraft({ ...draft, trafficLimitMb: '', trafficLimitCleared: true })
                    }
                  >
                    {t('users.sub.clear')}
                  </button>
                ) : null}
              </div>
              <Input
                type="number"
                min={1}
                disabled={draft.trafficLimitCleared}
                value={draft.trafficLimitMb}
                placeholder={
                  draft.trafficLimitCleared
                    ? t('users.sub.willClearNull')
                    : t('users.sub.unchanged')
                }
                onChange={(e) =>
                  setDraft({ ...draft, trafficLimitMb: e.target.value, trafficLimitCleared: false })
                }
              />
            </div>
            <div className="space-y-1">
              <div className="flex items-center justify-between">
                <Label>{t('users.sub.limitDayMb')}</Label>
                {subscription.traffic_limit_day !== null ? (
                  <button
                    type="button"
                    className="text-xs text-status-error hover:underline"
                    onClick={() =>
                      setDraft({ ...draft, trafficLimitDayMb: '', trafficLimitDayCleared: true })
                    }
                  >
                    {t('users.sub.clear')}
                  </button>
                ) : null}
              </div>
              <Input
                type="number"
                min={1}
                disabled={draft.trafficLimitDayCleared}
                value={draft.trafficLimitDayMb}
                placeholder={
                  draft.trafficLimitDayCleared
                    ? t('users.sub.willClearNull')
                    : t('users.sub.unchanged')
                }
                onChange={(e) =>
                  setDraft({
                    ...draft,
                    trafficLimitDayMb: e.target.value,
                    trafficLimitDayCleared: false,
                  })
                }
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-5 pt-1 text-xs">
            <div className="flex items-center gap-2">
              <Switch
                id="edit-sub-inf-traffic"
                checked={draft.infiniteTraffic}
                onCheckedChange={(v) => setDraft({ ...draft, infiniteTraffic: v })}
              />
              <Label htmlFor="edit-sub-inf-traffic" className="text-xs font-normal">
                {t('users.sub.infiniteTraffic')}
              </Label>
            </div>
            <div className="flex items-center gap-2">
              <Switch
                id="edit-sub-inf-expire"
                checked={draft.infiniteExpire}
                onCheckedChange={(v) => setDraft({ ...draft, infiniteExpire: v })}
              />
              <Label htmlFor="edit-sub-inf-expire" className="text-xs font-normal">
                {t('users.sub.infiniteExpire')}
              </Label>
            </div>
          </div>
          {!draft.infiniteExpire ? (
            <div className="space-y-1">
              <Label>{t('users.sub.expireDate')}</Label>
              <Input
                type="datetime-local"
                value={draft.expireDate}
                onChange={(e) => setDraft({ ...draft, expireDate: e.target.value })}
              />
            </div>
          ) : null}
          <div className="space-y-1">
            <Label htmlFor="edit-sub-note">{t('users.sub.noteLabel')}</Label>
            <Input
              id="edit-sub-note"
              value={draft.note ?? ''}
              onChange={(e) => setDraft({ ...draft, note: e.target.value })}
              maxLength={255}
              placeholder={t('users.sub.notePlaceholderEdit')}
            />
          </div>
          {errorMsg ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <AlertDescription>{errorMsg}</AlertDescription>
            </Alert>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              disabled={mutation.isPending}
              onClick={() => onOpenChange(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={mutation.isPending}>
              {t('common.save')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
