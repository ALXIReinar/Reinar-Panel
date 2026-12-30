import { ApiError, normalizeApiError } from '@/api/errors';
import type { paths } from '@/api/schema';
import createClient, { type Middleware } from 'openapi-fetch';
import type { z } from 'zod';

type UnauthorizedListener = () => void;

const unauthorizedListeners = new Set<UnauthorizedListener>();

export function subscribeUnauthorized(listener: UnauthorizedListener): () => void {
  unauthorizedListeners.add(listener);
  return () => {
    unauthorizedListeners.delete(listener);
  };
}

function notifyUnauthorized(): void {
  for (const listener of unauthorizedListeners) {
    listener();
  }
}

const authRedirectMiddleware: Middleware = {
  async onResponse({ request, response }) {
    if (response.status === 401 && request.url.includes('/api/v1/private/')) {
      notifyUnauthorized();
    }
    return response;
  },
};

export const apiClient = createClient<paths>({
  baseUrl: '',
  credentials: 'include',
});

apiClient.use(authRedirectMiddleware);

interface OpenApiCallResult<TData = unknown> {
  data?: TData;
  error?: unknown;
  response: Response;
}

export function unwrapData<T>(result: OpenApiCallResult<T>): T {
  if (!result.response.ok || result.error !== undefined) {
    throw normalizeApiError(result.response.status, result.error);
  }
  if (result.data === undefined) {
    throw new ApiError({
      status: result.response.status,
      message: 'Empty API response body',
    });
  }
  return result.data;
}

export function unwrapApiResponse<S extends z.ZodTypeAny>(
  result: OpenApiCallResult,
  schema: S,
): z.output<S> {
  if (!result.response.ok || result.error !== undefined) {
    throw normalizeApiError(result.response.status, result.error);
  }
  const parsed = schema.safeParse(result.data);
  if (!parsed.success) {
    throw new ApiError({
      status: result.response.status,
      message: `Unexpected API response format: ${parsed.error.issues[0]?.message ?? 'schema mismatch'}`,
      details: { issues: parsed.error.issues },
    });
  }
  return parsed.data;
}
