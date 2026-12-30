import { apiClient, unwrapData } from '@/api/client';
import type { components } from '@/api/schema';
import { useQuery } from '@tanstack/react-query';

export type DashboardSummary = components['schemas']['DashboardSummary'];
type OrderItem = components['schemas']['OrderItem'];
type OutboxEvent = components['schemas']['OutboxEvent'];

const DASHBOARD_STALE_MS = 30_000;

export function useDashboardSummary() {
  return useQuery({
    queryKey: ['dashboard', 'summary'] as const,
    staleTime: DASHBOARD_STALE_MS,
    queryFn: async (): Promise<DashboardSummary> => {
      const res = await apiClient.GET('/api/v1/private/dashboard/summary');
      return unwrapData(res);
    },
  });
}

export function useRecentOrders(limit = 5) {
  return useQuery({
    queryKey: ['dashboard', 'orders', limit] as const,
    staleTime: DASHBOARD_STALE_MS,
    queryFn: async (): Promise<OrderItem[]> => {
      const res = await apiClient.GET('/api/v1/private/orders/all', {
        params: { query: { limit } },
      });
      return unwrapData(res).orders;
    },
  });
}

export function useRecentOutbox(limit = 5) {
  return useQuery({
    queryKey: ['dashboard', 'outbox', limit] as const,
    staleTime: DASHBOARD_STALE_MS,
    queryFn: async ({ signal }): Promise<OutboxEvent[]> => {
      const res = await apiClient.GET('/api/v1/private/outbox/all', {
        params: { query: { limit } },
        signal,
      });
      return unwrapData(res).events;
    },
  });
}

export type OutboxSortDir = 'asc' | 'desc';

interface OutboxEventsParams {
  lastId: number | null;
  limit?: number;
  userSubId?: number | null;
  nodeProtoId?: number | null;
  operation?: 1 | 2 | null;
  isRetried?: boolean | null;
  sortDir?: OutboxSortDir;
}

export function useOutboxEvents(params: OutboxEventsParams) {
  const limit = params.limit ?? 50;
  const sortDir: OutboxSortDir = params.sortDir ?? 'asc';
  const userSubId = params.userSubId ?? null;
  const nodeProtoId = params.nodeProtoId ?? null;
  const operation = params.operation ?? null;
  const isRetried = params.isRetried ?? null;

  return useQuery({
    queryKey: [
      'dashboard',
      'outbox',
      'page',
      {
        lastId: params.lastId ?? 'start',
        limit,
        userSubId,
        nodeProtoId,
        operation,
        isRetried,
        sortDir,
      },
    ] as const,
    queryFn: async ({ signal }): Promise<OutboxEvent[]> => {
      const res = await apiClient.GET('/api/v1/private/outbox/all', {
        params: {
          query: {
            limit,
            sort_dir: sortDir,
            ...(params.lastId !== null ? { last_id: params.lastId } : {}),
            ...(userSubId !== null ? { user_sub_id: userSubId } : {}),
            ...(nodeProtoId !== null ? { node_proto_id: nodeProtoId } : {}),
            ...(operation !== null ? { operation } : {}),
            ...(isRetried !== null ? { is_retried: isRetried } : {}),
          },
        },
        signal,
      });
      return unwrapData(res).events;
    },
  });
}
