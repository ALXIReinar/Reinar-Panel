import { apiClient, unwrapApiResponse, unwrapData } from '@/api/client';
import {
  type NodeReinitResult,
  type NodeVitals,
  type NodeVnodeItem,
  type PhysicalNodeDetail,
  type PhysicalNodeListItem,
  type VnodeDetail,
  type VnodeVerifyResult,
  basicMessageResponseSchema,
  nodeCreateResponseSchema,
  nodeDetailResponseSchema,
  nodeReinitResponseSchema,
  nodeVitalsResponseSchema,
  nodeVnodesResponseSchema,
  nodesListResponseSchema,
  vnodeDetailResponseSchema,
  vnodeVerifyResponseSchema,
} from '@/api/dto/nodes';
import type { components } from '@/api/schema';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

interface InstancesListParams {
  limit?: number;
  offset?: number;
  search?: string;
  nodeId?: number | null;
  tmpId?: number | null;
  coreId?: number | null;
  regStatus?: number | null;
  userVisible?: boolean | null;
  isActive?: boolean | null;
  enabled?: boolean;
}

const nodeKeys = {
  all: ['nodes'] as const,
  list: (params: { limit: number; offset: number; isActive: boolean | null }) =>
    [...nodeKeys.all, 'list', params] as const,
  detail: (nodeId: number) => [...nodeKeys.all, 'detail', nodeId] as const,
  vitals: (nodeId: number) => [...nodeKeys.all, 'vitals', nodeId] as const,
  vnodes: (nodeId: number, limit: number, offset: number) =>
    [...nodeKeys.all, 'vnodes', nodeId, limit, offset] as const,
  globalVnodes: ['vnodes', 'global'] as const,
  instances: (params: Omit<InstancesListParams, 'enabled'>) =>
    ['vnodes', 'global', 'list', params] as const,
  vnodeDetail: (npId: number) => ['vnodes', 'detail', npId] as const,
};

type NodeCreatePayload = components['schemas']['NodeCreateSchema'];
export type NodeUpdatePayload = components['schemas']['NodeUpdateSchema'];
export type VnodeUpdatePayload = Partial<components['schemas']['UpdateNodeProtoSchema']>;
export type GlobalVNodeItem = components['schemas']['GlobalVNodeItem'];
type GlobalVNodeResponse = components['schemas']['GlobalVNodeResponse'];

export function useNodesList(params: { limit: number; offset: number; isActive: boolean | null }) {
  const safeLimit = Math.min(Math.max(params.limit, 1), 50);
  const safeOffset = Math.max(params.offset, 0);

  return useQuery({
    queryKey: nodeKeys.list({ limit: safeLimit, offset: safeOffset, isActive: params.isActive }),
    queryFn: async ({ signal }): Promise<PhysicalNodeListItem[]> => {
      const result = await apiClient.GET('/api/v1/private/nodes/all', {
        params: {
          query: {
            limit: safeLimit,
            offset: safeOffset,
            ...(params.isActive !== null ? { is_active: params.isActive } : {}),
          },
        },
        signal,
      });
      return unwrapApiResponse(result, nodesListResponseSchema).nodes;
    },
  });
}

export function useNodeDetail(nodeId: number | null) {
  return useQuery({
    queryKey: nodeKeys.detail(nodeId ?? 0),
    enabled: nodeId !== null && nodeId > 0,
    queryFn: async (): Promise<PhysicalNodeDetail> => {
      const result = await apiClient.GET('/api/v1/private/nodes/{node_id}', {
        params: { path: { node_id: nodeId as number } },
      });
      return unwrapApiResponse(result, nodeDetailResponseSchema).node;
    },
  });
}

export function useNodeVnodes(nodeId: number | null, limit = 30, offset = 0) {
  const safeLimit = Math.min(Math.max(limit, 1), 30);

  return useQuery({
    queryKey: nodeKeys.vnodes(nodeId ?? 0, safeLimit, offset),
    enabled: nodeId !== null && nodeId > 0,
    queryFn: async (): Promise<NodeVnodeItem[]> => {
      const result = await apiClient.GET('/api/v1/private/nodes/{node_id}/vnodes', {
        params: {
          path: { node_id: nodeId as number },
          query: { limit: safeLimit, offset },
        },
      });
      return unwrapApiResponse(result, nodeVnodesResponseSchema).protocols;
    },
  });
}

export function useNodeVitals(nodeId: number | null, enabled = true) {
  return useQuery<NodeVitals>({
    queryKey: nodeKeys.vitals(nodeId ?? 0),
    enabled: enabled && nodeId !== null && nodeId > 0,
    refetchInterval: (query) => (query.state.status === 'error' ? false : 15_000),
    retry: false,
    queryFn: async ({ signal }): Promise<NodeVitals> => {
      const result = await apiClient.GET('/api/v1/private/nodes/{node_id}/vitals', {
        params: { path: { node_id: nodeId as number } },
        signal,
      });
      return unwrapApiResponse(result, nodeVitalsResponseSchema);
    },
  });
}

// Серверный список инстансов с фильтрами, пагинацией и summary (Wave 4)
export function useInstancesList(params: InstancesListParams = {}) {
  const { enabled = true, ...raw } = params;
  const trimmedSearch = raw.search?.trim() ?? '';
  const normalized = {
    limit: Math.min(Math.max(raw.limit ?? 50, 1), 100),
    offset: Math.max(raw.offset ?? 0, 0),
    search: trimmedSearch,
    nodeId: raw.nodeId ?? null,
    tmpId: raw.tmpId ?? null,
    coreId: raw.coreId ?? null,
    regStatus: raw.regStatus ?? null,
    userVisible: raw.userVisible ?? null,
    isActive: raw.isActive ?? null,
  };
  return useQuery({
    queryKey: nodeKeys.instances(normalized),
    enabled,
    staleTime: 20_000,
    queryFn: async ({ signal }): Promise<GlobalVNodeResponse> => {
      const result = await apiClient.GET('/api/v1/private/nodes/protocols/all', {
        params: {
          query: {
            limit: normalized.limit,
            offset: normalized.offset,
            ...(trimmedSearch ? { search: trimmedSearch } : {}),
            ...(normalized.nodeId !== null ? { node_id: normalized.nodeId } : {}),
            ...(normalized.tmpId !== null ? { tmp_id: normalized.tmpId } : {}),
            ...(normalized.coreId !== null ? { core_id: normalized.coreId } : {}),
            ...(normalized.regStatus !== null ? { reg_status: normalized.regStatus } : {}),
            ...(normalized.userVisible !== null ? { user_visible: normalized.userVisible } : {}),
            ...(normalized.isActive !== null ? { is_active: normalized.isActive } : {}),
          },
        },
        signal,
      });
      return unwrapData(result);
    },
  });
}

// Список инстансов для селекторов (Command Center, Plan Locations, History)
export function useGlobalVnodes() {
  return useQuery({
    queryKey: nodeKeys.globalVnodes,
    staleTime: 30_000,
    queryFn: async (): Promise<GlobalVNodeItem[]> => {
      const result = await apiClient.GET('/api/v1/private/nodes/protocols/all', {
        params: { query: { limit: 100, offset: 0 } },
      });
      return unwrapData(result).protocols;
    },
  });
}

export function useVerifyVnode(npId: number, nodeId?: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (): Promise<VnodeVerifyResult> => {
      const result = await apiClient.POST('/api/v1/private/nodes/protocols/{np_id}/verify', {
        params: { path: { np_id: npId } },
      });
      return unwrapApiResponse(result, vnodeVerifyResponseSchema);
    },
    onSuccess: async () => {
      const invalidations: Promise<unknown>[] = [
        queryClient.invalidateQueries({ queryKey: nodeKeys.vnodeDetail(npId) }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.globalVnodes }),
      ];
      if (nodeId) {
        invalidations.push(queryClient.invalidateQueries({ queryKey: nodeKeys.all }));
      }
      await Promise.all(invalidations);
    },
  });
}

export function useCreateNode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: NodeCreatePayload) => {
      const result = await apiClient.POST('/api/v1/private/nodes/create', { body });
      return unwrapApiResponse(result, nodeCreateResponseSchema);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: nodeKeys.all });
    },
  });
}

export function useUpdateNode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { nodeId: number; body: NodeUpdatePayload }) => {
      const result = await apiClient.PUT('/api/v1/private/nodes/update/{node_id}', {
        params: { path: { node_id: vars.nodeId } },
        body: vars.body,
      });
      return unwrapApiResponse(result, basicMessageResponseSchema);
    },
    onSuccess: async (_data, vars) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: nodeKeys.all }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.detail(vars.nodeId) }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.globalVnodes }),
      ]);
    },
  });
}

export function useDeleteNode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (nodeId: number) => {
      const result = await apiClient.DELETE('/api/v1/private/nodes/{node_id}', {
        params: { path: { node_id: nodeId } },
      });
      return unwrapApiResponse(result, basicMessageResponseSchema);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: nodeKeys.all }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.globalVnodes }),
      ]);
    },
  });
}

export function useReinitNode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: {
      nodeId: number;
      nodeProtoIds: number[];
    }): Promise<NodeReinitResult> => {
      const result = await apiClient.POST('/api/v1/private/nodes/{node_id}/reinit', {
        params: { path: { node_id: vars.nodeId } },
        body: { node_proto_ids: vars.nodeProtoIds },
      });
      return unwrapApiResponse(result, nodeReinitResponseSchema);
    },
    onSuccess: async (_data, vars) => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: nodeKeys.all }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.detail(vars.nodeId) }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.globalVnodes }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail'] }),
      ]);
    },
  });
}

export function useVnodeDetail(npId: number | null) {
  return useQuery({
    queryKey: nodeKeys.vnodeDetail(npId ?? 0),
    enabled: npId !== null && npId > 0,
    queryFn: async (): Promise<VnodeDetail> => {
      const result = await apiClient.GET('/api/v1/private/nodes/protocols/{np_id}', {
        params: { path: { np_id: npId as number } },
      });
      return unwrapApiResponse(result, vnodeDetailResponseSchema).node_protocol;
    },
  });
}

export function useUpdateVnode(npId: number, nodeId?: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: VnodeUpdatePayload) => {
      // Поля-сентинелы (sub_node_address, reload_core_command, metrics_command) имеют default=0 на сервере;
      // опускаем их из JSON при отсутствии изменений (openapi-typescript помечает defaulted поля обязательными).
      const result = await apiClient.PUT('/api/v1/private/nodes/protocols/{np_id}', {
        params: { path: { np_id: npId } },
        body: body as components['schemas']['UpdateNodeProtoSchema'],
      });
      return unwrapApiResponse(result, basicMessageResponseSchema);
    },
    onSuccess: async () => {
      const invalidations: Promise<unknown>[] = [
        queryClient.invalidateQueries({ queryKey: nodeKeys.vnodeDetail(npId) }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.all }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.globalVnodes }),
      ];
      if (nodeId) {
        invalidations.push(queryClient.invalidateQueries({ queryKey: nodeKeys.detail(nodeId) }));
      }
      await Promise.all(invalidations);
    },
  });
}

export function useDeleteVnode() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (npId: number) => {
      const result = await apiClient.DELETE('/api/v1/private/nodes/protocols/{np_id}', {
        params: { path: { np_id: npId } },
      });
      return unwrapApiResponse(result, basicMessageResponseSchema);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: nodeKeys.all }),
        queryClient.invalidateQueries({ queryKey: nodeKeys.globalVnodes }),
      ]);
    },
  });
}
