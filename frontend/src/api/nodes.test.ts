import { apiClient } from '@/api/client';
import { useReinitNode } from '@/api/nodes';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook } from '@testing-library/react';
import { type ReactNode, createElement } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';

describe('useReinitNode (Major-4)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // Ловит устаревшие списки нод и инстансов после успешного Re-init
  it('invalidates nodes list, detail, global vnodes, and vnode detail queries on success', async () => {
    vi.spyOn(apiClient, 'POST').mockResolvedValue({
      data: { success: true, registered: [1], removed: [] },
      response: new Response(null, { status: 200 }),
    } as never);

    const qc = new QueryClient({
      defaultOptions: { mutations: { retry: false } },
    });
    const invalidateSpy = vi.spyOn(qc, 'invalidateQueries');

    const wrapper = ({ children }: { children: ReactNode }) =>
      createElement(QueryClientProvider, { client: qc }, children);

    const { result } = renderHook(() => useReinitNode(), { wrapper });

    await act(async () => {
      await result.current.mutateAsync({ nodeId: 7, nodeProtoIds: [1] });
    });

    const keys = invalidateSpy.mock.calls.map((call) => call[0]?.queryKey);
    expect(keys).toContainEqual(['nodes']);
    expect(keys).toContainEqual(['nodes', 'detail', 7]);
    expect(keys).toContainEqual(['vnodes', 'global']);
    expect(keys).toContainEqual(['vnodes', 'detail']);
  });
});
