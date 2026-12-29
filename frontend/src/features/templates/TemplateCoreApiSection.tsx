import { CodeEditor } from '@/components/common/CodeEditor';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { SentinelCodeField } from '@/features/templates/SentinelCodeField';
import type { TemplateFormState } from '@/features/templates/templateValidation';
import { Eraser } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface TemplateCoreApiSectionProps {
  form: TemplateFormState;
  readOnly: boolean;
  fieldErrors: Record<string, string>;
  onChange: <K extends keyof TemplateFormState>(key: K, value: TemplateFormState[K]) => void;
}

export function TemplateCoreApiSection({
  form,
  readOnly,
  fieldErrors,
  onChange,
}: TemplateCoreApiSectionProps) {
  const { t } = useTranslation();

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('templates.sections.coreApiTitle')}</CardTitle>
        <CardDescription>{t('templates.sections.coreApiDescription')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Label htmlFor="tpl-proto-lib" className="font-mono text-xs">
                proto_python_lib
              </Label>
              {form.proto_python_lib === null ? <Badge variant="neutral">NULL</Badge> : null}
            </div>
            {!readOnly && form.proto_python_lib !== null ? (
              <Button
                type="button"
                variant="ghost"
                size="sm"
                onClick={() => onChange('proto_python_lib', null)}
              >
                <Eraser className="size-3.5" aria-hidden="true" />
                {t('templates.editor.clearNull')}
              </Button>
            ) : null}
          </div>
          <Input
            id="tpl-proto-lib"
            className="font-mono text-xs"
            value={form.proto_python_lib ?? ''}
            onChange={(e) => onChange('proto_python_lib', e.target.value)}
            disabled={readOnly}
            placeholder="grpcio,requests"
          />
        </div>

        <Tabs defaultValue="users">
          <TabsList>
            <TabsTrigger value="users">{t('templates.coreTabs.users')}</TabsTrigger>
            <TabsTrigger value="metrics">{t('templates.coreTabs.metrics')}</TabsTrigger>
            <TabsTrigger value="converters">{t('templates.coreTabs.converters')}</TabsTrigger>
          </TabsList>

          <TabsContent value="users" className="space-y-5 pt-3">
            <SentinelCodeField
              label="api_bulk_add_user_script"
              value={form.api_bulk_add_user_script}
              onChange={(next) => onChange('api_bulk_add_user_script', next)}
              readOnly={readOnly}
              minHeight="200px"
            />
            <div className="space-y-1.5">
              <Label className="font-mono text-xs">bulk_add_script_custom_params</Label>
              <CodeEditor
                value={form.bulk_add_script_custom_params}
                onChange={(next) => onChange('bulk_add_script_custom_params', next)}
                language="json"
                minHeight="110px"
                readOnly={readOnly}
                ariaLabel="bulk_add_script_custom_params"
              />
              {fieldErrors.bulk_add_script_custom_params ? (
                <p className="text-xs text-status-error">
                  {fieldErrors.bulk_add_script_custom_params}
                </p>
              ) : null}
            </div>
            <SentinelCodeField
              label="api_bulk_delete_user_script"
              value={form.api_bulk_delete_user_script}
              onChange={(next) => onChange('api_bulk_delete_user_script', next)}
              readOnly={readOnly}
              minHeight="200px"
            />
            <div className="space-y-1.5">
              <Label className="font-mono text-xs">bulk_delete_script_custom_params</Label>
              <CodeEditor
                value={form.bulk_delete_script_custom_params}
                onChange={(next) => onChange('bulk_delete_script_custom_params', next)}
                language="json"
                minHeight="110px"
                readOnly={readOnly}
                ariaLabel="bulk_delete_script_custom_params"
              />
              {fieldErrors.bulk_delete_script_custom_params ? (
                <p className="text-xs text-status-error">
                  {fieldErrors.bulk_delete_script_custom_params}
                </p>
              ) : null}
            </div>
          </TabsContent>

          <TabsContent value="metrics" className="space-y-5 pt-3">
            <SentinelCodeField
              label="api_metrics_script"
              value={form.api_metrics_script}
              onChange={(next) => onChange('api_metrics_script', next)}
              readOnly={readOnly}
              minHeight="200px"
            />
            <div className="space-y-1.5">
              <Label htmlFor="tpl-metrics-cmd" className="font-mono text-xs">
                metrics_command
              </Label>
              <Input
                id="tpl-metrics-cmd"
                className="font-mono text-xs"
                value={form.metrics_command}
                onChange={(e) => onChange('metrics_command', e.target.value)}
                disabled={readOnly}
                placeholder="wg show wg0 transfer"
              />
            </div>
            <div className="space-y-1.5">
              <Label className="font-mono text-xs">metrics_parser_code</Label>
              <CodeEditor
                value={form.metrics_parser_code}
                onChange={(next) => onChange('metrics_parser_code', next)}
                language="python"
                minHeight="180px"
                readOnly={readOnly}
                ariaLabel="metrics_parser_code"
              />
            </div>
          </TabsContent>

          <TabsContent value="converters" className="space-y-5 pt-3">
            <div className="space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <Label htmlFor="tpl-conv-libs" className="font-mono text-xs">
                    conf_converter_libs
                  </Label>
                  {form.conf_converter_libs === null ? <Badge variant="neutral">NULL</Badge> : null}
                </div>
                {!readOnly && form.conf_converter_libs !== null ? (
                  <Button
                    type="button"
                    variant="ghost"
                    size="sm"
                    onClick={() => onChange('conf_converter_libs', null)}
                  >
                    <Eraser className="size-3.5" aria-hidden="true" />
                    {t('templates.editor.clearNull')}
                  </Button>
                ) : null}
              </div>
              <Input
                id="tpl-conv-libs"
                className="font-mono text-xs"
                value={form.conf_converter_libs ?? ''}
                onChange={(e) => onChange('conf_converter_libs', e.target.value)}
                disabled={readOnly}
                placeholder="yaml"
              />
            </div>
            <SentinelCodeField
              label="config2json_script"
              value={form.config2json_script}
              onChange={(next) => onChange('config2json_script', next)}
              readOnly={readOnly}
              minHeight="180px"
            />
            <SentinelCodeField
              label="json2config_script"
              value={form.json2config_script}
              onChange={(next) => onChange('json2config_script', next)}
              readOnly={readOnly}
              minHeight="180px"
            />
          </TabsContent>
        </Tabs>
      </CardContent>
    </Card>
  );
}
