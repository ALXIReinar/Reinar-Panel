import { apiClient, unwrapData } from '@/api/client';
import type { components } from '@/api/schema';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

export type PlanListItem = components['schemas']['PlanListItem'];
export type PlanDetail = components['schemas']['PlanDetail'];
export type PlanOffer = components['schemas']['PlanOffer'];
export type PlanLocationsUpdated = components['schemas']['PlanLocationsUpdated'];
type SubPlanUpdatePayload = components['schemas']['SubPlanUpdateSchema'];
export type SubPlanOfferUpdate = components['schemas']['SubPlanOfferSchema'];
type OfferCreatePayload = components['schemas']['OfferCreate'];

export type PlanOrderBy = 'position' | 'is_active' | 'id';
export type PlanOrderDir = 'asc' | 'desc';

interface PlansListParams {
  limit?: number;
  offset?: number;
  orderBy?: PlanOrderBy;
  orderDir?: PlanOrderDir;
  staleTime?: number;
}

const planKeys = {
  all: ['plans'] as const,
  list: (limit: number, offset: number, orderBy: PlanOrderBy, orderDir: PlanOrderDir) =>
    ['plans', 'list', { limit, offset, orderBy, orderDir }] as const,
  detail: (planId: number) => ['plans', 'detail', planId] as const,
};

export function usePlansList(params: PlansListParams = {}) {
  const limit = params.limit ?? 50;
  const offset = params.offset ?? 0;
  const orderBy: PlanOrderBy = params.orderBy ?? 'position';
  const orderDir: PlanOrderDir = params.orderDir ?? 'asc';
  return useQuery({
    queryKey: planKeys.list(limit, offset, orderBy, orderDir),
    staleTime: params.staleTime,
    queryFn: async () => {
      const res = await apiClient.GET('/api/v1/private/subscriptions/plans/all', {
        params: { query: { limit, offset, order_by: orderBy, order_dir: orderDir } },
      });
      return unwrapData(res).plans;
    },
  });
}

export function usePlanDetail(planId: number | null) {
  return useQuery({
    queryKey: planKeys.detail(planId ?? 0),
    enabled: planId !== null && planId > 0,
    queryFn: async (): Promise<PlanDetail> => {
      const res = await apiClient.GET('/api/v1/private/subscriptions/plans/{plan_id}', {
        params: { path: { plan_id: planId as number } },
      });
      return unwrapData(res).plan;
    },
  });
}

export function useCreatePlan() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (title: string) => {
      const res = await apiClient.POST('/api/v1/private/subscriptions/plans/create', {
        body: { title },
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: ['plans', 'list'] });
    },
  });
}

export function useUpdatePlan(planId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: SubPlanUpdatePayload) => {
      const res = await apiClient.PUT('/api/v1/private/subscriptions/plans/{plan_id}', {
        params: { path: { plan_id: planId } },
        body,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: planKeys.detail(planId) }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
      ]);
    },
  });
}

export function useDeletePlan() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (planId: number) => {
      const res = await apiClient.DELETE('/api/v1/private/subscriptions/plans/{plan_id}', {
        params: { path: { plan_id: planId } },
      });
      return unwrapData(res);
    },
    onSuccess: async (_data, planId) => {
      await Promise.all([
        queryClient.cancelQueries({ queryKey: planKeys.detail(planId) }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
      ]);
    },
  });
}

export function useCreatePlanOffer(planId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: OfferCreatePayload) => {
      const res = await apiClient.POST('/api/v1/private/subscriptions/plans/{plan_id}/offers', {
        params: { path: { plan_id: planId } },
        body,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: planKeys.detail(planId) }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
      ]);
    },
  });
}

export function useDeletePlanOffer(planId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (offerId: number) => {
      const res = await apiClient.DELETE(
        '/api/v1/private/subscriptions/plans/{plan_id}/offers/{offer_id}',
        {
          params: { path: { plan_id: planId, offer_id: offerId } },
        },
      );
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: planKeys.detail(planId) }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
      ]);
    },
  });
}

export function useUpdatePlanLocations(planId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: { add_vnodes: number[]; remove_vnodes: number[] }) => {
      const res = await apiClient.PUT('/api/v1/private/subscriptions/plans/{plan_id}/locations', {
        params: { path: { plan_id: planId } },
        body: vars,
      });
      return unwrapData(res);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: planKeys.detail(planId) }),
        queryClient.invalidateQueries({ queryKey: ['plans', 'list'] }),
        queryClient.invalidateQueries({ queryKey: ['dashboard'] }),
      ]);
    },
  });
}
