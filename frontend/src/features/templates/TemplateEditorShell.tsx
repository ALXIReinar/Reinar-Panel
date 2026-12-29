import { isApiError } from '@/api/errors';
import { type TemplateDetail, type TemplateWarning, useUpdateTemplate } from '@/api/templates';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { TemplateCliCmdsSection } from '@/features/templates/TemplateCliCmdsSection';
import { TemplateCoreApiSection } from '@/features/templates/TemplateCoreApiSection';
import { TemplateGeneralSection } from '@/features/templates/TemplateGeneralSection';
import { TemplateInjectorsSection } from '@/features/templates/TemplateInjectorsSection';
import { TemplateSubSection } from '@/features/templates/TemplateSubSection';
import { TemplateUserJsonSection } from '@/features/templates/TemplateUserJsonSection';
import {
  type TemplateFormState,
  type TemplateProbeInput,
  buildTemplateUpdatePayload,
  isTemplateFormDirty,
  toTemplateFormState,
} from '@/features/templates/templateValidation';
import { cn } from '@/utils/cn';
import { AlertCircle, CheckCircle2, Circle, XCircle } from 'lucide-react';
import { type Ref, useCallback, useEffect, useImperativeHandle, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

export type StageKey = 'general' | 'user-json' | 'subscription' | 'core-api' | 'cli' | 'injectors';
type StageStatus = 'ok' | 'error' | 'na';

export interface TemplateEditorShellHandle {
  save: () => void;
  reset: () => void;
}

interface TemplateEditorShellProps {
  shellRef?: Ref<TemplateEditorShellHandle>;
  template: TemplateDetail;
  readOnly: boolean;
  activeStage: StageKey;
  onStageChange: (stage: StageKey) => void;
  onStateChange: (state: {
    mainDirty: boolean;
    injectorsDirty: boolean;
    canSave: boolean;
    isSaving: boolean;
  }) => void;
  onSaved: (flags: {
    changedScripts: boolean;
    changedUrlTmp: boolean;
    warnings: TemplateWarning[];
  }) => void;
}

function isValidJson(raw: string): boolean {
  if (!raw.trim()) return true;
  try {
    JSON.parse(raw);
    return true;
  } catch {
    return false;
  }
}

export function TemplateEditorShell({
  shellRef,
  template,
  readOnly,
  activeStage,
  onStageChange,
  onStateChange,
  onSaved,
}: TemplateEditorShellProps) {
  const { t } = useTranslation();
  const updateMutation = useUpdateTemplate();
  const [initial] = useState<TemplateFormState>(() => toTemplateFormState(template));
  const [form, setForm] = useState<TemplateFormState>(initial);
  const [probe, setProbe] = useState<TemplateProbeInput>({
    testConfigLink: '',
    testNodeConstants: '',
  });
  const [fieldErrors, setFieldErrors] = useState<Record<string, string>>({});
  const [saveError, setSaveError] = useState<{ status?: number; message: string } | null>(null);
  const [injectorsDirty, setInjectorsDirty] = useState(false);

  const mainDirty = !readOnly && isTemplateFormDirty(initial, form);
  const canSave = mainDirty || Boolean(probe.testConfigLink.trim());

  useEffect(() => {
    onStateChange({
      mainDirty,
      injectorsDirty,
      canSave,
      isSaving: updateMutation.isPending,
    });
  }, [mainDirty, injectorsDirty, canSave, updateMutation.isPending, onStateChange]);

  const handleFieldChange = useCallback(
    <K extends keyof TemplateFormState>(key: K, value: TemplateFormState[K]) => {
      setForm((prev) => ({ ...prev, [key]: value }));
      setFieldErrors((prev) => {
        if (!(key in prev)) return prev;
        const next = { ...prev };
        delete next[key];
        return next;
      });
    },
    [],
  );

  // Роадмап готовности этапов шаблона: цветная левая полоса + иконка статуса (B-03, P2 #14)
  const stages = useMemo<
    Array<{ key: StageKey; step: number; label: string; status: StageStatus }>
  >(() => {
    const checkFailed = Boolean(template.check_status?.toLowerCase().includes('fail'));
    const generalStatus: StageStatus =
      fieldErrors.title || fieldErrors.url_tmp
        ? 'error'
        : form.title.trim() && form.url_tmp.trim()
          ? 'ok'
          : 'na';

    const userJsonStatus: StageStatus =
      fieldErrors.required_user_data_obj ||
      fieldErrors.constant_user_data_obj ||
      !isValidJson(form.required_user_data_obj) ||
      !isValidJson(form.constant_user_data_obj)
        ? 'error'
        : form.required_user_data_obj.trim()
          ? 'ok'
          : 'na';

    const subStatus: StageStatus =
      fieldErrors.sub_prepare_script || fieldErrors.sub_required_libs || checkFailed
        ? 'error'
        : form.sub_prepare_script?.trim()
          ? 'ok'
          : 'na';

    const coreApiHasAny = Boolean(
      form.api_bulk_add_user_script?.trim() ||
        form.api_bulk_delete_user_script?.trim() ||
        form.api_metrics_script?.trim() ||
        form.metrics_parser_code?.trim() ||
        form.config2json_script?.trim() ||
        form.json2config_script?.trim(),
    );
    const coreApiStatus: StageStatus =
      fieldErrors.api_bulk_add_user_script ||
      fieldErrors.api_bulk_delete_user_script ||
      fieldErrors.api_metrics_script ||
      fieldErrors.metrics_parser_code ||
      fieldErrors.config2json_script ||
      fieldErrors.json2config_script
        ? 'error'
        : coreApiHasAny
          ? 'ok'
          : 'na';

    const cliStatus: StageStatus = fieldErrors.cli_cmds
      ? 'error'
      : form.cli_cmds.length > 0
        ? 'ok'
        : 'na';

    const injectorsStatus: StageStatus = template.user_injectors.length > 0 ? 'ok' : 'na';

    return [
      { key: 'general', step: 1, label: t('templates.tabs.general'), status: generalStatus },
      { key: 'user-json', step: 2, label: t('templates.tabs.userJson'), status: userJsonStatus },
      { key: 'subscription', step: 3, label: t('templates.tabs.subscription'), status: subStatus },
      { key: 'core-api', step: 4, label: t('templates.tabs.coreApi'), status: coreApiStatus },
      { key: 'cli', step: 5, label: t('templates.tabs.cli'), status: cliStatus },
      {
        key: 'injectors',
        step: 6,
        label: `${t('templates.tabs.injectors')} (${template.user_injectors.length})`,
        status: injectorsStatus,
      },
    ];
  }, [t, form, fieldErrors, template.check_status, template.user_injectors.length]);

  async function handleSave() {
    setSaveError(null);
    setFieldErrors({});
    const built = buildTemplateUpdatePayload(initial, form, probe);
    if (!built.ok) {
      setFieldErrors(built.fieldErrors);
      setSaveError({ message: built.summary });
      return;
    }
    if (built.isEmpty) {
      toast.info(t('templates.toasts.noChanges'));
      return;
    }
    try {
      const updated = await updateMutation.mutateAsync({
        tmpId: template.id,
        payload: built.payload,
      });
      const warnings = updated.warnings ?? [];
      toast.success(t('templates.toasts.saved'));
      onSaved({
        changedScripts: built.changedScripts,
        changedUrlTmp: built.changedUrlTmp,
        warnings,
      });
    } catch (err) {
      if (isApiError(err)) {
        if (err.fieldErrors) setFieldErrors(err.fieldErrors);
        setSaveError({ status: err.status, message: err.message });
      } else {
        setSaveError({ message: err instanceof Error ? err.message : t('errors.generic') });
      }
    }
  }

  useImperativeHandle(shellRef, () => ({
    save: () => {
      void handleSave();
    },
    reset: () => {
      setForm(initial);
      setFieldErrors({});
      setSaveError(null);
    },
  }));

  return (
    <div className="space-y-4">
      {saveError ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <div className="min-w-0">
            <AlertTitle>
              {saveError.status === 503
                ? t('templates.errors.sandboxUnavailable')
                : t('templates.errors.saveFailed')}
            </AlertTitle>
            <AlertDescription className="font-mono text-xs whitespace-pre-wrap break-all">
              {saveError.message}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      {/* Интерактивный роадмап этапов шаблона с цветной левой границей статуса (P2 #14) */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-6">
        {stages.map((st) => {
          const active = activeStage === st.key;
          const statusLeftBorder =
            st.status === 'ok'
              ? 'border-l-status-ok'
              : st.status === 'error'
                ? 'border-l-status-error'
                : 'border-l-border-strong';
          return (
            <button
              key={st.key}
              type="button"
              onClick={() => onStageChange(st.key)}
              className={cn(
                'flex items-center justify-between gap-2 rounded-lg border border-l-4 px-3 py-2.5 text-left transition-colors cursor-pointer',
                statusLeftBorder,
                active
                  ? 'border-y-brand-primary border-r-brand-primary bg-brand-tint/60 text-primary'
                  : 'border-y-border-subtle border-r-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
              )}
            >
              <div className="min-w-0">
                <div className="font-mono text-xs text-muted">
                  {t('templates.editor.stepLabel', { step: st.step })}
                </div>
                <div className="truncate text-sm font-semibold text-primary">{st.label}</div>
              </div>
              {st.status === 'ok' ? (
                <CheckCircle2
                  className="size-4 shrink-0 text-status-ok"
                  aria-label={t('templates.editor.statusReady')}
                />
              ) : st.status === 'error' ? (
                <XCircle
                  className="size-4 shrink-0 text-status-error"
                  aria-label={t('templates.editor.statusFailed')}
                />
              ) : (
                <Circle
                  className="size-4 shrink-0 text-muted"
                  aria-label={t('templates.editor.statusNa')}
                />
              )}
            </button>
          );
        })}
      </div>

      {/* Активный этап */}
      <div className="pt-1">
        {activeStage === 'general' ? (
          <TemplateGeneralSection
            form={form}
            checkStatus={template.check_status}
            readOnly={readOnly}
            fieldErrors={fieldErrors}
            onChange={handleFieldChange}
          />
        ) : activeStage === 'user-json' ? (
          <TemplateUserJsonSection
            form={form}
            readOnly={readOnly}
            fieldErrors={fieldErrors}
            onChange={handleFieldChange}
          />
        ) : activeStage === 'subscription' ? (
          <TemplateSubSection
            form={form}
            probe={probe}
            readOnly={readOnly}
            fieldErrors={fieldErrors}
            onChange={handleFieldChange}
            onProbeChange={setProbe}
          />
        ) : activeStage === 'core-api' ? (
          <TemplateCoreApiSection
            form={form}
            readOnly={readOnly}
            fieldErrors={fieldErrors}
            onChange={handleFieldChange}
          />
        ) : activeStage === 'cli' ? (
          <TemplateCliCmdsSection
            commands={form.cli_cmds}
            readOnly={readOnly}
            error={fieldErrors.cli_cmds}
            onChange={(next) => handleFieldChange('cli_cmds', next)}
          />
        ) : (
          <TemplateInjectorsSection
            tmpId={template.id}
            initialInjectors={template.user_injectors}
            readOnly={readOnly}
            onDirtyChange={setInjectorsDirty}
          />
        )}
      </div>
    </div>
  );
}
