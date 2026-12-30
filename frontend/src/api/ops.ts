import { apiClient, unwrapApiResponse } from '@/api/client';
import {
  type ConfigBackupItem,
  type ConfigFileWriteResult,
  type ConfigRollbackResult,
  type ExecHistoryDetail,
  type ExecHistoryRecord,
  type RemoteExecuteResult,
  type WhitelistCommand,
  configBackupReadResponseSchema,
  configBackupsResponseSchema,
  configFileReadResponseSchema,
  configFileWriteResponseSchema,
  configRollbackResponseSchema,
  coreUserActionResponseSchema,
  historyDetailResponseSchema,
  historyListResponseSchema,
  remoteExecuteResponseSchema,
  whitelistAllResponseSchema,
  whitelistBulkAddResponseSchema,
  whitelistBulkDeleteResponseSchema,
  whitelistBulkUpdateResponseSchema,
} from '@/api/dto/ops';
import type { components } from '@/api/schema';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

type WhitelistAddItem = components['schemas']['WhitelistAddItem'];

interface HistoryFilterParams {
  lastId: number | null;
  sortBy: 'asc' | 'desc';
  limit?: number;
  nodeProtoId?: number | null;
  status?: number | null;
  command?: string;
  staleTime?: number;
}

const opsKeys = {
  configRead: (npId: number, excludeUsers: boolean) =>
    ['ops', 'config-read', npId, excludeUsers] as const,
  configBackups: (npId: number) => ['ops', 'config-backups', npId] as const,
  whitelist: ['ops', 'whitelist'] as const,
  history: (params: HistoryFilterParams) => ['ops', 'history', params] as const,
  historyDetail: (recordId: number) => ['ops', 'history', 'detail', recordId] as const,
};

export function useRemoteExecute() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (
      body: components['schemas']['ExecCMDNodeSchema'],
    ): Promise<RemoteExecuteResult> => {
      const res = await apiClient.POST('/api/v1/private/cmd_center/remote_execute', { body });
      return unwrapApiResponse(res, remoteExecuteResponseSchema);
    },
    onSettled: async () => {
      await queryClient.invalidateQueries({ queryKey: ['ops', 'history'] });
    },
  });
}

export function useCoreConfigRead(npId: number | null, excludeUsers = true) {
  return useQuery({
    queryKey: opsKeys.configRead(npId ?? 0, excludeUsers),
    enabled: npId !== null && npId > 0,
    queryFn: async () => {
      // Инвариант: по умолчанию всегда передаём flatten_json_users_key=['1'] (exclude_users=true)
      const res = await apiClient.GET('/api/v1/private/cmd_center/config_file/read', {
        params: {
          query: {
            node_proto_id: npId as number,
            ...(excludeUsers ? { flatten_json_users_key: ['1'] } : {}),
          },
        },
      });
      return unwrapApiResponse(res, configFileReadResponseSchema);
    },
  });
}

export function useCoreConfigWrite(npId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: {
      fileContent: string;
      transferUsers: boolean;
    }): Promise<ConfigFileWriteResult> => {
      // Критический инвариант: flatten_json_users_key=['1'] по умолчанию переносит пользователей
      // из старого конфига; пропуск поля приведёт к их удалению.
      const body: components['schemas']['WriteConfigSchema'] = {
        node_proto_id: npId,
        file_content: vars.fileContent,
        ...(vars.transferUsers ? { flatten_json_users_key: ['1'] } : {}),
      };
      const res = await apiClient.PUT('/api/v1/private/cmd_center/config_file/write', { body });
      return unwrapApiResponse(res, configFileWriteResponseSchema);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['ops', 'config-read', npId] }),
        queryClient.invalidateQueries({ queryKey: opsKeys.configBackups(npId) }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail', npId] }),
      ]);
    },
  });
}

export function useConfigBackups(npId: number | null, enabled = true) {
  return useQuery({
    queryKey: opsKeys.configBackups(npId ?? 0),
    enabled: enabled && npId !== null && npId > 0,
    queryFn: async (): Promise<ConfigBackupItem[]> => {
      const res = await apiClient.GET('/api/v1/private/cmd_center/config_file/backups', {
        params: { query: { node_proto_id: npId as number } },
      });
      return unwrapApiResponse(res, configBackupsResponseSchema).backups;
    },
  });
}

export async function fetchConfigBackupContent(
  npId: number,
  versionId: string,
  excludeUsers = true,
): Promise<string> {
  const res = await apiClient.GET('/api/v1/private/cmd_center/config_file/backups/{version_id}', {
    params: {
      path: { version_id: versionId },
      query: { node_proto_id: npId, exclude_users: excludeUsers },
    },
  });
  return unwrapApiResponse(res, configBackupReadResponseSchema).file_content;
}

export function useConfigRollback(npId: number) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (vars: {
      versionId: string;
      transferUsers: boolean;
    }): Promise<ConfigRollbackResult> => {
      const res = await apiClient.POST('/api/v1/private/cmd_center/config_file/rollback', {
        body: {
          node_proto_id: npId,
          version_id: vars.versionId,
          ...(vars.transferUsers ? { flatten_json_users_key: ['1'] } : {}),
        },
      });
      return unwrapApiResponse(res, configRollbackResponseSchema);
    },
    onSuccess: async () => {
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ['ops', 'config-read', npId] }),
        queryClient.invalidateQueries({ queryKey: opsKeys.configBackups(npId) }),
        queryClient.invalidateQueries({ queryKey: ['vnodes', 'detail', npId] }),
      ]);
    },
  });
}

export function useCoreUserAction() {
  return useMutation({
    mutationFn: async (body: components['schemas']['UserCoreProtoActionSchema']) => {
      const res = await apiClient.POST('/api/v1/private/cmd_center/core_protocol/user/action', {
        body,
      });
      return unwrapApiResponse(res, coreUserActionResponseSchema);
    },
  });
}

export function useWhitelistAll() {
  return useQuery({
    queryKey: opsKeys.whitelist,
    queryFn: async (): Promise<WhitelistCommand[]> => {
      const res = await apiClient.GET('/api/v1/private/whitelist/all');
      return unwrapApiResponse(res, whitelistAllResponseSchema).commands;
    },
  });
}

export function useWhitelistBulkAdd() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (commands: WhitelistAddItem[]) => {
      const res = await apiClient.POST('/api/v1/private/whitelist/bulk/add', {
        body: { commands },
      });
      const parsed = unwrapApiResponse(res, whitelistBulkAddResponseSchema);
      const insertedIds =
        res.response.status === 202
          ? (parsed.success_insert_cmds ?? [])
          : (parsed.white_cmd_ids ?? parsed.success_insert_cmds ?? []);
      return {
        status: res.response.status,
        insertedIds,
        requestedCount: commands.length,
        message: parsed.message,
      };
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: opsKeys.whitelist });
    },
  });
}

export function useWhitelistBulkUpdate() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (body: components['schemas']['WhitelistUpdateSchema']) => {
      const res = await apiClient.PUT('/api/v1/private/whitelist/bulk/update', { body });
      return unwrapApiResponse(res, whitelistBulkUpdateResponseSchema);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: opsKeys.whitelist });
    },
  });
}

export function useWhitelistBulkDelete() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async (ids: number[]) => {
      const res = await apiClient.DELETE('/api/v1/private/whitelist/bulk/delete', {
        body: { ids },
      });
      return unwrapApiResponse(res, whitelistBulkDeleteResponseSchema);
    },
    onSuccess: async () => {
      await queryClient.invalidateQueries({ queryKey: opsKeys.whitelist });
    },
  });
}

export function useExecHistory(params: HistoryFilterParams) {
  const { staleTime, ...filter } = params;
  const limit = filter.limit ?? 20;
  const trimmedCmd = filter.command?.trim() ?? '';

  return useQuery({
    queryKey: opsKeys.history({ ...filter, limit, command: trimmedCmd }),
    staleTime,
    queryFn: async (): Promise<ExecHistoryRecord[]> => {
      const res = await apiClient.GET('/api/v1/private/cmd_center/history/all', {
        params: {
          query: {
            sort_by: params.sortBy,
            limit,
            ...(params.lastId !== null ? { last_id: params.lastId } : {}),
            ...(params.nodeProtoId ? { node_proto_id: params.nodeProtoId } : {}),
            ...(params.status ? { status: params.status } : {}),
            ...(trimmedCmd ? { command: trimmedCmd } : {}),
          },
        },
      });
      return unwrapApiResponse(res, historyListResponseSchema).records;
    },
  });
}

// Детализация записи истории команд с stdout/stderr/exception_text (B-07)
export function useExecHistoryDetail(recordId: number | null) {
  return useQuery({
    queryKey: opsKeys.historyDetail(recordId ?? 0),
    enabled: recordId !== null && recordId > 0,
    queryFn: async (): Promise<ExecHistoryDetail> => {
      const res = await apiClient.GET('/api/v1/private/cmd_center/history/{record_id}', {
        params: { path: { record_id: recordId as number } },
      });
      return unwrapApiResponse(res, historyDetailResponseSchema).record;
    },
  });
}
