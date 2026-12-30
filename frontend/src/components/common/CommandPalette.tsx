import { useGlobalSearch } from '@/api/search';
import { CountryFlag } from '@/components/common/CountryFlag';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogDescription, DialogTitle } from '@/components/ui/dialog';
import { cn } from '@/utils/cn';
import {
  AlertTriangle,
  Box,
  CreditCard,
  FileCode2,
  History,
  KeyRound,
  Layers,
  LayoutDashboard,
  Loader2,
  Search,
  Server,
  ShieldCheck,
  Terminal,
  Users,
} from 'lucide-react';
import { type ReactNode, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';

interface PaletteEntry {
  id: string;
  group: string;
  label: string;
  flagCode?: string | null;
  subtitle?: string;
  keywords: string;
  icon: ReactNode;
  to: string;
}

interface CommandPaletteProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function CommandPalette({ open, onOpenChange }: CommandPaletteProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [selectedIdx, setSelectedIdx] = useState(0);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const itemRefs = useRef<Map<number, HTMLButtonElement>>(new Map());

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedQuery(query.trim());
    }, 200);
    return () => window.clearTimeout(timer);
  }, [query]);

  // Единый серверный поиск (GET /api/v1/private/search?q=...&limit=5) вместо 5 параллельных списков
  const searchQuery = useGlobalSearch(open ? debouncedQuery : '', 5);

  useEffect(() => {
    function handleKeyDown(e: KeyboardEvent) {
      if ((e.metaKey || e.ctrlKey) && e.code === 'KeyK') {
        e.preventDefault();
        onOpenChange(!open);
      }
    }
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [open, onOpenChange]);

  useEffect(() => {
    if (!open) {
      return;
    }
    setQuery('');
    setDebouncedQuery('');
    setSelectedIdx(0);
    const timer = window.setTimeout(() => inputRef.current?.focus(), 20);
    return () => window.clearTimeout(timer);
  }, [open]);

  const navEntries = useMemo<PaletteEntry[]>(() => {
    const navGroup = t('cmdPalette.groups.navigation');
    return [
      {
        id: 'nav-overview',
        group: navGroup,
        label: t('nav.items.overview'),
        subtitle: '/',
        keywords: 'overview dashboard home ops',
        icon: <LayoutDashboard className="size-4 text-secondary" />,
        to: '/',
      },
      {
        id: 'nav-instances',
        group: navGroup,
        label: t('nav.items.instances'),
        subtitle: '/instances',
        keywords: 'instances vnodes virtual nodes locations protocols',
        icon: <Box className="size-4 text-secondary" />,
        to: '/instances',
      },
      {
        id: 'nav-servers',
        group: navGroup,
        label: t('nav.items.nodes'),
        subtitle: '/nodes',
        keywords: 'servers physical nodes hosts edge',
        icon: <Server className="size-4 text-secondary" />,
        to: '/nodes',
      },
      {
        id: 'nav-templates',
        group: navGroup,
        label: t('nav.items.templates'),
        subtitle: '/templates',
        keywords: 'templates proto xray singbox vless hysteria amneziawg',
        icon: <FileCode2 className="size-4 text-secondary" />,
        to: '/templates',
      },
      {
        id: 'nav-users',
        group: navGroup,
        label: t('nav.items.users'),
        subtitle: '/users',
        keywords: 'users subscribers clients accounts',
        icon: <Users className="size-4 text-secondary" />,
        to: '/users',
      },
      {
        id: 'nav-plans',
        group: navGroup,
        label: t('nav.items.plans'),
        subtitle: '/plans',
        keywords: 'plans tariffs subscriptions offers pricing',
        icon: <CreditCard className="size-4 text-secondary" />,
        to: '/plans',
      },
      {
        id: 'nav-cmd',
        group: navGroup,
        label: t('nav.items.cmdCenter'),
        subtitle: '/cmd-center',
        keywords: 'command center remote shell exec',
        icon: <Terminal className="size-4 text-secondary" />,
        to: '/cmd-center',
      },
      {
        id: 'nav-outbox',
        group: navGroup,
        label: t('nav.items.outbox'),
        subtitle: '/outbox',
        keywords: 'sync queue outbox pending events',
        icon: <Layers className="size-4 text-secondary" />,
        to: '/outbox',
      },
      {
        id: 'nav-history',
        group: navGroup,
        label: t('nav.items.history'),
        subtitle: '/history',
        keywords: 'history logs execution audit',
        icon: <History className="size-4 text-secondary" />,
        to: '/history',
      },
      {
        id: 'nav-whitelist',
        group: navGroup,
        label: t('nav.items.whitelist'),
        subtitle: '/whitelist',
        keywords: 'whitelist allowed commands security',
        icon: <ShieldCheck className="size-4 text-secondary" />,
        to: '/whitelist',
      },
      {
        id: 'nav-seances',
        group: navGroup,
        label: t('nav.items.seances'),
        subtitle: '/seances',
        keywords: 'sessions seances devices admin auth',
        icon: <KeyRound className="size-4 text-secondary" />,
        to: '/seances',
      },
    ];
  }, [t]);

  const filtered = useMemo<PaletteEntry[]>(() => {
    const q = query.trim().toLowerCase();
    const matchedNav = q
      ? navEntries.filter(
          (e) =>
            e.label.toLowerCase().includes(q) ||
            (e.subtitle?.toLowerCase().includes(q) ?? false) ||
            e.keywords.toLowerCase().includes(q),
        )
      : navEntries;

    if (debouncedQuery.length < 2 || !searchQuery.data) {
      return matchedNav;
    }

    const remote: PaletteEntry[] = [];
    const data = searchQuery.data;

    const instGroup = t('cmdPalette.groups.instances');
    for (const vn of data.instances) {
      remote.push({
        id: `vn-${vn.id}`,
        group: instGroup,
        label: vn.title,
        subtitle: `#${vn.id} · ${vn.node_title ?? '—'}${vn.proto_port ? ` · :${vn.proto_port}` : ''}`,
        keywords: '',
        icon: <Box className="size-4 text-brand-primary" />,
        to: `/vnodes/${vn.id}`,
      });
    }

    const srvGroup = t('cmdPalette.groups.servers');
    for (const n of data.nodes) {
      remote.push({
        id: `srv-${n.id}`,
        group: srvGroup,
        label: n.title ?? t('cmdPalette.serverFallback', { id: n.id }),
        flagCode: n.country_code,
        subtitle: n.ip,
        keywords: '',
        icon: <Server className="size-4 text-status-info" />,
        to: `/nodes?server=${n.id}`,
      });
    }

    const userGroup = t('cmdPalette.groups.users');
    for (const u of data.users) {
      remote.push({
        id: `usr-${u.id}`,
        group: userGroup,
        label: u.tg_username ? `@${u.tg_username}` : t('cmdPalette.userFallback', { id: u.id }),
        subtitle: `${t('cmdPalette.userIdLabel', { id: u.id })}${u.tg_id ? ` · tg:${u.tg_id}` : ''}`,
        keywords: '',
        icon: <Users className="size-4 text-status-ok" />,
        to: `/users/${u.id}`,
      });
    }

    const planGroup = t('cmdPalette.groups.plans');
    for (const p of data.plans) {
      remote.push({
        id: `plan-${p.id}`,
        group: planGroup,
        label: p.title,
        subtitle: `#${p.id}`,
        keywords: '',
        icon: <CreditCard className="size-4 text-status-warn" />,
        to: `/plans/${p.id}`,
      });
    }

    const tplGroup = t('cmdPalette.groups.templates');
    for (const tpl of data.templates) {
      remote.push({
        id: `tpl-${tpl.id}`,
        group: tplGroup,
        label: tpl.title,
        subtitle: `#${tpl.id} · ${tpl.core_title}`,
        keywords: '',
        icon: <FileCode2 className="size-4 text-secondary" />,
        to: `/templates/${tpl.id}`,
      });
    }

    return [...matchedNav, ...remote];
  }, [query, debouncedQuery, navEntries, searchQuery.data, t]);

  const activeIdx = filtered.length === 0 ? 0 : Math.min(selectedIdx, filtered.length - 1);

  useEffect(() => {
    const el = itemRefs.current.get(activeIdx);
    el?.scrollIntoView({ block: 'nearest' });
  }, [activeIdx]);

  function selectEntry(entry: PaletteEntry) {
    onOpenChange(false);
    navigate(entry.to);
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setSelectedIdx((i) => Math.min(i + 1, Math.max(0, filtered.length - 1)));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setSelectedIdx((i) => Math.max(i - 1, 0));
    } else if (e.key === 'Enter' && filtered[activeIdx]) {
      e.preventDefault();
      selectEntry(filtered[activeIdx]);
    }
  }

  const trimmedQuery = query.trim();
  const isDebouncing = trimmedQuery.length >= 2 && trimmedQuery !== debouncedQuery;
  const isSearching = searchQuery.isFetching || isDebouncing;

  const grouped = useMemo(() => {
    const map = new Map<string, Array<{ entry: PaletteEntry; flatIdx: number }>>();
    filtered.forEach((entry, flatIdx) => {
      const list = map.get(entry.group) ?? [];
      list.push({ entry, flatIdx });
      map.set(entry.group, list);
    });
    return Array.from(map.entries());
  }, [filtered]);

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl gap-0 overflow-hidden p-0" onKeyDown={handleKeyDown}>
        <DialogTitle className="sr-only">{t('cmdPalette.title')}</DialogTitle>
        <DialogDescription className="sr-only">{t('cmdPalette.placeholder')}</DialogDescription>

        <div className="flex items-center gap-2.5 border-b border-border-subtle py-3 pl-4 pr-11">
          {isSearching ? (
            <Loader2
              className="size-4 shrink-0 animate-spin text-brand-primary"
              aria-hidden="true"
            />
          ) : (
            <Search className="size-4 shrink-0 text-muted" aria-hidden="true" />
          )}
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setSelectedIdx(0);
            }}
            placeholder={t('cmdPalette.placeholder')}
            className="w-full bg-transparent text-sm text-primary placeholder:text-muted focus:outline-none"
          />
          <kbd className="rounded border border-border-subtle bg-elevated px-1.5 py-0.5 text-xs text-muted">
            ESC
          </kbd>
        </div>

        <div className="max-h-[420px] overflow-y-auto p-2">
          {debouncedQuery.length >= 2 && searchQuery.isError ? (
            <div className="mb-2 flex items-center justify-between gap-3 rounded-md border border-status-error/40 bg-status-error-bg/40 px-3 py-2 text-sm text-primary">
              <span className="flex min-w-0 items-center gap-2">
                <AlertTriangle className="size-4 shrink-0 text-status-error" aria-hidden="true" />
                <span className="truncate">
                  {t('cmdPalette.searchError')}: {searchQuery.error.message}
                </span>
              </span>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                onClick={() => void searchQuery.refetch()}
              >
                {t('common.retry')}
              </Button>
            </div>
          ) : null}

          {grouped.length === 0 ? (
            <div className="px-4 py-8 text-center text-sm text-secondary">
              {isSearching
                ? t('common.loading')
                : searchQuery.isError
                  ? null
                  : t('cmdPalette.empty')}
            </div>
          ) : (
            grouped.map(([groupName, groupItems]) => (
              <div key={groupName} className="mb-2 last:mb-0">
                <div className="px-2.5 py-1 text-xs font-medium text-muted">{groupName}</div>
                <div className="space-y-0.5">
                  {groupItems.map(({ entry, flatIdx }) => (
                    <button
                      key={entry.id}
                      ref={(el) => {
                        if (el) itemRefs.current.set(flatIdx, el);
                        else itemRefs.current.delete(flatIdx);
                      }}
                      type="button"
                      onMouseEnter={() => setSelectedIdx(flatIdx)}
                      onClick={() => selectEntry(entry)}
                      className={cn(
                        'flex w-full items-center justify-between gap-3 rounded-md px-2.5 py-2 text-left text-sm transition-colors cursor-pointer',
                        flatIdx === activeIdx
                          ? 'bg-brand-tint text-primary'
                          : 'text-secondary hover:bg-hover hover:text-primary',
                      )}
                    >
                      <span className="flex min-w-0 items-center gap-2.5">
                        {entry.icon}
                        {entry.flagCode !== undefined ? (
                          <CountryFlag code={entry.flagCode} />
                        ) : null}
                        <span className="truncate font-medium text-primary">{entry.label}</span>
                      </span>
                      {entry.subtitle ? (
                        <span className="shrink-0 truncate font-mono text-xs text-muted max-w-[240px]">
                          {entry.subtitle}
                        </span>
                      ) : null}
                    </button>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>

        {trimmedQuery.length < 2 ? (
          <div className="border-t border-border-subtle bg-elevated/40 px-4 py-2 text-xs text-muted">
            {t('cmdPalette.minCharsHint')}
          </div>
        ) : null}
      </DialogContent>
    </Dialog>
  );
}
