import type {
  UserDetail,
  UserSubAddItem,
  UserSubUpdPartial,
  UserSubscription,
  UserUpdatePayload,
} from '@/api/users';

export function generateUuidV4(): string {
  if (typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function') {
    return crypto.randomUUID();
  }
  const bytes = new Uint8Array(16);
  crypto.getRandomValues(bytes);
  bytes[6] = ((bytes[6] ?? 0) & 0x0f) | 0x40;
  bytes[8] = ((bytes[8] ?? 0) & 0x3f) | 0x80;
  const hex = Array.from(bytes, (b) => b.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

// 27 байт -> 36 символов URL-safe base64 без padding (минимум 32 по контракту)
export function generateSubscriptionB64Id(byteLength = 27): string {
  const safeBytes = Math.max(byteLength, 24);
  const bytes = new Uint8Array(safeBytes);
  crypto.getRandomValues(bytes);
  let binary = '';
  for (const byte of bytes) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/, '');
}

export function buildSubscriptionUrl(b64Id: string, subDomain?: string | null): string {
  const runtimeDomain = subDomain?.trim().replace(/\/+$/, '');
  const configured = import.meta.env.VITE_SUB_DOMAIN?.trim().replace(/\/+$/, '');
  const origin =
    runtimeDomain || configured || (typeof window !== 'undefined' ? window.location.origin : '');
  return `${origin}/sub/${b64Id}`;
}

export function buildUserMetaDiff(
  initial: Pick<UserDetail, 'tg_username' | 'tg_id'>,
  current: { tgUsername: string; tgId: string },
): { ok: true; payload: UserUpdatePayload; isEmpty: boolean } | { ok: false; error: string } {
  const payload: UserUpdatePayload = {};
  const nextUsername = current.tgUsername.trim();
  const prevUsername = initial.tg_username ?? '';

  if (nextUsername !== prevUsername) {
    if (!nextUsername) {
      return { ok: false, error: 'Telegram username cannot be empty.' };
    }
    payload.tg_username = nextUsername;
  }

  const nextTgIdRaw = current.tgId.trim();
  const prevTgIdRaw = initial.tg_id === null ? '' : String(initial.tg_id);
  if (nextTgIdRaw !== prevTgIdRaw) {
    if (!nextTgIdRaw) {
      payload.tg_id = null;
    } else if (!/^\d+$/.test(nextTgIdRaw)) {
      return { ok: false, error: 'Telegram ID must be a positive integer.' };
    } else {
      payload.tg_id = Number(nextTgIdRaw);
    }
  }

  return { ok: true, payload, isEmpty: Object.keys(payload).length === 0 };
}

export interface UserSubEditDraft {
  b64Id: string;
  orderId: string;
  orderIdCleared: boolean;
  trafficUsedMb: string;
  trafficUsedDayMb: string;
  trafficLimitMb: string;
  trafficLimitCleared: boolean;
  trafficLimitDayMb: string;
  trafficLimitDayCleared: boolean;
  infiniteTraffic: boolean;
  expireDate: string;
  infiniteExpire: boolean;
  note?: string;
}

function parseOptionalInt(raw: string): number | null {
  const trimmed = raw.trim();
  if (!trimmed) return null;
  const num = Number(trimmed);
  if (!Number.isFinite(num) || !Number.isInteger(num) || num < 0) return null;
  return num;
}

export function toDatetimeLocalValue(iso: string | null): string {
  if (!iso) return '';
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '';
  const pad = (n: number) => String(n).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}T${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function buildUserSubUpdateItem(
  initial: UserSubscription,
  draft: UserSubEditDraft,
): { ok: true; item: UserSubUpdPartial; isEmpty: boolean } | { ok: false; error: string } {
  const item: UserSubUpdPartial = { user_sub_id: initial.user_sub_id };

  const b64 = draft.b64Id.trim();
  if (b64 !== initial.b64_id) {
    if (b64.length < 32) {
      return { ok: false, error: 'b64_id must be at least 32 characters.' };
    }
    item.b64_id = b64;
  }

  // B-01b: пропуск/0 сохраняет order_id и лимиты, null — снимает
  if (draft.orderIdCleared && initial.order_id !== null) {
    item.order_id = null;
  } else if (!draft.orderIdCleared) {
    const prev = initial.order_id === null ? '' : String(initial.order_id);
    if (draft.orderId.trim() !== prev && draft.orderId.trim() !== '') {
      const parsed = parseOptionalInt(draft.orderId);
      if (parsed === null || parsed === 0) {
        return { ok: false, error: 'order_id must be a positive integer.' };
      }
      item.order_id = parsed;
    }
  }

  if (draft.trafficLimitCleared && initial.traffic_limit_mb !== null) {
    item.traffic_limit_mb = null;
  } else if (!draft.trafficLimitCleared) {
    const prev = initial.traffic_limit_mb === null ? '' : String(initial.traffic_limit_mb);
    if (draft.trafficLimitMb.trim() !== prev && draft.trafficLimitMb.trim() !== '') {
      const parsed = parseOptionalInt(draft.trafficLimitMb);
      if (parsed === null || parsed === 0) {
        return {
          ok: false,
          error: 'Total traffic limit must be a positive integer (use Clear to remove).',
        };
      }
      item.traffic_limit_mb = parsed;
    }
  }

  if (draft.trafficLimitDayCleared && initial.traffic_limit_day !== null) {
    item.traffic_limit_day_mb = null;
  } else if (!draft.trafficLimitDayCleared) {
    const prev = initial.traffic_limit_day === null ? '' : String(initial.traffic_limit_day);
    if (draft.trafficLimitDayMb.trim() !== prev && draft.trafficLimitDayMb.trim() !== '') {
      const parsed = parseOptionalInt(draft.trafficLimitDayMb);
      if (parsed === null || parsed === 0) {
        return {
          ok: false,
          error: 'Daily traffic limit must be a positive integer (use Clear to remove).',
        };
      }
      item.traffic_limit_day_mb = parsed;
    }
  }

  const prevUsed = String(initial.traffic_used_mb ?? 0);
  if (draft.trafficUsedMb.trim() !== prevUsed) {
    const parsed = parseOptionalInt(draft.trafficUsedMb);
    if (parsed === null)
      return { ok: false, error: 'Used traffic must be a non-negative integer.' };
    item.traffic_used_mb = parsed;
  }

  const prevUsedDay = String(initial.traffic_used_day_mb ?? 0);
  if (draft.trafficUsedDayMb.trim() !== prevUsedDay) {
    const parsed = parseOptionalInt(draft.trafficUsedDayMb);
    if (parsed === null) {
      return { ok: false, error: 'Daily used traffic must be a non-negative integer.' };
    }
    item.traffic_used_day_mb = parsed;
  }

  if (draft.infiniteTraffic !== initial.infinite_traffic) {
    item.infinite_traffic = draft.infiniteTraffic;
  }
  const effectiveTotalLimit =
    'traffic_limit_mb' in item ? (item.traffic_limit_mb ?? null) : initial.traffic_limit_mb;
  const effectiveDayLimit =
    'traffic_limit_day_mb' in item
      ? (item.traffic_limit_day_mb ?? null)
      : initial.traffic_limit_day;
  if (!draft.infiniteTraffic && effectiveTotalLimit === null && effectiveDayLimit === null) {
    return {
      ok: false,
      error: 'Enable Unlimited traffic or specify a total/daily traffic limit.',
    };
  }
  if (draft.infiniteExpire !== initial.infinite_expire) {
    item.infinite_expire = draft.infiniteExpire;
  }

  const prevExpireLocal = toDatetimeLocalValue(initial.expire_date);
  if (draft.expireDate !== prevExpireLocal) {
    if (!draft.expireDate) {
      item.expire_date = null;
    } else {
      const parsedDate = new Date(draft.expireDate);
      if (Number.isNaN(parsedDate.getTime())) {
        return { ok: false, error: 'Invalid expiration date.' };
      }
      item.expire_date = parsedDate.toISOString();
    }
  }

  if (draft.note !== undefined) {
    const nextNote = draft.note.trim();
    const prevNote = initial.note?.trim() ?? '';
    if (nextNote !== prevNote) {
      item.note = nextNote || null;
    }
  }

  return { ok: true, item, isEmpty: Object.keys(item).length <= 1 };
}

export function parseFocusedSubId(raw: string | null): number | null {
  if (!raw) return null;
  const trimmed = raw.trim();
  if (!/^\d+$/.test(trimmed)) return null;
  const num = Number(trimmed);
  return Number.isSafeInteger(num) && num > 0 ? num : null;
}

export function buildChangePlanPayload(
  sub: UserSubscription,
  newPlanId: number,
): { user_subs_to_delete: number[]; user_subs_to_add: UserSubAddItem[] } {
  return {
    user_subs_to_delete: [sub.user_sub_id],
    user_subs_to_add: [
      {
        b64_id: generateSubscriptionB64Id(),
        uuid: generateUuidV4(),
        order_id: sub.order_id,
        sub_plan_id: newPlanId,
        traffic_used_mb: sub.traffic_used_mb ?? 0,
        traffic_used_day_mb: sub.traffic_used_day_mb ?? 0,
        traffic_limit_mb: sub.traffic_limit_mb,
        traffic_limit_day_mb: sub.traffic_limit_day,
        infinite_traffic: sub.infinite_traffic,
        expire_date: sub.expire_date,
        infinite_expire: sub.infinite_expire,
        is_active: sub.is_active ?? true,
        is_limited: sub.is_limited ?? false,
        note: sub.note ?? null,
      },
    ],
  };
}
