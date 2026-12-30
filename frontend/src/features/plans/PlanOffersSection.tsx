import { type PlanOffer, useDeletePlanOffer } from '@/api/plans';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { PlanOfferCreateDialog } from '@/features/plans/PlanOfferCreateDialog';
import { kopecksToRublesInput } from '@/features/plans/planHelpers';
import { ArrowUpDown, Plus, Trash2 } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

export interface OfferDraft {
  offer_id: number;
  priceRub: string;
  ttlDays: string;
  limitMb: string;
  limitDayMb: string;
  position: string;
  infiniteTraffic: boolean;
  infiniteExpire: boolean;
  isActive: boolean;
}

export function offersToDrafts(offers: PlanOffer[]): OfferDraft[] {
  return offers.map((o) => ({
    offer_id: o.offer_id,
    priceRub: kopecksToRublesInput(o.cost),
    ttlDays: String(o.ttl_days),
    limitMb: o.traffic_limit_mb === null ? '' : String(o.traffic_limit_mb),
    limitDayMb: o.traffic_limit_day_mb === null ? '' : String(o.traffic_limit_day_mb),
    position: o.position === null ? '' : String(o.position),
    infiniteTraffic: Boolean(o.infinite_traffic),
    infiniteExpire: Boolean(o.infinite_expire),
    isActive: Boolean(o.is_active),
  }));
}

interface PlanOffersSectionProps {
  planId: number;
  offers: PlanOffer[];
  drafts: OfferDraft[];
  dirty: boolean;
  onUpdateRow: (offerId: number, patch: Partial<OfferDraft>) => void;
}

type OfferSort = 'position' | 'price' | 'ttl' | 'limit';

export function PlanOffersSection({
  planId,
  offers,
  drafts,
  dirty,
  onUpdateRow,
}: PlanOffersSectionProps) {
  const { t } = useTranslation();
  const deleteOffer = useDeletePlanOffer(planId);
  const [createOpen, setCreateOpen] = useState(false);
  const [deleteTarget, setDeleteTarget] = useState<PlanOffer | null>(null);
  const [sortCol, setSortCol] = useState<OfferSort>('position');
  const [sortAsc, setSortAsc] = useState(true);

  const maxPos = offers.reduce((acc, o) => Math.max(acc, o.position ?? 0), 0);

  function toggleSort(col: OfferSort) {
    if (sortCol === col) setSortAsc((p) => !p);
    else {
      setSortCol(col);
      setSortAsc(true);
    }
  }

  const sortedDrafts = useMemo(() => {
    const dir = sortAsc ? 1 : -1;
    return [...drafts].sort((a, b) => {
      if (sortCol === 'price') return (Number(a.priceRub) - Number(b.priceRub)) * dir;
      if (sortCol === 'ttl') return (Number(a.ttlDays) - Number(b.ttlDays)) * dir;
      if (sortCol === 'limit') {
        const la = a.infiniteTraffic || !a.limitMb ? Number.MAX_SAFE_INTEGER : Number(a.limitMb);
        const lb = b.infiniteTraffic || !b.limitMb ? Number.MAX_SAFE_INTEGER : Number(b.limitMb);
        return (la - lb) * dir;
      }
      return ((Number(a.position) || 999) - (Number(b.position) || 999)) * dir;
    });
  }, [drafts, sortCol, sortAsc]);

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    try {
      await deleteOffer.mutateAsync(deleteTarget.offer_id);
      toast.success(t('plans.toasts.offerDeleted'));
      setDeleteTarget(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <CardTitle>
              {t('plans.detail.offersTitle')} ({offers.length})
            </CardTitle>
            {dirty ? <Badge variant="warn">{t('plans.offers.modified')}</Badge> : null}
          </div>
          <CardDescription>{t('plans.detail.offersDescription')}</CardDescription>
        </div>
        <Button type="button" variant="secondary" size="sm" onClick={() => setCreateOpen(true)}>
          <Plus className="size-3.5" aria-hidden="true" />
          {t('plans.actions.addOffer')}
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {sortedDrafts.length === 0 ? (
          <p className="rounded-md border border-dashed border-border-strong bg-canvas/50 px-4 py-6 text-center text-sm text-muted">
            {t('plans.offers.empty')}
          </p>
        ) : (
          <div className="overflow-x-auto rounded-md border border-border-subtle">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border-subtle bg-elevated text-xs font-semibold uppercase tracking-wide text-secondary">
                  <th className="px-2.5 py-2.5">ID</th>
                  <th className="px-2.5 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('price')}
                      className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                    >
                      {t('plans.offers.priceRub')}
                      <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-2.5 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('ttl')}
                      className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                    >
                      {t('plans.offers.ttlDays')}
                      <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-2.5 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('limit')}
                      className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                    >
                      {t('plans.offers.limitMb')}
                      <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-2.5 py-2.5">{t('plans.offers.dayMb')}</th>
                  <th className="px-2.5 py-2.5">
                    <button
                      type="button"
                      onClick={() => toggleSort('position')}
                      className="inline-flex items-center gap-1 hover:text-primary cursor-pointer"
                    >
                      {t('plans.offers.pos')}
                      <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-2.5 py-2.5">{t('plans.offers.infTraffic')}</th>
                  <th className="px-2.5 py-2.5">{t('plans.offers.infExpire')}</th>
                  <th className="px-2.5 py-2.5">{t('plans.fields.isActive')}</th>
                  <th className="px-2.5 py-2.5 text-right">{t('common.actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {sortedDrafts.map((row) => {
                  const orig = offers.find((o) => o.offer_id === row.offer_id);
                  return (
                    <tr key={row.offer_id} className="hover:bg-hover/40">
                      <td className="px-2.5 py-2 font-mono text-muted tabular-nums">
                        #{row.offer_id}
                      </td>
                      <td className="px-2.5 py-2">
                        <Input
                          className="h-8 w-24 font-mono text-sm"
                          type="number"
                          step="0.01"
                          min={0}
                          value={row.priceRub}
                          onChange={(e) => onUpdateRow(row.offer_id, { priceRub: e.target.value })}
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Input
                          className="h-8 w-20 font-mono text-sm"
                          type="number"
                          min={0}
                          value={row.ttlDays}
                          onChange={(e) => onUpdateRow(row.offer_id, { ttlDays: e.target.value })}
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Input
                          className="h-8 w-28 font-mono text-sm"
                          type="number"
                          min={0}
                          placeholder={t('plans.offers.unlimited')}
                          value={row.limitMb}
                          onChange={(e) => onUpdateRow(row.offer_id, { limitMb: e.target.value })}
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Input
                          className="h-8 w-28 font-mono text-sm"
                          type="number"
                          min={0}
                          placeholder={t('plans.offers.unlimited')}
                          value={row.limitDayMb}
                          onChange={(e) =>
                            onUpdateRow(row.offer_id, { limitDayMb: e.target.value })
                          }
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Input
                          className="h-8 w-16 font-mono text-sm"
                          type="number"
                          min={0}
                          value={row.position}
                          onChange={(e) => onUpdateRow(row.offer_id, { position: e.target.value })}
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Switch
                          aria-label={t('plans.offers.ariaInfTraffic', { id: row.offer_id })}
                          checked={row.infiniteTraffic}
                          onCheckedChange={(v) => onUpdateRow(row.offer_id, { infiniteTraffic: v })}
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Switch
                          aria-label={t('plans.offers.ariaInfExpire', { id: row.offer_id })}
                          checked={row.infiniteExpire}
                          onCheckedChange={(v) => onUpdateRow(row.offer_id, { infiniteExpire: v })}
                        />
                      </td>
                      <td className="px-2.5 py-2">
                        <Switch
                          aria-label={t('plans.offers.ariaActive', { id: row.offer_id })}
                          checked={row.isActive}
                          onCheckedChange={(v) => onUpdateRow(row.offer_id, { isActive: v })}
                        />
                      </td>
                      <td className="px-2.5 py-2 text-right">
                        <Button
                          type="button"
                          variant="ghost"
                          size="iconSm"
                          aria-label={t('common.delete')}
                          onClick={() => orig && setDeleteTarget(orig)}
                        >
                          <Trash2 className="size-3.5 text-status-error" aria-hidden="true" />
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </CardContent>

      <PlanOfferCreateDialog
        open={createOpen}
        onOpenChange={setCreateOpen}
        planId={planId}
        suggestedPosition={maxPos + 1}
      />
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t('plans.dialogs.deleteOfferTitle', { id: deleteTarget?.offer_id ?? '' })}
        description={t('plans.dialogs.deleteOfferDescription')}
        isPending={deleteOffer.isPending}
        onConfirm={handleConfirmDelete}
      />
    </Card>
  );
}
