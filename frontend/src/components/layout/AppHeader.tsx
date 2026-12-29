import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { useTheme } from '@/utils/theme';
import { ChevronRight, Moon, Search, Sun } from 'lucide-react';
import { Fragment } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useLocation } from 'react-router';

interface Crumb {
  label: string;
  to?: string;
}

interface AppHeaderProps {
  onOpenPalette: () => void;
}

function useBreadcrumbs(): Crumb[] {
  const { pathname, search } = useLocation();
  const { t } = useTranslation();

  if (pathname === '/') {
    return [{ label: t('nav.items.overview') }];
  }

  const segments = pathname.split('/').filter(Boolean);
  const first = segments[0];
  const second = segments[1];
  const third = segments[2];
  const params = new URLSearchParams(search);
  const fromServer = params.get('fromServer');

  switch (first) {
    case 'instances':
      return [{ label: t('nav.items.instances') }];
    case 'nodes':
      return [{ label: t('nav.items.nodes') }];
    case 'vnodes': {
      const crumbs: Crumb[] = fromServer
        ? [
            { label: t('nav.items.nodes'), to: `/nodes?server=${fromServer}` },
            { label: t('nav.items.instances'), to: '/instances' },
          ]
        : [{ label: t('nav.items.instances'), to: '/instances' }];
      if (second) {
        crumbs.push({
          label: t('nav.breadcrumbs.vnodeDetail', { id: second }),
          to: third
            ? `/vnodes/${second}${fromServer ? `?fromServer=${fromServer}` : ''}`
            : undefined,
        });
      }
      if (third === 'config') {
        crumbs.push({ label: t('nav.breadcrumbs.vnodeConfig') });
      }
      return crumbs;
    }
    case 'templates':
      if (second) {
        return [
          { label: t('nav.items.templates'), to: '/templates' },
          { label: t('nav.breadcrumbs.templateDetail', { id: second }) },
        ];
      }
      return [{ label: t('nav.items.templates') }];
    case 'users':
      if (second) {
        return [
          { label: t('nav.items.users'), to: '/users' },
          { label: t('nav.breadcrumbs.userDetail', { id: second }) },
        ];
      }
      return [{ label: t('nav.items.users') }];
    case 'plans':
      if (second) {
        return [
          { label: t('nav.items.plans'), to: '/plans' },
          { label: t('nav.breadcrumbs.planDetail', { id: second }) },
        ];
      }
      return [{ label: t('nav.items.plans') }];
    case 'cmd-center':
      return [{ label: t('nav.items.cmdCenter') }];
    case 'outbox':
      return [{ label: t('nav.items.outbox') }];
    case 'history':
      return [{ label: t('nav.items.history') }];
    case 'whitelist':
      return [{ label: t('nav.items.whitelist') }];
    case 'seances':
      return [{ label: t('nav.items.seances') }];
    default:
      return [{ label: t('nav.items.overview'), to: '/' }];
  }
}

export function AppHeader({ onOpenPalette }: AppHeaderProps) {
  const { t } = useTranslation();
  const { theme, toggleTheme } = useTheme();
  const crumbs = useBreadcrumbs();

  const nextThemeLabel = theme === 'dark' ? t('theme.switchToLight') : t('theme.switchToDark');

  return (
    <header className="flex h-14 shrink-0 items-center justify-between gap-4 border-b border-border-subtle bg-surface/90 px-6">
      <nav
        aria-label={t('nav.breadcrumbs.ariaLabel')}
        className="flex min-w-0 items-center gap-1.5 text-sm"
      >
        {crumbs.map((crumb, idx) => (
          <Fragment key={`${crumb.label}-${idx}`}>
            {idx > 0 ? (
              <ChevronRight className="size-3.5 shrink-0 text-muted" aria-hidden="true" />
            ) : null}
            {crumb.to ? (
              <Link
                to={crumb.to}
                className="truncate rounded px-1 py-0.5 text-secondary transition-colors hover:bg-hover hover:text-primary"
              >
                {crumb.label}
              </Link>
            ) : (
              <span className="truncate font-medium text-primary">{crumb.label}</span>
            )}
          </Fragment>
        ))}
      </nav>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onOpenPalette}
          className="flex h-8 items-center gap-2 rounded-md border border-border-subtle bg-elevated/80 px-2.5 text-xs text-secondary transition-colors hover:border-border-strong hover:text-primary cursor-pointer"
        >
          <Search className="size-3.5 text-muted" aria-hidden="true" />
          <span className="hidden sm:inline">{t('cmdPalette.trigger')}</span>
          <kbd className="rounded border border-border-subtle bg-surface px-1.5 py-0.5 font-mono text-xs text-muted">
            Ctrl+K
          </kbd>
        </button>

        <Tooltip>
          <TooltipTrigger asChild>
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={toggleTheme}
              aria-label={nextThemeLabel}
              className="gap-1.5 text-xs text-secondary hover:text-primary"
            >
              {theme === 'dark' ? (
                <>
                  <Sun className="size-4" aria-hidden="true" />
                  <span>{t('theme.light')}</span>
                </>
              ) : (
                <>
                  <Moon className="size-4" aria-hidden="true" />
                  <span>{t('theme.dark')}</span>
                </>
              )}
            </Button>
          </TooltipTrigger>
          <TooltipContent side="bottom">{nextThemeLabel}</TooltipContent>
        </Tooltip>
      </div>
    </header>
  );
}
