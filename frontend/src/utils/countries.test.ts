import { getCountryFlag, getCountryName } from '@/utils/countries';
import { describe, expect, it } from 'vitest';

describe('countries helpers', () => {
  it('returns emoji flag for valid ISO alpha-2 codes regardless of case', () => {
    expect(getCountryFlag('DE')).toBe('🇩🇪');
    expect(getCountryFlag('fi')).toBe('🇫🇮');
    expect(getCountryFlag('JP')).toBe('🇯🇵');
  });

  it('falls back to globe emoji for missing, invalid, or unknown region codes', () => {
    expect(getCountryFlag(null)).toBe('🌐');
    expect(getCountryFlag('')).toBe('🌐');
    expect(getCountryFlag('USA')).toBe('🌐');
    expect(getCountryFlag('12')).toBe('🌐');
    expect(getCountryFlag('XX')).toBe('🌐');
  });

  it('resolves human-readable country names and trims blank strings to null', () => {
    expect(getCountryName('NL')).toBe('Netherlands');
    expect(getCountryName(null)).toBeNull();
    expect(getCountryName('   ')).toBeNull();
  });
});
