import {
  type PlanDetail,
  type SubPlanOfferUpdate,
  useDeletePlan,
  usePlanDetail,
  useUpdatePlan,
  useUpdatePlanLocations,
} from '@/api/plans';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { ErrorState } from '@/components/common/ErrorState';
import { UnsavedChangesGuard } from '@/components/common/UnsavedChangesGuard';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { PlanLocationsSection } from '@/features/plans/PlanLocationsSection';
import { type PlanMetaDraft, PlanMetaForm, planToMetaDraft } from '@/features/plans/PlanMetaForm';
import {
  type OfferDraft,
  PlanOffersSection,
  offersToDrafts,
} from '@/features/plans/PlanOffersSection';
import {
  computeLocationDiff,
  extractJobIds,
  findDuplicateActivePositions,
  rublesInputToKopecks,
} from '@/features/plans/planHelpers';
import { AlertCircle, ArrowLeft, RotateCcw, Save, Trash2 } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams } from 'react-router';
import { toast } from 'sonner';

function PlanEditorWorkspace({
  plan,
  deleted,
  onRequestDelete,
}: {
  plan: PlanDetail;
  deleted: boolean;
  onRequestDelete: () => void;
}) {
  const { t } = useTranslation();
  const updatePlan = useUpdatePlan(plan.sub_plan_id);
  const updateLocations = useUpdatePlanLocations(plan.sub_plan_id);

  // Храним базовые значения в state, синхронизируя их только когда форма чиста или после полного сохранения,
  // чтобы invalidateQueries в useUpdatePlan.onSuccess не размонтировал компонент (Blocker-1).
  const [baselineMeta, setBaselineMeta] = useState<PlanMetaDraft>(() => planToMetaDraft(plan));
  const [baselineOffers, setBaselineOffers] = useState<OfferDraft[]>(() =>
    offersToDrafts(plan.offers),
  );
  const [baselineLocIds, setBaselineLocIds] = useState<number[]>(() =>
    plan.vnodes.map((v) => v.node_proto_id),
  );

  const [metaDraft, setMetaDraft] = useState<PlanMetaDraft>(baselineMeta);
  const [offerDrafts, setOfferDrafts] = useState<OfferDraft[]>(baselineOffers);
  const [selectedLocs, setSelectedLocs] = useState<Set<number>>(() => new Set(baselineLocIds));
  const [saveError, setSaveError] = useState<string | null>(null);
  const [lastLocationJobs, setLastLocationJobs] = useState<{
    attachJobId: string | null;
    detachJobId: string | null;
  } | null>(null);

  const metaDirty = JSON.stringify(metaDraft) !== JSON.stringify(baselineMeta);
  const offersDirty = JSON.stringify(offerDrafts) !== JSON.stringify(baselineOffers);
  const locDiff = computeLocationDiff(baselineLocIds, Array.from(selectedLocs));
  const locsDirty = locDiff.add_vnodes.length > 0 || locDiff.remove_vnodes.length > 0;
  const anyDirty = metaDirty || offersDirty || locsDirty;
  const saving = updatePlan.isPending || updateLocations.isPending;

  // Синхронизируем список офферов после Add Offer / Delete Offer (если список offer_id изменился)
  const prevOfferIdsRef = useRef<string>(plan.offers.map((o) => o.offer_id).join(','));
  useEffect(() => {
    const nextIdsKey = plan.offers.map((o) => o.offer_id).join(',');
    if (nextIdsKey !== prevOfferIdsRef.current) {
      prevOfferIdsRef.current = nextIdsKey;
      const nextOffers = offersToDrafts(plan.offers);
      setBaselineOffers(nextOffers);
      setOfferDrafts((prev) => {
        const editedMap = new Map(prev.map((row) => [row.offer_id, row]));
        return nextOffers.map((fresh) => editedMap.get(fresh.offer_id) ?? fresh);
      });
    }
  }, [plan.offers]);

  function handleResetAll() {
    setMetaDraft(baselineMeta);
    setOfferDrafts(baselineOffers);
    setSelectedLocs(new Set(baselineLocIds));
    setSaveError(null);
  }

  function handleToggleLocation(id: number, checked: boolean) {
    setSelectedLocs((prev) => {
      const next = new Set(prev);
      if (checked) next.add(id);
      else next.delete(id);
      return next;
    });
  }

  function handleUpdateOfferRow(offerId: number, patch: Partial<OfferDraft>) {
    setOfferDrafts((prev) =>
      prev.map((row) => (row.offer_id === offerId ? { ...row, ...patch } : row)),
    );
  }

  async function handleSaveAll() {
    setSaveError(null);

    // 1. Валидация meta и offers перед отправкой
    const planPayload: {
      title?: string;
      description?: string | null;
      position?: number | null;
      is_active?: boolean;
      hide_config_settings?: boolean;
      offers?: SubPlanOfferUpdate[];
    } = {};

    if (metaDirty) {
      const trimmed = metaDraft.title.trim();
      if (!trimmed) {
        setSaveError(t('plans.errors.titleRequired'));
        return;
      }
      const posTrimmed = metaDraft.position.trim();
      const posNum = posTrimmed ? Number(posTrimmed) : null;
      if (posTrimmed && (!Number.isInteger(posNum) || (posNum ?? 0) < 0)) {
        setSaveError(t('plans.errors.invalidPosition'));
        return;
      }
      planPayload.title = trimmed;
      planPayload.description = metaDraft.description.trim() ? metaDraft.description : null;
      planPayload.position = posNum;
      planPayload.is_active = metaDraft.isActive;
      planPayload.hide_config_settings = metaDraft.hideConfigSettings;
    }

    if (offersDirty) {
      const parsedForDup = offerDrafts.map((d) => ({
        is_active: d.isActive,
        position: d.position.trim() ? Number(d.position.trim()) : null,
      }));
      const dupPos = findDuplicateActivePositions(parsedForDup);
      if (dupPos.length > 0) {
        setSaveError(t('plans.errors.duplicateActivePositions', { positions: dupPos.join(', ') }));
        return;
      }

      const updates: SubPlanOfferUpdate[] = [];
      for (const d of offerDrafts) {
        const base = baselineOffers.find((b) => b.offer_id === d.offer_id);
        if (!base || JSON.stringify(d) === JSON.stringify(base)) continue;

        const cost = rublesInputToKopecks(d.priceRub);
        if (cost === null) {
          setSaveError(
            t('plans.errors.offerErrorPrefix', {
              id: d.offer_id,
              message: t('plans.errors.invalidPrice'),
            }),
          );
          return;
        }
        const ttl = Number(d.ttlDays);
        if (!Number.isInteger(ttl) || ttl < 0) {
          setSaveError(
            t('plans.errors.offerErrorPrefix', {
              id: d.offer_id,
              message: t('plans.errors.invalidTtl'),
            }),
          );
          return;
        }
        const posTrimmed = d.position.trim();
        const parsedPos = posTrimmed ? Number(posTrimmed) : null;
        if (posTrimmed && (!Number.isInteger(parsedPos) || (parsedPos ?? 0) < 0)) {
          setSaveError(
            t('plans.errors.offerErrorPrefix', {
              id: d.offer_id,
              message: t('plans.errors.invalidPosition'),
            }),
          );
          return;
        }
        const limitTrimmed = d.limitMb.trim();
        const parsedLimit = limitTrimmed ? Number(limitTrimmed) : null;
        if (limitTrimmed && (!Number.isInteger(parsedLimit) || (parsedLimit ?? 0) < 0)) {
          setSaveError(
            t('plans.errors.offerErrorPrefix', {
              id: d.offer_id,
              message: t('plans.errors.invalidLimitMb'),
            }),
          );
          return;
        }
        const dayLimitTrimmed = d.limitDayMb.trim();
        const parsedDayLimit = dayLimitTrimmed ? Number(dayLimitTrimmed) : null;
        if (dayLimitTrimmed && (!Number.isInteger(parsedDayLimit) || (parsedDayLimit ?? 0) < 0)) {
          setSaveError(
            t('plans.errors.offerErrorPrefix', {
              id: d.offer_id,
              message: t('plans.errors.invalidLimitMb'),
            }),
          );
          return;
        }
        if (!d.infiniteTraffic && parsedLimit === null && parsedDayLimit === null) {
          setSaveError(
            t('plans.errors.offerErrorPrefix', {
              id: d.offer_id,
              message: t('plans.errors.trafficQuotaRequired'),
            }),
          );
          return;
        }
        const patch: SubPlanOfferUpdate = {
          offer_id: d.offer_id,
          cost,
          ttl_days: ttl,
          infinite_traffic: d.infiniteTraffic,
          infinite_expire: d.infiniteExpire,
          is_active: d.isActive,
          position: parsedPos,
        };
        if (d.limitMb !== base.limitMb) {
          patch.traffic_limit_mb = parsedLimit;
        }
        if (d.limitDayMb !== base.limitDayMb) {
          patch.traffic_limit_day_mb = parsedDayLimit;
        }
        updates.push(patch);
      }
      if (updates.length > 0) {
        planPayload.offers = updates;
      }
    }

    // 2. Вызываем изменившиеся эндпоинты последовательно, сохраняя dirty-стейт при частичном сбое (Blocker-1)
    let planSaved = false;
    if (Object.keys(planPayload).length > 0) {
      try {
        await updatePlan.mutateAsync(planPayload);
        planSaved = true;
        setBaselineMeta(metaDraft);
        setBaselineOffers(offerDrafts);
      } catch (err) {
        setSaveError(err instanceof Error ? err.message : t('errors.generic'));
        return;
      }
    }

    if (locsDirty) {
      try {
        const res = await updateLocations.mutateAsync(locDiff);
        setLastLocationJobs(extractJobIds(res));
        setBaselineLocIds(Array.from(selectedLocs));
      } catch (err) {
        const errMsg = err instanceof Error ? err.message : t('errors.generic');
        setSaveError(
          planSaved ? t('plans.errors.partialLocationSaveFailed', { message: errMsg }) : errMsg,
        );
        return;
      }
    }

    toast.success(t('plans.toasts.metaSaved'));
  }

  return (
    <div className="space-y-4">
      <UnsavedChangesGuard when={anyDirty && !deleted} />

      {/* P1 #10: Единая sticky-шапка Plan Detail (без backdrop-blur) */}
      <div className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface px-4 py-3 shadow-sm">
        <div className="min-w-0 space-y-0.5">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-lg font-semibold tracking-tight text-primary">
              {plan.title}
            </h1>
            <span className="font-mono text-xs text-muted tabular-nums">
              {t('plans.detail.planSubtitle', { id: plan.sub_plan_id })}
            </span>
            {anyDirty ? <Badge variant="warn">{t('templates.editor.unsaved')}</Badge> : null}
            {metaDirty ? <Badge variant="neutral">{t('plans.detail.badgeSettings')}</Badge> : null}
            {offersDirty ? <Badge variant="neutral">{t('plans.detail.badgeOffers')}</Badge> : null}
            {locsDirty ? (
              <Badge variant="info" className="tabular-nums">
                {t('plans.detail.badgeLocations', {
                  added: locDiff.add_vnodes.length,
                  removed: locDiff.remove_vnodes.length,
                })}
              </Badge>
            ) : null}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="secondary" size="sm" asChild>
            <Link to="/plans">
              <ArrowLeft className="size-4" aria-hidden="true" />
              {t('common.back')}
            </Link>
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!anyDirty || saving}
            onClick={handleResetAll}
          >
            <RotateCcw className="size-3.5" aria-hidden="true" />
            {t('common.reset')}
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={!anyDirty || saving}
            onClick={() => void handleSaveAll()}
          >
            <Save className="size-3.5" aria-hidden="true" />
            {t('common.saveChanges')}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="border-status-error/40 text-status-error hover:bg-status-error-bg hover:text-status-error"
            onClick={onRequestDelete}
          >
            <Trash2 className="size-3.5" aria-hidden="true" />
            {t('common.delete')}
          </Button>
        </div>
      </div>

      {saveError ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <AlertDescription>{saveError}</AlertDescription>
        </Alert>
      ) : null}

      <PlanMetaForm
        draft={metaDraft}
        onChange={(patch) => setMetaDraft((prev) => ({ ...prev, ...patch }))}
      />

      <PlanOffersSection
        planId={plan.sub_plan_id}
        offers={plan.offers}
        drafts={offerDrafts}
        dirty={offersDirty}
        onUpdateRow={handleUpdateOfferRow}
      />

      <PlanLocationsSection
        selected={selectedLocs}
        diffAdded={locDiff.add_vnodes.length}
        diffRemoved={locDiff.remove_vnodes.length}
        lastJobs={lastLocationJobs}
        onToggle={handleToggleLocation}
      />
    </div>
  );
}

export default function PlanDetailPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { planId: rawId } = useParams();
  const planId = rawId && /^\d+$/.test(rawId) ? Number(rawId) : null;

  const query = usePlanDetail(planId);
  const deleteMutation = useDeletePlan();
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [deleted, setDeleted] = useState(false);

  useEffect(() => {
    if (deleted) {
      navigate('/plans');
    }
  }, [deleted, navigate]);

  if (planId === null) {
    return (
      <ErrorState title={t('plans.errors.invalidId')} message={t('plans.errors.invalidIdHint')} />
    );
  }

  if (query.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-52 w-full" />
        <Skeleton className="h-64 w-full" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <ErrorState
        title={t('plans.errors.loadDetail')}
        message={query.error?.message ?? t('errors.notFound')}
        onRetry={() => void query.refetch()}
      />
    );
  }

  const plan = query.data;

  async function handleConfirmDelete() {
    try {
      await deleteMutation.mutateAsync(plan.sub_plan_id);
      toast.success(t('plans.toasts.deleted', { title: plan.title }));
      setDeleteOpen(false);
      setDeleted(true);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <>
      {/* Blocker-1: ключ только по sub_plan_id, без dataUpdatedAt */}
      <PlanEditorWorkspace
        key={plan.sub_plan_id}
        plan={plan}
        deleted={deleted}
        onRequestDelete={() => setDeleteOpen(true)}
      />
      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t('plans.dialogs.deleteTitle', { title: plan.title })}
        description={t('plans.dialogs.deleteDescription')}
        isPending={deleteMutation.isPending}
        onConfirm={handleConfirmDelete}
      />
    </>
  );
}
