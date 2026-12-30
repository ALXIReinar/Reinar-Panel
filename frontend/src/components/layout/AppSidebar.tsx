import { useLogout } from '@/api/auth';
import type { AdminInfo } from '@/api/dto/auth';
import { SIDEBAR_GROUPS } from '@/components/layout/navConfig';
import { Separator } from '@/components/ui/separator';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { cn } from '@/utils/cn';
import { formatDate } from '@/utils/format';
import { KeyRound, LogOut, PanelLeftClose, PanelLeftOpen, Shield } from 'lucide-react';
import type { ReactNode } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, NavLink, useLocation, useNavigate } from 'react-router';
import { toast } from 'sonner';

interface AppSidebarProps {
  collapsed: boolean;
  onToggleCollapse: () => void;
  admin: AdminInfo;
}

function MaybeTooltip({
  show,
  label,
  children,
}: {
  show: boolean;
  label: string;
  children: ReactNode;
}) {
  if (!show) {
    return <>{children}</>;
  }
  return (
    <Tooltip>
      <TooltipTrigger asChild>{children}</TooltipTrigger>
      <TooltipContent side="right">{label}</TooltipContent>
    </Tooltip>
  );
}

export function AppSidebar({ collapsed, onToggleCollapse, admin }: AppSidebarProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const location = useLocation();
  const logout = useLogout();

  async function handleLogout() {
    try {
      await logout.mutateAsync();
      toast.success(t('auth.logout.success'), { duration: 3000 });
    } catch {
      toast.error(t('auth.logout.error'), { duration: 5000 });
    } finally {
      navigate('/login', { replace: true });
    }
  }

  function isPathActive(to: string, end?: boolean): boolean {
    if (end || to === '/') {
      return location.pathname === '/';
    }
    if (to === '/instances' && location.pathname.startsWith('/vnodes')) {
      return true;
    }
    return location.pathname === to || location.pathname.startsWith(`${to}/`);
  }

  const sessionsActive = isPathActive('/seances');

  return (
    <aside
      aria-label={t('nav.sidebar.ariaLabel')}
      className={cn(
        'flex h-full shrink-0 flex-col border-r border-border-subtle bg-surface transition-[width] duration-150',
        collapsed ? 'w-[60px]' : 'w-[228px]',
      )}
    >
      {/* Кликабельный логотип — возвращает на главную (H-02) */}
      <Link
        to="/"
        className={cn(
          'flex h-14 shrink-0 items-center border-b border-border-subtle transition-colors hover:bg-hover/60',
          collapsed ? 'justify-center px-2' : 'gap-2.5 px-4',
        )}
        aria-label={t('app.name')}
      >
        <div className="flex size-8 shrink-0 items-center justify-center rounded-md bg-brand-primary text-brand-on-primary">
          <Shield className="size-4" aria-hidden="true" />
        </div>
        {!collapsed ? (
          <div className="min-w-0 leading-tight">
            <div className="truncate text-sm font-semibold tracking-tight text-primary">
              {t('app.name')}
            </div>
            <div className="truncate text-xs text-muted">{t('app.subtitle')}</div>
          </div>
        ) : null}
      </Link>

      {/* Навигация по 4 группам */}
      <nav className="flex-1 overflow-y-auto px-2 py-3 space-y-4">
        {SIDEBAR_GROUPS.map((group, groupIdx) => (
          <div key={group.id} className="space-y-1">
            {!collapsed ? (
              <div className="px-2.5 pb-1 text-xs font-medium tracking-wide text-muted">
                {t(group.labelKey)}
              </div>
            ) : groupIdx > 0 ? (
              <Separator className="my-2" />
            ) : null}
            {group.items.map((item) => {
              const Icon = item.icon;
              const label = t(item.labelKey);
              const active = isPathActive(item.to, item.end);
              return (
                <MaybeTooltip key={item.to} show={collapsed} label={label}>
                  <NavLink
                    to={item.to}
                    end={item.end}
                    aria-label={collapsed ? label : undefined}
                    className={cn(
                      'relative flex h-9 w-full items-center rounded-md text-sm transition-colors',
                      collapsed ? 'justify-center px-0' : 'gap-2.5 px-2.5',
                      active
                        ? 'bg-brand-tint font-medium text-primary'
                        : 'text-secondary hover:bg-hover hover:text-primary',
                    )}
                  >
                    {active ? (
                      <span
                        aria-hidden="true"
                        className="absolute inset-y-1.5 left-0 w-[3px] rounded-r bg-brand-primary"
                      />
                    ) : null}
                    <Icon
                      className={cn(
                        'size-4 shrink-0',
                        active ? 'text-brand-primary' : 'text-secondary',
                      )}
                      aria-hidden="true"
                    />
                    {!collapsed ? <span className="truncate">{label}</span> : null}
                  </NavLink>
                </MaybeTooltip>
              );
            })}
          </div>
        ))}
      </nav>

      {/* Кнопка сворачивания НАД блоком аккаунта, чтобы нельзя было случайно нажать Log out (H-01) */}
      <div className="shrink-0 border-t border-border-subtle p-2 space-y-1">
        <MaybeTooltip
          show={collapsed}
          label={collapsed ? t('nav.sidebar.expand') : t('nav.sidebar.collapse')}
        >
          <button
            type="button"
            onClick={onToggleCollapse}
            aria-label={collapsed ? t('nav.sidebar.expand') : t('nav.sidebar.collapse')}
            className={cn(
              'flex h-8 w-full items-center rounded-md text-xs font-medium text-secondary transition-colors hover:bg-hover hover:text-primary cursor-pointer',
              collapsed ? 'justify-center px-0' : 'gap-2.5 px-2.5',
            )}
          >
            {collapsed ? (
              <PanelLeftOpen className="size-4 shrink-0" aria-hidden="true" />
            ) : (
              <>
                <PanelLeftClose className="size-4 shrink-0" aria-hidden="true" />
                <span className="truncate">{t('nav.sidebar.collapse')}</span>
              </>
            )}
          </button>
        </MaybeTooltip>

        <Separator className="my-1" />

        {!collapsed ? (
          <div className="rounded-md bg-elevated/60 px-2.5 py-2 mb-1">
            <div className="truncate text-sm font-medium text-primary">{admin.login}</div>
            <div className="truncate text-xs text-muted tabular-nums">
              {t('nav.sidebar.registered', { date: formatDate(admin.date_register) })}
            </div>
          </div>
        ) : null}

        <MaybeTooltip show={collapsed} label={t('nav.sidebar.sessions')}>
          <NavLink
            to="/seances"
            aria-label={collapsed ? t('nav.sidebar.sessions') : undefined}
            className={cn(
              'relative flex h-8 w-full items-center rounded-md text-xs font-medium transition-colors',
              collapsed ? 'justify-center px-0' : 'gap-2.5 px-2.5',
              sessionsActive
                ? 'bg-brand-tint text-primary'
                : 'text-secondary hover:bg-hover hover:text-primary',
            )}
          >
            {sessionsActive ? (
              <span
                aria-hidden="true"
                className="absolute inset-y-1 left-0 w-[3px] rounded-r bg-brand-primary"
              />
            ) : null}
            <KeyRound
              className={cn(
                'size-4 shrink-0',
                sessionsActive ? 'text-brand-primary' : 'text-secondary',
              )}
              aria-hidden="true"
            />
            {!collapsed ? <span className="truncate">{t('nav.sidebar.sessions')}</span> : null}
          </NavLink>
        </MaybeTooltip>

        <MaybeTooltip show={collapsed} label={t('nav.sidebar.logout')}>
          <button
            type="button"
            disabled={logout.isPending}
            onClick={handleLogout}
            aria-label={collapsed ? t('nav.sidebar.logout') : undefined}
            className={cn(
              'flex h-8 w-full items-center rounded-md text-xs font-medium text-secondary transition-colors hover:bg-hover hover:text-status-error disabled:opacity-50 cursor-pointer',
              collapsed ? 'justify-center px-0' : 'gap-2.5 px-2.5',
            )}
          >
            <LogOut className="size-4 shrink-0" aria-hidden="true" />
            {!collapsed ? <span className="truncate">{t('nav.sidebar.logout')}</span> : null}
          </button>
        </MaybeTooltip>
      </div>
    </aside>
  );
}
