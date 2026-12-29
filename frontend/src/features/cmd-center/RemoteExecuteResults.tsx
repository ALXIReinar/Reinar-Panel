import type { GlobalVNodeItem } from '@/api/nodes';
import { CopyButton } from '@/components/common/CopyButton';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { AlertCircle, Clock } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export interface TargetExecutionOutcome {
  target: GlobalVNodeItem;
  ok: boolean;
  timedOut?: boolean;
  message?: string;
  stdout: string;
  stderr: string;
  errorMessage?: string;
}

export function RemoteExecuteResults({ outcomes }: { outcomes: TargetExecutionOutcome[] }) {
  const { t } = useTranslation();

  if (outcomes.length === 0) {
    return null;
  }

  return (
    <div className="space-y-3">
      <h2 className="text-sm font-semibold text-primary">{t('cmdCenter.output.title')}</h2>
      {outcomes.map((item) => {
        const copyPayload =
          [item.stdout, item.stderr].filter(Boolean).join('\n--- stderr ---\n') ||
          item.message ||
          item.errorMessage ||
          '';
        return (
          <Card key={item.target.node_proto_id}>
            <CardHeader className="flex flex-row items-center justify-between gap-2 py-3">
              <div className="flex flex-wrap items-center gap-2 min-w-0">
                {item.timedOut ? (
                  <StatusBadge
                    variant="warn"
                    label={t('cmdCenter.timedOutBadge')}
                    icon={<Clock className="size-3.5" aria-hidden="true" />}
                  />
                ) : (
                  <StatusBadge
                    variant={item.ok ? 'ok' : 'error'}
                    label={item.ok ? t('cmdCenter.output.success') : t('cmdCenter.output.failed')}
                  />
                )}
                <span className="truncate text-sm font-semibold text-primary">
                  {item.target.title}
                </span>
                <span className="font-mono text-xs text-muted tabular-nums">
                  ({item.target.node_private_ip}:{item.target.api_port})
                </span>
              </div>
              <CopyButton value={copyPayload} />
            </CardHeader>
            <CardContent className="space-y-3 pt-0">
              {item.timedOut && item.message ? (
                <Alert variant="warn">
                  <Clock className="size-4" aria-hidden="true" />
                  <AlertDescription className="text-sm">{item.message}</AlertDescription>
                </Alert>
              ) : !item.ok && item.message && !item.errorMessage ? (
                <Alert variant="error">
                  <AlertCircle className="size-4" aria-hidden="true" />
                  <AlertDescription className="text-sm">{item.message}</AlertDescription>
                </Alert>
              ) : null}
              {item.errorMessage ? (
                <Alert variant="error">
                  <AlertCircle className="size-4" aria-hidden="true" />
                  <AlertDescription>{item.errorMessage}</AlertDescription>
                </Alert>
              ) : (
                <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                  <div className="space-y-1">
                    <div className="text-xs font-medium text-secondary">
                      {t('cmdCenter.output.stdout')}
                    </div>
                    <pre className="max-h-56 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-primary whitespace-pre-wrap">
                      {item.stdout || t('cmdCenter.output.emptyStream')}
                    </pre>
                  </div>
                  <div className="space-y-1">
                    <div className="text-xs font-medium text-secondary">
                      {t('cmdCenter.output.stderr')}
                    </div>
                    <pre
                      className={
                        item.stderr
                          ? 'max-h-56 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-status-error whitespace-pre-wrap'
                          : 'max-h-56 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-muted whitespace-pre-wrap'
                      }
                    >
                      {item.stderr || t('cmdCenter.output.emptyStream')}
                    </pre>
                  </div>
                </div>
              )}
            </CardContent>
          </Card>
        );
      })}
    </div>
  );
}
