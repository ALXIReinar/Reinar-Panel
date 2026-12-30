import { useCreatePlanOffer } from '@/api/plans';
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
import { rublesInputToKopecks } from '@/features/plans/planHelpers';
import { AlertCircle } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface PlanOfferCreateDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  planId: number;
  suggestedPosition: number;
}

export function PlanOfferCreateDialog({
  open,
  onOpenChange,
  planId,
  suggestedPosition,
}: PlanOfferCreateDialogProps) {
  const { t } = useTranslation();
  const mutation = useCreatePlanOffer(planId);
  const [priceRub, setPriceRub] = useState('299');
  const [ttlDays, setTtlDays] = useState('30');
  const [limitMb, setLimitMb] = useState('');
  const [limitDayMb, setLimitDayMb] = useState('');
  const [position, setPosition] = useState(String(suggestedPosition));
  const [infiniteTraffic, setInfiniteTraffic] = useState(false);
  const [infiniteExpire, setInfiniteExpire] = useState(false);
  const [isActive, setIsActive] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  useEffect(() => {
    if (open) {
      setPriceRub('299');
      setTtlDays('30');
      setLimitMb('');
      setLimitDayMb('');
      setPosition(String(suggestedPosition));
      setInfiniteTraffic(false);
      setInfiniteExpire(false);
      setIsActive(false);
      setErrorMsg(null);
    }
  }, [open, suggestedPosition]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    const cost = rublesInputToKopecks(priceRub);
    if (cost === null) {
      setErrorMsg(t('plans.errors.invalidPrice'));
      return;
    }
    const ttl = Number(ttlDays);
    if (!Number.isInteger(ttl) || ttl < 0) {
      setErrorMsg(t('plans.errors.invalidTtl'));
      return;
    }
    const pos = position.trim() ? Number(position.trim()) : null;
    if (position.trim() && (!Number.isInteger(pos) || (pos ?? 0) < 0)) {
      setErrorMsg(t('plans.errors.invalidPosition'));
      return;
    }
    if (!infiniteTraffic && !limitMb.trim() && !limitDayMb.trim()) {
      setErrorMsg(t('plans.errors.trafficQuotaRequired'));
      return;
    }
    try {
      await mutation.mutateAsync({
        cost,
        ttl_days: ttl,
        traffic_limit_mb: limitMb.trim() ? Number(limitMb.trim()) : null,
        traffic_limit_day_mb: limitDayMb.trim() ? Number(limitDayMb.trim()) : null,
        infinite_traffic: infiniteTraffic,
        infinite_expire: infiniteExpire,
        is_active: isActive,
        position: pos,
      });
      toast.success(t('plans.toasts.offerCreated'));
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t('plans.dialogs.createOfferTitle')}</DialogTitle>
          <DialogDescription>{t('plans.dialogs.createOfferDescription')}</DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5">
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <Label htmlFor="offer-price">{t('plans.offers.priceRub')}</Label>
              <Input
                id="offer-price"
                type="number"
                step="0.01"
                min={0}
                value={priceRub}
                onChange={(e) => setPriceRub(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="offer-ttl">{t('plans.offers.ttlDays')}</Label>
              <Input
                id="offer-ttl"
                type="number"
                min={0}
                value={ttlDays}
                onChange={(e) => setTtlDays(e.target.value)}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="offer-pos">{t('plans.fields.position')}</Label>
              <Input
                id="offer-pos"
                type="number"
                min={0}
                value={position}
                onChange={(e) => setPosition(e.target.value)}
              />
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div className="space-y-1">
              <Label htmlFor="offer-limit-total">{t('users.sub.limitTotalMb')}</Label>
              <Input
                id="offer-limit-total"
                type="number"
                min={0}
                value={limitMb}
                onChange={(e) => setLimitMb(e.target.value)}
                placeholder="NULL"
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor="offer-limit-day">{t('users.sub.limitDayMb')}</Label>
              <Input
                id="offer-limit-day"
                type="number"
                min={0}
                value={limitDayMb}
                onChange={(e) => setLimitDayMb(e.target.value)}
                placeholder="NULL"
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-5 pt-1 text-xs">
            <div className="flex items-center gap-2">
              <Switch id="offer-active" checked={isActive} onCheckedChange={setIsActive} />
              <Label htmlFor="offer-active" className="text-xs font-normal">
                {t('plans.fields.isActive')}
              </Label>
            </div>
            <div className="flex items-center gap-2">
              <Switch
                id="offer-inf-traffic"
                checked={infiniteTraffic}
                onCheckedChange={setInfiniteTraffic}
              />
              <Label htmlFor="offer-inf-traffic" className="text-xs font-normal">
                {t('users.sub.infiniteTraffic')}
              </Label>
            </div>
            <div className="flex items-center gap-2">
              <Switch
                id="offer-inf-expire"
                checked={infiniteExpire}
                onCheckedChange={setInfiniteExpire}
              />
              <Label htmlFor="offer-inf-expire" className="text-xs font-normal">
                {t('users.sub.infiniteExpire')}
              </Label>
            </div>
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
              {t('common.create')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
