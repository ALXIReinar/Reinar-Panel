import { z } from 'zod';

// DTO-схемы Physical Nodes & Virtual Nodes (обновлено под Wave 4)

const nodeVnodesSummarySchema = z
  .object({
    total: z.number().default(0),
    ok: z.number().default(0),
    pending: z.number().default(0),
    failed: z.number().default(0),
    ports: z.array(z.number()).default([]),
  })
  .passthrough();

const physicalNodeListItemSchema = z
  .object({
    id: z.number(),
    ip: z.string(),
    private_ip: z.string().nullable(),
    api_port: z.number(),
    title: z.string().nullable(),
    country_code: z.string().nullable().optional(),
    created_at: z.string().nullable().optional(),
    updated_at: z.string().nullable().optional(),
    is_active: z
      .boolean()
      .nullable()
      .transform((v) => Boolean(v)),
    binded_vnodes_count: z.number(),
    vnodes_summary: nodeVnodesSummarySchema.optional(),
  })
  .passthrough();

export const nodesListResponseSchema = z
  .object({
    nodes: z.array(physicalNodeListItemSchema),
  })
  .passthrough();

const physicalNodeDetailSchema = z
  .object({
    node_id: z.number(),
    ip: z.string(),
    private_ip: z.string().nullable(),
    api_port: z.number(),
    title: z.string().nullable(),
    country_code: z.string().nullable().optional(),
    is_active: z
      .boolean()
      .nullable()
      .transform((v) => Boolean(v)),
    created_at: z.string().nullable().optional(),
    updated_at: z.string().nullable().optional(),
  })
  .passthrough();

export const nodeDetailResponseSchema = z
  .object({
    node: physicalNodeDetailSchema,
  })
  .passthrough();

export const nodeCreateResponseSchema = z
  .object({
    success: z.boolean(),
    node_id: z.number(),
    node_name: z.string(),
    message: z.string(),
  })
  .passthrough();

const nodeVnodeItemSchema = z
  .object({
    node_proto_id: z.number(),
    tmp_id: z.number().nullable(),
    template_title: z.string().nullable().optional(),
    core_id: z.number().nullable().optional(),
    core_title: z.string().nullable().optional(),
    sub_node_address: z.string().nullable(),
    proto_port: z.number().nullable(),
    metrics_port: z.number().nullable(),
    user_visible: z
      .boolean()
      .nullable()
      .transform((v) => Boolean(v)),
    is_verified: z.boolean().optional().default(false),
    verified_at: z.string().nullable().optional(),
    title: z.string(),
    reg_status: z.number().nullable().optional(),
    config_link: z.string().nullable().optional(),
    config_path: z.string().nullable().optional(),
  })
  .passthrough();

export const nodeVnodesResponseSchema = z
  .object({
    protocols: z.array(nodeVnodeItemSchema),
  })
  .passthrough();

export const nodeReinitResponseSchema = z
  .object({
    success: z.boolean(),
    registered: z.array(z.number()),
    removed: z.array(z.number()),
  })
  .passthrough();

const vnodeDetailSchema = z
  .object({
    node_proto_id: z.number(),
    tmp_id: z.number().nullable(),
    template_title: z.string().nullable(),
    core_id: z.number().nullable().optional(),
    core_title: z.string().nullable().optional(),
    node_id: z.number(),
    ip: z.string(),
    private_ip: z.string().nullable(),
    api_port: z.number(),
    sub_node_address: z.string().nullable(),
    proto_port: z.number().nullable(),
    metrics_port: z.number().nullable(),
    is_active: z
      .boolean()
      .nullable()
      .transform((v) => Boolean(v)),
    user_visible: z
      .boolean()
      .nullable()
      .transform((v) => Boolean(v)),
    is_verified: z.boolean().optional().default(false),
    verified_at: z.string().nullable().optional(),
    title: z.string(),
    reg_status: z.number().nullable(),
    config_link: z.string().nullable(),
    config_path: z.string().nullable(),
    node_title: z.string().nullable(),
    country_code: z.string().nullable().optional(),
    active_subs_count: z.number().optional().default(0),
    created_at: z.string().nullable().optional(),
    updated_at: z.string().nullable().optional(),
    constant_node_data_obj: z.record(z.string(), z.unknown()).nullable(),
    reload_core_command: z.string().nullable(),
    metrics_command: z.string().nullable(),
    service_name: z.string().nullable(),
  })
  .passthrough();

export const vnodeDetailResponseSchema = z
  .object({
    node_protocol: vnodeDetailSchema,
  })
  .passthrough();

export const nodeVitalsResponseSchema = z
  .object({
    success: z.boolean().default(true),
    cpu_pct: z.number(),
    ram_pct: z.number(),
    ram_used_mb: z.number(),
    ram_total_mb: z.number(),
    uptime_sec: z.number(),
    load_avg: z.array(z.number()),
    online_peers: z.number(),
    vnodes_count: z.number(),
  })
  .passthrough();

const vnodeCheckItemSchema = z
  .object({
    name: z.string(),
    ok: z.boolean(),
    message: z.string(),
  })
  .passthrough();

export const vnodeVerifyResponseSchema = z
  .object({
    success: z.boolean(),
    is_verified: z.boolean(),
    verified_at: z.string().nullable(),
    user_visible: z.boolean().nullable(),
    checks: z.array(vnodeCheckItemSchema),
  })
  .passthrough();

export const basicMessageResponseSchema = z
  .object({
    success: z.boolean().optional(),
    message: z.string().optional(),
  })
  .passthrough();

export type PhysicalNodeListItem = z.infer<typeof physicalNodeListItemSchema>;
export type PhysicalNodeDetail = z.infer<typeof physicalNodeDetailSchema>;
export type NodeVnodeItem = z.infer<typeof nodeVnodeItemSchema>;
export type NodeReinitResult = z.infer<typeof nodeReinitResponseSchema>;
export type VnodeDetail = z.infer<typeof vnodeDetailSchema>;
export type NodeVitals = z.infer<typeof nodeVitalsResponseSchema>;
export type VnodeVerifyResult = z.infer<typeof vnodeVerifyResponseSchema>;
