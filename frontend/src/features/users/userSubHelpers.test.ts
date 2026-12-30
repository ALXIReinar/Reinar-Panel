import type { UserSubscription } from '@/api/users';
import {
  buildChangePlanPayload,
  buildSubscriptionUrl,
  buildUserMetaDiff,
  buildUserSubUpdateItem,
  generateSubscriptionB64Id,
  generateUuidV4,
  parseFocusedSubId,
  toDatetimeLocalValue,
} from '@/features/users/userSubHelpers';
import { describe, expect, it } from 'vitest';

const sampleSub: UserSubscription = {
  user_sub_id: 10,
  order_id: 42,
  b64_id: 'demo-sub-reinar-panel-0000000001',
  uuid: '00000000-0000-4000-8000-000000000101',
  traffic_used_day_mb: 50,
  traffic_limit_day: 1000,
  traffic_used_mb: 500,
  traffic_limit_mb: 102400,
  infinite_traffic: false,
  expire_date: '2027-01-15T12:00:00Z',
  infinite_expire: false,
  is_active: true,
  is_limited: false,
  sub_bought_at: '2026-12-15T12:00:00Z',
  sub_plan_id: 1,
  sub_plan_title: 'Demo Pro Plan',
  sub_plan_active: true,
};

describe('userSubHelpers', () => {
  it('generates URL-safe b64_id of length >= 32 and UUIDv4', () => {
    const id = generateSubscriptionB64Id();
    expect(id.length).toBeGreaterThanOrEqual(32);
    expect(/^[A-Za-z0-9_-]+$/.test(id)).toBe(true);
    expect(
      /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(
        generateUuidV4(),
      ),
    ).toBe(true);
  });

  it('builds user meta diff without online_status and flags empty updates', () => {
    const unchanged = buildUserMetaDiff(
      { tg_username: 'alice', tg_id: 123 },
      { tgUsername: 'alice', tgId: '123' },
    );
    expect(unchanged).toEqual({ ok: true, payload: {}, isEmpty: true });

    const changed = buildUserMetaDiff(
      { tg_username: 'alice', tg_id: 123 },
      { tgUsername: 'alice2', tgId: '' },
    );
    expect(changed).toEqual({
      ok: true,
      payload: { tg_username: 'alice2', tg_id: null },
      isEmpty: false,
    });
  });

  it('omits unchanged sentinel limits and sends null only on explicit clear (B-01b)', () => {
    const baseDraft = {
      b64Id: sampleSub.b64_id,
      orderId: '42',
      orderIdCleared: false,
      trafficUsedMb: '500',
      trafficUsedDayMb: '50',
      trafficLimitMb: '102400',
      trafficLimitCleared: false,
      trafficLimitDayMb: '1000',
      trafficLimitDayCleared: false,
      infiniteTraffic: false,
      expireDate: toDatetimeLocalValue(sampleSub.expire_date),
      infiniteExpire: false,
    };

    const same = buildUserSubUpdateItem(sampleSub, baseDraft);
    expect(same.ok && same.isEmpty).toBe(true);

    const cleared = buildUserSubUpdateItem(sampleSub, {
      ...baseDraft,
      trafficLimitCleared: true,
      infiniteTraffic: true,
    });
    expect(cleared.ok).toBe(true);
    if (cleared.ok) {
      expect(cleared.item).toEqual({
        user_sub_id: 10,
        traffic_limit_mb: null,
        infinite_traffic: true,
      });
      expect('traffic_limit_day_mb' in cleared.item).toBe(false);
      expect('order_id' in cleared.item).toBe(false);
    }
  });

  it('builds atomic delete+add payload for plan change', () => {
    const payload = buildChangePlanPayload(sampleSub, 2);
    expect(payload.user_subs_to_delete).toEqual([10]);
    expect(payload.user_subs_to_add[0]?.sub_plan_id).toBe(2);
    expect(payload.user_subs_to_add[0]?.uuid).not.toBe(sampleSub.uuid);
    expect(payload.user_subs_to_add[0]?.b64_id).not.toBe(sampleSub.b64_id);
  });

  // Ловит нарушение контракта user_subs.note: очистка должна слать null, неизменённая заметка опускается
  it('sends note: null on clear and omits note when unchanged', () => {
    const subWithNote: UserSubscription = { ...sampleSub, note: 'VIP client' };
    const baseDraft = {
      b64Id: subWithNote.b64_id,
      orderId: '42',
      orderIdCleared: false,
      trafficUsedMb: '500',
      trafficUsedDayMb: '50',
      trafficLimitMb: '102400',
      trafficLimitCleared: false,
      trafficLimitDayMb: '1000',
      trafficLimitDayCleared: false,
      infiniteTraffic: false,
      expireDate: toDatetimeLocalValue(subWithNote.expire_date),
      infiniteExpire: false,
      note: 'VIP client',
    };

    const unchanged = buildUserSubUpdateItem(subWithNote, baseDraft);
    expect(unchanged.ok && unchanged.isEmpty).toBe(true);

    const cleared = buildUserSubUpdateItem(subWithNote, { ...baseDraft, note: '   ' });
    expect(cleared.ok).toBe(true);
    if (cleared.ok) {
      expect(cleared.item).toEqual({ user_sub_id: 10, note: null });
    }
  });

  // Ловит "мёртвую" подписку: infinite_traffic=false при обоих пустых лимитах в sub_sql.py считается traffic_limited
  it('rejects saving non-infinite subscription when both traffic limits are null', () => {
    const broken = buildUserSubUpdateItem(sampleSub, {
      b64Id: sampleSub.b64_id,
      orderId: '42',
      orderIdCleared: false,
      trafficUsedMb: '500',
      trafficUsedDayMb: '50',
      trafficLimitMb: '',
      trafficLimitCleared: true,
      trafficLimitDayMb: '',
      trafficLimitDayCleared: true,
      infiniteTraffic: false,
      expireDate: toDatetimeLocalValue(sampleSub.expire_date),
      infiniteExpire: false,
    });
    expect(broken.ok).toBe(false);
  });
});

describe('parseFocusedSubId', () => {
  it('парсит положительный ID подписки и отклоняет невалидные значения', () => {
    expect(parseFocusedSubId('42')).toBe(42);
    expect(parseFocusedSubId(' 7 ')).toBe(7);
    expect(parseFocusedSubId('0')).toBeNull();
    expect(parseFocusedSubId('-5')).toBeNull();
    expect(parseFocusedSubId('abc')).toBeNull();
    expect(parseFocusedSubId(null)).toBeNull();
  });
});

describe('buildSubscriptionUrl', () => {
  // Ловит подстановку admin-домена вместо runtime sub_domain из профиля и дубль слеша
  it('предпочитает runtime subDomain из профиля и нормализует завершающий слеш', () => {
    expect(buildSubscriptionUrl('abc123', 'https://subscription.example.com/')).toBe(
      'https://subscription.example.com/sub/abc123',
    );
    expect(buildSubscriptionUrl('abc123', '  https://sub.example.com  ')).toBe(
      'https://sub.example.com/sub/abc123',
    );
  });
});
