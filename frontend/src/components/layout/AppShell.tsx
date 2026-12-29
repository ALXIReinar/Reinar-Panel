import { useAdminProfile } from '@/api/auth';
import { subscribeUnauthorized } from '@/api/client';
import { isApiError } from '@/api/errors';
import { CommandPalette } from '@/components/common/CommandPalette';
import { ErrorState } from '@/components/common/ErrorState';
import { AppHeader } from '@/components/layout/AppHeader';
import { AppSidebar } from '@/components/layout/AppSidebar';
import { Skeleton } from '@/components/ui/skeleton';
import { useQueryClient } from '@tanstack/react-query';
import { useCallback, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Navigate, Outlet, useLocation, useNavigate } from 'react-router';

const SIDEBAR_STORAGE_KEY = 'reinar-panel-sidebar-collapsed';

function readSidebarState(): boolean {
  try {
    return window.localStorage.getItem(SIDEBAR_STORAGE_KEY) === '1';
  } catch {
    return false;
  }
}

export function AppShell() {
  const { t } = useTranslation();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const profileQuery = useAdminProfile();
  const [collapsed, setCollapsed] = useState<boolean>(readSidebarState);
  const [paletteOpen, setPaletteOpen] = useState(false);

  const handleToggleCollapse = useCallback(() => {
    setCollapsed((prev) => {
      const next = !prev;
      try {
        window.localStorage.setItem(SIDEBAR_STORAGE_KEY, next ? '1' : '0');
      } catch {
        // Игнорируем ошибку записи localStorage
      }
      return next;
    });
  }, []);

  useEffect(() => {
    return subscribeUnauthorized(() => {
      queryClient.clear();
      const target = `${location.pathname}${location.search}`;
      if (location.pathname !== '/login') {
        navigate(`/login?next=${encodeURIComponent(target)}`, { replace: true });
      }
    });
  }, [location.pathname, location.search, navigate, queryClient]);

  if (profileQuery.isPending) {
    return (
      <div className="flex h-full w-full items-center justify-center bg-canvas px-4">
        <div className="flex w-full max-w-xs flex-col items-center gap-3 text-center">
          <Skeleton className="h-8 w-8 rounded-md" />
          <p className="text-sm text-secondary">{t('auth.session.checking')}</p>
        </div>
      </div>
    );
  }

  if (profileQuery.isError) {
    if (isApiError(profileQuery.error) && profileQuery.error.status === 401) {
      const target = `${location.pathname}${location.search}`;
      return <Navigate to={`/login?next=${encodeURIComponent(target)}`} replace />;
    }
    return (
      <div className="flex h-full w-full items-center justify-center bg-canvas p-6">
        <div className="w-full max-w-lg">
          <ErrorState
            message={profileQuery.error.message}
            onRetry={() => void profileQuery.refetch()}
          />
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full w-full overflow-hidden bg-canvas">
      <AppSidebar
        collapsed={collapsed}
        onToggleCollapse={handleToggleCollapse}
        admin={profileQuery.data}
      />
      <div className="flex min-w-0 flex-1 flex-col overflow-hidden">
        <AppHeader onOpenPalette={() => setPaletteOpen(true)} />
        <main className="flex-1 overflow-y-auto px-6 py-6 xl:px-8">
          <div className="mx-auto w-full max-w-[1840px]">
            <Outlet />
          </div>
        </main>
      </div>
      <CommandPalette open={paletteOpen} onOpenChange={setPaletteOpen} />
    </div>
  );
}
