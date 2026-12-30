import { z } from 'zod';

// DTO-схемы для Command Center, Core Config, Whitelist и History (обновлено под Wave 4)

export const remoteExecuteResponseSchema = z
  .object({
    success: z.boolean(),
    stdout: z
      .string()
      .nullable()
      .optional()
      .transform((v) => v ?? ''),
    stderr: z
      .string()
      .nullable()
      .optional()
      .transform((v) => v ?? ''),
    timed_out: z.boolean().optional().default(false),
    message: z.string().nullable().optional(),
  })
  .passthrough();

export const configFileReadResponseSchema = z
  .object({
    success: z.boolean(),
    file_content: z.string(),
    message: z.string().optional(),
    active_subs_count: z.number().optional().default(0),
  })
  .passthrough();

export const configFileWriteResponseSchema = z
  .object({
    success: z.boolean(),
    message: z.string().optional(),
    tip: z.string().optional(),
    sub_ready_link: z.string().nullable().optional(),
  })
  .passthrough();

const configBackupItemSchema = z
  .object({
    version_id: z.string(),
    filename: z.string(),
    created_at: z.string(),
    size_bytes: z.number(),
  })
  .passthrough();

export const configBackupsResponseSchema = z
  .object({
    success: z.boolean().default(true),
    node_proto_id: z.number(),
    path: z.string(),
    backups: z.array(configBackupItemSchema),
  })
  .passthrough();

export const configBackupReadResponseSchema = z
  .object({
    success: z.boolean(),
    message: z.string().optional(),
    node_proto_id: z.number(),
    version_id: z.string(),
    path: z.string(),
    file_content: z.string(),
  })
  .passthrough();

export const configRollbackResponseSchema = z
  .object({
    success: z.boolean(),
    message: z.string().optional(),
    tip: z.string().optional(),
    sub_ready_link: z.string().nullable().optional(),
    restored_version_id: z.string(),
  })
  .passthrough();

export const coreUserActionResponseSchema = z
  .object({
    success: z.boolean(),
    message: z.string().optional(),
    job_id: z.string(),
  })
  .passthrough();

const historyRecordSchema = z
  .object({
    id: z.number(),
    status: z.number(),
    command: z.string(),
    exit_code: z.number().nullable(),
    node_proto_id: z.number().nullable(),
    api_port: z.number().nullable(),
    private_ip: z.string().nullable(),
    created_at: z.string(),
    status_code: z.number().nullable(),
    node_success: z.boolean().nullable(),
    updated_at: z.string().nullable(),
  })
  .passthrough();

export const historyListResponseSchema = z
  .object({
    records: z.array(historyRecordSchema),
  })
  .passthrough();

const historyDetailSchema = historyRecordSchema.extend({
  stdout: z.string().nullable(),
  stderr: z.string().nullable(),
  exception_text: z.string().nullable(),
});

export const historyDetailResponseSchema = z
  .object({
    record: historyDetailSchema,
  })
  .passthrough();

const whitelistCommandSchema = z
  .object({
    id: z.number(),
    command: z.string(),
    is_active: z
      .boolean()
      .nullable()
      .transform((v) => Boolean(v)),
    category: z
      .string()
      .nullable()
      .optional()
      .transform((v) => (v?.trim() ? v : 'general')),
  })
  .passthrough();

export const whitelistAllResponseSchema = z
  .object({
    commands: z.array(whitelistCommandSchema),
  })
  .passthrough();

export const whitelistBulkAddResponseSchema = z
  .object({
    success: z.boolean().optional(),
    message: z.string().optional(),
    white_cmd_ids: z.array(z.number()).optional(),
    success_insert_cmds: z.array(z.number()).optional(),
  })
  .passthrough();

export const whitelistBulkUpdateResponseSchema = z
  .object({
    success: z.boolean().optional(),
    message: z.string().optional(),
    active_count: z.number(),
    inactive_count: z.number(),
    category_updated_count: z.number().optional().default(0),
  })
  .passthrough();

export const whitelistBulkDeleteResponseSchema = z
  .object({
    success: z.boolean().optional(),
    message: z.string().optional(),
  })
  .passthrough();

export type RemoteExecuteResult = z.infer<typeof remoteExecuteResponseSchema>;
export type ConfigFileWriteResult = z.infer<typeof configFileWriteResponseSchema>;
export type ConfigBackupItem = z.infer<typeof configBackupItemSchema>;
export type ConfigRollbackResult = z.infer<typeof configRollbackResponseSchema>;
export type ExecHistoryRecord = z.infer<typeof historyRecordSchema>;
export type ExecHistoryDetail = z.infer<typeof historyDetailSchema>;
export type WhitelistCommand = z.infer<typeof whitelistCommandSchema>;
