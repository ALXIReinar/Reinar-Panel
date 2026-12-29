import type { ConfigFileWriteResult } from '@/api/dto/ops';
import { isApiError } from '@/api/errors';
import { useUpdateVnode, useVnodeDetail } from '@/api/nodes';
import {
  useCoreConfigRead,
  useCoreConfigWrite,
  useRemoteExecute,
  useWhitelistAll,
} from '@/api/ops';
import {
  CodeEditor,
  type CodeEditorHandle,
  type CodeLanguage,
} from '@/components/common/CodeEditor';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { ErrorState } from '@/components/common/ErrorState';
import { StatusBadge } from '@/components/common/StatusBadge';
import { UnsavedChangesGuard } from '@/components/common/UnsavedChangesGuard';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader } from '@/components/ui/card';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';
import { Switch } from '@/components/ui/switch';
import { ConfigBackupsSheet } from '@/features/cmd-center/ConfigBackupsSheet';
import { ConfigDiffDialog } from '@/features/cmd-center/ConfigDiffDialog';
import { ConfigJsonTree } from '@/features/cmd-center/ConfigJsonTree';
import { ConfigPostSaveBanner } from '@/features/cmd-center/ConfigPostSaveBanner';
import {
  detectConfigLanguage,
  isCommandAllowedByWhitelist,
} from '@/features/cmd-center/commandSafety';
import {
  type JsonPathSegment,
  deleteJsonAtPath,
  detectPortMismatches,
  findJsonPathLine,
} from '@/features/cmd-center/configHelpers';
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Diff,
  FolderTree,
  History,
  Network,
  RefreshCw,
  RotateCcw,
  Users,
} from 'lucide-react';
import { useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useParams, useSearchParams } from 'react-router';
import { toast } from 'sonner';

interface SplitBrainRevertState {
  prevProtoPort: number | null;
  prevMetricsPort: number | null;
  autoReverted: boolean;
}

export default function CoreConfigEditorPage() {
  const { t } = useTranslation();
  const [searchParams] = useSearchParams();
  const { npId: rawNpId } = useParams();
  const npId = Number(rawNpId);
  const validId = Number.isInteger(npId) && npId > 0 ? npId : null;
  const fromServer = searchParams.get('fromServer');

  const editorRef = useRef<CodeEditorHandle | null>(null);
  const lastValidJsonRef = useRef<unknown>(null);

  const [rawMode, setRawMode] = useState(false);
  const [pendingRawMode, setPendingRawMode] = useState<boolean | null>(null);
  const [manualSyntax, setManualSyntax] = useState<CodeLanguage | null>(null);
  const [editedContent, setEditedContent] = useState<string | null>(null);
  const [diffOpen, setDiffOpen] = useState(false);
  const [backupsOpen, setBackupsOpen] = useState(false);
  const [rawDangerConfirmOpen, setRawDangerConfirmOpen] = useState(false);
  const [headerReloadConfirmOpen, setHeaderReloadConfirmOpen] = useState(false);
  const [showTree, setShowTree] = useState(false);
  const [writeResult, setWriteResult] = useState<ConfigFileWriteResult | null>(null);

  // Эвристическое подтверждение портов перед записью
  const [syncPortsEnabled, setSyncPortsEnabled] = useState(true);
  const [overrideProtoPort, setOverrideProtoPort] = useState<string | null>(null);
  const [overrideMetricsPort, setOverrideMetricsPort] = useState<string | null>(null);
  const [portSyncError, setPortSyncError] = useState<string | null>(null);
  const [splitBrainState, setSplitBrainState] = useState<SplitBrainRevertState | null>(null);

  const vnodeQuery = useVnodeDetail(validId);
  const configQuery = useCoreConfigRead(validId, !rawMode);
  const whitelistQuery = useWhitelistAll();
  const writeMutation = useCoreConfigWrite(validId ?? 0);
  const updateVnodeMutation = useUpdateVnode(validId ?? 0, vnodeQuery.data?.node_id);
  const remoteExec = useRemoteExecute();

  const vnode = vnodeQuery.data;
  const serverContent = configQuery.data?.file_content ?? '';
  const currentContent = editedContent ?? serverContent;
  const isDirty = editedContent !== null && editedContent !== serverContent;
  const activeLanguage = manualSyntax ?? detectConfigLanguage(vnode?.config_path);
  const activeSubsCount = configQuery.data?.active_subs_count ?? vnode?.active_subs_count ?? 0;

  // Один синхронный JSON.parse на изменение текста (используется и для дерева, и для портов)
  const parsedJson = useMemo(() => {
    if (activeLanguage !== 'json') return { ok: false as const, value: null };
    try {
      return { ok: true as const, value: JSON.parse(currentContent) as unknown };
    } catch {
      return { ok: false as const, value: null };
    }
  }, [activeLanguage, currentContent]);

  useEffect(() => {
    if (parsedJson.ok) {
      lastValidJsonRef.current = parsedJson.value;
    }
  }, [parsedJson]);

  const treeData = parsedJson.ok ? parsedJson.value : lastValidJsonRef.current;

  const portAnalysis = useMemo(
    () =>
      detectPortMismatches(
        currentContent,
        vnode?.proto_port ?? null,
        vnode?.metrics_port ?? null,
        activeLanguage === 'json' ? parsedJson : undefined,
      ),
    [currentContent, vnode?.proto_port, vnode?.metrics_port, activeLanguage, parsedJson],
  );

  // Сбрасываем stale override, когда соответствующий mismatch исчез
  const targetProtoPortStr =
    portAnalysis.suggestedProtoPort !== null
      ? (overrideProtoPort ?? String(portAnalysis.suggestedProtoPort))
      : '';
  const targetMetricsPortStr =
    portAnalysis.suggestedMetricsPort !== null
      ? (overrideMetricsPort ?? String(portAnalysis.suggestedMetricsPort))
      : '';

  const reloadCmd = vnode?.reload_core_command?.trim() ?? '';
  const wlCheck = reloadCmd
    ? isCommandAllowedByWhitelist(reloadCmd, whitelistQuery.data ?? [])
    : null;
  const canQuickReload = Boolean(reloadCmd && vnode?.private_ip && wlCheck?.allowed);

  function handleSelectJsonPath(path: JsonPathSegment[]) {
    const line = findJsonPathLine(currentContent, path);
    if (line !== null) {
      editorRef.current?.scrollToLine(line);
    }
  }

  function handleDeleteJsonPath(path: JsonPathSegment[]) {
    const next = deleteJsonAtPath(currentContent, path);
    if (next === null) {
      toast.error(t('configEditor.tree.removeInvalidToast'));
      return;
    }
    setEditedContent(next);
    toast.info(t('configEditor.tree.removedToast', { path: path.join('.') }));
  }

  function handleRawModeToggle(checked: boolean) {
    if (isDirty) {
      setPendingRawMode(checked);
      return;
    }
    setRawMode(checked);
    setEditedContent(null);
  }

  async function handleRevertDbPorts() {
    if (!splitBrainState) return;
    const payload: { proto_port?: number; metrics_port?: number } = {};
    if (splitBrainState.prevProtoPort !== null) {
      payload.proto_port = splitBrainState.prevProtoPort;
    }
    if (splitBrainState.prevMetricsPort !== null) {
      payload.metrics_port = splitBrainState.prevMetricsPort;
    }
    if (Object.keys(payload).length === 0) {
      setSplitBrainState(null);
      return;
    }
    try {
      await updateVnodeMutation.mutateAsync(payload);
      setSplitBrainState(null);
      toast.success(t('configEditor.portSync.revertedToast'));
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('configEditor.portSync.revertError'));
    }
  }

  async function handleQuickReload() {
    if (!vnode || !reloadCmd || !vnode.private_ip || validId === null) {
      return;
    }
    try {
      const res = await remoteExec.mutateAsync({
        node_proto_id: validId,
        private_ip: vnode.private_ip,
        api_port: vnode.api_port,
        cmd: reloadCmd,
      });
      if (res.success) {
        toast.success(t('configEditor.reloadSuccess'), { duration: 3500 });
      } else if (res.timed_out) {
        toast.warning(res.message || t('configEditor.reloadTimedOut'), { duration: 6000 });
      } else {
        toast.error(res.stderr || res.message || t('configEditor.reloadError'), { duration: 6000 });
      }
      setHeaderReloadConfirmOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('configEditor.reloadError'), {
        duration: 6000,
      });
    }
  }

  async function executeWrite() {
    setPortSyncError(null);
    setSplitBrainState(null);

    let portsSynced = false;
    const prevPorts = {
      proto: vnode?.proto_port ?? null,
      metrics: vnode?.metrics_port ?? null,
    };

    // Если обнаружено расхождение портов и включена синхронизация — сначала обновляем БД (с обработкой 409)
    if (portAnalysis.hasMismatch && syncPortsEnabled) {
      const payload: { proto_port?: number; metrics_port?: number } = {};
      if (portAnalysis.suggestedProtoPort !== null && targetProtoPortStr.trim()) {
        const p = Number(targetProtoPortStr.trim());
        if (!Number.isInteger(p) || p < 1 || p > 65535) {
          setPortSyncError(t('configEditor.portSync.invalidProto'));
          setDiffOpen(false);
          return;
        }
        if (p !== vnode?.proto_port) payload.proto_port = p;
      }
      if (portAnalysis.suggestedMetricsPort !== null && targetMetricsPortStr.trim()) {
        const m = Number(targetMetricsPortStr.trim());
        if (!Number.isInteger(m) || m < 1 || m > 65535) {
          setPortSyncError(t('configEditor.portSync.invalidMetrics'));
          setDiffOpen(false);
          return;
        }
        if (m !== vnode?.metrics_port) payload.metrics_port = m;
      }
      if (Object.keys(payload).length > 0) {
        try {
          await updateVnodeMutation.mutateAsync(payload);
          portsSynced = true;
          toast.success(t('configEditor.portSync.syncedToast'));
        } catch (err) {
          const msg =
            isApiError(err) && err.status === 409
              ? t('configEditor.portSync.conflictError', { message: err.message })
              : err instanceof Error
                ? err.message
                : t('configEditor.portSync.syncFailed');
          setPortSyncError(msg);
          setDiffOpen(false);
          setRawDangerConfirmOpen(false);
          return;
        }
      }
    }

    try {
      const res = await writeMutation.mutateAsync({
        fileContent: currentContent,
        transferUsers: !rawMode,
      });
      setWriteResult(res);
      setEditedContent(null);
      setOverrideProtoPort(null);
      setOverrideMetricsPort(null);
      setDiffOpen(false);
      setRawDangerConfirmOpen(false);
      toast.success(t('configEditor.writeSuccess'), { duration: 3500 });
    } catch {
      setDiffOpen(false);
      setRawDangerConfirmOpen(false);

      // Blocker-2: при сбое записи файла после обновления портов в БД пытаемся откатить порты обратно
      if (portsSynced) {
        const revertPayload: { proto_port?: number; metrics_port?: number } = {};
        if (prevPorts.proto !== null) revertPayload.proto_port = prevPorts.proto;
        if (prevPorts.metrics !== null) revertPayload.metrics_port = prevPorts.metrics;

        let autoReverted = false;
        if (Object.keys(revertPayload).length > 0) {
          try {
            await updateVnodeMutation.mutateAsync(revertPayload);
            autoReverted = true;
          } catch {
            autoReverted = false;
          }
        }
        setSplitBrainState({
          prevProtoPort: prevPorts.proto,
          prevMetricsPort: prevPorts.metrics,
          autoReverted,
        });
      }
    }
  }

  function handleConfirmFromDiff() {
    if (rawMode) {
      setDiffOpen(false);
      setRawDangerConfirmOpen(true);
      return;
    }
    void executeWrite();
  }

  if (validId === null) {
    return <ErrorState message={t('errors.notFound')} />;
  }

  if (vnodeQuery.isPending || configQuery.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-80" />
        <Skeleton className="h-96 w-full" />
      </div>
    );
  }

  if (vnodeQuery.isError || !vnode) {
    return (
      <ErrorState
        message={vnodeQuery.error?.message ?? t('errors.notFound')}
        onRetry={() => void vnodeQuery.refetch()}
      />
    );
  }

  const writing = writeMutation.isPending || updateVnodeMutation.isPending;

  return (
    <div className="space-y-4">
      <UnsavedChangesGuard when={isDirty} />

      {/* P1 #10: Единая sticky-шапка редактора конфига (без backdrop-blur) */}
      <div className="sticky top-0 z-20 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-border-subtle bg-surface px-4 py-3 shadow-sm">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="truncate text-lg font-semibold tracking-tight text-primary">
              {t('configEditor.title')}
            </h1>
            {isDirty ? <StatusBadge variant="warn" label={t('vnodes.form.unsavedBadge')} /> : null}
          </div>
          <p className="truncate font-mono text-xs text-secondary">
            {t('configEditor.subtitle', {
              vnodeTitle: vnode.title,
              configPath: vnode.config_path ?? '—',
            })}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <Badge
            variant={activeSubsCount > 0 ? 'warn' : 'neutral'}
            className="gap-1.5 py-1 text-xs tabular-nums"
          >
            <Users className="size-3.5" aria-hidden="true" />
            {t('configEditor.activeSubscribers', { count: activeSubsCount })}
          </Badge>
          {reloadCmd ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!canQuickReload || remoteExec.isPending}
              onClick={() => setHeaderReloadConfirmOpen(true)}
            >
              <RefreshCw
                className={remoteExec.isPending ? 'size-4 animate-spin' : 'size-4'}
                aria-hidden="true"
              />
              {t('configEditor.reloadCore')}
            </Button>
          ) : null}
          <Button type="button" variant="secondary" size="sm" onClick={() => setBackupsOpen(true)}>
            <History className="size-4" aria-hidden="true" />
            {t('configEditor.backupsButton')}
          </Button>
          <Button asChild variant="secondary" size="sm">
            <Link to={`/vnodes/${validId}${fromServer ? `?fromServer=${fromServer}` : ''}`}>
              <ArrowLeft className="size-4" aria-hidden="true" />
              {t('configEditor.backToVnode')}
            </Link>
          </Button>
        </div>
      </div>

      {configQuery.isError ? (
        <ErrorState
          title={t('configEditor.readErrorTitle')}
          message={configQuery.error.message}
          onRetry={() => void configQuery.refetch()}
        />
      ) : null}

      {portSyncError ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <div>
            <AlertTitle>{t('configEditor.portSync.failedTitle')}</AlertTitle>
            <AlertDescription>{portSyncError}</AlertDescription>
          </div>
        </Alert>
      ) : null}

      {splitBrainState ? (
        <Alert variant={splitBrainState.autoReverted ? 'warn' : 'error'}>
          <AlertTriangle className="size-4" aria-hidden="true" />
          <div className="flex flex-1 flex-wrap items-center justify-between gap-3">
            <div>
              <AlertTitle>{t('configEditor.portSync.splitBrainTitle')}</AlertTitle>
              <AlertDescription>
                {splitBrainState.autoReverted
                  ? t('configEditor.portSync.splitBrainReverted')
                  : t('configEditor.portSync.splitBrainRevertFailed')}
              </AlertDescription>
            </div>
            {!splitBrainState.autoReverted ? (
              <Button
                type="button"
                size="sm"
                variant="destructive"
                disabled={updateVnodeMutation.isPending}
                onClick={() => void handleRevertDbPorts()}
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                {t('configEditor.portSync.revertButton')}
              </Button>
            ) : null}
          </div>
        </Alert>
      ) : null}

      {writeMutation.error ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <div>
            <AlertTitle>{t('configEditor.writeErrorTitle')}</AlertTitle>
            <AlertDescription>{writeMutation.error.message}</AlertDescription>
          </div>
        </Alert>
      ) : null}

      {writeResult ? (
        <ConfigPostSaveBanner
          npId={validId}
          vnode={vnode}
          writeResult={writeResult}
          whitelist={whitelistQuery.data ?? []}
        />
      ) : null}

      {rawMode ? (
        <Alert variant="error">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <div>
            <AlertTitle>{t('configEditor.rawModeDangerTitle')}</AlertTitle>
            <AlertDescription>{t('configEditor.rawModeDangerDescription')}</AlertDescription>
          </div>
        </Alert>
      ) : null}

      {/* Эвристический блок ручной проверки портов перед записью */}
      {isDirty && portAnalysis.hasMismatch ? (
        <Alert variant="warn" className="flex-col items-stretch gap-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div className="flex items-start gap-2">
              <Network className="mt-0.5 size-4 shrink-0" aria-hidden="true" />
              <div>
                <AlertTitle>{t('configEditor.portSync.detectedTitle')}</AlertTitle>
                <AlertDescription>
                  {t('configEditor.portSync.detectedDescription', {
                    proto: vnode.proto_port ?? '—',
                    metrics: vnode.metrics_port ?? '—',
                  })}
                </AlertDescription>
              </div>
            </div>
            <div className="flex items-center gap-2">
              <Checkbox
                id="sync-ports-checkbox"
                checked={syncPortsEnabled}
                onCheckedChange={(v) => {
                  setSyncPortsEnabled(Boolean(v));
                  setPortSyncError(null);
                }}
              />
              <Label
                htmlFor="sync-ports-checkbox"
                className="text-sm font-medium text-primary cursor-pointer"
              >
                {t('configEditor.portSync.syncCheckbox')}
              </Label>
            </div>
          </div>

          {syncPortsEnabled ? (
            <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 rounded-md border border-border-subtle bg-surface p-3">
              {portAnalysis.suggestedProtoPort !== null ? (
                <div className="space-y-1">
                  <Label htmlFor="sync-proto-port" className="text-xs">
                    {t('configEditor.portSync.protoLabel', {
                      db: vnode.proto_port ?? '—',
                      config: portAnalysis.suggestedProtoPort,
                    })}
                  </Label>
                  <Input
                    id="sync-proto-port"
                    type="number"
                    min={1}
                    max={65535}
                    value={targetProtoPortStr}
                    onChange={(e) => {
                      setOverrideProtoPort(e.target.value);
                      setPortSyncError(null);
                    }}
                    className="h-8 font-mono text-sm"
                  />
                </div>
              ) : null}
              {portAnalysis.suggestedMetricsPort !== null ? (
                <div className="space-y-1">
                  <Label htmlFor="sync-metrics-port" className="text-xs">
                    {t('configEditor.portSync.metricsLabel', {
                      db: vnode.metrics_port ?? '—',
                      config: portAnalysis.suggestedMetricsPort,
                    })}
                  </Label>
                  <Input
                    id="sync-metrics-port"
                    type="number"
                    min={1}
                    max={65535}
                    value={targetMetricsPortStr}
                    onChange={(e) => {
                      setOverrideMetricsPort(e.target.value);
                      setPortSyncError(null);
                    }}
                    className="h-8 font-mono text-sm"
                  />
                </div>
              ) : null}
            </div>
          ) : null}
        </Alert>
      ) : null}

      {!configQuery.isError ? (
        <Card>
          <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 rounded-t-lg border-b border-border-subtle bg-surface py-3">
            <div className="flex flex-wrap items-center gap-3">
              <div className="w-40">
                <Select
                  value={activeLanguage}
                  onValueChange={(val) => setManualSyntax(val as CodeLanguage)}
                >
                  <SelectTrigger aria-label={t('configEditor.syntaxLabel')} className="h-8 text-sm">
                    <SelectValue />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="json">{t('configEditor.syntaxJson')}</SelectItem>
                    <SelectItem value="yaml">{t('configEditor.syntaxYaml')}</SelectItem>
                    <SelectItem value="plain">{t('configEditor.syntaxPlain')}</SelectItem>
                  </SelectContent>
                </Select>
              </div>

              <div className="flex items-center gap-2">
                <Switch
                  id="config-raw-mode"
                  checked={rawMode}
                  onCheckedChange={handleRawModeToggle}
                />
                <Label htmlFor="config-raw-mode" className="text-sm font-medium text-secondary">
                  {t('configEditor.rawModeLabel')}
                </Label>
              </div>

              {activeLanguage === 'json' ? (
                <Button
                  type="button"
                  size="sm"
                  variant={showTree ? 'secondary' : 'ghost'}
                  onClick={() => setShowTree((prev) => !prev)}
                >
                  <FolderTree className="size-3.5" aria-hidden="true" />
                  {t('configEditor.jsonTreeButton')}
                </Button>
              ) : null}
            </div>

            <div className="flex items-center gap-2">
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={!isDirty || writing}
                onClick={() => {
                  setEditedContent(null);
                  setOverrideProtoPort(null);
                  setOverrideMetricsPort(null);
                  setPortSyncError(null);
                }}
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                {t('common.reset')}
              </Button>
              <Button
                type="button"
                size="sm"
                disabled={!isDirty || writing}
                onClick={() => setDiffOpen(true)}
              >
                <Diff className="size-3.5" aria-hidden="true" />
                {t('configEditor.reviewDiff')}
              </Button>
            </div>
          </CardHeader>

          <CardContent className="space-y-3 pt-4">
            {!rawMode ? (
              <p className="text-sm text-secondary">{t('configEditor.rawModeSafeNote')}</p>
            ) : null}

            <div
              className={
                showTree && activeLanguage === 'json'
                  ? 'grid grid-cols-1 gap-4 lg:grid-cols-[300px_1fr]'
                  : ''
              }
            >
              {showTree && activeLanguage === 'json' ? (
                <ConfigJsonTree
                  data={treeData}
                  isStaleInvalid={!parsedJson.ok}
                  onSelectPath={handleSelectJsonPath}
                  onDeletePath={handleDeleteJsonPath}
                />
              ) : null}

              <CodeEditor
                editorRef={editorRef}
                value={currentContent}
                onChange={setEditedContent}
                language={activeLanguage}
                minHeight="480px"
                ariaLabel={t('configEditor.editorAriaLabel')}
              />
            </div>
          </CardContent>
        </Card>
      ) : null}

      <ConfigBackupsSheet
        open={backupsOpen}
        onOpenChange={setBackupsOpen}
        npId={validId}
        configPath={vnode.config_path ?? '—'}
        serverContent={serverContent}
        isDirty={isDirty}
        transferUsers={!rawMode}
        onRolledBack={(res) => {
          setEditedContent(null);
          setOverrideProtoPort(null);
          setOverrideMetricsPort(null);
          setPortSyncError(null);
          setSplitBrainState(null);
          setWriteResult({
            success: res.success,
            message: res.message,
            tip: res.tip,
            sub_ready_link: res.sub_ready_link,
          });
        }}
      />

      <ConfigDiffDialog
        open={diffOpen}
        onOpenChange={setDiffOpen}
        configPath={vnode.config_path ?? '—'}
        before={serverContent}
        after={currentContent}
        isWriting={writing}
        onConfirmWrite={handleConfirmFromDiff}
      />

      <ConfirmDialog
        open={rawDangerConfirmOpen}
        onOpenChange={setRawDangerConfirmOpen}
        title={t('configEditor.rawModeConfirmTitle')}
        description={t('configEditor.rawModeConfirmDescription')}
        confirmLabel={t('configEditor.rawModeConfirmButton')}
        variant="destructive"
        isPending={writing}
        onConfirm={executeWrite}
      />

      <ConfirmDialog
        open={pendingRawMode !== null}
        onOpenChange={(open) => !open && setPendingRawMode(null)}
        title={t('configEditor.rawModeSwitchDirtyTitle')}
        description={t('configEditor.rawModeSwitchDirtyDescription')}
        confirmLabel={t('configEditor.rawModeSwitchDirtyConfirm')}
        variant="destructive"
        onConfirm={() => {
          if (pendingRawMode !== null) {
            setRawMode(pendingRawMode);
            setEditedContent(null);
            setOverrideProtoPort(null);
            setOverrideMetricsPort(null);
            setPortSyncError(null);
          }
          setPendingRawMode(null);
        }}
      />

      <ConfirmDialog
        open={headerReloadConfirmOpen}
        onOpenChange={setHeaderReloadConfirmOpen}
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
        onConfirm={handleQuickReload}
      />
    </div>
  );
}
