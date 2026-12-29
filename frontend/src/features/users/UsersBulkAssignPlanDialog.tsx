import type { PlanListItem } from '@/api/plans';
import { useBulkAssignPlan } from '@/api/users';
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
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { formatKopecks } from '@/utils/format';
import { AlertCircle } from 'lucide-react';
import { type FormEvent, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface UsersBulkAssignPlanDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  userIds: number[];
  plans: PlanListItem[];
  onAssigned: () => void;
}

export function UsersBulkAssignPlanDialog({
  open,
  onOpenChange,
  userIds,
  plans,
  onAssigned,
}: UsersBulkAssignPlanDialogProps) {
  const { t } = useTranslation();
  const mutation = useBulkAssignPlan();
  const [planId, setPlanId] = useState('');
  const [offerId, setOfferId] = useState('none');
  const [ttlDays, setTtlDays] = useState('');
  const [note, setNote] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  // P0 #5: активные планы сверху, неактивные помечены бейджем Hidden
  const sortedPlans = useMemo(
    () => [...plans].sort((a, b) => Number(Boolean(b.is_active)) - Number(Boolean(a.is_active))),
    [plans],
  );

  useEffect(() => {
    if (open) {
      setPlanId(sortedPlans[0] ? String(sortedPlans[0].id) : '');
      setOfferId('none');
      setTtlDays('');
      setNote('');
      setErrorMsg(null);
    }
  }, [open, sortedPlans]);

  const selectedPlan = useMemo(
    () => sortedPlans.find((p) => String(p.id) === planId) ?? null,
    [sortedPlans, planId],
  );
  const offers = selectedPlan?.offers ?? [];

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    if (userIds.length === 0) {
      setErrorMsg(t('users.validation.noUsersSelected'));
      return;
    }
    if (!planId) {
      setErrorMsg(t('users.sub.planRequired'));
      return;
    }
    const parsedTtl = ttlDays.trim() ? Number(ttlDays.trim()) : null;
    if (parsedTtl !== null && (!Number.isInteger(parsedTtl) || parsedTtl < 0)) {
      setErrorMsg(t('users.validation.invalidTtlDays'));
      return;
    }

    try {
      const res = await mutation.mutateAsync({
        user_ids: userIds,
        sub_plan_id: Number(planId),
        offer_id: offerId !== 'none' ? Number(offerId) : null,
        ttl_days: parsedTtl,
        note: note.trim() || null,
      });
      if (res.assigned_subs_count < userIds.length) {
        toast.warning(
          t('users.toasts.bulkAssignedPartial', {
            assigned: res.assigned_subs_count,
            total: userIds.length,
          }),
        );
      } else {
        toast.success(
          res.message || t('users.toasts.bulkAssigned', { count: res.assigned_subs_count }),
        );
      }
      onAssigned();
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-md">
        <DialogHeader>
          <DialogTitle>{t('users.dialogs.bulkAssignTitle', { count: userIds.length })}</DialogTitle>
          <DialogDescription>{t('users.dialogs.bulkAssignDescription')}</DialogDescription>
        </DialogHeader>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div className="space-y-1.5">
            <Label>{t('users.sub.plan')}</Label>
            <Select
              value={planId}
              onValueChange={(val) => {
                setPlanId(val);
                setOfferId('none');
              }}
            >
              <SelectTrigger>
                <SelectValue placeholder={t('users.sub.selectPlan')} />
              </SelectTrigger>
              <SelectContent>
                {sortedPlans.map((p) => (
                  <SelectItem key={p.id} value={String(p.id)}>
                    <span className="inline-flex items-center gap-2">
                      <span>{p.title}</span>
                      {!p.is_active ? (
                        <Badge variant="neutral" className="text-xs">
                          {t('users.sub.planHiddenBadge')}
                        </Badge>
                      ) : null}
                    </span>
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          {offers.length > 0 ? (
            <div className="space-y-1.5">
              <Label>{t('users.dialogs.offerOptional')}</Label>
              <Select value={offerId} onValueChange={setOfferId}>
                <SelectTrigger>
                  <SelectValue placeholder={t('users.dialogs.noOfferManual')} />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">{t('users.dialogs.noOfferManual')}</SelectItem>
                  {offers.map((o) => (
                    <SelectItem key={o.offer_id} value={String(o.offer_id)}>
                      #{o.offer_id} · {formatKopecks(o.cost)} ·{' '}
                      {o.infinite_expire
                        ? '∞'
                        : t('overview.tables.daysShort', { days: o.ttl_days })}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="bulk-assign-ttl">{t('users.dialogs.ttlDaysOverrideLabel')}</Label>
            <Input
              id="bulk-assign-ttl"
              type="number"
              min={0}
              value={ttlDays}
              onChange={(e) => setTtlDays(e.target.value)}
              placeholder={t('users.dialogs.ttlDaysOverridePlaceholder')}
            />
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="bulk-assign-note">{t('users.dialogs.noteOptional')}</Label>
            <Input
              id="bulk-assign-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={255}
              placeholder={t('users.dialogs.noteAssignPlaceholder')}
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
            <Button type="submit" disabled={mutation.isPending || !planId || userIds.length === 0}>
              {t('users.actions.assignPlanCount', { count: userIds.length })}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
