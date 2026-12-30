import { RouteErrorBoundary } from '@/components/common/RouteErrorBoundary';
import { AppShell } from '@/components/layout/AppShell';
import { Skeleton } from '@/components/ui/skeleton';
import { type ReactNode, Suspense, lazy } from 'react';
import { createBrowserRouter } from 'react-router';

const LoginPage = lazy(() => import('@/pages/LoginPage'));
const OverviewPage = lazy(() => import('@/pages/OverviewPage'));
const SeancesPage = lazy(() => import('@/pages/SeancesPage'));
const InstancesPage = lazy(() => import('@/pages/InstancesPage'));
const NodesPage = lazy(() => import('@/pages/NodesPage'));
const VnodeDetailPage = lazy(() => import('@/pages/VnodeDetailPage'));
const CoreConfigEditorPage = lazy(() => import('@/pages/CoreConfigEditorPage'));
const CommandCenterPage = lazy(() => import('@/pages/CommandCenterPage'));
const OutboxPage = lazy(() => import('@/pages/OutboxPage'));
const HistoryPage = lazy(() => import('@/pages/HistoryPage'));
const WhitelistPage = lazy(() => import('@/pages/WhitelistPage'));
const TemplatesPage = lazy(() => import('@/pages/TemplatesPage'));
const TemplateDetailPage = lazy(() => import('@/pages/TemplateDetailPage'));
const UsersPage = lazy(() => import('@/pages/UsersPage'));
const UserDetailPage = lazy(() => import('@/pages/UserDetailPage'));
const PlansPage = lazy(() => import('@/pages/PlansPage'));
const PlanDetailPage = lazy(() => import('@/pages/PlanDetailPage'));
const NotFoundPage = lazy(() => import('@/pages/NotFoundPage'));

function PageFallback() {
  return (
    <div className="space-y-4">
      <Skeleton className="h-8 w-56" />
      <Skeleton className="h-32 w-full" />
      <Skeleton className="h-48 w-full" />
    </div>
  );
}

function withSuspense(node: ReactNode) {
  return <Suspense fallback={<PageFallback />}>{node}</Suspense>;
}

export const router = createBrowserRouter([
  {
    path: '/login',
    element: withSuspense(<LoginPage />),
    errorElement: <RouteErrorBoundary />,
  },
  {
    path: '/',
    element: <AppShell />,
    errorElement: <RouteErrorBoundary />,
    children: [
      { index: true, element: withSuspense(<OverviewPage />) },
      { path: 'seances', element: withSuspense(<SeancesPage />) },
      { path: 'instances', element: withSuspense(<InstancesPage />) },
      { path: 'nodes', element: withSuspense(<NodesPage />) },
      { path: 'vnodes/:npId', element: withSuspense(<VnodeDetailPage />) },
      { path: 'vnodes/:npId/config', element: withSuspense(<CoreConfigEditorPage />) },
      { path: 'templates', element: withSuspense(<TemplatesPage />) },
      { path: 'templates/:tmpId', element: withSuspense(<TemplateDetailPage />) },
      { path: 'users', element: withSuspense(<UsersPage />) },
      { path: 'users/:userId', element: withSuspense(<UserDetailPage />) },
      { path: 'plans', element: withSuspense(<PlansPage />) },
      { path: 'plans/:planId', element: withSuspense(<PlanDetailPage />) },
      { path: 'cmd-center', element: withSuspense(<CommandCenterPage />) },
      { path: 'outbox', element: withSuspense(<OutboxPage />) },
      { path: 'history', element: withSuspense(<HistoryPage />) },
      { path: 'whitelist', element: withSuspense(<WhitelistPage />) },
      { path: '*', element: withSuspense(<NotFoundPage />) },
    ],
  },
]);
