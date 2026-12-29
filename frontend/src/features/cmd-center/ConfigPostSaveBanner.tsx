import type { VnodeDetail } from '@/api/dto/nodes';
import type { ConfigFileWriteResult, WhitelistCommand } from '@/api/dto/ops';
import { useRemoteExecute } from '@/api/ops';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyButton } from '@/components/common/CopyButton';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { isCommandAllowedByWhitelist } from '@/features/cmd-center/commandSafety';
import { AlertTriangle, CheckCircle2, RefreshCw } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface ConfigPostSaveBannerProps {
  npId: number;
  vnode: VnodeDetail;
  writeResult: ConfigFileWriteResult;
  whitelist: WhitelistCommand[];
}

export function ConfigPostSaveBanner({
  npId,
  vnode,
  writeResult,
  whitelist,
}: ConfigPostSaveBannerProps) {
  const { t } = useTranslation();
  const remoteExec = useRemoteExecute();
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [reloadedAt, setReloadedAt] = useState<string | null>(null);

  const reloadCmd = vnode.reload_core_command?.trim() ?? '';
  const wlCheck = reloadCmd ? isCommandAllowedByWhitelist(reloadCmd, whitelist) : null;
  const canReload = Boolean(reloadCmd && vnode.private_ip && wlCheck?.allowed);

  async function handleConfirmReload() {
    if (!reloadCmd || !vnode.private_ip) {
      return;
    }
    try {
      const res = await remoteExec.mutateAsync({
        node_proto_id: npId,
        private_ip: vnode.private_ip,
        api_port: vnode.api_port,
        cmd: reloadCmd,
      });
      if (res.success) {
        setReloadedAt(
          new Date().toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
          }),
        );
        toast.success(t('configEditor.reloadSuccess'), { duration: 3500 });
      } else if (res.timed_out) {
        toast.warning(res.message || t('configEditor.reloadTimedOut'), { duration: 6000 });
      } else {
        toast.error(res.stderr || res.message || t('configEditor.reloadError'), { duration: 6000 });
      }
      setConfirmOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('configEditor.reloadError'), {
        duration: 6000,
      });
    }
  }

  return (
    <>
      <Alert variant="ok" className="flex-col items-stretch gap-3">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-start gap-2.5">
            <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-status-ok" aria-hidden="true" />
            <div>
              <AlertTitle>{t('configEditor.postSaveTitle')}</AlertTitle>
              {writeResult.tip ? <AlertDescription>{writeResult.tip}</AlertDescription> : null}
            </div>
          </div>

          {reloadCmd ? (
            <div className="flex items-center gap-2">
              {reloadedAt ? (
                <span className="inline-flex items-center gap-1 rounded-md border border-status-ok/40 bg-status-ok-bg/20 px-2.5 py-1 text-xs font-medium text-status-ok">
                  <CheckCircle2 className="size-3.5" aria-hidden="true" />
                  {t('configEditor.reloadedAt', { time: reloadedAt })}
                </span>
              ) : null}
              <Button
                type="button"
                size="sm"
                variant={reloadedAt ? 'secondary' : 'default'}
                disabled={!canReload || remoteExec.isPending}
                onClick={() => setConfirmOpen(true)}
              >
                <RefreshCw
                  className={remoteExec.isPending ? 'size-3.5 animate-spin' : 'size-3.5'}
                  aria-hidden="true"
                />
                {t('configEditor.reloadCore')}
              </Button>
            </div>
          ) : null}
        </div>

        {reloadCmd && wlCheck && !wlCheck.allowed ? (
          <p className="text-xs text-status-warn">
            {t('configEditor.reloadNotWhitelisted', { cmd: reloadCmd })}
          </p>
        ) : null}

        {writeResult.sub_ready_link !== undefined ? (
          <div className="space-y-1.5 rounded-md border border-border-subtle bg-surface p-3">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-secondary">
                {t('configEditor.subReadyLinkLabel')}
              </span>
              {writeResult.sub_ready_link ? (
                <CopyButton value={writeResult.sub_ready_link} />
              ) : null}
            </div>
            <div className="font-mono text-xs text-primary break-all">
              {writeResult.sub_ready_link || '—'}
            </div>
            <div className="flex items-start gap-1.5 pt-1 text-xs text-status-warn">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>{t('configEditor.postSaveJinjaWarning')}</span>
            </div>
          </div>
        ) : null}
      </Alert>

      <ConfirmDialog
        open={confirmOpen}
        onOpenChange={setConfirmOpen}
        title={t('configEditor.reloadConfirmTitle')}
        description={t('configEditor.reloadConfirmDescription', {
          cmd: reloadCmd,
          nodeTitle: vnode.node_title ?? `#${vnode.node_id}`,
          privateIp: vnode.private_ip ?? '',
          apiPort: vnode.api_port,
        })}
        confirmLabel={t('configEditor.reloadCore')}
        variant="default"
        isPending={remoteExec.isPending}
        onConfirm={handleConfirmReload}
      />
    </>
  );
}
