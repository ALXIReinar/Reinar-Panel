import { CodeEditor } from '@/components/common/CodeEditor';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { SentinelCodeField } from '@/features/templates/SentinelCodeField';
import type {
  TemplateFormState,
  TemplateProbeInput,
} from '@/features/templates/templateValidation';
import { ChevronDown, ChevronRight, Eraser } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface TemplateSubSectionProps {
  form: TemplateFormState;
  probe: TemplateProbeInput;
  readOnly: boolean;
  fieldErrors: Record<string, string>;
  onChange: <K extends keyof TemplateFormState>(key: K, value: TemplateFormState[K]) => void;
  onProbeChange: (next: TemplateProbeInput) => void;
}

export function TemplateSubSection({
  form,
  probe,
  readOnly,
  fieldErrors,
  onChange,
  onProbeChange,
}: TemplateSubSectionProps) {
  const { t } = useTranslation();
  const [probeOpen, setProbeOpen] = useState(false);
  const probeContentRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (probeOpen) {
      window.requestAnimationFrame(() => {
        probeContentRef.current?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
      });
    }
  }, [probeOpen]);

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t('templates.sections.subscriptionTitle')}</CardTitle>
          <CardDescription>{t('templates.sections.subscriptionDescription')}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Label htmlFor="tpl-sub-libs" className="font-mono text-xs">
                  sub_required_libs
                </Label>
                {form.sub_required_libs === null ? <Badge variant="neutral">NULL</Badge> : null}
              </div>
              {!readOnly && form.sub_required_libs !== null ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => onChange('sub_required_libs', null)}
                >
                  <Eraser className="size-3.5" aria-hidden="true" />
                  {t('templates.editor.clearNull')}
                </Button>
              ) : null}
            </div>
            <Input
              id="tpl-sub-libs"
              className="font-mono text-xs"
              value={form.sub_required_libs ?? ''}
              onChange={(e) => onChange('sub_required_libs', e.target.value)}
              disabled={readOnly}
              placeholder="base64,urllib,cryptography"
            />
            <p className="text-xs text-muted">{t('templates.fields.libsHint')}</p>
          </div>

          <SentinelCodeField
            label="sub_prepare_script"
            description={t('templates.fields.subPrepareHint')}
            value={form.sub_prepare_script}
            onChange={(next) => onChange('sub_prepare_script', next)}
            language="python"
            minHeight="280px"
            readOnly={readOnly}
            error={fieldErrors.sub_prepare_script}
            defaultTemplate={'def prepare_sub(items):\n    return items\n'}
          />
        </CardContent>
      </Card>

      {!readOnly ? (
        <Card>
          <CardHeader className="py-3">
            <button
              type="button"
              className="flex w-full items-center justify-between text-left"
              onClick={() => setProbeOpen((v) => !v)}
            >
              <div>
                <CardTitle className="text-sm">{t('templates.probe.title')}</CardTitle>
                <CardDescription className="text-xs">
                  {t('templates.probe.description')}
                </CardDescription>
              </div>
              {probeOpen ? (
                <ChevronDown className="size-4 text-muted" aria-hidden="true" />
              ) : (
                <ChevronRight className="size-4 text-muted" aria-hidden="true" />
              )}
            </button>
          </CardHeader>
          {probeOpen ? (
            <CardContent className="border-t border-border-subtle pt-4">
              <div ref={probeContentRef} className="space-y-4">
                <div className="space-y-1.5">
                  <Label htmlFor="tpl-probe-link" className="font-mono text-xs">
                    test_config_link
                  </Label>
                  <Input
                    id="tpl-probe-link"
                    className="font-mono text-sm"
                    value={probe.testConfigLink}
                    onChange={(e) => onProbeChange({ ...probe, testConfigLink: e.target.value })}
                    placeholder="vless://{user_uuid}@{n_address}:443#Test"
                  />
                </div>
                <div className="space-y-1.5">
                  <Label className="font-mono text-xs">test_constant_node_data_obj</Label>
                  <CodeEditor
                    value={probe.testNodeConstants}
                    onChange={(next) => onProbeChange({ ...probe, testNodeConstants: next })}
                    language="json"
                    minHeight="120px"
                    ariaLabel="test_constant_node_data_obj"
                  />
                  {fieldErrors.test_constant_node_data_obj ? (
                    <p className="text-xs text-status-error">
                      {fieldErrors.test_constant_node_data_obj}
                    </p>
                  ) : null}
                </div>
              </div>
            </CardContent>
          ) : null}
        </Card>
      ) : null}
    </div>
  );
}
