import type { NodeVnodeItem, VnodeDetail } from '@/api/dto/nodes';
import { isApiError } from '@/api/errors';
import { useUpdateVnode } from '@/api/nodes';
import { StatusBadge } from '@/components/common/StatusBadge';
import { UnsavedChangesGuard } from '@/components/common/UnsavedChangesGuard';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { VnodePortsSection } from '@/features/nodes/VnodePortsSection';
import { VnodeSentinelFields } from '@/features/nodes/VnodeSentinelFields';
import {
  type VnodeDraftValues,
  buildVnodeUpdatePayload,
  getOccupiedSiblingPorts,
} from '@/features/nodes/vnodePayload';
import { AlertCircle, AlertTriangle, Loader2, RotateCcw, Save } from 'lucide-react';
import { type Ref, useEffect, useImperativeHandle, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

export interface VnodeEditFormHandle {
  save: () => void;
  reset: () => void;
}

interface VnodeEditFormProps {
  npId: number;
  vnode: VnodeDetail;
  siblings: NodeVnodeItem[];
  formRef?: Ref<VnodeEditFormHandle>;
  onStateChange?: (state: { isDirty: boolean; isSaving: boolean }) => void;
  onPortsUpdated: () => void;
  onSaved?: () => void;
}

function toInitialDraft(vnode: VnodeDetail): VnodeDraftValues {
  return {
    title: vnode.title,
    config_path: vnode.config_path ?? '',
    proto_port: vnode.proto_port ?? 0,
    metrics_port: vnode.metrics_port,
    sub_node_address: vnode.sub_node_address ?? '',
    clear_sub_node_address: false,
    reload_core_command: vnode.reload_core_command ?? '',
    clear_reload_core_command: false,
    metrics_command: vnode.metrics_command ?? '',
    clear_metrics_command: false,
    user_visible: vnode.user_visible,
    constant_node_data_json: JSON.stringify(vnode.constant_node_data_obj ?? {}, null, 2),
  };
}

export function VnodeEditForm({
  npId,
  vnode,
  siblings,
  formRef,
  onStateChange,
  onPortsUpdated,
  onSaved,
}: VnodeEditFormProps) {
  const { t } = useTranslation();
  const updateVnode = useUpdateVnode(npId, vnode.node_id);

  const [draft, setDraft] = useState<VnodeDraftValues>(() => toInitialDraft(vnode));
  const [clientError, setClientError] = useState<{ field?: string; message: string } | null>(null);

  const occupiedPorts = useMemo(() => getOccupiedSiblingPorts(siblings, npId), [siblings, npId]);
  const computed = useMemo(() => buildVnodeUpdatePayload(vnode, draft), [vnode, draft]);
  const isDirty = computed.ok ? computed.hasChanges : true;

  useEffect(() => {
    onStateChange?.({ isDirty, isSaving: updateVnode.isPending });
  }, [isDirty, updateVnode.isPending, onStateChange]);

  const apiErr = isApiError(updateVnode.error) ? updateVnode.error : null;
  const isPortConflict = apiErr?.status === 409;
  const portsInvalid =
    isPortConflict ||
    (!computed.ok &&
      (computed.errorCode === 'ports_equal' || computed.errorCode === 'port_range')) ||
    clientError?.field === 'ports';

  function handleReset() {
    setDraft(toInitialDraft(vnode));
    setClientError(null);
    updateVnode.reset();
  }

  async function handleSave() {
    setClientError(null);
    updateVnode.reset();

    if (!computed.ok) {
      if (computed.errorCode === 'ports_equal') {
        setClientError({ field: 'ports', message: t('vnodes.form.portsEqualError') });
      } else if (computed.errorCode === 'port_range') {
        setClientError({ field: 'ports', message: t('vnodes.form.portRangeError') });
      } else if (computed.errorCode === 'sub_domain_length') {
        setClientError({ field: 'sub', message: t('vnodes.form.subDomainLengthError') });
      } else if (computed.errorCode === 'invalid_json') {
        setClientError({ field: 'json', message: t('vnodes.form.invalidJsonError') });
      } else if (computed.errorCode === 'not_object') {
        setClientError({ field: 'json', message: t('vnodes.form.notObjectError') });
      } else if (computed.errorCode === 'forbidden_key') {
        setClientError({
          field: 'json',
          message: t('vnodes.form.forbiddenKeyError', { key: computed.forbiddenKey ?? '' }),
        });
      }
      return;
    }

    if (!computed.hasChanges) {
      toast.info(t('nodes.form.noChanges'), { duration: 2500 });
      return;
    }

    try {
      await updateVnode.mutateAsync(computed.payload);
      toast.success(t('vnodes.form.saveSuccess'), { duration: 3000 });
      onSaved?.();
      if (computed.portsChanged) {
        onPortsUpdated();
      }
    } catch {
      // Серверная ошибка отображается красным баннером
    }
  }

  useImperativeHandle(formRef, () => ({
    save: () => {
      void handleSave();
    },
    reset: () => {
      handleReset();
    },
  }));

  return (
    <>
      <UnsavedChangesGuard when={isDirty} />

      <Card>
        <CardHeader className="flex flex-row flex-wrap items-center justify-between gap-3 rounded-t-lg border-b border-border-subtle bg-surface py-3.5">
          <div className="flex items-center gap-2.5">
            <CardTitle>{t('vnodes.form.sectionTitle')}</CardTitle>
            {isDirty ? <StatusBadge variant="warn" label={t('vnodes.form.unsavedBadge')} /> : null}
          </div>
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!isDirty || updateVnode.isPending}
              onClick={handleReset}
            >
              <RotateCcw className="size-3.5" aria-hidden="true" />
              {t('common.reset')}
            </Button>
            <Button
              type="button"
              size="sm"
              disabled={!isDirty || updateVnode.isPending}
              onClick={() => void handleSave()}
            >
              {updateVnode.isPending ? (
                <Loader2 className="size-3.5 animate-spin" aria-hidden="true" />
              ) : (
                <Save className="size-3.5" aria-hidden="true" />
              )}
              {updateVnode.isPending ? t('vnodes.form.saving') : t('common.save')}
            </Button>
          </div>
        </CardHeader>

        <CardContent className="space-y-5 pt-5">
          {updateVnode.error ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <div>
                <AlertTitle>
                  {isPortConflict ? t('vnodes.form.portConflictTitle') : t('errors.generic')}
                </AlertTitle>
                <AlertDescription>{updateVnode.error.message}</AlertDescription>
              </div>
            </Alert>
          ) : null}

          {clientError ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <div>
                <AlertTitle>{t('errors.validation')}</AlertTitle>
                <AlertDescription>{clientError.message}</AlertDescription>
              </div>
            </Alert>
          ) : null}

          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="vnode-title">{t('vnodes.form.titleLabel')}</Label>
              <Input
                id="vnode-title"
                disabled={updateVnode.isPending}
                value={draft.title}
                onChange={(e) => setDraft((prev) => ({ ...prev, title: e.target.value }))}
              />
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="vnode-config-path">{t('vnodes.form.configPathLabel')}</Label>
              <Input
                id="vnode-config-path"
                className="font-mono"
                disabled={updateVnode.isPending}
                value={draft.config_path}
                onChange={(e) => setDraft((prev) => ({ ...prev, config_path: e.target.value }))}
              />
            </div>
          </div>

          <VnodePortsSection
            nodeTitle={vnode.node_title ?? `#${vnode.node_id}`}
            protoPort={draft.proto_port}
            metricsPort={draft.metrics_port}
            portsInvalid={portsInvalid}
            occupiedPorts={occupiedPorts}
            disabled={updateVnode.isPending}
            onProtoPortChange={(port) => setDraft((prev) => ({ ...prev, proto_port: port }))}
            onMetricsPortChange={(port) => setDraft((prev) => ({ ...prev, metrics_port: port }))}
          />

          <VnodeSentinelFields
            nodeIp={vnode.ip}
            subNodeAddress={draft.sub_node_address}
            clearSubNodeAddress={draft.clear_sub_node_address}
            onSubNodeAddressChange={(val) =>
              setDraft((prev) => ({ ...prev, sub_node_address: val }))
            }
            onToggleClearSubNodeAddress={() =>
              setDraft((prev) => ({
                ...prev,
                clear_sub_node_address: !prev.clear_sub_node_address,
              }))
            }
            reloadCoreCommand={draft.reload_core_command}
            clearReloadCoreCommand={draft.clear_reload_core_command}
            onReloadCoreCommandChange={(val) =>
              setDraft((prev) => ({ ...prev, reload_core_command: val }))
            }
            onToggleClearReloadCoreCommand={() =>
              setDraft((prev) => ({
                ...prev,
                clear_reload_core_command: !prev.clear_reload_core_command,
              }))
            }
            metricsCommand={draft.metrics_command}
            clearMetricsCommand={draft.clear_metrics_command}
            onMetricsCommandChange={(val) =>
              setDraft((prev) => ({ ...prev, metrics_command: val }))
            }
            onToggleClearMetricsCommand={() =>
              setDraft((prev) => ({
                ...prev,
                clear_metrics_command: !prev.clear_metrics_command,
              }))
            }
            subError={clientError?.field === 'sub' ? clientError.message : null}
            disabled={updateVnode.isPending}
          />

          <div className="rounded-lg border border-border-subtle bg-elevated/40 p-4 space-y-2.5">
            <div className="flex items-center justify-between gap-4">
              <Label htmlFor="vnode-user-visible">{t('vnodes.form.userVisibleLabel')}</Label>
              <Switch
                id="vnode-user-visible"
                checked={draft.user_visible}
                disabled={updateVnode.isPending}
                onCheckedChange={(checked) =>
                  setDraft((prev) => ({ ...prev, user_visible: checked }))
                }
              />
            </div>
            <div className="flex items-start gap-2 text-xs text-status-warn">
              <AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
              <span>{t('vnodes.form.userVisibleWarning')}</span>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="vnode-constant-json">{t('vnodes.form.constantDataLabel')}</Label>
            <p className="text-xs text-secondary">{t('vnodes.form.constantDataHint')}</p>
            <Textarea
              id="vnode-constant-json"
              rows={8}
              className="font-mono text-xs leading-relaxed"
              invalid={clientError?.field === 'json'}
              disabled={updateVnode.isPending}
              value={draft.constant_node_data_json}
              onChange={(e) =>
                setDraft((prev) => ({ ...prev, constant_node_data_json: e.target.value }))
              }
            />
          </div>
        </CardContent>
      </Card>
    </>
  );
}
