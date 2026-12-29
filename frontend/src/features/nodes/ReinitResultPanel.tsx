import type { NodeReinitResult, NodeVnodeItem } from '@/api/dto/nodes';
import { isApiError } from '@/api/errors';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { AlertCircle, CheckCircle2, ExternalLink } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

interface ReinitResultPanelProps {
  result: NodeReinitResult | null;
  error: Error | null;
  vnodes: NodeVnodeItem[];
}

export function ReinitResultPanel({ result, error, vnodes }: ReinitResultPanelProps) {
  const { t } = useTranslation();

  if (error) {
    const apiErr = isApiError(error) ? error : null;
    const details = apiErr?.details ?? {};

    if (apiErr?.status === 422) {
      const vnodeId = typeof details.node_proto_id === 'number' ? details.node_proto_id : null;
      const field = typeof details.field === 'string' ? details.field : t('common.unknown');
      const reason = typeof details.reason === 'string' ? details.reason : error.message;
      const matchedVnode =
        vnodeId !== null ? vnodes.find((v) => v.node_proto_id === vnodeId) : null;

      return (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <div className="space-y-1.5 min-w-0">
            <AlertTitle>{t('nodes.drawer.reinit422Title')}</AlertTitle>
            <AlertDescription>{t('nodes.drawer.reinit422Hint')}</AlertDescription>
            <p className="font-mono text-xs text-primary break-words">
              {t('nodes.drawer.reinit422Meta', {
                vnodeId: vnodeId ?? '?',
                field,
                reason,
              })}
            </p>
            {vnodeId !== null ? (
              <div className="flex flex-wrap gap-3 pt-1 text-xs font-medium">
                <Link
                  to={`/vnodes/${vnodeId}`}
                  className="inline-flex items-center gap-1 text-brand-primary hover:underline"
                >
                  {t('nodes.drawer.openVnode')} #{vnodeId}
                  <ExternalLink className="size-3" aria-hidden="true" />
                </Link>
                {matchedVnode && matchedVnode.tmp_id !== null ? (
                  <Link
                    to={`/templates/${matchedVnode.tmp_id}`}
                    className="inline-flex items-center gap-1 text-brand-primary hover:underline"
                  >
                    {t('nodes.drawer.openTemplate', { id: matchedVnode.tmp_id })}
                    <ExternalLink className="size-3" aria-hidden="true" />
                  </Link>
                ) : null}
              </div>
            ) : null}
          </div>
        </Alert>
      );
    }

    if (apiErr?.status === 400 && Array.isArray(details.foreign_node_proto_ids)) {
      return (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <div>
            <AlertTitle>{t('nodes.drawer.reinit400Title')}</AlertTitle>
            <AlertDescription>
              {t('nodes.drawer.reinit400Foreign', {
                ids: details.foreign_node_proto_ids.join(', '),
              })}
            </AlertDescription>
          </div>
        </Alert>
      );
    }

    const extra502 =
      typeof details.err_message === 'string'
        ? details.err_message
        : details.node_client_status !== undefined
          ? `HTTP ${String(details.node_client_status)}: ${JSON.stringify(details.node_client_response ?? '')}`
          : null;

    return (
      <Alert variant="error">
        <AlertCircle className="size-4" aria-hidden="true" />
        <div className="space-y-1">
          <AlertTitle>
            {apiErr?.status === 502 ? t('nodes.drawer.reinit502Title') : t('errors.generic')}
          </AlertTitle>
          <AlertDescription>{error.message}</AlertDescription>
          {extra502 ? (
            <p className="font-mono text-xs text-primary/90 break-all">{extra502}</p>
          ) : null}
        </div>
      </Alert>
    );
  }

  if (!result) {
    return null;
  }

  const regText =
    result.registered.length > 0 ? result.registered.join(', ') : t('nodes.drawer.reinitNone');
  const remText =
    result.removed.length > 0 ? result.removed.join(', ') : t('nodes.drawer.reinitNone');

  return (
    <Alert variant="ok">
      <CheckCircle2 className="size-4" aria-hidden="true" />
      <div className="space-y-1">
        <AlertTitle>{t('nodes.drawer.reinitSuccessTitle')}</AlertTitle>
        <p className="font-mono text-xs text-primary tabular-nums">
          {t('nodes.drawer.reinitRegistered', { ids: regText })}
        </p>
        <p className="font-mono text-xs text-secondary tabular-nums">
          {t('nodes.drawer.reinitRemoved', { ids: remText })}
        </p>
      </div>
    </Alert>
  );
}
