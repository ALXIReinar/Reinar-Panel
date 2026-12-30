import { formatRelativeTime, parseUserAgent } from '@/utils/format';
import { describe, expect, it } from 'vitest';

describe('format helpers', () => {
  // Ловит возврат сырого ISO time-only с микросекундами вместо форматированного времени (F-07)
  it('formats time-only ISO string without throwing or returning raw microseconds', () => {
    const out = formatRelativeTime('18:05:01.511774Z');
    expect(out).not.toContain('511774');
    expect(out.length).toBeGreaterThan(0);
  });

  // Ловит поломку распознавания ОС и браузера для Active Sessions (F-18)
  it('parses desktop and mobile user agents into readable labels', () => {
    const mac = parseUserAgent(
      'Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/131.0.0.0 Safari/537.36',
    );
    expect(mac.label).toBe('Chrome 131 · macOS');
    expect(mac.device).toBe('desktop');

    const ios = parseUserAgent(
      'Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 Version/18.1 Mobile/15E148 Safari/604.1',
    );
    expect(ios.label).toBe('Safari 18 · iOS');
    expect(ios.device).toBe('mobile');
  });
});
