import type { PlanListItem } from '@/api/plans';
import { type UserCreateItem, useBulkAddUsers } from '@/api/users';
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
import { Textarea } from '@/components/ui/textarea';
import { cn } from '@/utils/cn';
import { formatKopecks } from '@/utils/format';
import { AlertCircle, Plus, Trash2 } from 'lucide-react';
import { type FormEvent, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface UsersBulkAddDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  plans?: PlanListItem[];
}

interface RowDraft {
  id: string;
  username: string;
  tgId: string;
}

function makeRow(): RowDraft {
  return { id: Math.random().toString(36).slice(2, 9), username: '', tgId: '' };
}

function parseUserLines(
  raw: string,
  msgs: {
    missingUsername: (line: number) => string;
    invalidTgId: (line: number) => string;
  },
): { ok: true; items: UserCreateItem[] } | { ok: false; error: string } {
  const lines = raw
    .split(/\r?\n/)
    .map((line) => line.trim())
    .filter(Boolean);
  const items: UserCreateItem[] = [];
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i] ?? '';
    const parts = line.split(/[,\t;]+/).map((p) => p.trim());
    const username = (parts[0] ?? '').replace(/^@+/, '');
    if (!username) {
      return { ok: false, error: msgs.missingUsername(i + 1) };
    }
    const tgIdRaw = parts[1];
    if (tgIdRaw) {
      if (!/^\d+$/.test(tgIdRaw) || Number(tgIdRaw) <= 0) {
        return { ok: false, error: msgs.invalidTgId(i + 1) };
      }
      items.push({ tg_username: username, tg_id: Number(tgIdRaw) });
    } else {
      items.push({ tg_username: username });
    }
  }
  return { ok: true, items };
}

export function UsersBulkAddDialog({ open, onOpenChange, plans = [] }: UsersBulkAddDialogProps) {
  const { t } = useTranslation();
  const mutation = useBulkAddUsers();
  const [mode, setMode] = useState<'table' | 'text'>('table');
  const [rows, setRows] = useState<RowDraft[]>(() => [makeRow(), makeRow(), makeRow()]);
  const [raw, setRaw] = useState('');
  const [assignPlan, setAssignPlan] = useState(false);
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

  const effectivePlanId = planId || (sortedPlans[0] ? String(sortedPlans[0].id) : '');
  const selectedPlan = useMemo(
    () => sortedPlans.find((p) => String(p.id) === effectivePlanId) ?? null,
    [sortedPlans, effectivePlanId],
  );
  const offers = selectedPlan?.offers ?? [];

  function handleClose(next: boolean) {
    if (!next) {
      setRows([makeRow(), makeRow(), makeRow()]);
      setRaw('');
      setAssignPlan(false);
      setPlanId('');
      setOfferId('none');
      setTtlDays('');
      setNote('');
      setErrorMsg(null);
    }
    onOpenChange(next);
  }

  function updateRow(id: string, patch: Partial<RowDraft>) {
    setRows((prev) => prev.map((r) => (r.id === id ? { ...r, ...patch } : r)));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);

    let items: UserCreateItem[] = [];
    if (mode === 'table') {
      const nonEmpty = rows.filter((r) => r.username.trim() || r.tgId.trim());
      if (nonEmpty.length === 0) {
        setErrorMsg(t('users.dialogs.bulkAddEmpty'));
        return;
      }
      for (let i = 0; i < nonEmpty.length; i++) {
        const r = nonEmpty[i];
        if (!r) continue;
        const uname = r.username.trim().replace(/^@+/, '');
        if (!uname) {
          setErrorMsg(t('users.validation.rowMissingUsername', { row: i + 1 }));
          return;
        }
        const tid = r.tgId.trim();
        if (tid) {
          if (!/^\d+$/.test(tid) || Number(tid) <= 0) {
            setErrorMsg(t('users.validation.rowInvalidTgId', { row: i + 1 }));
            return;
          }
          items.push({ tg_username: uname, tg_id: Number(tid) });
        } else {
          items.push({ tg_username: uname });
        }
      }
    } else {
      const parsed = parseUserLines(raw, {
        missingUsername: (line) => t('users.validation.lineMissingUsername', { line }),
        invalidTgId: (line) => t('users.validation.lineInvalidTgId', { line }),
      });
      if (!parsed.ok) {
        setErrorMsg(parsed.error);
        return;
      }
      if (parsed.items.length === 0) {
        setErrorMsg(t('users.dialogs.bulkAddEmpty'));
        return;
      }
      items = parsed.items;
    }

    let parsedTtl: number | null = null;
    if (assignPlan) {
      if (!effectivePlanId) {
        setErrorMsg(t('users.sub.planRequired'));
        return;
      }
      if (ttlDays.trim()) {
        const n = Number(ttlDays.trim());
        if (!Number.isInteger(n) || n < 0) {
          setErrorMsg(t('users.validation.invalidTtlDays'));
          return;
        }
        parsedTtl = n;
      }
    }

    try {
      const res = await mutation.mutateAsync({
        users: items,
        ...(assignPlan && effectivePlanId
          ? {
              sub_plan_id: Number(effectivePlanId),
              offer_id: offerId !== 'none' ? Number(offerId) : null,
              ttl_days: parsedTtl,
              note: note.trim() || null,
            }
          : {}),
      });
      const createdCount = res.users.length;
      const skipped = items.length - createdCount;
      const subsSuffix =
        res.assigned_subs_count > 0
          ? t('users.toasts.subsAssignedSuffix', { count: res.assigned_subs_count })
          : '';
      if (skipped > 0) {
        toast.warning(
          `${t('users.toasts.bulkAddPartial', { created: createdCount, skipped })}${subsSuffix}`,
        );
      } else {
        toast.success(`${t('users.toasts.bulkAdded', { count: createdCount })}${subsSuffix}`);
      }
      handleClose(false);
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  const canSubmit =
    mode === 'table' ? rows.some((r) => r.username.trim().length > 0) : raw.trim().length > 0;

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent className="max-w-lg max-h-[90vh] overflow-y-auto">
        <DialogHeader>
          <DialogTitle>{t('users.dialogs.bulkAddTitle')}</DialogTitle>
          <DialogDescription>{t('users.dialogs.bulkAddDescription')}</DialogDescription>
        </DialogHeader>

        {/* Переключатель Таблица / Текст (H-04) */}
        <div className="flex items-center gap-1 rounded-md border border-border-subtle bg-elevated p-1 text-sm">
          <button
            type="button"
            onClick={() => setMode('table')}
            className={cn(
              'flex-1 rounded px-3 py-1.5 font-medium transition-colors cursor-pointer',
              mode === 'table'
                ? 'bg-surface text-primary shadow-xs'
                : 'text-secondary hover:text-primary',
            )}
          >
            {t('users.dialogs.tableInput')}
          </button>
          <button
            type="button"
            onClick={() => setMode('text')}
            className={cn(
              'flex-1 rounded px-3 py-1.5 font-medium transition-colors cursor-pointer',
              mode === 'text'
                ? 'bg-surface text-primary shadow-xs'
                : 'text-secondary hover:text-primary',
            )}
          >
            {t('users.dialogs.pasteLines')}
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          {mode === 'table' ? (
            <div className="space-y-2">
              <div className="grid grid-cols-[1fr_140px_32px] gap-2 px-1.5 text-xs font-medium text-secondary">
                <span>{t('users.fields.tgUsername')}</span>
                <span>{t('users.fields.tgId')}</span>
                <span />
              </div>
              {/* P0 #4: внутренний отступ p-1.5 предотвращает обрезку focus ring */}
              <div className="max-h-52 space-y-2 overflow-y-auto p-1.5">
                {rows.map((r) => (
                  <div key={r.id} className="grid grid-cols-[1fr_140px_32px] items-center gap-2">
                    <Input
                      value={r.username}
                      onChange={(e) => updateRow(r.id, { username: e.target.value })}
                      placeholder="alice_vpn"
                      className="h-9 text-sm"
                    />
                    <Input
                      value={r.tgId}
                      onChange={(e) => updateRow(r.id, { tgId: e.target.value })}
                      placeholder={t('users.dialogs.optionalPlaceholder')}
                      className="h-9 font-mono text-sm"
                    />
                    <Button
                      type="button"
                      variant="ghost"
                      size="iconSm"
                      aria-label={t('common.delete')}
                      disabled={rows.length <= 1}
                      onClick={() => setRows((prev) => prev.filter((x) => x.id !== r.id))}
                    >
                      <Trash2 className="size-3.5 text-muted hover:text-status-error" />
                    </Button>
                  </div>
                ))}
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                onClick={() => setRows((prev) => [...prev, makeRow()])}
              >
                <Plus className="size-3.5" aria-hidden="true" />
                {t('users.dialogs.addRow')}
              </Button>
            </div>
          ) : (
            <div className="space-y-1.5">
              <Label htmlFor="users-bulk-input">{t('users.dialogs.bulkAddLabel')}</Label>
              <Textarea
                id="users-bulk-input"
                rows={5}
                className="font-mono text-sm"
                value={raw}
                onChange={(e) => setRaw(e.target.value)}
                placeholder={'alice_vpn, 123456789\nbob_vpn'}
              />
            </div>
          )}

          {/* Опциональное назначение плана сразу при создании (F-16) */}
          {sortedPlans.length > 0 ? (
            <div className="space-y-3 rounded-lg border border-border-subtle bg-elevated/40 p-3.5">
              <div className="flex items-center justify-between gap-2">
                <div>
                  <Label htmlFor="bulk-add-assign-plan" className="text-sm font-semibold">
                    {t('users.dialogs.immediatelyAssignPlan')}
                  </Label>
                  <p className="text-xs text-muted">
                    {t('users.dialogs.immediatelyAssignPlanHint')}
                  </p>
                </div>
                <Switch
                  id="bulk-add-assign-plan"
                  checked={assignPlan}
                  onCheckedChange={setAssignPlan}
                />
              </div>

              {assignPlan ? (
                <div className="space-y-3 border-t border-border-subtle/70 pt-3">
                  <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
                    <div className="space-y-1">
                      <Label className="text-xs">{t('users.sub.plan')}</Label>
                      <Select
                        value={effectivePlanId}
                        onValueChange={(val) => {
                          setPlanId(val);
                          setOfferId('none');
                        }}
                      >
                        <SelectTrigger className="h-8 text-sm">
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
                    <div className="space-y-1">
                      <Label htmlFor="bulk-add-ttl" className="text-xs">
                        {t('users.dialogs.ttlDaysOptional')}
                      </Label>
                      <Input
                        id="bulk-add-ttl"
                        type="number"
                        min={0}
                        value={ttlDays}
                        onChange={(e) => setTtlDays(e.target.value)}
                        placeholder={t('users.dialogs.ttlDaysPlaceholder')}
                        className="h-8 text-sm"
                      />
                    </div>
                  </div>

                  {offers.length > 0 ? (
                    <div className="space-y-1">
                      <Label className="text-xs">{t('users.dialogs.offerOptional')}</Label>
                      <Select value={offerId} onValueChange={setOfferId}>
                        <SelectTrigger className="h-8 text-sm">
                          <SelectValue />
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

                  <div className="space-y-1">
                    <Label htmlFor="bulk-add-note" className="text-xs">
                      {t('users.dialogs.subNoteOptional')}
                    </Label>
                    <Input
                      id="bulk-add-note"
                      value={note}
                      onChange={(e) => setNote(e.target.value)}
                      maxLength={255}
                      placeholder={t('users.dialogs.subNotePlaceholder')}
                      className="h-8 text-sm"
                    />
                  </div>
                </div>
              ) : null}
            </div>
          ) : null}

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
              onClick={() => handleClose(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={mutation.isPending || !canSubmit}>
              {t('users.actions.addUsers')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
