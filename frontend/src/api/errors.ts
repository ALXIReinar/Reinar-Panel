// Единый нормализатор HTTP-ошибок бэкенда ReinarPanel (5 форматов, см. 03-contracts-and-errors.md)

interface ApiErrorShape {
  status: number;
  message: string;
  fieldErrors?: Record<string, string>;
  details?: Record<string, unknown>;
}

export class ApiError extends Error implements ApiErrorShape {
  readonly status: number;
  readonly fieldErrors?: Record<string, string>;
  readonly details?: Record<string, unknown>;

  constructor({ status, message, fieldErrors, details }: ApiErrorShape) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.fieldErrors = fieldErrors;
    this.details = details;
  }
}

interface PydanticValidationItem {
  loc?: unknown[];
  msg?: unknown;
  type?: unknown;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value);
}

function defaultMessageForStatus(status: number): string {
  switch (status) {
    case 400:
      return 'Bad request';
    case 401:
      return 'Authentication required';
    case 403:
      return 'Access denied';
    case 404:
      return 'Resource not found';
    case 409:
      return 'Conflict with existing data';
    case 422:
      return 'Validation error';
    case 429:
      return 'Too many requests — rate limit exceeded';
    case 502:
    case 504:
      return 'Node client is unreachable or timed out';
    case 503:
      return 'Template runner sandbox is unavailable';
    default:
      return status >= 500 ? 'Internal server error' : 'Request failed';
  }
}

function extractPydanticFieldErrors(items: unknown[]): {
  fieldErrors: Record<string, string>;
  summary: string;
} {
  const fieldErrors: Record<string, string> = {};
  const messages: string[] = [];

  for (const rawItem of items) {
    if (!isRecord(rawItem)) {
      continue;
    }
    const item = rawItem as PydanticValidationItem;
    const msg = typeof item.msg === 'string' && item.msg.trim() ? item.msg.trim() : 'Invalid value';
    const loc = Array.isArray(item.loc) ? item.loc : [];
    const filteredLoc = loc.filter(
      (part, index) => !(index === 0 && (part === 'body' || part === 'query' || part === 'path')),
    );
    const lastPart = filteredLoc.at(-1);
    const fieldKey =
      lastPart !== undefined
        ? String(lastPart)
        : filteredLoc.length > 0
          ? filteredLoc.join('.')
          : '_root';

    if (!fieldErrors[fieldKey]) {
      fieldErrors[fieldKey] = msg;
    }
    messages.push(fieldKey !== '_root' ? `${fieldKey}: ${msg}` : msg);
  }

  return {
    fieldErrors,
    summary: messages.length > 0 ? messages.join('; ') : 'Validation error',
  };
}

function extractExtraDetails(obj: Record<string, unknown>): Record<string, unknown> | undefined {
  const details: Record<string, unknown> = {};
  for (const [key, value] of Object.entries(obj)) {
    if (key === 'success' || key === 'message') {
      continue;
    }
    details[key] = value;
  }
  return Object.keys(details).length > 0 ? details : undefined;
}

export function normalizeApiError(status: number, payload: unknown): ApiError {
  // 1. Сырая JSON-строка (например, POST /public/admins/login 401)
  if (typeof payload === 'string') {
    const trimmed = payload.trim();
    return new ApiError({
      status,
      message: trimmed || defaultMessageForStatus(status),
    });
  }

  if (isRecord(payload)) {
    const detail = payload.detail;

    // 5. FastAPI Pydantic validation 422: { detail: Array<{ loc, msg, type }> }
    if (Array.isArray(detail)) {
      const { fieldErrors, summary } = extractPydanticFieldErrors(detail);
      return new ApiError({
        status,
        message: summary,
        fieldErrors: Object.keys(fieldErrors).length > 0 ? fieldErrors : undefined,
      });
    }

    // 3. FastAPI HTTPException со строковым detail: { detail: "..." }
    if (typeof detail === 'string') {
      const trimmed = detail.trim();
      return new ApiError({
        status,
        message: trimmed || defaultMessageForStatus(status),
      });
    }

    // 4. FastAPI HTTPException с объектным detail: { detail: { success, message, ...extra } }
    if (isRecord(detail)) {
      const rawMessage =
        typeof detail.message === 'string' && detail.message.trim()
          ? detail.message.trim()
          : typeof detail.reason === 'string' && detail.reason.trim()
            ? detail.reason.trim()
            : typeof detail.err_message === 'string' && detail.err_message.trim()
              ? detail.err_message.trim()
              : defaultMessageForStatus(status);
      return new ApiError({
        status,
        message: rawMessage,
        details: extractExtraDetails(detail),
      });
    }

    // 2. Плоский объект: { success: false, message: "...", ...extra }
    if (typeof payload.message === 'string' && payload.message.trim()) {
      return new ApiError({
        status,
        message: payload.message.trim(),
        details: extractExtraDetails(payload),
      });
    }

    const fallbackDetails = extractExtraDetails(payload);
    if (fallbackDetails) {
      const candidate =
        typeof payload.reason === 'string'
          ? payload.reason
          : typeof payload.err_message === 'string'
            ? payload.err_message
            : defaultMessageForStatus(status);
      return new ApiError({
        status,
        message: candidate,
        details: fallbackDetails,
      });
    }
  }

  return new ApiError({
    status,
    message: defaultMessageForStatus(status),
  });
}

export function isApiError(error: unknown): error is ApiError {
  return error instanceof ApiError;
}
