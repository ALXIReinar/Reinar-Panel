import { apiClient, unwrapData } from '@/api/client';
import type { components } from '@/api/schema';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

export type CoreItem = components['schemas']['CoreItem'];
type CoreCreatePayload = components['schemas']['CoreCreateSchema'];

const coreKeys = {
  all: ['cores'] as const,
};

export function useCoresList() {
  return useQuery({
    queryKey: coreKeys.all,
    staleTime: 5 * 60_000,
    queryFn: async (): Promise<CoreItem[]> => {
      const res = await apiClient.GET('/api/v1/private/cores');
      return unwrapData(res).cores;
    },
  });
}

export function useCreateCore() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: CoreCreatePayload): Promise<CoreItem> => {
      const res = await apiClient.POST('/api/v1/private/cores', { body });
      return unwrapData(res).core;
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: coreKeys.all });
    },
  });
}
