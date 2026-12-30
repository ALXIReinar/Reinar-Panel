import { isApiError } from '@/api/errors';
import { type TemplateInjector, useUpdateTemplateInjectors } from '@/api/templates';
import { CodeEditor } from '@/components/common/CodeEditor';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { createRowId, parseJsonObject } from '@/features/templates/templateValidation';
import { AlertCircle, Plus, RotateCcw, Save, Trash2 } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface InjectorDraft {
  id: string;
  flatten_array_cursor: string;
  extractor_script: string;
  libs: string;
}

interface TemplateInjectorsSectionProps {
  tmpId: number;
  initialInjectors: TemplateInjector[];
  readOnly: boolean;
  onDirtyChange: (dirty: boolean) => void;
}

function toDrafts(items: TemplateInjector[]): InjectorDraft[] {
  return items.map((item) => ({
    id: createRowId('inj'),
    flatten_array_cursor: item.flatten_array_cursor,
    extractor_script: item.extractor_script,
    libs: item.libs ?? '',
  }));
}

function draftsEqual(a: TemplateInjector[], b: InjectorDraft[]): boolean {
  if (a.length !== b.length) return false;
  return a.every(
    (item, idx) =>
      item.flatten_array_cursor === b[idx]?.flatten_array_cursor &&
      item.extractor_script === b[idx]?.extractor_script &&
      (item.libs ?? '') === b[idx]?.libs,
  );
}

export function TemplateInjectorsSection({
  tmpId,
  initialInjectors,
  readOnly,
  onDirtyChange,
}: TemplateInjectorsSectionProps) {
  const { t } = useTranslation();
  const mutation = useUpdateTemplateInjectors();
  const [drafts, setDrafts] = useState<InjectorDraft[]>(() => toDrafts(initialInjectors));
  const [probeNodeConstants, setProbeNodeConstants] = useState('');
  const [errorBanner, setErrorBanner] = useState<{ status?: number; message: string } | null>(null);

  const dirty = !readOnly && !draftsEqual(initialInjectors, drafts);

  useEffect(() => {
    onDirtyChange(dirty);
    return () => onDirtyChange(false);
  }, [dirty, onDirtyChange]);

  function updateItem(id: string, patch: Partial<InjectorDraft>) {
    setDrafts((prev) => prev.map((row) => (row.id === id ? { ...row, ...patch } : row)));
  }

  async function handleSave() {
    setErrorBanner(null);
    for (let i = 0; i < drafts.length; i++) {
      if ((drafts[i]?.extractor_script.trim().length ?? 0) < 1) {
        setErrorBanner({ message: t('templates.injectors.emptyScriptError', { index: i + 1 }) });
        return;
      }
    }
    let testConstants: Record<string, unknown> | undefined;
    if (probeNodeConstants.trim()) {
      const parsed = parseJsonObject(probeNodeConstants);
      if (!parsed.ok) {
        setErrorBanner({ message: parsed.error });
        return;
      }
      testConstants = parsed.value;
    }
    try {
      await mutation.mutateAsync({
        tmpId,
        body: {
          user_injectors: drafts.map((item) => ({
            flatten_array_cursor: item.flatten_array_cursor,
            extractor_script: item.extractor_script,
            libs: item.libs.trim() ? item.libs.trim() : null,
          })),
          ...(testConstants ? { test_constant_node_data_obj: testConstants } : {}),
        },
      });
      toast.success(t('templates.toasts.injectorsSaved'));
    } catch (err) {
      setErrorBanner(
        isApiError(err)
          ? { status: err.status, message: err.message }
          : { message: err instanceof Error ? err.message : t('errors.generic') },
      );
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex items-center gap-2">
            <CardTitle>{t('templates.sections.injectorsTitle')}</CardTitle>
            {dirty ? <Badge variant="warn">{t('templates.editor.unsaved')}</Badge> : null}
          </div>
          <CardDescription>{t('templates.sections.injectorsDescription')}</CardDescription>
        </div>
        {!readOnly ? (
          <div className="flex flex-wrap items-center gap-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() =>
                setDrafts((prev) => [
                  ...prev,
                  {
                    id: createRowId('inj'),
                    flatten_array_cursor: '',
                    extractor_script: '',
                    libs: '',
                  },
                ])
              }
            >
              <Plus className="size-3.5" aria-hidden="true" />
              {t('templates.injectors.add')}
            </Button>
            {dirty ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                disabled={mutation.isPending}
                onClick={() => {
                  setDrafts(toDrafts(initialInjectors));
                  setErrorBanner(null);
                }}
              >
                <RotateCcw className="size-3.5" aria-hidden="true" />
                {t('common.reset')}
              </Button>
            ) : null}
            <Button
              type="button"
              size="sm"
              disabled={!dirty || mutation.isPending}
              onClick={() => void handleSave()}
            >
              <Save className="size-3.5" aria-hidden="true" />
              {t('templates.injectors.save')}
            </Button>
          </div>
        ) : null}
      </CardHeader>
      <CardContent className="space-y-4">
        {errorBanner ? (
          <Alert variant="error">
            <AlertCircle className="size-4" aria-hidden="true" />
            <div className="min-w-0">
              <AlertTitle>
                {errorBanner.status === 503
                  ? t('templates.errors.sandboxUnavailable')
                  : t('templates.errors.sandboxFailed')}
              </AlertTitle>
              <AlertDescription className="font-mono text-xs whitespace-pre-wrap break-all">
                {errorBanner.message}
              </AlertDescription>
            </div>
          </Alert>
        ) : null}

        {drafts.length === 0 ? (
          <p className="rounded-md border border-dashed border-border-strong bg-canvas/50 px-4 py-6 text-center text-xs text-muted">
            {t('templates.injectors.empty')}
          </p>
        ) : (
          drafts.map((item, idx) => (
            <div
              key={item.id}
              className="space-y-3 rounded-lg border border-border-subtle bg-elevated/40 p-4"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-xs font-semibold text-primary">
                  {t('templates.injectors.itemTitle', { index: idx + 1 })}
                </span>
                {!readOnly ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => setDrafts((prev) => prev.filter((r) => r.id !== item.id))}
                  >
                    <Trash2 className="size-3.5 text-status-error" aria-hidden="true" />
                    {t('common.delete')}
                  </Button>
                ) : null}
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="space-y-1">
                  <Label className="font-mono text-xs">flatten_array_cursor</Label>
                  <Input
                    className="font-mono text-xs"
                    value={item.flatten_array_cursor}
                    onChange={(e) => updateItem(item.id, { flatten_array_cursor: e.target.value })}
                    disabled={readOnly}
                    placeholder="inbounds___0___settings___clients"
                  />
                </div>
                <div className="space-y-1">
                  <Label className="font-mono text-xs">libs</Label>
                  <Input
                    className="font-mono text-xs"
                    value={item.libs}
                    onChange={(e) => updateItem(item.id, { libs: e.target.value })}
                    disabled={readOnly}
                    placeholder="base64,hashlib"
                  />
                </div>
              </div>
              <div className="space-y-1">
                <Label className="font-mono text-xs">extractor_script</Label>
                <CodeEditor
                  value={item.extractor_script}
                  onChange={(next) => updateItem(item.id, { extractor_script: next })}
                  language="python"
                  minHeight="170px"
                  readOnly={readOnly}
                  ariaLabel={`extractor_script #${idx + 1}`}
                />
              </div>
            </div>
          ))
        )}

        {!readOnly ? (
          <div className="space-y-1.5 border-t border-border-subtle pt-3">
            <Label className="font-mono text-xs">
              test_constant_node_data_obj ({t('templates.probe.optional')})
            </Label>
            <CodeEditor
              value={probeNodeConstants}
              onChange={setProbeNodeConstants}
              language="json"
              minHeight="90px"
              ariaLabel="test_constant_node_data_obj"
            />
          </div>
        ) : null}
      </CardContent>
    </Card>
  );
}
