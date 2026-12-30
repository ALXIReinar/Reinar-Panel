const CHUNK_RELOAD_STORAGE_KEY = 'reinar_chunk_reload_at';
const CHUNK_RELOAD_COOLDOWN_MS = 15_000;

const CHUNK_ERROR_PATTERNS = [
  'failed to fetch dynamically imported module',
  'importing a module script failed',
  'error loading dynamically imported module',
  'loading chunk',
  'chunkloaderror',
] as const;

export function isChunkLoadError(error: unknown): boolean {
  if (!error) return false;
  const message =
    error instanceof Error
      ? `${error.name} ${error.message}`
      : typeof error === 'string'
        ? error
        : typeof error === 'object' && 'message' in error
          ? String((error as { message: unknown }).message)
          : '';
  const lower = message.toLowerCase();
  return CHUNK_ERROR_PATTERNS.some((pattern) => lower.includes(pattern));
}

/**
 * Однократно перезагружает страницу при рассинхроне хэшей Vite-чанков после деплоя.
 * Кулдаун в sessionStorage исключает бесконечный цикл перезагрузок.
 */
export function tryReloadForChunkError(
  now: number = Date.now(),
  storage: Pick<Storage, 'getItem' | 'setItem'> | null = typeof window !== 'undefined'
    ? window.sessionStorage
    : null,
  reload: () => void = () => window.location.reload(),
): boolean {
  try {
    const raw = storage?.getItem(CHUNK_RELOAD_STORAGE_KEY);
    const last = raw ? Number(raw) : 0;
    if (Number.isFinite(last) && last > 0 && now - last < CHUNK_RELOAD_COOLDOWN_MS) {
      return false;
    }
    storage?.setItem(CHUNK_RELOAD_STORAGE_KEY, String(now));
  } catch {
    // Если sessionStorage недоступен (например, приватный режим), не уходим в цикл
    return false;
  }
  reload();
  return true;
}
