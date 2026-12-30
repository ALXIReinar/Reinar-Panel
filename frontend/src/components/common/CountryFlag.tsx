import { cn } from '@/utils/cn';
import { getCountryName } from '@/utils/countries';
import { Globe } from 'lucide-react';
import type { ReactNode } from 'react';

interface CountryFlagProps {
  code: string | null | undefined;
  className?: string;
}

// Компактные SVG-флаги 3:2 (18x12) вместо системных Unicode-эмодзи,
// которые в Windows/WSL Chrome отображаются как текстовые буквы ("DE", "FI").
function renderFlagPaths(code: string): ReactNode | null {
  switch (code) {
    case 'DE':
      return (
        <>
          <rect width="18" height="4" fill="#111111" />
          <rect y="4" width="18" height="4" fill="#DD0000" />
          <rect y="8" width="18" height="4" fill="#FFCE00" />
        </>
      );
    case 'NL':
      return (
        <>
          <rect width="18" height="4" fill="#AE1C28" />
          <rect y="4" width="18" height="4" fill="#FFFFFF" />
          <rect y="8" width="18" height="4" fill="#21468B" />
        </>
      );
    case 'FI':
      return (
        <>
          <rect width="18" height="12" fill="#FFFFFF" />
          <rect x="5" width="3" height="12" fill="#003580" />
          <rect y="4.5" width="18" height="3" fill="#003580" />
        </>
      );
    case 'US':
      return (
        <>
          <rect width="18" height="12" fill="#B22234" />
          <rect y="1.7" width="18" height="1.5" fill="#FFFFFF" />
          <rect y="4.7" width="18" height="1.5" fill="#FFFFFF" />
          <rect y="7.7" width="18" height="1.5" fill="#FFFFFF" />
          <rect y="10.5" width="18" height="1.5" fill="#FFFFFF" />
          <rect width="8" height="6.5" fill="#3C3B6E" />
        </>
      );
    case 'GB':
      return (
        <>
          <rect width="18" height="12" fill="#012169" />
          <path d="M0,0 L18,12 M18,0 L0,12" stroke="#FFFFFF" strokeWidth="2.4" />
          <path d="M0,0 L18,12 M18,0 L0,12" stroke="#C8102E" strokeWidth="1.2" />
          <rect x="7" width="4" height="12" fill="#FFFFFF" />
          <rect y="4" width="18" height="4" fill="#FFFFFF" />
          <rect x="7.8" width="2.4" height="12" fill="#C8102E" />
          <rect y="4.8" width="18" height="2.4" fill="#C8102E" />
        </>
      );
    case 'FR':
      return (
        <>
          <rect width="6" height="12" fill="#002395" />
          <rect x="6" width="6" height="12" fill="#FFFFFF" />
          <rect x="12" width="6" height="12" fill="#ED2939" />
        </>
      );
    case 'SE':
      return (
        <>
          <rect width="18" height="12" fill="#006AA7" />
          <rect x="5" width="2.6" height="12" fill="#FECC00" />
          <rect y="4.7" width="18" height="2.6" fill="#FECC00" />
        </>
      );
    case 'NO':
      return (
        <>
          <rect width="18" height="12" fill="#BA0C2F" />
          <rect x="4.8" width="3.2" height="12" fill="#FFFFFF" />
          <rect y="4.4" width="18" height="3.2" fill="#FFFFFF" />
          <rect x="5.6" width="1.6" height="12" fill="#00205B" />
          <rect y="5.2" width="18" height="1.6" fill="#00205B" />
        </>
      );
    case 'CH':
      return (
        <>
          <rect width="18" height="12" fill="#D52B1E" />
          <rect x="7.5" y="2.5" width="3" height="7" fill="#FFFFFF" />
          <rect x="5.5" y="4.5" width="7" height="3" fill="#FFFFFF" />
        </>
      );
    case 'AT':
      return (
        <>
          <rect width="18" height="4" fill="#ED2939" />
          <rect y="4" width="18" height="4" fill="#FFFFFF" />
          <rect y="8" width="18" height="4" fill="#ED2939" />
        </>
      );
    case 'PL':
      return (
        <>
          <rect width="18" height="6" fill="#FFFFFF" />
          <rect y="6" width="18" height="6" fill="#DC143C" />
        </>
      );
    case 'CZ':
      return (
        <>
          <rect width="18" height="6" fill="#FFFFFF" />
          <rect y="6" width="18" height="6" fill="#D7141A" />
          <polygon points="0,0 8.5,6 0,12" fill="#11457E" />
        </>
      );
    case 'LT':
      return (
        <>
          <rect width="18" height="4" fill="#FDB913" />
          <rect y="4" width="18" height="4" fill="#006A44" />
          <rect y="8" width="18" height="4" fill="#C1272D" />
        </>
      );
    case 'LV':
      return (
        <>
          <rect width="18" height="12" fill="#9E3039" />
          <rect y="4.8" width="18" height="2.4" fill="#FFFFFF" />
        </>
      );
    case 'EE':
      return (
        <>
          <rect width="18" height="4" fill="#0072CE" />
          <rect y="4" width="18" height="4" fill="#111111" />
          <rect y="8" width="18" height="4" fill="#FFFFFF" />
        </>
      );
    case 'ES':
      return (
        <>
          <rect width="18" height="3" fill="#AA151B" />
          <rect y="3" width="18" height="6" fill="#F1BF00" />
          <rect y="9" width="18" height="3" fill="#AA151B" />
        </>
      );
    case 'IT':
      return (
        <>
          <rect width="6" height="12" fill="#009246" />
          <rect x="6" width="6" height="12" fill="#FFFFFF" />
          <rect x="12" width="6" height="12" fill="#CE2B37" />
        </>
      );
    case 'RO':
      return (
        <>
          <rect width="6" height="12" fill="#002B7F" />
          <rect x="6" width="6" height="12" fill="#FCD116" />
          <rect x="12" width="6" height="12" fill="#CE1126" />
        </>
      );
    case 'BG':
      return (
        <>
          <rect width="18" height="4" fill="#FFFFFF" />
          <rect y="4" width="18" height="4" fill="#00966E" />
          <rect y="8" width="18" height="4" fill="#D62612" />
        </>
      );
    case 'MD':
      return (
        <>
          <rect width="6" height="12" fill="#0046AE" />
          <rect x="6" width="6" height="12" fill="#FFD200" />
          <rect x="12" width="6" height="12" fill="#CC092F" />
          <circle cx="9" cy="6" r="1.4" fill="#7F4F24" />
        </>
      );
    case 'UA':
      return (
        <>
          <rect width="18" height="6" fill="#0057B7" />
          <rect y="6" width="18" height="6" fill="#FFD700" />
        </>
      );
    case 'TR':
      return (
        <>
          <rect width="18" height="12" fill="#E30A17" />
          <circle cx="7.4" cy="6" r="3" fill="#FFFFFF" />
          <circle cx="8.3" cy="6" r="2.4" fill="#E30A17" />
          <circle cx="11.2" cy="6" r="1" fill="#FFFFFF" />
        </>
      );
    case 'KZ':
      return (
        <>
          <rect width="18" height="12" fill="#00AFCA" />
          <circle cx="9" cy="6" r="2.2" fill="#FEC50C" />
        </>
      );
    case 'AE':
      return (
        <>
          <rect x="4.5" width="13.5" height="4" fill="#00732F" />
          <rect x="4.5" y="4" width="13.5" height="4" fill="#FFFFFF" />
          <rect x="4.5" y="8" width="13.5" height="4" fill="#111111" />
          <rect width="4.5" height="12" fill="#FF0000" />
        </>
      );
    case 'IL':
      return (
        <>
          <rect width="18" height="12" fill="#FFFFFF" />
          <rect y="1.5" width="18" height="1.6" fill="#0038B8" />
          <rect y="8.9" width="18" height="1.6" fill="#0038B8" />
          <polygon points="9,4 10.8,7.4 7.2,7.4" fill="none" stroke="#0038B8" strokeWidth="0.8" />
          <polygon points="9,8 10.8,4.6 7.2,4.6" fill="none" stroke="#0038B8" strokeWidth="0.8" />
        </>
      );
    case 'SG':
      return (
        <>
          <rect width="18" height="6" fill="#EF3340" />
          <rect y="6" width="18" height="6" fill="#FFFFFF" />
          <circle cx="4.5" cy="3" r="1.7" fill="#FFFFFF" />
          <circle cx="5.2" cy="3" r="1.4" fill="#EF3340" />
        </>
      );
    case 'JP':
      return (
        <>
          <rect width="18" height="12" fill="#FFFFFF" />
          <circle cx="9" cy="6" r="3.4" fill="#BC002D" />
        </>
      );
    case 'KR':
      return (
        <>
          <rect width="18" height="12" fill="#FFFFFF" />
          <circle cx="9" cy="6" r="2.8" fill="#CD2E3A" />
          <path d="M6.2,6 A2.8,2.8 0 0,0 11.8,6 Z" fill="#0047A0" />
        </>
      );
    case 'HK':
      return (
        <>
          <rect width="18" height="12" fill="#DE2910" />
          <circle cx="9" cy="6" r="2.4" fill="#FFFFFF" />
          <circle cx="9" cy="6" r="0.9" fill="#DE2910" />
        </>
      );
    case 'TW':
      return (
        <>
          <rect width="18" height="12" fill="#FE0000" />
          <rect width="9" height="6" fill="#000095" />
          <circle cx="4.5" cy="3" r="1.6" fill="#FFFFFF" />
        </>
      );
    case 'IN':
      return (
        <>
          <rect width="18" height="4" fill="#FF9933" />
          <rect y="4" width="18" height="4" fill="#FFFFFF" />
          <rect y="8" width="18" height="4" fill="#138808" />
          <circle cx="9" cy="6" r="1.3" fill="none" stroke="#000080" strokeWidth="0.7" />
        </>
      );
    case 'AU':
      return (
        <>
          <rect width="18" height="12" fill="#012169" />
          <rect width="8" height="6" fill="#012169" />
          <rect x="3.2" width="1.6" height="6" fill="#FFFFFF" />
          <rect y="2.2" width="8" height="1.6" fill="#FFFFFF" />
          <rect x="3.6" width="0.8" height="6" fill="#C8102E" />
          <rect y="2.6" width="8" height="0.8" fill="#C8102E" />
          <circle cx="13.5" cy="4" r="0.8" fill="#FFFFFF" />
          <circle cx="14.8" cy="7.5" r="0.8" fill="#FFFFFF" />
          <circle cx="12.2" cy="8.5" r="0.8" fill="#FFFFFF" />
        </>
      );
    case 'CA':
      return (
        <>
          <rect width="4.5" height="12" fill="#FF0000" />
          <rect x="4.5" width="9" height="12" fill="#FFFFFF" />
          <rect x="13.5" width="4.5" height="12" fill="#FF0000" />
          <polygon points="9,3 10.6,6.8 9,8.5 7.4,6.8" fill="#FF0000" />
        </>
      );
    case 'BR':
      return (
        <>
          <rect width="18" height="12" fill="#009C3B" />
          <polygon points="9,1.8 15.8,6 9,10.2 2.2,6" fill="#FFDF00" />
          <circle cx="9" cy="6" r="2.2" fill="#002776" />
        </>
      );
    case 'AR':
      return (
        <>
          <rect width="18" height="4" fill="#74ACDF" />
          <rect y="4" width="18" height="4" fill="#FFFFFF" />
          <rect y="8" width="18" height="4" fill="#74ACDF" />
          <circle cx="9" cy="6" r="1.2" fill="#F6B40E" />
        </>
      );
    case 'ZA':
      return (
        <>
          <rect width="18" height="6" fill="#DE3831" />
          <rect y="6" width="18" height="6" fill="#002395" />
          <polygon points="0,0 7.5,6 0,12" fill="#111111" />
          <path d="M0,1 L7,6 L0,11 M7,6 L18,6" fill="none" stroke="#007A4D" strokeWidth="2.4" />
        </>
      );
    case 'RU':
      return (
        <>
          <rect width="18" height="4" fill="#FFFFFF" />
          <rect y="4" width="18" height="4" fill="#0039A6" />
          <rect y="8" width="18" height="4" fill="#D52B1E" />
        </>
      );
    case 'BY':
      return (
        <>
          <rect width="18" height="8" fill="#C8313E" />
          <rect y="8" width="18" height="4" fill="#4AA657" />
          <rect width="2.4" height="12" fill="#FFFFFF" />
        </>
      );
    case 'GE':
      return (
        <>
          <rect width="18" height="12" fill="#FFFFFF" />
          <rect x="7.8" width="2.4" height="12" fill="#FF0000" />
          <rect y="4.8" width="18" height="2.4" fill="#FF0000" />
        </>
      );
    case 'AM':
      return (
        <>
          <rect width="18" height="4" fill="#D90012" />
          <rect y="4" width="18" height="4" fill="#0033A0" />
          <rect y="8" width="18" height="4" fill="#F2A800" />
        </>
      );
    case 'CY':
      return (
        <>
          <rect width="18" height="12" fill="#FFFFFF" />
          <ellipse cx="9" cy="5.6" rx="3.4" ry="2.2" fill="#D47600" />
        </>
      );
    case 'IE':
      return (
        <>
          <rect width="6" height="12" fill="#169B62" />
          <rect x="6" width="6" height="12" fill="#FFFFFF" />
          <rect x="12" width="6" height="12" fill="#FF883E" />
        </>
      );
    case 'PT':
      return (
        <>
          <rect width="7" height="12" fill="#006600" />
          <rect x="7" width="11" height="12" fill="#FF0000" />
          <circle cx="7" cy="6" r="2.2" fill="#FFCC00" />
        </>
      );
    case 'LU':
      return (
        <>
          <rect width="18" height="4" fill="#EA141D" />
          <rect y="4" width="18" height="4" fill="#FFFFFF" />
          <rect y="8" width="18" height="4" fill="#00A1DE" />
        </>
      );
    default:
      return null;
  }
}

export function CountryFlag({ code, className }: CountryFlagProps) {
  const upper = code?.trim().toUpperCase() ?? '';
  const paths = upper ? renderFlagPaths(upper) : null;
  const label = getCountryName(upper) ?? upper;

  if (!paths) {
    return (
      <Globe
        className={cn('inline-block size-4 shrink-0 text-muted', className)}
        aria-hidden="true"
      />
    );
  }

  return (
    <svg
      viewBox="0 0 18 12"
      width="18"
      height="12"
      role="img"
      aria-label={label}
      className={cn(
        'inline-block h-3.5 w-[21px] shrink-0 rounded-[2px] ring-1 ring-black/15 dark:ring-white/15',
        className,
      )}
    >
      {paths}
    </svg>
  );
}
