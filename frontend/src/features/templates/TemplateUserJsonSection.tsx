import { CodeEditor } from '@/components/common/CodeEditor';
import { CopyButton } from '@/components/common/CopyButton';
import { Badge } from '@/components/ui/badge';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import type { TemplateFormState } from '@/features/templates/templateValidation';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

interface TemplateUserJsonSectionProps {
  form: TemplateFormState;
  readOnly: boolean;
  fieldErrors: Record<string, string>;
  onChange: <K extends keyof TemplateFormState>(key: K, value: TemplateFormState[K]) => void;
}

export function TemplateUserJsonSection({
  form,
  readOnly,
  fieldErrors,
  onChange,
}: TemplateUserJsonSectionProps) {
  const { t } = useTranslation();

  // Предпросмотр итогового суперобъекта пользователя, который подаётся скриптам (H-06)
  const superObjectPreview = useMemo(() => {
    try {
      const req = form.required_user_data_obj.trim()
        ? (JSON.parse(form.required_user_data_obj) as Record<string, unknown>)
        : {};
      const cst = form.constant_user_data_obj.trim()
        ? (JSON.parse(form.constant_user_data_obj) as Record<string, unknown>)
        : {};
      const merged: Record<string, unknown> = { ...cst };
      for (const [k, v] of Object.entries(req)) {
        if (v === '{USER_UUID}') merged[k] = '550e8400-e29b-41d4-a716-446655440000';
        else if (v === '{USER_SUB_ID}') merged[k] = 42;
        else merged[k] = v;
      }
      return { ok: true as const, json: JSON.stringify(merged, null, 2) };
    } catch {
      return { ok: false as const, json: '' };
    }
  }, [form.required_user_data_obj, form.constant_user_data_obj]);

  return (
    <div className="space-y-4">
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle className="text-sm">{t('templates.fields.requiredUserDataTitle')}</CardTitle>
            <CardDescription>{t('templates.fields.requiredUserDataHint')}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <CodeEditor
              value={form.required_user_data_obj}
              onChange={(next) => onChange('required_user_data_obj', next)}
              language="json"
              minHeight="240px"
              readOnly={readOnly}
              ariaLabel={t('templates.fields.requiredUserDataAria')}
            />
            {fieldErrors.required_user_data_obj ? (
              <p className="text-xs text-status-error">{fieldErrors.required_user_data_obj}</p>
            ) : null}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle className="text-sm">{t('templates.fields.constantUserDataTitle')}</CardTitle>
            <CardDescription>{t('templates.fields.constantUserDataHint')}</CardDescription>
          </CardHeader>
          <CardContent className="space-y-2">
            <CodeEditor
              value={form.constant_user_data_obj}
              onChange={(next) => onChange('constant_user_data_obj', next)}
              language="json"
              minHeight="240px"
              readOnly={readOnly}
              ariaLabel={t('templates.fields.constantUserDataAria')}
            />
            {fieldErrors.constant_user_data_obj ? (
              <p className="text-xs text-status-error">{fieldErrors.constant_user_data_obj}</p>
            ) : null}
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader className="flex flex-row items-center justify-between py-3.5">
          <div className="space-y-0.5">
            <div className="flex items-center gap-2">
              <CardTitle className="text-sm">{t('templates.userJson.previewTitle')}</CardTitle>
              <Badge variant={superObjectPreview.ok ? 'ok' : 'error'}>
                {superObjectPreview.ok
                  ? t('templates.userJson.validJson')
                  : t('templates.userJson.invalidJson')}
              </Badge>
            </div>
            <CardDescription>{t('templates.userJson.previewDescription')}</CardDescription>
          </div>
          {superObjectPreview.ok ? <CopyButton value={superObjectPreview.json} compact /> : null}
        </CardHeader>
        <CardContent className="pt-0">
          {superObjectPreview.ok ? (
            <CodeEditor
              value={superObjectPreview.json}
              language="json"
              readOnly
              minHeight="140px"
              ariaLabel={t('templates.userJson.previewAria')}
            />
          ) : (
            <p className="text-sm text-status-error">{t('templates.userJson.fixSyntaxHint')}</p>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
