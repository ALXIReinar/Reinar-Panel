import { apiClient, unwrapData } from '@/api/client';
import type { components } from '@/api/schema';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

export type TemplateListItem = components['schemas']['TemplateListItem'];
export type TemplateDetail = components['schemas']['TemplateDetail'];
export type TemplateInjector = components['schemas']['TemplateInjector'];
export type TemplateWarning = components['schemas']['TemplateWarning'];
type TemplatesListResponse = components['schemas']['TemplatesResponseSchema'];
export type UpdateTmpPayload = Partial<components['schemas']['UpdateTmpSchema']>;
type EditUserInjectorsPayload = components['schemas']['EditUserInjectorsSchema'];

interface TemplatesListParams {
  sortBy?: 'asc' | 'desc';
  limit?: number;
  lastId?: number | null;
  search?: string;
  coreId?: number | null;
  status?: number | null;
  isAccepted?: boolean | null;
}

const templateKeys = {
  all: ['templates'] as const,
  list: (params: TemplatesListParams) => ['templates', 'list', params] as const,
  detail: (tmpId: number) => ['templates', 'detail', tmpId] as const,
};

export async function fetchTemplateDetail(tmpId: number): Promise<TemplateDetail> {
  const res = await apiClient.GET('/api/v1/private/templates/{tmp_id}', {
    params: { path: { tmp_id: tmpId } },
  });
  return unwrapData(res).template;
}

export function useTemplatesList(params: TemplatesListParams = {}) {
  const trimmedSearch = params.search?.trim() ?? '';
  const normalized: TemplatesListParams = {
    sortBy: params.sortBy ?? 'desc',
    limit: params.limit ?? 24,
    lastId: params.lastId ?? null,
    search: trimmedSearch,
    coreId: params.coreId ?? null,
    status: params.status ?? null,
    isAccepted: params.isAccepted ?? null,
  };
  return useQuery({
    queryKey: templateKeys.list(normalized),
    staleTime: 30_000,
    queryFn: async ({ signal }): Promise<TemplatesListResponse> => {
      const res = await apiClient.GET('/api/v1/private/templates/all', {
        params: {
          query: {
            sort_by: normalized.sortBy,
            limit: normalized.limit,
            ...(normalized.lastId !== null && normalized.lastId !== undefined
              ? { last_id: normalized.lastId }
              : {}),
            ...(trimmedSearch ? { search: trimmedSearch } : {}),
            ...(normalized.coreId !== null && normalized.coreId !== undefined
              ? { core_id: normalized.coreId }
              : {}),
            ...(normalized.status !== null && normalized.status !== undefined
              ? { status: normalized.status }
              : {}),
            ...(normalized.isAccepted !== null && normalized.isAccepted !== undefined
              ? { is_accepted: normalized.isAccepted }
              : {}),
          },
        },
        signal,
      });
      return unwrapData(res);
    },
  });
}

export function useTemplateDetail(tmpId: number | null) {
  return useQuery({
    queryKey: templateKeys.detail(tmpId ?? 0),
    enabled: tmpId !== null && tmpId > 0,
    queryFn: () => fetchTemplateDetail(tmpId as number),
  });
}

export function useCreateTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { title: string; core_id: number }) => {
      const res = await apiClient.POST('/api/v1/private/templates/create', {
        body: { title: vars.title, core_id: vars.core_id },
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: templateKeys.all });
    },
  });
}

export function useUpdateTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { tmpId: number; payload: UpdateTmpPayload }) => {
      // Неизменённые sentinel-поля опускаются, чтобы FastAPI применил default=0
      const res = await apiClient.PUT('/api/v1/private/templates/{tmp_id}', {
        params: { path: { tmp_id: vars.tmpId } },
        body: vars.payload as components['schemas']['UpdateTmpSchema'],
      });
      return unwrapData(res);
    },
    onSuccess: async (_data, vars) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: templateKeys.detail(vars.tmpId) }),
        queryClient.invalidateQueries({ queryKey: templateKeys.all }),
      ]);
    },
  });
}

export function useUpdateTemplateInjectors() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { tmpId: number; body: EditUserInjectorsPayload }) => {
      const res = await apiClient.PUT('/api/v1/private/templates/{tmp_id}/user_injectors', {
        params: { path: { tmp_id: vars.tmpId } },
        body: vars.body,
      });
      return unwrapData(res);
    },
    onSuccess: async (_data, vars) => {
      await queryClient.invalidateQueries({ queryKey: templateKeys.detail(vars.tmpId) });
    },
  });
}

export function useDeleteTemplate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (tmpId: number) => {
      const res = await apiClient.DELETE('/api/v1/private/templates/{tmp_id}', {
        params: { path: { tmp_id: tmpId } },
      });
      return unwrapData(res);
    },
    onSuccess: async (_data, tmpId) => {
      await queryClient.cancelQueries({ queryKey: templateKeys.detail(tmpId) });
      await queryClient.invalidateQueries({ queryKey: templateKeys.all });
    },
  });
}
