import { type UserSubscription, useUpdateUserSubs } from '@/api/users';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { buildChangePlanPayload } from '@/features/users/userSubHelpers';
import { AlertCircle, AlertTriangle } from 'lucide-react';
import { type FormEvent, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface PlanOption {
  id: number;
  title: string;
  is_active?: boolean | null;
}

interface UserChangePlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  userId: number;
  subscription: UserSubscription | null;
  existingPlanIds: number[];
  plans: PlanOption[];
}

export function UserChangePlanDialog({
  open,
  onOpenChange,
  userId,
  subscription,
  existingPlanIds,
  plans,
}: UserChangePlanDialogProps) {
  const { t } = useTranslation();
  const mutation = useUpdateUserSubs(userId);
  const [targetPlanId, setTargetPlanId] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const existingSet = useMemo(() => new Set(existingPlanIds), [existingPlanIds]);

  // P0 #5: активные планы сверху, неактивные помечены бейджем Hidden; все уже имеющиеся у юзера планы дизейблим
  const sortedOtherPlans = useMemo(() => {
    return plans
      .filter((p) => p.id !== subscription?.sub_plan_id)
      .sort((a, b) => Number(Boolean(b.is_active ?? true)) - Number(Boolean(a.is_active ?? true)));
  }, [plans, subscription?.sub_plan_id]);

  const firstSelectablePlanId = useMemo(() => {
    const first = sortedOtherPlans.find((p) => !existingSet.has(p.id));
    return first ? String(first.id) : '';
  }, [sortedOtherPlans, existingSet]);

  useEffect(() => {
    if (open) {
      setTargetPlanId(firstSelectablePlanId);
      setErrorMsg(null);
    }
  }, [open, firstSelectablePlanId]);

  if (!subscription) return null;

  const hasSelectablePlans = firstSelectablePlanId !== '';

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!subscription || !targetPlanId) return;
    const numericId = Number(targetPlanId);
    if (existingSet.has(numericId)) {
      return;
    }
    setErrorMsg(null);
    try {
      await mutation.mutateAsync(buildChangePlanPayload(subscription, numericId));
      toast.success(t('users.toasts.planChanged'));
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('users.dialogs.changePlanTitle')}</DialogTitle>
          <DialogDescription>
            {t('users.dialogs.changePlanCurrent', { plan: subscription.sub_plan_title })}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <Alert variant="warn">
            <AlertTriangle className="size-4" aria-hidden="true" />
            <AlertDescription>{t('users.dialogs.changePlanWarning')}</AlertDescription>
          </Alert>
          <div className="space-y-1.5">
            <Label>{t('users.sub.newPlan')}</Label>
            {!hasSelectablePlans ? (
              <p className="rounded-md border border-border-subtle bg-elevated/50 px-3 py-2 text-sm text-muted">
                {t('users.sub.noAvailablePlans')}
              </p>
            ) : (
              <Select value={targetPlanId} onValueChange={setTargetPlanId}>
                <SelectTrigger>
                  <SelectValue placeholder={t('users.sub.selectPlan')} />
                </SelectTrigger>
                <SelectContent>
                  {sortedOtherPlans.map((p) => {
                    const alreadyHas = existingSet.has(p.id);
                    const isHidden = p.is_active === false;
                    return (
                      <SelectItem key={p.id} value={String(p.id)} disabled={alreadyHas}>
                        <span className="inline-flex items-center gap-2">
                          <span>{p.title}</span>
                          {isHidden ? (
                            <Badge variant="neutral" className="text-xs">
                              {t('users.sub.planHiddenBadge')}
                            </Badge>
                          ) : null}
                          {alreadyHas ? (
                            <span className="text-xs text-muted">
                              ({t('users.sub.alreadySubscribed')})
                            </span>
                          ) : null}
                        </span>
                      </SelectItem>
                    );
                  })}
                </SelectContent>
              </Select>
            )}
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
            <Button
              type="submit"
              disabled={mutation.isPending || !targetPlanId || !hasSelectablePlans}
            >
              {t('users.actions.changePlan')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
