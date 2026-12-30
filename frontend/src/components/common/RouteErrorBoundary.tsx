import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { isChunkLoadError, tryReloadForChunkError } from '@/utils/chunkRecovery';
import { AlertTriangle, Home, RefreshCw } from 'lucide-react';
import { useEffect } from 'react';
import { useTranslation } from 'react-i18next';
import { isRouteErrorResponse, useRouteError } from 'react-router';

function formatRouteError(error: unknown, fallback: string): string {
  if (isRouteErrorResponse(error)) {
    return `${error.status} ${error.statusText}`.trim() || fallback;
  }
  if (error instanceof Error && error.message) {
    return error.message;
  }
  return fallback;
}

export function RouteErrorBoundary() {
  const { t } = useTranslation();
  const error = useRouteError();
  const chunkError = isChunkLoadError(error);

  useEffect(() => {
    if (chunkError) {
      tryReloadForChunkError();
    }
  }, [chunkError]);

  const detail = formatRouteError(error, t('errors.generic'));

  return (
    <div className="flex min-h-screen w-full items-center justify-center bg-canvas px-4 py-10">
      <Card className="w-full max-w-lg border-border-strong/70">
        <CardHeader>
          <div className="flex items-center gap-2.5 text-status-error">
            <AlertTriangle className="size-5 shrink-0" aria-hidden="true" />
            <CardTitle className="text-lg">
              {chunkError ? t('errors.boundary.chunkTitle') : t('errors.boundary.title')}
            </CardTitle>
          </div>
          <CardDescription>
            {chunkError ? t('errors.boundary.chunkDescription') : t('errors.boundary.description')}
          </CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="rounded-md border border-border-subtle bg-elevated px-3 py-2 font-mono text-xs text-secondary break-all">
            {detail}
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <Button type="button" size="sm" onClick={() => window.location.reload()}>
              <RefreshCw className="size-4" aria-hidden="true" />
              {t('errors.boundary.reload')}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => {
                window.location.assign('/');
              }}
            >
              <Home className="size-4" aria-hidden="true" />
              {t('errors.boundary.goHome')}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
