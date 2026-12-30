import { isChunkLoadError, tryReloadForChunkError } from '@/utils/chunkRecovery';
import { describe, expect, it, vi } from 'vitest';

function makeStorage(): Pick<Storage, 'getItem' | 'setItem'> {
  const map = new Map<string, string>();
  return {
    getItem: (k) => map.get(k) ?? null,
    setItem: (k, v) => {
      map.set(k, v);
    },
  };
}

describe('chunkRecovery', () => {
  it('распознаёт ошибки загрузки динамических модулей Vite после пересборки', () => {
    expect(
      isChunkLoadError(
        new TypeError(
          'Failed to fetch dynamically imported module: https://admin.example.ru/assets/CoreConfigEditorPage-CHhxxYV8.js',
        ),
      ),
    ).toBe(true);
    expect(isChunkLoadError(new Error('Importing a module script failed.'))).toBe(true);
    expect(isChunkLoadError(new Error('Regular runtime failure'))).toBe(false);
    expect(isChunkLoadError(null)).toBe(false);
  });

  it('перезагружает страницу один раз и блокирует повтор в течение кулдауна', () => {
    const storage = makeStorage();
    const reload = vi.fn();

    expect(tryReloadForChunkError(10_000, storage, reload)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(1);

    // Повтор через 5с блокируется защитой от цикла
    expect(tryReloadForChunkError(15_000, storage, reload)).toBe(false);
    expect(reload).toHaveBeenCalledTimes(1);

    // После истечения 15с кулдауна снова разрешён
    expect(tryReloadForChunkError(30_000, storage, reload)).toBe(true);
    expect(reload).toHaveBeenCalledTimes(2);
  });
});
