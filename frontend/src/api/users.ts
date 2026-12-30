import { apiClient, unwrapData } from '@/api/client';
import type { components } from '@/api/schema';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

export type UserDetail = components['schemas']['UserDetail'];
export type UserSubscription = components['schemas']['UserSubscription'];
export type UserCreateItem = components['schemas']['UserCreateItem'];
export type UserUpdatePayload = components['schemas']['UserUpdateSchema'];
export type UserSubAddItem = components['schemas']['UserSubAddItem'];
export type UserSubUpdPartial = { user_sub_id: number } & Partial<
  Omit<components['schemas']['UserSubUpdItem'], 'user_sub_id'>
>;
interface UserSubsUpdatePayload {
  user_subs_to_delete?: number[];
  user_subs_to_add?: UserSubAddItem[];
  user_subs_to_update?: UserSubUpdPartial[];
}
export type BulkUserAction = components['schemas']['UserBulkUpdateSchema']['action'];

export type UserOrderBy = 'id' | 'traffic' | 'expire_date' | 'registered_at';

interface UsersListParams {
  lastId?: number | null;
  offset?: number;
  sortBy?: 'asc' | 'desc';
  orderBy?: UserOrderBy;
  limit?: number;
  search?: string;
  onlineStatus?: number | null;
  subPlanId?: number | null;
  isActive?: boolean | null;
  isLimited?: boolean | null;
  staleTime?: number;
}

interface BulkAddUsersPayload {
  users: UserCreateItem[];
  sub_plan_id?: number | null;
  offer_id?: number | null;
  ttl_days?: number | null;
  note?: string | null;
}

interface BulkAssignPlanPayload {
  user_ids: number[];
  sub_plan_id: number;
  offer_id?: number | null;
  ttl_days?: number | null;
  note?: string | null;
}

const userKeys = {
  all: ['users'] as const,
  list: (params: Omit<UsersListParams, 'staleTime'>) => ['users', 'list', params] as const,
  detail: (userId: number) => ['users', 'detail', userId] as const,
};

export async function fetchUserDetail(userId: number) {
  const res = await apiClient.GET('/api/v1/private/users/{user_id}', {
    params: { path: { user_id: userId } },
  });
  return unwrapData(res);
}

export function useUsersList(params: UsersListParams = {}) {
  const { staleTime, ...filter } = params;
  return useQuery({
    queryKey: userKeys.list(filter),
    staleTime,
    queryFn: async ({ signal }) => {
      const res = await apiClient.GET('/api/v1/private/users/all', {
        params: {
          query: {
            sort_by: filter.sortBy ?? 'desc',
            order_by: filter.orderBy ?? 'id',
            limit: filter.limit ?? 20,
            ...(filter.offset !== undefined ? { offset: filter.offset } : {}),
            ...(filter.lastId !== null && filter.lastId !== undefined
              ? { last_id: filter.lastId }
              : {}),
            ...(filter.search ? { search: filter.search } : {}),
            ...(filter.onlineStatus !== null && filter.onlineStatus !== undefined
              ? { online_status: filter.onlineStatus }
              : {}),
            ...(filter.subPlanId !== null && filter.subPlanId !== undefined
              ? { sub_plan_id: filter.subPlanId }
              : {}),
            ...(filter.isActive !== null && filter.isActive !== undefined
              ? { is_active: filter.isActive }
              : {}),
            ...(filter.isLimited !== null && filter.isLimited !== undefined
              ? { is_limited: filter.isLimited }
              : {}),
          },
        },
        signal,
      });
      return unwrapData(res);
    },
  });
}

export function useUserDetail(userId: number | null) {
  return useQuery({
    queryKey: userKeys.detail(userId ?? 0),
    enabled: userId !== null && userId > 0,
    queryFn: async () => {
      const res = await apiClient.GET('/api/v1/private/users/{user_id}', {
        params: { path: { user_id: userId as number } },
      });
      return unwrapData(res);
    },
  });
}

export function useBulkAddUsers() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: BulkAddUsersPayload) => {
      const res = await apiClient.POST('/api/v1/private/users/bulk/add', {
        body,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['users', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}

export function useBulkAssignPlan() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: BulkAssignPlanPayload) => {
      const res = await apiClient.POST('/api/v1/private/users/bulk/assign-plan', {
        body,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: userKeys.all }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}

export function useBulkUpdateUsers() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { userIds: number[]; action: BulkUserAction }) => {
      const res = await apiClient.PUT('/api/v1/private/users/bulk/update', {
        body: { user_ids: vars.userIds, action: vars.action },
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: userKeys.all }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}

export function useBulkSubAction(userId?: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { userSubIds: number[]; action: BulkUserAction }) => {
      const res = await apiClient.PUT('/api/v1/private/users/subs/bulk/action', {
        body: { user_sub_ids: vars.userSubIds, action: vars.action },
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        userId ? queryClient.invalidateQueries({ queryKey: userKeys.detail(userId) }) : null,
        queryClient.invalidateQueries({ queryKey: ['users', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}

export function useBulkDeleteUsers() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (userIds: number[]) => {
      const res = await apiClient.DELETE('/api/v1/private/users/bulk/delete', {
        body: { user_ids: userIds },
      });
      return unwrapData(res);
    },
    onSuccess: async (_data, userIds) => {
      await Promise.all([
        ...userIds.map((id) => queryClient.cancelQueries({ queryKey: userKeys.detail(id) })),
        queryClient.invalidateQueries({ queryKey: ['users', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}

export function useUpdateUserMeta(userId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: UserUpdatePayload) => {
      const res = await apiClient.PUT('/api/v1/private/users/meta/{user_id}', {
        params: { path: { user_id: userId } },
        body,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: userKeys.detail(userId) }),
        queryClient.invalidateQueries({ queryKey: ['users', 'list'] }),
      ]);
    },
  });
}

export function useUpdateUserSubs(userId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (payload: UserSubsUpdatePayload) => {
      // Неизменённые sentinel-поля (order_id, traffic_limit_day_mb, traffic_limit_mb) опускаются (B-01b)
      const body = {
        user_subs_to_delete: payload.user_subs_to_delete ?? [],
        user_subs_to_add: payload.user_subs_to_add ?? [],
        user_subs_to_update: payload.user_subs_to_update ?? [],
      } as components['schemas']['UserSubsUpdateSchema'];
      const res = await apiClient.PUT('/api/v1/private/users/subs/{user_id}', {
        params: { path: { user_id: userId } },
        body,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: userKeys.detail(userId) }),
        queryClient.invalidateQueries({ queryKey: ['users', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}
