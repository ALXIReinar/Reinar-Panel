import { ApiError, normalizeApiError } from '@/api/errors';
import { describe, expect, it } from 'vitest';

describe('normalizeApiError', () => {
  // Ловит поломку парсинга сырой JSON-строки 401 от POST /public/admins/login
  it('normalizes raw JSON string error payload', () => {
    const err = normalizeApiError(401, 'Требуется повторная аутентификация');
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(401);
    expect(err.message).toBe('Требуется повторная аутентификация');
    expect(err.fieldErrors).toBeUndefined();
  });

  // Ловит поломку плоского ответа middleware AuthUXASGIMiddleware
  it('normalizes flat { success: false, message } payload', () => {
    const err = normalizeApiError(401, {
      success: false,
      message: 'Нужна повторная аутентификация',
    });
    expect(err.status).toBe(401);
    expect(err.message).toBe('Нужна повторная аутентификация');
  });

  // Ловит поломку FastAPI HTTPException со строковым detail
  it('normalizes FastAPI string detail payload', () => {
    const err = normalizeApiError(404, { detail: 'Шаблон не найден' });
    expect(err.status).toBe(404);
    expect(err.message).toBe('Шаблон не найден');
  });

  // Ловит потерю extra-полей (node_proto_id, field, reason) из объектного detail при 422/409/502
  it('normalizes object detail payload and preserves extra details', () => {
    const err = normalizeApiError(422, {
      detail: {
        success: false,
        message: 'Template failed validation',
        node_proto_id: 42,
        field: 'extractor_script',
        reason: 'Missing transform()',
      },
    });
    expect(err.status).toBe(422);
    expect(err.message).toBe('Template failed validation');
    expect(err.details).toEqual({
      node_proto_id: 42,
      field: 'extractor_script',
      reason: 'Missing transform()',
    });
  });

  // Ловит поломку маппинга Pydantic 422 detail[] на fieldErrors формы
  it('normalizes Pydantic validation array into fieldErrors', () => {
    const err = normalizeApiError(422, {
      detail: [
        { loc: ['body', 'proto_port'], msg: 'Input should be <= 65535', type: 'less_than_equal' },
        {
          loc: ['body', 'title'],
          msg: 'String should have at least 1 character',
          type: 'string_too_short',
        },
      ],
    });
    expect(err.status).toBe(422);
    expect(err.fieldErrors).toEqual({
      proto_port: 'Input should be <= 65535',
      title: 'String should have at least 1 character',
    });
    expect(err.message).toBe(
      'proto_port: Input should be <= 65535; title: String should have at least 1 character',
    );
  });

  // Ловит падение на пустом/неизвестном payload при 500 или 429
  it('falls back to status-based default message for empty payload', () => {
    const err503 = normalizeApiError(503, null);
    expect(err503.message).toBe('Template runner sandbox is unavailable');

    const err429 = normalizeApiError(429, undefined);
    expect(err429.message).toBe('Too many requests — rate limit exceeded');
  });
});
