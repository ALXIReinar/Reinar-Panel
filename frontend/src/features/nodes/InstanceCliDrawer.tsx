import type { VnodeDetail } from '@/api/dto/nodes';
import type { RemoteExecuteResult } from '@/api/dto/ops';
import { useRemoteExecute } from '@/api/ops';
import { useTemplateDetail } from '@/api/templates';
import { CopyButton } from '@/components/common/CopyButton';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetBody,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { resolveCliCommand } from '@/features/nodes/cliCmdHelpers';
import { AlertTriangle, Play, Terminal } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface InstanceCliDrawerProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  npId: number;
  vnode: VnodeDetail;
}

interface CliCmdItem {
  title: string;
  cmd: string;
}

function extractCliCommands(raw: unknown): CliCmdItem[] {
  if (!raw || typeof raw !== 'object') return [];
  const rec = raw as Record<string, unknown>;
  const list = Array.isArray(rec.commands) ? rec.commands : Array.isArray(raw) ? raw : [];
  const items: CliCmdItem[] = [];
  for (const entry of list) {
    if (entry && typeof entry === 'object') {
      const obj = entry as Record<string, unknown>;
      const cmd =
        typeof obj.cmd === 'string' ? obj.cmd : typeof obj.command === 'string' ? obj.command : '';
      const title = typeof obj.title === 'string' && obj.title.trim() ? obj.title : cmd;
      if (cmd.trim()) {
        items.push({ title, cmd: cmd.trim() });
      }
    } else if (typeof entry === 'string' && entry.trim()) {
      items.push({ title: entry.trim(), cmd: entry.trim() });
    }
  }
  return items;
}

export function InstanceCliDrawer({ open, onOpenChange, npId, vnode }: InstanceCliDrawerProps) {
  const { t } = useTranslation();
  const templateQuery = useTemplateDetail(open ? vnode.tmp_id : null);
  const remoteExec = useRemoteExecute();
  const [runningCmd, setRunningCmd] = useState<string | null>(null);
  const [lastResult, setLastResult] = useState<{ cmd: string; res: RemoteExecuteResult } | null>(
    null,
  );

  const templateCommands = extractCliCommands(templateQuery.data?.cli_cmds);
  const commands: CliCmdItem[] = [
    ...(vnode.reload_core_command
      ? [{ title: t('vnodes.form.reloadCmdLabel'), cmd: vnode.reload_core_command }]
      : []),
    ...(vnode.metrics_command
      ? [{ title: t('vnodes.form.metricsCmdLabel'), cmd: vnode.metrics_command }]
      : []),
    ...templateCommands,
  ];

  async function runCmd(cmd: string) {
    if (!vnode.private_ip) {
      toast.error(t('nodes.drawer.reinitNoPrivateIp'));
      return;
    }
    setRunningCmd(cmd);
    try {
      const res = await remoteExec.mutateAsync({
        node_proto_id: npId,
        private_ip: vnode.private_ip,
        api_port: vnode.api_port,
        cmd,
      });
      setLastResult({ cmd, res });
      if (res.success) {
        toast.success(t('cmdCenter.output.success'), { duration: 2500 });
      } else {
        toast.error(res.stderr || t('cmdCenter.output.failed'), { duration: 5000 });
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 5000 });
    } finally {
      setRunningCmd(null);
    }
  }

  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent>
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            <Terminal className="size-4 text-brand-primary" aria-hidden="true" />
            {t('instances.cliDrawerTitle')}
          </SheetTitle>
          <SheetDescription>{t('instances.cliDrawerDescription')}</SheetDescription>
        </SheetHeader>

        <SheetBody className="space-y-4">
          {templateQuery.isPending && vnode.tmp_id ? (
            <div className="space-y-2">
              <Skeleton className="h-16 w-full" />
              <Skeleton className="h-16 w-full" />
            </div>
          ) : commands.length === 0 ? (
            <div className="rounded-lg border border-border-subtle bg-elevated/40 p-5 text-center text-sm text-muted">
              {t('instances.cliDrawerEmpty')}
            </div>
          ) : (
            <div className="space-y-2.5">
              {commands.map((item, idx) => {
                const { resolved, unresolvedTokens, hasUnresolved } = resolveCliCommand(
                  item.cmd,
                  vnode,
                );
                const isRunning = runningCmd === resolved;
                return (
                  <div
                    key={`${item.cmd}-${idx}`}
                    className="rounded-lg border border-border-subtle bg-elevated/40 p-3.5 space-y-2"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-sm font-medium text-primary">{item.title}</span>
                      <div className="flex items-center gap-1.5">
                        <CopyButton value={resolved} compact />
                        <Button
                          type="button"
                          size="sm"
                          disabled={Boolean(runningCmd) || !vnode.private_ip || hasUnresolved}
                          onClick={() => void runCmd(resolved)}
                        >
                          <Play className="size-3.5" aria-hidden="true" />
                          {isRunning ? t('instances.cliRunning') : t('instances.cliRun')}
                        </Button>
                      </div>
                    </div>
                    <div className="rounded border border-border-subtle/70 bg-surface px-2.5 py-1.5 font-mono text-xs text-secondary break-all">
                      {resolved}
                    </div>
                    {hasUnresolved ? (
                      <div className="flex items-center gap-1.5 text-xs text-status-warn">
                        <AlertTriangle className="size-3.5 shrink-0" aria-hidden="true" />
                        <span>
                          {unresolvedTokens.length > 0
                            ? t('instances.cliUnresolvedHint', {
                                tokens: unresolvedTokens.join(', '),
                              })
                            : t('instances.cliUnresolvedBraces')}
                        </span>
                      </div>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}

          {lastResult ? (
            <div className="space-y-2 rounded-lg border border-border-subtle bg-surface p-3.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold uppercase tracking-wide text-secondary">
                  {t('instances.cliOutput')}
                </span>
                <StatusBadge
                  variant={lastResult.res.success ? 'ok' : 'error'}
                  label={
                    lastResult.res.success
                      ? t('cmdCenter.output.success')
                      : t('cmdCenter.output.failed')
                  }
                />
              </div>
              <div className="font-mono text-xs text-muted break-all">$ {lastResult.cmd}</div>
              <pre className="max-h-64 overflow-auto rounded-md border border-border-subtle bg-elevated p-3 font-mono text-xs text-primary whitespace-pre-wrap">
                {lastResult.res.stdout ||
                  lastResult.res.stderr ||
                  t('cmdCenter.output.emptyStream')}
              </pre>
            </div>
          ) : null}
        </SheetBody>
      </SheetContent>
    </Sheet>
  );
}
