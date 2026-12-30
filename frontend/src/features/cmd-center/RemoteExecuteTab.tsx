import { useGlobalVnodes } from '@/api/nodes';
import { useRemoteExecute, useWhitelistAll } from '@/api/ops';
import { ErrorState } from '@/components/common/ErrorState';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Skeleton } from '@/components/ui/skeleton';
import {
  RemoteExecuteResults,
  type TargetExecutionOutcome,
} from '@/features/cmd-center/RemoteExecuteResults';
import {
  isCommandAllowedByWhitelist,
  validateRemoteCommand,
} from '@/features/cmd-center/commandSafety';
import { AlertCircle, AlertTriangle, ExternalLink, Loader2, Play, Terminal } from 'lucide-react';
import { type FormEvent, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useSearchParams } from 'react-router';

const DIAGNOSTIC_PRESETS = [
  { labelKey: 'cmdCenter.presets.xrayStatus', cmd: 'systemctl status xray' },
  { labelKey: 'cmdCenter.presets.xrayLogs', cmd: 'journalctl -u xray -n 30 --no-pager' },
  { labelKey: 'cmdCenter.presets.listeningPorts', cmd: 'ss -tulpn' },
  { labelKey: 'cmdCenter.presets.xrayVersion', cmd: 'xray version' },
  { labelKey: 'cmdCenter.presets.diskUsage', cmd: 'df -h' },
  { labelKey: 'cmdCenter.presets.uptime', cmd: 'uptime' },
] as const;

export function RemoteExecuteTab() {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const initialCmd = searchParams.get('cmd') ?? '';
  const initialVnode = Number(searchParams.get('vnode'));

  const targetsQuery = useGlobalVnodes();
  const whitelistQuery = useWhitelistAll();
  const execMutation = useRemoteExecute();

  const [selectedIds, setSelectedIds] = useState<number[]>(() =>
    Number.isInteger(initialVnode) && initialVnode > 0 ? [initialVnode] : [],
  );
  const [command, setCommand] = useState(initialCmd);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [running, setRunning] = useState(false);
  const [outcomes, setOutcomes] = useState<TargetExecutionOutcome[]>([]);

  const targets = useMemo(
    () => (targetsQuery.data ?? []).filter((item) => Boolean(item.node_private_ip)),
    [targetsQuery.data],
  );
  const whitelist = whitelistQuery.data ?? [];
  const activePresets = useMemo(
    () => whitelist.filter((item) => item.is_active).slice(0, 12),
    [whitelist],
  );

  const wlCheck = useMemo(() => {
    if (!command.trim()) {
      return null;
    }
    return isCommandAllowedByWhitelist(command, whitelist);
  }, [command, whitelist]);

  function toggleTarget(npId: number, checked: boolean) {
    setSelectedIds((prev) => (checked ? [...prev, npId] : prev.filter((id) => id !== npId)));
  }

  async function handleRun(event: FormEvent) {
    event.preventDefault();
    if (running) {
      return;
    }
    setValidationError(null);

    const chosen = targets.filter((item) => selectedIds.includes(item.node_proto_id));
    if (chosen.length === 0) {
      setValidationError(t('cmdCenter.validation.noTargets'));
      return;
    }

    const check = validateRemoteCommand(command);
    if (!check.ok) {
      setValidationError(t(`cmdCenter.validation.${check.code}`));
      return;
    }

    setRunning(true);
    setOutcomes([]);

    const results = await Promise.all(
      chosen.map(async (target): Promise<TargetExecutionOutcome> => {
        try {
          const res = await execMutation.mutateAsync({
            node_proto_id: target.node_proto_id,
            private_ip: target.node_private_ip as string,
            api_port: target.api_port,
            cmd: check.normalized,
          });
          return {
            target,
            ok: res.success,
            timedOut: res.timed_out,
            message: res.message ?? undefined,
            stdout: res.stdout,
            stderr: res.stderr,
          };
        } catch (err) {
          return {
            target,
            ok: false,
            stdout: '',
            stderr: '',
            errorMessage: err instanceof Error ? err.message : t('errors.generic'),
          };
        }
      }),
    );

    setOutcomes(results);
    setRunning(false);
  }

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
        <Card className="lg:col-span-1">
          <CardHeader className="flex flex-row items-center justify-between gap-2 pb-3">
            <CardTitle className="text-sm">{t('cmdCenter.targetsTitle')}</CardTitle>
            <div className="flex gap-1">
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => setSelectedIds(targets.map((item) => item.node_proto_id))}
              >
                {t('cmdCenter.selectAllTargets')}
              </Button>
              <Button
                type="button"
                variant="ghost"
                size="sm"
                className="h-7 px-2 text-xs"
                onClick={() => setSelectedIds([])}
              >
                {t('cmdCenter.clearTargets')}
              </Button>
            </div>
          </CardHeader>
          <CardContent className="space-y-2">
            <p className="text-xs text-secondary">{t('cmdCenter.targetsHint')}</p>
            {targetsQuery.isPending ? (
              <Skeleton className="h-24 w-full" />
            ) : targetsQuery.isError ? (
              <ErrorState
                message={targetsQuery.error.message}
                onRetry={() => void targetsQuery.refetch()}
              />
            ) : targets.length === 0 ? (
              <p className="text-xs text-muted">{t('cmdCenter.noTargets')}</p>
            ) : (
              <div className="max-h-80 space-y-2 overflow-y-auto pr-1">
                {targets.map((item) => {
                  const id = item.node_proto_id;
                  const inputId = `cmd-target-${id}`;
                  const isFailed = item.reg_status === 3;
                  const isPending = item.reg_status === 1;
                  return (
                    <div
                      key={id}
                      className="flex items-start gap-2.5 rounded-md border border-border-subtle bg-elevated/50 px-3 py-2 text-xs hover:bg-hover/60"
                    >
                      <Checkbox
                        id={inputId}
                        checked={selectedIds.includes(id)}
                        onCheckedChange={(val) => toggleTarget(id, val === true)}
                        className="mt-0.5"
                      />
                      <label htmlFor={inputId} className="min-w-0 flex-1 cursor-pointer">
                        <span className="flex items-center justify-between gap-1.5">
                          <span className="truncate font-medium text-primary">
                            #{id} {item.title}
                          </span>
                          {isFailed ? (
                            <StatusBadge variant="error" label={t('vnodes.regStatus.failed')} />
                          ) : isPending ? (
                            <StatusBadge variant="warn" label={t('vnodes.regStatus.pending')} />
                          ) : null}
                        </span>
                        <span className="block truncate font-mono text-muted tabular-nums">
                          {item.node_title ?? `#${item.node_id}`} · {item.node_private_ip}:
                          {item.api_port}
                        </span>
                      </label>
                    </div>
                  );
                })}
              </div>
            )}
          </CardContent>
        </Card>

        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Terminal className="size-4 text-brand-primary" aria-hidden="true" />
              {t('cmdCenter.tabs.remoteExecute')}
            </CardTitle>
            <Button asChild variant="ghost" size="sm">
              <Link to="/history">
                {t('cmdCenter.openHistory')}
                <ExternalLink className="size-3.5" aria-hidden="true" />
              </Link>
            </Button>
          </CardHeader>
          <CardContent className="space-y-4">
            <form onSubmit={handleRun} className="space-y-3" noValidate>
              <div className="space-y-1.5">
                <Label htmlFor="remote-cmd-input">{t('cmdCenter.commandLabel')}</Label>
                <div className="flex gap-2">
                  <Input
                    id="remote-cmd-input"
                    className="font-mono"
                    value={command}
                    placeholder={t('cmdCenter.commandPlaceholder')}
                    invalid={Boolean(validationError)}
                    disabled={running}
                    onChange={(e) => {
                      setCommand(e.target.value);
                      setValidationError(null);
                    }}
                  />
                  <Button type="submit" disabled={running}>
                    {running ? (
                      <Loader2 className="size-4 animate-spin" aria-hidden="true" />
                    ) : (
                      <Play className="size-4" aria-hidden="true" />
                    )}
                    {running
                      ? t('cmdCenter.running')
                      : t('cmdCenter.runCommand', { count: selectedIds.length })}
                  </Button>
                </div>
              </div>

              {validationError ? (
                <Alert variant="error">
                  <AlertCircle className="size-4" aria-hidden="true" />
                  <div>
                    <AlertTitle>{t('errors.validation')}</AlertTitle>
                    <AlertDescription>{validationError}</AlertDescription>
                  </div>
                </Alert>
              ) : null}

              {wlCheck?.whitelistActive && !wlCheck.allowed ? (
                <Alert variant="warn">
                  <AlertTriangle className="size-4" aria-hidden="true" />
                  <div>
                    <AlertTitle>{t('cmdCenter.whitelistWarningTitle')}</AlertTitle>
                    <AlertDescription>
                      {t('cmdCenter.whitelistWarningDescription', { cmd: wlCheck.baseCmd })}
                    </AlertDescription>
                  </div>
                </Alert>
              ) : null}
            </form>

            {/* Готовые диагностические пресеты (B-08, F-17) */}
            <div className="space-y-2 border-t border-border-subtle pt-3">
              <div className="text-xs font-medium text-secondary">
                {t('cmdCenter.quickPresetsTitle')}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {DIAGNOSTIC_PRESETS.map((preset) => (
                  <Button
                    key={preset.cmd}
                    type="button"
                    variant="secondary"
                    size="sm"
                    className="h-7 text-xs"
                    onClick={() => setCommand(preset.cmd)}
                  >
                    {t(preset.labelKey)}
                  </Button>
                ))}
              </div>
            </div>

            <div className="space-y-2 border-t border-border-subtle pt-3">
              <div className="text-xs font-medium text-secondary">
                {t('cmdCenter.presetsTitle')}
              </div>
              <div className="flex flex-wrap gap-1.5">
                {activePresets.map((item) => (
                  <Button
                    key={item.id}
                    type="button"
                    variant="ghost"
                    size="sm"
                    className="h-7 border border-border-subtle font-mono text-xs"
                    onClick={() => setCommand(item.command)}
                  >
                    {item.command}
                  </Button>
                ))}
              </div>
            </div>
          </CardContent>
        </Card>
      </div>

      <RemoteExecuteResults outcomes={outcomes} />
    </div>
  );
}
