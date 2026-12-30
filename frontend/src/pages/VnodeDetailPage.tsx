import type { VnodeVerifyResult } from '@/api/dto/nodes';
import { useDeleteVnode, useNodeVnodes, useVerifyVnode, useVnodeDetail } from '@/api/nodes';
import { useRemoteExecute, useWhitelistAll } from '@/api/ops';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { CopyButton } from '@/components/common/CopyButton';
import { CountryFlag } from '@/components/common/CountryFlag';
import { ErrorState } from '@/components/common/ErrorState';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge, type BadgeVariant } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Skeleton } from '@/components/ui/skeleton';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { isCommandAllowedByWhitelist } from '@/features/cmd-center/commandSafety';
import { InstanceCliDrawer } from '@/features/nodes/InstanceCliDrawer';
import { VnodeEditForm, type VnodeEditFormHandle } from '@/features/nodes/VnodeEditForm';
import { VnodePortSyncDialog } from '@/features/nodes/VnodePortSyncDialog';
import { formatDateTime } from '@/utils/format';
import {
  AlertTriangle,
  ArrowLeft,
  CheckCircle2,
  Loader2,
  RefreshCw,
  RotateCcw,
  Save,
  ShieldCheck,
  Terminal,
  Trash2,
  Users,
  Wrench,
  XCircle,
} from 'lucide-react';
import { useCallback, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { toast } from 'sonner';

const VERIFY_CHECK_KEYS = {
  node_active: 'vnodes.verify.checks.node_active',
  config_meta: 'vnodes.verify.checks.config_meta',
  node_reachable: 'vnodes.verify.checks.node_reachable',
  config_readable: 'vnodes.verify.checks.config_readable',
  metrics_dry_run: 'vnodes.verify.checks.metrics_dry_run',
  config_link: 'vnodes.verify.checks.config_link',
  ports_valid: 'vnodes.verify.checks.ports_valid',
  reg_status: 'vnodes.verify.checks.reg_status',
} as const;

function humanizeCheckName(name: string): string {
  return name
    .split('_')
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(' ');
}

function regStatusMeta(status: number | null | undefined): {
  variant: BadgeVariant;
  key:
    | 'vnodes.regStatus.pending'
    | 'vnodes.regStatus.registered'
    | 'vnodes.regStatus.failed'
    | 'vnodes.regStatus.unknown';
} {
  if (status === 1) return { variant: 'warn', key: 'vnodes.regStatus.pending' };
  if (status === 2) return { variant: 'ok', key: 'vnodes.regStatus.registered' };
  if (status === 3) return { variant: 'error', key: 'vnodes.regStatus.failed' };
  return { variant: 'neutral', key: 'vnodes.regStatus.unknown' };
}

function VnodeDetailWorkspace({
  validId,
  fromServer,
}: {
  validId: number;
  fromServer: string | null;
}) {
  const { t } = useTranslation();
  const navigate = useNavigate();

  const vnodeQuery = useVnodeDetail(validId);
  const vnode = vnodeQuery.data;
  const siblingsQuery = useNodeVnodes(vnode?.node_id ?? null, 30, 0);
  const siblings = siblingsQuery.data ?? [];
  const deleteVnode = useDeleteVnode();
  const remoteExec = useRemoteExecute();
  const whitelistQuery = useWhitelistAll();
  const verifyVnode = useVerifyVnode(validId, vnode?.node_id);

  const formRef = useRef<VnodeEditFormHandle | null>(null);
  const [formState, setFormState] = useState({ isDirty: false, isSaving: false });
  const [saveVersion, setSaveVersion] = useState(0);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [reloadConfirmOpen, setReloadConfirmOpen] = useState(false);
  const [portSyncOpen, setPortSyncOpen] = useState(false);
  const [cliOpen, setCliOpen] = useState(false);
  const [lastReloadTime, setLastReloadTime] = useState<string | null>(null);
  const [verifyResult, setVerifyResult] = useState<VnodeVerifyResult | null>(null);
  const [suggestVerify, setSuggestVerify] = useState(false);

  const handleFormStateChange = useCallback((next: { isDirty: boolean; isSaving: boolean }) => {
    setFormState(next);
  }, []);

  async function handleRunVerify() {
    try {
      const res = await verifyVnode.mutateAsync();
      setVerifyResult(res);
      setSuggestVerify(false);
      if (res.is_verified) {
        toast.success(t('vnodes.verify.passedToast'), { duration: 3500 });
      } else {
        toast.warning(t('vnodes.verify.failedToast'), { duration: 4500 });
      }
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 6000 });
    }
  }

  const backTarget = fromServer ? `/nodes?server=${fromServer}` : '/instances';
  const backLabel = fromServer ? t('vnodes.backToServer') : t('vnodes.backToNodes');

  const reloadCmd = vnode?.reload_core_command?.trim() ?? '';
  const wlCheck = reloadCmd
    ? isCommandAllowedByWhitelist(reloadCmd, whitelistQuery.data ?? [])
    : null;
  const canQuickReload = Boolean(reloadCmd && vnode?.private_ip && wlCheck?.allowed);

  async function handleReloadCore() {
    if (!vnode || !reloadCmd || !vnode.private_ip) return;
    try {
      const res = await remoteExec.mutateAsync({
        node_proto_id: validId,
        private_ip: vnode.private_ip,
        api_port: vnode.api_port,
        cmd: reloadCmd,
      });
      if (res.success) {
        const timeStr = new Date().toLocaleTimeString([], {
          hour: '2-digit',
          minute: '2-digit',
          second: '2-digit',
        });
        setLastReloadTime(timeStr);
        toast.success(t('configEditor.reloadSuccess'), { duration: 3500 });
      } else if (res.timed_out) {
        toast.warning(res.message || t('configEditor.reloadTimedOut'), { duration: 6000 });
      } else {
        toast.error(res.stderr || res.message || t('configEditor.reloadError'), { duration: 6000 });
      }
      setReloadConfirmOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('configEditor.reloadError'), {
        duration: 6000,
      });
    }
  }

  async function handleDelete() {
    if (!vnode) return;
    try {
      await deleteVnode.mutateAsync(validId);
      toast.success(t('vnodes.delete.success', { title: vnode.title }), { duration: 3500 });
      navigate(backTarget, { replace: true });
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 6000 });
    }
  }

  if (vnodeQuery.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-36 w-full" />
        <Skeleton className="h-80 w-full" />
      </div>
    );
  }

  if (vnodeQuery.isError || !vnode) {
    return (
      <ErrorState
        title={t('vnodes.errorTitle')}
        message={vnodeQuery.error?.message ?? t('errors.notFound')}
        onRetry={() => void vnodeQuery.refetch()}
      />
    );
  }

  const reg = regStatusMeta(vnode.reg_status);
  const nodeLabel = vnode.node_title ?? `#${vnode.node_id}`;

  return (
    <div className="space-y-5">
      {/* P1 #10: Единая sticky-шапка Instance Detail (Save/Reset/Reload/CLI/Edit Config/Delete/Back) */}
      <div className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface px-4 py-3 shadow-sm">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-lg font-semibold tracking-tight text-primary">
              {vnode.title}
            </h1>
            {formState.isDirty ? (
              <StatusBadge variant="warn" label={t('vnodes.form.unsavedBadge')} />
            ) : null}
          </div>
          <p className="truncate text-sm text-secondary">
            {t('vnodes.subtitle', { nodeTitle: nodeLabel, nodeId: vnode.node_id })}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Button asChild variant="secondary" size="sm">
            <Link to={backTarget}>
              <ArrowLeft className="size-4" aria-hidden="true" />
              {backLabel}
            </Link>
          </Button>
          <Tooltip>
            <TooltipTrigger asChild>
              <span>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={remoteExec.isPending || !canQuickReload}
                  onClick={() => setReloadConfirmOpen(true)}
                >
                  <RefreshCw
                    className={remoteExec.isPending ? 'size-4 animate-spin' : 'size-4'}
                    aria-hidden="true"
                  />
                  {remoteExec.isPending ? t('vnodes.reloading') : t('vnodes.reloadInstance')}
                </Button>
              </span>
            </TooltipTrigger>
            {!canQuickReload ? (
              <TooltipContent className="max-w-xs text-xs">
                {!reloadCmd
                  ? t('vnodes.reloadNotConfigured')
                  : t('configEditor.reloadNotWhitelisted', { cmd: reloadCmd })}
              </TooltipContent>
            ) : null}
          </Tooltip>
          <Button type="button" variant="secondary" size="sm" onClick={() => setCliOpen(true)}>
            <Terminal className="size-4" aria-hidden="true" />
            {t('vnodes.quickCli')}
          </Button>
          <Button asChild variant="secondary" size="sm">
            <Link to={`/vnodes/${validId}/config${fromServer ? `?fromServer=${fromServer}` : ''}`}>
              <Wrench className="size-4" aria-hidden="true" />
              {t('vnodes.editConfig')}
            </Link>
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!formState.isDirty || formState.isSaving}
            onClick={() => formRef.current?.reset()}
          >
            <RotateCcw className="size-3.5" aria-hidden="true" />
            {t('common.reset')}
          </Button>
          <Button
            type="button"
            size="sm"
            disabled={!formState.isDirty || formState.isSaving}
            onClick={() => formRef.current?.save()}
          >
            {formState.isSaving ? (
              <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
            ) : (
              <Save className="size-3.5" aria-hidden="true" />
            )}
            {formState.isSaving ? t('vnodes.form.saving') : t('common.save')}
          </Button>
          <Button
            type="button"
            variant="outline"
            size="sm"
            className="border-status-error/45 text-status-error hover:bg-status-error-bg hover:text-status-error"
            onClick={() => setDeleteOpen(true)}
          >
            <Trash2 className="size-4" aria-hidden="true" />
            {t('common.delete')}
          </Button>
        </div>
      </div>

      {lastReloadTime ? (
        <Alert variant="ok" className="py-2.5">
          <CheckCircle2 className="size-4" aria-hidden="true" />
          <AlertDescription className="text-sm font-medium">
            {t('vnodes.reloadedJustNow', { time: lastReloadTime })}
          </AlertDescription>
        </Alert>
      ) : null}

      {suggestVerify ? (
        <Alert variant="info" className="py-2.5">
          <ShieldCheck className="size-4" aria-hidden="true" />
          <div className="flex flex-1 flex-wrap items-center justify-between gap-2">
            <AlertDescription className="text-sm">
              {t('vnodes.verify.suggestBanner')}
            </AlertDescription>
            <Button
              type="button"
              size="sm"
              variant="secondary"
              disabled={verifyVnode.isPending}
              onClick={() => void handleRunVerify()}
            >
              {t('vnodes.verify.runButton')}
            </Button>
          </div>
        </Alert>
      ) : null}

      <Card>
        <CardHeader className="pb-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap items-center gap-2">
              <CardTitle>{t('vnodes.metadataTitle')}</CardTitle>
              {vnode.core_title ? <Badge variant="info">{vnode.core_title}</Badge> : null}
              <Badge
                variant={vnode.active_subs_count > 0 ? 'warn' : 'neutral'}
                className="gap-1 tabular-nums"
              >
                <Users className="size-3" aria-hidden="true" />
                {t('vnodes.activeSubscribers', { count: vnode.active_subs_count })}
              </Badge>
            </div>
            <div className="flex flex-wrap items-center gap-2">
              {vnode.is_verified ? (
                <StatusBadge
                  variant="ok"
                  label={t('vnodes.verify.verified')}
                  icon={<ShieldCheck className="size-3.5" aria-hidden="true" />}
                />
              ) : (
                <StatusBadge variant="neutral" label={t('vnodes.verify.notVerified')} />
              )}
              {vnode.reg_status !== 2 ? (
                <StatusBadge variant={reg.variant} label={t(reg.key)} />
              ) : null}
              <StatusBadge
                variant={vnode.is_active ? 'ok' : 'neutral'}
                label={vnode.is_active ? t('nodes.status.active') : t('nodes.status.inactive')}
              />
              <StatusBadge
                variant={vnode.user_visible ? 'info' : 'neutral'}
                label={vnode.user_visible ? t('nodes.drawer.visible') : t('nodes.drawer.hidden')}
              />
            </div>
          </div>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-5 text-sm">
            <div>
              <div className="text-xs text-muted">{t('vnodes.parentNode')}</div>
              <div className="mt-0.5 flex items-center gap-1.5 font-medium text-primary">
                <CountryFlag code={vnode.country_code} />
                <Link
                  to={`/nodes?server=${vnode.node_id}`}
                  className="hover:text-brand-primary hover:underline"
                >
                  {nodeLabel}
                </Link>{' '}
                <span className="font-mono text-xs text-muted tabular-nums">({vnode.ip})</span>
              </div>
            </div>
            <div>
              <div className="text-xs text-muted">{t('nodes.drawer.privateApi')}</div>
              <div className="mt-0.5 font-mono text-sm text-primary tabular-nums">
                {vnode.private_ip ? `${vnode.private_ip}:${vnode.api_port}` : '—'}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted">{t('vnodes.templateLink')}</div>
              <div className="mt-0.5">
                {vnode.tmp_id !== null ? (
                  <Link
                    to={`/templates/${vnode.tmp_id}`}
                    className="font-mono text-sm text-brand-primary hover:underline break-all"
                  >
                    {vnode.template_title ?? `#${vnode.tmp_id}`}
                  </Link>
                ) : (
                  <span className="text-sm text-muted">{t('vnodes.templateUnknown')}</span>
                )}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted">{t('vnodes.serviceName')}</div>
              <div className="mt-0.5 font-mono text-sm text-primary">
                {vnode.service_name ?? '—'}
              </div>
            </div>
            <div>
              <div className="text-xs text-muted">{t('vnodes.updatedAt')}</div>
              <div className="mt-0.5 text-sm text-primary tabular-nums">
                {formatDateTime(vnode.updated_at ?? vnode.created_at)}
              </div>
            </div>
          </div>

          <div className="space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-secondary">
                {t('vnodes.configLinkLabel')}
              </span>
              {vnode.config_link ? <CopyButton value={vnode.config_link} /> : null}
            </div>
            {vnode.config_link ? (
              <div className="rounded-md border border-border-subtle bg-elevated px-3 py-2 font-mono text-xs text-primary break-all">
                {vnode.config_link}
              </div>
            ) : (
              <Alert variant="warn">
                <AlertTriangle className="size-4" aria-hidden="true" />
                <AlertDescription>{t('vnodes.configLinkEmpty')}</AlertDescription>
              </Alert>
            )}
          </div>

          {/* Диагностический чеклист B-19 (информационный, не блокирует user_visible) */}
          <div className="rounded-lg border border-border-subtle bg-elevated/40 p-3.5 space-y-2.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 text-sm">
                <ShieldCheck
                  className={vnode.is_verified ? 'size-4 text-status-ok' : 'size-4 text-muted'}
                  aria-hidden="true"
                />
                <span className="font-semibold text-primary">{t('vnodes.verify.title')}</span>
                <span className="text-xs text-muted tabular-nums">
                  {vnode.verified_at
                    ? t('vnodes.verify.lastVerified', { date: formatDateTime(vnode.verified_at) })
                    : t('vnodes.verify.neverVerified')}
                </span>
              </div>
              <Button
                type="button"
                size="sm"
                variant="secondary"
                disabled={verifyVnode.isPending}
                onClick={() => void handleRunVerify()}
              >
                {verifyVnode.isPending ? (
                  <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
                ) : (
                  <ShieldCheck className="size-3.5" aria-hidden="true" />
                )}
                {t('vnodes.verify.runButton')}
              </Button>
            </div>
            {verifyResult ? (
              verifyResult.checks.length === 0 ? (
                <p className="text-sm text-muted">{t('vnodes.verify.emptyChecks')}</p>
              ) : (
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {verifyResult.checks.map((chk) => (
                    <div
                      key={chk.name}
                      className="flex items-start gap-2 rounded-md border border-border-subtle bg-surface px-3 py-2.5 text-sm"
                    >
                      {chk.ok ? (
                        <CheckCircle2
                          className="mt-0.5 size-4 shrink-0 text-status-ok"
                          aria-hidden="true"
                        />
                      ) : (
                        <XCircle
                          className="mt-0.5 size-4 shrink-0 text-status-error"
                          aria-hidden="true"
                        />
                      )}
                      <div className="min-w-0">
                        <div className="font-medium text-primary">
                          {chk.name in VERIFY_CHECK_KEYS
                            ? t(VERIFY_CHECK_KEYS[chk.name as keyof typeof VERIFY_CHECK_KEYS])
                            : humanizeCheckName(chk.name)}
                        </div>
                        <div className="text-xs text-secondary">{chk.message}</div>
                      </div>
                    </div>
                  ))}
                </div>
              )
            ) : null}
          </div>
        </CardContent>
      </Card>

      {/* Major-3: ключевание по validId + saveVersion (не по dataUpdatedAt), чтобы фоновый refetch не стирал правки */}
      <VnodeEditForm
        key={`${validId}-${saveVersion}`}
        formRef={formRef}
        npId={validId}
        vnode={vnode}
        siblings={siblings}
        onStateChange={handleFormStateChange}
        onPortsUpdated={() => setPortSyncOpen(true)}
        onSaved={() => {
          setSuggestVerify(true);
          setSaveVersion((v) => v + 1);
        }}
      />

      <InstanceCliDrawer open={cliOpen} onOpenChange={setCliOpen} npId={validId} vnode={vnode} />

      <VnodePortSyncDialog
        open={portSyncOpen}
        onOpenChange={setPortSyncOpen}
        onOpenConfigEditor={() => {
          setPortSyncOpen(false);
          navigate(`/vnodes/${validId}/config${fromServer ? `?fromServer=${fromServer}` : ''}`);
        }}
      />

      <ConfirmDialog
        open={reloadConfirmOpen}
        onOpenChange={setReloadConfirmOpen}
        title={t('configEditor.reloadConfirmTitle')}
        description={t('configEditor.reloadConfirmDescription', {
          cmd: reloadCmd,
          nodeTitle: nodeLabel,
          privateIp: vnode.private_ip ?? '',
          apiPort: vnode.api_port,
        })}
        confirmLabel={t('vnodes.reloadInstance')}
        variant="default"
        isPending={remoteExec.isPending}
        onConfirm={handleReloadCore}
      />

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t('vnodes.delete.title', { title: vnode.title })}
        description={t('vnodes.delete.description', { title: vnode.title, id: validId })}
        confirmLabel={t('vnodes.delete.confirm')}
        isPending={deleteVnode.isPending}
        onConfirm={handleDelete}
      />
    </div>
  );
}

export default function VnodeDetailPage() {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const { npId: rawNpId } = useParams();
  const npId = Number(rawNpId);
  const validId = Number.isInteger(npId) && npId > 0 ? npId : null;
  const fromServer = searchParams.get('fromServer');

  if (validId === null) {
    return <ErrorState message={t('errors.notFound')} />;
  }

  // Major-3: key={validId} сбрасывает весь локальный стейт страницы при переходе между инстансами
  return <VnodeDetailWorkspace key={validId} validId={validId} fromServer={fromServer} />;
}
