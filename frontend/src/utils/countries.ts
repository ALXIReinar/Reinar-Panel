// Справочник стран ISO 3166-1 alpha-2 → эмодзи-флаг и название (дефолт 🌐)

interface CountryOption {
  code: string;
  name: string;
  flag: string;
}

export const COUNTRIES: readonly CountryOption[] = [
  { code: 'DE', name: 'Germany', flag: '🇩🇪' },
  { code: 'NL', name: 'Netherlands', flag: '🇳🇱' },
  { code: 'FI', name: 'Finland', flag: '🇫🇮' },
  { code: 'US', name: 'United States', flag: '🇺🇸' },
  { code: 'GB', name: 'United Kingdom', flag: '🇬🇧' },
  { code: 'FR', name: 'France', flag: '🇫🇷' },
  { code: 'SE', name: 'Sweden', flag: '🇸🇪' },
  { code: 'NO', name: 'Norway', flag: '🇳🇴' },
  { code: 'CH', name: 'Switzerland', flag: '🇨🇭' },
  { code: 'AT', name: 'Austria', flag: '🇦🇹' },
  { code: 'PL', name: 'Poland', flag: '🇵🇱' },
  { code: 'CZ', name: 'Czechia', flag: '🇨🇿' },
  { code: 'LT', name: 'Lithuania', flag: '🇱🇹' },
  { code: 'LV', name: 'Latvia', flag: '🇱🇻' },
  { code: 'EE', name: 'Estonia', flag: '🇪🇪' },
  { code: 'ES', name: 'Spain', flag: '🇪🇸' },
  { code: 'IT', name: 'Italy', flag: '🇮🇹' },
  { code: 'RO', name: 'Romania', flag: '🇷🇴' },
  { code: 'BG', name: 'Bulgaria', flag: '🇧🇬' },
  { code: 'MD', name: 'Moldova', flag: '🇲🇩' },
  { code: 'UA', name: 'Ukraine', flag: '🇺🇦' },
  { code: 'TR', name: 'Turkey', flag: '🇹🇷' },
  { code: 'KZ', name: 'Kazakhstan', flag: '🇰🇿' },
  { code: 'AE', name: 'United Arab Emirates', flag: '🇦🇪' },
  { code: 'IL', name: 'Israel', flag: '🇮🇱' },
  { code: 'SG', name: 'Singapore', flag: '🇸🇬' },
  { code: 'JP', name: 'Japan', flag: '🇯🇵' },
  { code: 'KR', name: 'South Korea', flag: '🇰🇷' },
  { code: 'HK', name: 'Hong Kong', flag: '🇭🇰' },
  { code: 'TW', name: 'Taiwan', flag: '🇹🇼' },
  { code: 'IN', name: 'India', flag: '🇮🇳' },
  { code: 'AU', name: 'Australia', flag: '🇦🇺' },
  { code: 'CA', name: 'Canada', flag: '🇨🇦' },
  { code: 'BR', name: 'Brazil', flag: '🇧🇷' },
  { code: 'AR', name: 'Argentina', flag: '🇦🇷' },
  { code: 'ZA', name: 'South Africa', flag: '🇿🇦' },
  { code: 'RU', name: 'Russia', flag: '🇷🇺' },
  { code: 'BY', name: 'Belarus', flag: '🇧🇾' },
  { code: 'GE', name: 'Georgia', flag: '🇬🇪' },
  { code: 'AM', name: 'Armenia', flag: '🇦🇲' },
  { code: 'CY', name: 'Cyprus', flag: '🇨🇾' },
  { code: 'IE', name: 'Ireland', flag: '🇮🇪' },
  { code: 'PT', name: 'Portugal', flag: '🇵🇹' },
  { code: 'LU', name: 'Luxembourg', flag: '🇱🇺' },
] as const;

const COUNTRY_BY_CODE = new Map<string, CountryOption>(
  COUNTRIES.map((country) => [country.code, country]),
);

const regionDisplayNames =
  typeof Intl !== 'undefined' && typeof Intl.DisplayNames === 'function'
    ? new Intl.DisplayNames(['en'], { type: 'region' })
    : null;

function isKnownIsoRegion(upper: string): boolean {
  if (COUNTRY_BY_CODE.has(upper)) {
    return true;
  }
  if (!regionDisplayNames) {
    return false;
  }
  try {
    const name = regionDisplayNames.of(upper);
    return Boolean(name && name !== upper && name !== 'Unknown Region');
  } catch {
    return false;
  }
}

/** Преобразует ISO 3166-1 alpha-2 в эмодзи-флаг; при отсутствии/невалидном коде возвращает 🌐 */
export function getCountryFlag(code: string | null | undefined): string {
  if (!code) return '🌐';
  const upper = code.trim().toUpperCase();
  if (!/^[A-Z]{2}$/.test(upper)) return '🌐';
  const known = COUNTRY_BY_CODE.get(upper);
  if (known) return known.flag;
  if (!isKnownIsoRegion(upper)) return '🌐';
  const first = upper.codePointAt(0);
  const second = upper.codePointAt(1);
  if (first === undefined || second === undefined) return '🌐';
  return String.fromCodePoint(0x1f1e6 + (first - 65), 0x1f1e6 + (second - 65));
}

export function getCountryName(code: string | null | undefined): string | null {
  if (!code) return null;
  const upper = code.trim().toUpperCase();
  if (!upper) return null;
  const known = COUNTRY_BY_CODE.get(upper);
  if (known) return known.name;
  if (/^[A-Z]{2}$/.test(upper) && regionDisplayNames) {
    try {
      const name = regionDisplayNames.of(upper);
      if (name && name !== 'Unknown Region') return name;
    } catch {
      // игнорируем невалидные коды
    }
  }
  return upper;
}
