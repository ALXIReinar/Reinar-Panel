import { useExecHistoryDetail } from '@/api/ops';
import { CopyButton } from '@/components/common/CopyButton';
import { ErrorState } from '@/components/common/ErrorState';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Skeleton } from '@/components/ui/skeleton';
import { formatDateTime } from '@/utils/format';
import { AlertCircle } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface HistoryRecordDetailsProps {
  recordId: number;
}

export function HistoryRecordDetails({ recordId }: HistoryRecordDetailsProps) {
  const { t } = useTranslation();
  const detailQuery = useExecHistoryDetail(recordId);

  if (detailQuery.isPending) {
    return (
      <div className="space-y-2 p-4">
        <Skeleton className="h-4 w-48" />
        <Skeleton className="h-24 w-full" />
      </div>
    );
  }

  if (detailQuery.isError || !detailQuery.data) {
    return (
      <div className="p-4">
        <ErrorState
          title={t('history.detailError')}
          message={detailQuery.error?.message ?? t('errors.notFound')}
          onRetry={() => void detailQuery.refetch()}
        />
      </div>
    );
  }

  const rec = detailQuery.data;

  return (
    <div className="space-y-3 bg-canvas/70 p-4">
      <div className="flex flex-wrap items-center gap-4 text-xs text-secondary tabular-nums">
        <span>{t('history.updatedAt', { date: formatDateTime(rec.updated_at) })}</span>
        <span>
          {t('history.nodeSuccess', {
            value: rec.node_success === null ? '—' : String(rec.node_success),
          })}
        </span>
      </div>

      {rec.exception_text ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <div className="min-w-0">
            <AlertTitle>{t('history.exceptionText')}</AlertTitle>
            <AlertDescription className="font-mono text-xs whitespace-pre-wrap break-all">
              {rec.exception_text}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
        <div className="space-y-1">
          <div className="flex min-h-7 items-center justify-between">
            <span className="text-xs font-medium text-secondary">{t('history.stdout')}</span>
            {rec.stdout ? <CopyButton value={rec.stdout} compact /> : null}
          </div>
          <pre className="max-h-64 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-primary whitespace-pre-wrap">
            {rec.stdout || t('history.emptyStream')}
          </pre>
        </div>

        <div className="space-y-1">
          <div className="flex min-h-7 items-center justify-between">
            <span className="text-xs font-medium text-secondary">{t('history.stderr')}</span>
            {rec.stderr ? <CopyButton value={rec.stderr} compact /> : null}
          </div>
          <pre
            className={
              rec.stderr
                ? 'max-h-64 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-status-error whitespace-pre-wrap'
                : 'max-h-64 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-muted whitespace-pre-wrap'
            }
          >
            {rec.stderr || t('history.emptyStream')}
          </pre>
        </div>
      </div>
    </div>
  );
}
