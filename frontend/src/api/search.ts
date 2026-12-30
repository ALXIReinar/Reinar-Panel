import { apiClient, unwrapData } from '@/api/client';
import type { components } from '@/api/schema';
import { useQuery } from '@tanstack/react-query';

type GlobalSearchResult = components['schemas']['GlobalSearchResponse'];

export function useGlobalSearch(query: string, limit = 5) {
  const trimmed = query.trim();
  return useQuery({
    queryKey: ['search', 'global', trimmed, limit] as const,
    enabled: trimmed.length >= 2,
    staleTime: 15_000,
    queryFn: async ({ signal }): Promise<GlobalSearchResult> => {
      const res = await apiClient.GET('/api/v1/private/search', {
        params: { query: { q: trimmed, limit } },
        signal,
      });
      return unwrapData(res);
    },
  });
}
