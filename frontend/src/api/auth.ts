import { apiClient, unwrapApiResponse } from '@/api/client';
import {
  type AdminInfo,
  type AdminSeance,
  adminProfileResponseSchema,
  adminSeancesResponseSchema,
  authStatusResponseSchema,
} from '@/api/dto/auth';
import { isApiError } from '@/api/errors';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

const authKeys = {
  all: ['auth'] as const,
  profile: () => [...authKeys.all, 'profile'] as const,
  seances: () => [...authKeys.all, 'seances'] as const,
};

interface LoginCredentials {
  login: string;
  passw: string;
}

async function fetchAdminProfile(): Promise<AdminInfo> {
  const result = await apiClient.GET('/api/v1/private/admins/profile');
  const data = unwrapApiResponse(result, adminProfileResponseSchema);
  return { ...data.admin_info, sub_domain: data.sub_domain ?? null };
}

async function fetchAdminSeances(): Promise<AdminSeance[]> {
  // POST /api/v1/private/admins/seances возвращает все активные сеансы текущего админа (B-10)
  const result = await apiClient.POST('/api/v1/private/admins/seances');
  const data = unwrapApiResponse(result, adminSeancesResponseSchema);
  return data.seances;
}

async function loginAdmin(credentials: LoginCredentials) {
  const result = await apiClient.POST('/api/v1/public/admins/login', {
    body: credentials,
  });
  return unwrapApiResponse(result, authStatusResponseSchema);
}

async function logoutAdmin() {
  const result = await apiClient.PUT('/api/v1/private/admins/logout');
  return unwrapApiResponse(result, authStatusResponseSchema);
}

export function useAdminProfile() {
  return useQuery({
    queryKey: authKeys.profile(),
    queryFn: fetchAdminProfile,
    staleTime: 60_000,
    retry: (failureCount, error) => {
      if (
        isApiError(error) &&
        (error.status === 401 || error.status === 403 || error.status === 404)
      ) {
        return false;
      }
      return failureCount < 1;
    },
  });
}

export function useAdminSeances() {
  return useQuery({
    queryKey: authKeys.seances(),
    queryFn: fetchAdminSeances,
    staleTime: 30_000,
  });
}

export function useRevokeSeance() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (sessionId: string) => {
      const result = await apiClient.DELETE('/api/v1/private/admins/seances/{session_id}', {
        params: { path: { session_id: sessionId } },
      });
      return unwrapApiResponse(result, authStatusResponseSchema);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: authKeys.seances() });
    },
  });
}

export function useLogin() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: loginAdmin,
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: authKeys.profile() });
    },
  });
}

export function useLogout() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: logoutAdmin,
    onSettled: () => {
      queryClient.clear();
    },
  });
}
