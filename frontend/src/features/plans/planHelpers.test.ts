import {
  computeLocationDiff,
  extractJobIds,
  findDuplicateActivePositions,
  kopecksToRublesInput,
  rublesInputToKopecks,
} from '@/features/plans/planHelpers';
import { describe, expect, it } from 'vitest';

describe('planHelpers', () => {
  it('converts kopecks to/from rubles cleanly', () => {
    expect(kopecksToRublesInput(29900)).toBe('299');
    expect(kopecksToRublesInput(19950)).toBe('199.50');
    expect(rublesInputToKopecks('299.99')).toBe(29999);
    expect(rublesInputToKopecks('-5')).toBeNull();
  });

  it('detects duplicate positions among active offers only', () => {
    expect(
      findDuplicateActivePositions([
        { is_active: true, position: 1 },
        { is_active: false, position: 1 },
        { is_active: true, position: 2 },
      ]),
    ).toEqual([]);
    expect(
      findDuplicateActivePositions([
        { is_active: true, position: 1 },
        { is_active: true, position: 1 },
      ]),
    ).toEqual([1]);
  });

  it('computes location diff and reads legacy/new job id keys', () => {
    expect(computeLocationDiff([1, 2], [2, 3])).toEqual({
      add_vnodes: [3],
      remove_vnodes: [1],
    });
    expect(
      extractJobIds({
        success: true,
        attach_job_id: null,
        detach_job_id: 'd-1',
        attache_job_id: 'a-legacy',
        detache_job_id: null,
      }),
    ).toEqual({ attachJobId: 'a-legacy', detachJobId: 'd-1' });
  });
});
