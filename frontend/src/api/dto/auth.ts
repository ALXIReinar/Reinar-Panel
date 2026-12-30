import { z } from 'zod';

// DTO-схемы для Auth & Admin Profile (обновлено под B-06 и B-10)

const adminInfoSchema = z
  .object({
    login: z.string(),
    date_register: z.string(),
  })
  .passthrough();

export const adminProfileResponseSchema = z
  .object({
    admin_info: adminInfoSchema,
    sub_domain: z.string().nullable().optional(),
  })
  .passthrough();

const adminSeanceSchema = z
  .object({
    session_id: z.string(),
    user_agent: z.string().nullable(),
    ip: z.string(),
    iat: z.string().nullable().optional(),
    exp: z.string().nullable().optional(),
    is_current: z.boolean(),
    device_id: z.string().nullable().optional(),
    device_label: z.string().nullable().optional(),
  })
  .passthrough();

export const adminSeancesResponseSchema = z
  .object({
    seances: z.array(adminSeanceSchema),
  })
  .passthrough();

export const authStatusResponseSchema = z
  .object({
    success: z.boolean().optional(),
    message: z.string().optional(),
  })
  .passthrough();

export type AdminInfo = z.infer<typeof adminInfoSchema> & {
  sub_domain?: string | null;
};
export type AdminSeance = z.infer<typeof adminSeanceSchema>;
