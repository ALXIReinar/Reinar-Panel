import type { PlanLocationsUpdated } from '@/api/plans';

export function kopecksToRublesInput(kopecks: number): string {
  const rubles = kopecks / 100;
  return Number.isInteger(rubles) ? String(rubles) : rubles.toFixed(2);
}

export function rublesInputToKopecks(raw: string): number | null {
  const normalized = raw.trim().replace(',', '.');
  if (!normalized) return null;
  const num = Number(normalized);
  if (!Number.isFinite(num) || num < 0) return null;
  return Math.round(num * 100);
}

export function findDuplicateActivePositions(
  offers: Array<{ is_active: boolean; position: number | null }>,
): number[] {
  const seen = new Set<number>();
  const duplicates = new Set<number>();
  for (const offer of offers) {
    if (!offer.is_active || offer.position === null) continue;
    if (seen.has(offer.position)) {
      duplicates.add(offer.position);
    } else {
      seen.add(offer.position);
    }
  }
  return Array.from(duplicates).sort((a, b) => a - b);
}

export function computeLocationDiff(
  initialIds: number[],
  selectedIds: number[],
): { add_vnodes: number[]; remove_vnodes: number[] } {
  const initialSet = new Set(initialIds);
  const selectedSet = new Set(selectedIds);
  const add_vnodes = selectedIds.filter((id) => !initialSet.has(id)).sort((a, b) => a - b);
  const remove_vnodes = initialIds.filter((id) => !selectedSet.has(id)).sort((a, b) => a - b);
  return { add_vnodes, remove_vnodes };
}

export function extractJobIds(res: PlanLocationsUpdated): {
  attachJobId: string | null;
  detachJobId: string | null;
} {
  return {
    attachJobId: res.attach_job_id ?? res.attache_job_id ?? null,
    detachJobId: res.detach_job_id ?? res.detache_job_id ?? null,
  };
}
