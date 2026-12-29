const dateTimeFormatter = new Intl.DateTimeFormat('en-US', {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

const dateFormatter = new Intl.DateTimeFormat('en-US', {
  year: 'numeric',
  month: 'short',
  day: '2-digit',
});

const shortDateTimeFormatter = new Intl.DateTimeFormat('en-US', {
  month: 'short',
  day: '2-digit',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

function parseTimestamp(value: string | null | undefined): Date | null {
  if (!value) {
    return null;
  }
  const trimmed = value.trim();
  // Обработка сырого time-only ISO вида "18:05:01.511774Z" из PostgreSQL timetz
  if (/^\d{2}:\d{2}:\d{2}(\.\d+)?(Z|[+-]\d{2}:?\d{2})?$/i.test(trimmed)) {
    const todayIso = new Date().toISOString().slice(0, 10);
    const parsed = new Date(`${todayIso}T${trimmed}`);
    return Number.isNaN(parsed.getTime()) ? null : parsed;
  }
  const date = new Date(trimmed);
  return Number.isNaN(date.getTime()) ? null : date;
}

export function formatDateTime(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = parseTimestamp(value);
  if (!date) {
    return value;
  }
  return dateTimeFormatter.format(date);
}

export function formatRelativeTime(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = parseTimestamp(value);
  if (!date) {
    return value;
  }
  const diffSec = Math.round((Date.now() - date.getTime()) / 1000);
  if (diffSec < 0) {
    return shortDateTimeFormatter.format(date);
  }
  if (diffSec < 60) {
    return 'Just now';
  }
  const diffMin = Math.floor(diffSec / 60);
  if (diffMin < 60) {
    return `${diffMin}m ago`;
  }
  const diffHrs = Math.floor(diffMin / 60);
  if (diffHrs < 24) {
    return `${diffHrs}h ago`;
  }
  const diffDays = Math.floor(diffHrs / 24);
  if (diffDays < 7) {
    return `${diffDays}d ago`;
  }
  return shortDateTimeFormatter.format(date);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) {
    return '—';
  }
  const date = parseTimestamp(value);
  if (!date) {
    return value;
  }
  return dateFormatter.format(date);
}

const numberFormatter = new Intl.NumberFormat('en-US');

export function formatNumber(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) {
    return '0';
  }
  return numberFormatter.format(value);
}

export function formatTrafficMb(mb: number | null | undefined): string {
  if (mb === null || mb === undefined || Number.isNaN(mb)) {
    return '—';
  }
  if (mb >= 1024 * 1024) {
    return `${(mb / (1024 * 1024)).toFixed(2)} TB`;
  }
  if (mb >= 1024) {
    return `${(mb / 1024).toFixed(2)} GB`;
  }
  return `${Math.round(mb)} MB`;
}

export function formatKopecks(kopecks: number | null | undefined): string {
  if (kopecks === null || kopecks === undefined || Number.isNaN(kopecks)) {
    return '—';
  }
  return `${(kopecks / 100).toFixed(2)} RUB`;
}

interface ParsedUserAgent {
  browser: string;
  os: string;
  device: 'desktop' | 'mobile' | 'unknown';
  label: string;
}

export function parseUserAgent(raw: string | null | undefined): ParsedUserAgent {
  if (!raw) {
    return {
      browser: 'Unknown browser',
      os: 'Unknown OS',
      device: 'unknown',
      label: 'Unknown device',
    };
  }
  let os = 'Unknown OS';
  let device: 'desktop' | 'mobile' | 'unknown' = 'desktop';
  if (/iPhone|iPad|iPod/i.test(raw)) {
    os = 'iOS';
    device = 'mobile';
  } else if (/Android/i.test(raw)) {
    os = 'Android';
    device = 'mobile';
  } else if (/Mac OS X|Macintosh/i.test(raw)) {
    os = 'macOS';
  } else if (/Windows NT/i.test(raw)) {
    os = 'Windows';
  } else if (/Ubuntu/i.test(raw)) {
    os = 'Ubuntu';
  } else if (/Linux/i.test(raw)) {
    os = 'Linux';
  }

  let browser = 'Browser';
  const edge = raw.match(/Edg\/(\d+)/);
  const firefox = raw.match(/Firefox\/(\d+)/);
  const headless = raw.match(/HeadlessChrome\/(\d+)/);
  const chrome = raw.match(/Chrome\/(\d+)/);
  const safari = raw.match(/Version\/(\d+).+Safari\//);
  if (edge) {
    browser = `Edge ${edge[1]}`;
  } else if (firefox) {
    browser = `Firefox ${firefox[1]}`;
  } else if (headless) {
    browser = `Chrome ${headless[1]} (Headless)`;
  } else if (chrome) {
    browser = `Chrome ${chrome[1]}`;
  } else if (safari) {
    browser = `Safari ${safari[1]}`;
  }

  return { browser, os, device, label: `${browser} · ${os}` };
}
