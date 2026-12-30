import { useUpdateUserSubs } from '@/api/users';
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
import { Switch } from '@/components/ui/switch';
import { generateSubscriptionB64Id, generateUuidV4 } from '@/features/users/userSubHelpers';
import { AlertCircle, RefreshCw } from 'lucide-react';
import { type FormEvent, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface PlanOption {
  id: number;
  title: string;
  is_active?: boolean | null;
}

interface UserSubAddDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  userId: number;
  plans: PlanOption[];
}

export function UserSubAddDialog({ open, onOpenChange, userId, plans }: UserSubAddDialogProps) {
  const { t } = useTranslation();
  const mutation = useUpdateUserSubs(userId);
  const [planId, setPlanId] = useState('');
  const [uuid, setUuid] = useState('');
  const [b64Id, setB64Id] = useState('');
  const [orderId, setOrderId] = useState('');
  const [limitMb, setLimitMb] = useState('');
  const [limitDayMb, setLimitDayMb] = useState('');
  const [infiniteTraffic, setInfiniteTraffic] = useState(false);
  const [expireDate, setExpireDate] = useState('');
  const [infiniteExpire, setInfiniteExpire] = useState(true);
  const [isActive, setIsActive] = useState(true);
  const [note, setNote] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const sortedPlans = useMemo(
    () =>
      [...plans].sort(
        (a, b) => Number(Boolean(b.is_active ?? true)) - Number(Boolean(a.is_active ?? true)),
      ),
    [plans],
  );

  useEffect(() => {
    if (open) {
      setPlanId(sortedPlans[0] ? String(sortedPlans[0].id) : '');
      setUuid(generateUuidV4());
      setB64Id(generateSubscriptionB64Id());
      setOrderId('');
      setLimitMb('');
      setLimitDayMb('');
      setInfiniteTraffic(false);
      setExpireDate('');
      setInfiniteExpire(true);
      setIsActive(true);
      setNote('');
      setErrorMsg(null);
    }
  }, [open, sortedPlans]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    if (!planId) {
      setErrorMsg(t('users.sub.planRequired'));
      return;
    }
    if (b64Id.trim().length < 32) {
      setErrorMsg(t('users.sub.b64LengthError'));
      return;
    }
    if (!infiniteTraffic && !limitMb.trim() && !limitDayMb.trim()) {
      setErrorMsg(t('users.sub.trafficQuotaRequired'));
      return;
    }
    let expireIso: string | null = null;
    if (!infiniteExpire && expireDate) {
      const parsed = new Date(expireDate);
      if (Number.isNaN(parsed.getTime())) {
        setErrorMsg(t('users.sub.invalidDate'));
        return;
      }
      expireIso = parsed.toISOString();
    }

    try {
      await mutation.mutateAsync({
        user_subs_to_add: [
          {
            sub_plan_id: Number(planId),
            uuid: uuid.trim(),
            b64_id: b64Id.trim(),
            order_id: orderId.trim() ? Number(orderId.trim()) : null,
            traffic_used_mb: 0,
            traffic_used_day_mb: 0,
            traffic_limit_mb: limitMb.trim() ? Number(limitMb.trim()) : null,
            traffic_limit_day_mb: limitDayMb.trim() ? Number(limitDayMb.trim()) : null,
            infinite_traffic: infiniteTraffic,
            expire_date: expireIso,
            infinite_expire: infiniteExpire,
            is_active: isActive,
            is_limited: false,
            note: note.trim() || null,
          },
        ],
      });
      toast.success(t('users.toasts.subAdded'));
      onOpenChange(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-lg">
        <DialogHeader>
          <DialogTitle>{t('users.dialogs.addSubTitle')}</DialogTitle>
          <DialogDescription>{t('users.dialogs.addSubDescription')}</DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5">
          <div className="space-y-1">
            <Label>{t('users.sub.plan')}</Label>
            <Select value={planId} onValueChange={setPlanId}>
              <SelectTrigger>
                <SelectValue placeholder={t('users.sub.selectPlan')} />
              </SelectTrigger>
              <SelectContent>
                {sortedPlans.map((p) => (
                  <SelectItem key={p.id} value={String(p.id)}>
                    <span className="inline-flex items-center gap-2">
                      <span>{p.title}</span>
                      {p.is_active === false ? (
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
          <div className="space-y-1">
            <Label>UUID</Label>
            <div className="flex gap-2">
              <Input
                className="font-mono text-xs"
                value={uuid}
                onChange={(e) => setUuid(e.target.value)}
              />
              <Button
                type="button"
                variant="secondary"
                size="icon"
                aria-label={t('users.sub.regenerateUuid')}
                onClick={() => setUuid(generateUuidV4())}
              >
                <RefreshCw className="size-3.5" aria-hidden="true" />
              </Button>
            </div>
          </div>
          <div className="space-y-1">
            <Label>{t('users.sub.tokenLabel')}</Label>
            <div className="flex gap-2">
              <Input
                className="font-mono text-xs"
                value={b64Id}
                onChange={(e) => setB64Id(e.target.value)}
              />
              <Button
                type="button"
                variant="secondary"
                size="icon"
                aria-label={t('users.sub.regenerateToken')}
                onClick={() => setB64Id(generateSubscriptionB64Id())}
              >
                <RefreshCw className="size-3.5" aria-hidden="true" />
              </Button>
            </div>
          </div>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <div className="space-y-1">
              <Label>{t('users.sub.orderId')}</Label>
              <Input
                type="number"
                min={1}
                value={orderId}
                onChange={(e) => setOrderId(e.target.value)}
                placeholder="NULL"
              />
            </div>
            <div className="space-y-1">
              <Label>{t('users.sub.limitTotalMb')}</Label>
              <Input
                type="number"
                min={1}
                value={limitMb}
                onChange={(e) => setLimitMb(e.target.value)}
                placeholder="NULL"
              />
            </div>
            <div className="space-y-1">
              <Label>{t('users.sub.limitDayMb')}</Label>
              <Input
                type="number"
                min={1}
                value={limitDayMb}
                onChange={(e) => setLimitDayMb(e.target.value)}
                placeholder="NULL"
              />
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-5 pt-1 text-xs">
            <div className="flex items-center gap-2">
              <Switch id="add-sub-active" checked={isActive} onCheckedChange={setIsActive} />
              <Label htmlFor="add-sub-active" className="text-xs font-normal">
                {t('users.sub.active')}
              </Label>
            </div>
            <div className="flex items-center gap-2">
              <Switch
                id="add-sub-inf-traffic"
                checked={infiniteTraffic}
                onCheckedChange={setInfiniteTraffic}
              />
              <Label htmlFor="add-sub-inf-traffic" className="text-xs font-normal">
                {t('users.sub.infiniteTraffic')}
              </Label>
            </div>
            <div className="flex items-center gap-2">
              <Switch
                id="add-sub-inf-expire"
                checked={infiniteExpire}
                onCheckedChange={setInfiniteExpire}
              />
              <Label htmlFor="add-sub-inf-expire" className="text-xs font-normal">
                {t('users.sub.infiniteExpire')}
              </Label>
            </div>
          </div>
          {!infiniteExpire ? (
            <div className="space-y-1">
              <Label>{t('users.sub.expireDate')}</Label>
              <Input
                type="datetime-local"
                value={expireDate}
                onChange={(e) => setExpireDate(e.target.value)}
              />
            </div>
          ) : null}
          <div className="space-y-1">
            <Label htmlFor="add-sub-note">{t('users.sub.noteLabel')}</Label>
            <Input
              id="add-sub-note"
              value={note}
              onChange={(e) => setNote(e.target.value)}
              maxLength={255}
              placeholder={t('users.sub.notePlaceholderAdd')}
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
              {t('common.create')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
