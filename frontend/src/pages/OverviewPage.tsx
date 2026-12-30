import { useDashboardSummary } from '@/api/dashboard';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { OverviewActivityTables } from '@/features/overview/OverviewActivityTables';
import { OverviewKpiGrid } from '@/features/overview/OverviewKpiGrid';
import { useQueryClient } from '@tanstack/react-query';
import { RefreshCw } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export default function OverviewPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const summaryQuery = useDashboardSummary();

  function handleRefreshAll() {
    void queryClient.invalidateQueries({ queryKey: ['dashboard'] });
    void queryClient.invalidateQueries({ queryKey: ['users', 'list'] });
    void queryClient.invalidateQueries({ queryKey: ['ops', 'history'] });
    void queryClient.invalidateQueries({ queryKey: ['nodes'] });
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title={t('overview.title')}
        description={t('overview.description')}
        actions={
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={summaryQuery.isFetching}
            onClick={handleRefreshAll}
          >
            <RefreshCw
              className={summaryQuery.isFetching ? 'size-4 animate-spin' : 'size-4'}
              aria-hidden="true"
            />
            {t('common.refresh')}
          </Button>
        }
      />

      {summaryQuery.isError ? (
        <ErrorState
          title={t('overview.errors.summary')}
          message={summaryQuery.error.message}
          onRetry={() => void summaryQuery.refetch()}
        />
      ) : summaryQuery.isPending ? (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {['a', 'b', 'c', 'd', 'e', 'f'].map((k) => (
            <Skeleton key={k} className="h-28 w-full" />
          ))}
        </div>
      ) : (
        <OverviewKpiGrid summary={summaryQuery.data} />
      )}

      <OverviewActivityTables />
    </div>
  );
}
