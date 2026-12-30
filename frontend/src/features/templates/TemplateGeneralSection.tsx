import { CodeEditor, type CodeEditorHandle } from '@/components/common/CodeEditor';
import { CopyButton } from '@/components/common/CopyButton';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { CoreCombobox } from '@/features/templates/CoreCombobox';
import { JsonKeyTreeBuilder } from '@/features/templates/JsonKeyTreeBuilder';
import { TemplateCheckStatusBadge } from '@/features/templates/TemplateBadges';
import type { TemplateFormState } from '@/features/templates/templateValidation';
import { urlTemplateExtensions } from '@/features/templates/urlTemplateHighlight';
import { Eye, Pencil } from 'lucide-react';
import { useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';

interface TemplateGeneralSectionProps {
  form: TemplateFormState;
  checkStatus: string | null;
  readOnly: boolean;
  fieldErrors: Record<string, string>;
  onChange: <K extends keyof TemplateFormState>(key: K, value: TemplateFormState[K]) => void;
}

// Лёгкий безопасный рендер Markdown в React-узлы (без dangerouslySetInnerHTML)
function SimpleMarkdown({ text }: { text: string }) {
  const entries = text.split('\n').map((line, n) => ({ id: `${n}:${line.slice(0, 24)}`, line }));
  return (
    <div className="space-y-1.5 text-sm leading-relaxed text-primary">
      {entries.map(({ id, line }) => {
        const trimmed = line.trim();
        if (!trimmed) return <div key={id} className="h-1.5" />;
        if (trimmed.startsWith('### ')) {
          return (
            <h4 key={id} className="text-sm font-semibold text-primary pt-1">
              {trimmed.slice(4)}
            </h4>
          );
        }
        if (trimmed.startsWith('## ')) {
          return (
            <h3 key={id} className="text-base font-semibold text-primary pt-1">
              {trimmed.slice(3)}
            </h3>
          );
        }
        if (trimmed.startsWith('# ')) {
          return (
            <h2 key={id} className="text-base font-bold text-primary pt-1">
              {trimmed.slice(2)}
            </h2>
          );
        }
        if (trimmed.startsWith('- ') || trimmed.startsWith('* ')) {
          return (
            <div key={id} className="flex gap-2 pl-2">
              <span className="text-brand-primary">•</span>
              <span>{trimmed.slice(2)}</span>
            </div>
          );
        }
        return (
          <p key={id} className="whitespace-pre-wrap text-secondary">
            {line}
          </p>
        );
      })}
    </div>
  );
}

export function TemplateGeneralSection({
  form,
  checkStatus,
  readOnly,
  fieldErrors,
  onChange,
}: TemplateGeneralSectionProps) {
  const { t } = useTranslation();
  const urlEditorRef = useRef<CodeEditorHandle | null>(null);
  // P2 #14: по умолчанию открываем описание в режиме Markdown Preview
  const [descPreview, setDescPreview] = useState(true);

  function handleDrop(e: React.DragEvent) {
    if (readOnly) return;
    const token = e.dataTransfer.getData('text/plain');
    if (token && (token.startsWith('{{') || token.startsWith('{'))) {
      e.preventDefault();
      urlEditorRef.current?.insertAtCursor(token);
    }
  }

  return (
    <div className="space-y-4">
      <Card>
        <CardHeader>
          <CardTitle>{t('templates.sections.metadataTitle')}</CardTitle>
          <CardDescription>{t('templates.sections.metadataDescription')}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-3">
            <div className="space-y-1.5">
              <Label htmlFor="tpl-title">{t('templates.fields.title')}</Label>
              <Input
                id="tpl-title"
                value={form.title}
                onChange={(e) => onChange('title', e.target.value)}
                maxLength={32}
                disabled={readOnly}
              />
              {fieldErrors.title ? (
                <p className="text-xs text-status-error">{fieldErrors.title}</p>
              ) : null}
            </div>

            <div className="space-y-1.5">
              <Label htmlFor="tpl-core">{t('templates.fields.core')}</Label>
              <CoreCombobox
                id="tpl-core"
                value={form.core_id}
                onChange={(next) => onChange('core_id', next)}
                disabled={readOnly}
              />
            </div>

            <div className="flex flex-wrap items-center justify-between gap-4 rounded-md border border-border-subtle bg-elevated/60 px-3.5 py-2.5">
              <div className="space-y-0.5">
                <Label htmlFor="tpl-accepted">{t('templates.fields.isAccepted')}</Label>
                <p className="text-xs text-muted">{t('templates.fields.isAcceptedHint')}</p>
              </div>
              <Switch
                id="tpl-accepted"
                checked={form.is_accepted}
                onCheckedChange={(checked) => onChange('is_accepted', checked)}
                disabled={readOnly}
              />
            </div>
          </div>

          {/* Markdown-описание с кнопкой Copy и переключением Edit/Preview (H-06) */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <Label htmlFor="tpl-description">{t('templates.fields.description')}</Label>
              <div className="flex items-center gap-1.5">
                {form.description.trim() ? <CopyButton value={form.description} compact /> : null}
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  onClick={() => setDescPreview((prev) => !prev)}
                >
                  {descPreview ? (
                    <>
                      <Pencil className="size-3.5" aria-hidden="true" />
                      {t('common.edit')}
                    </>
                  ) : (
                    <>
                      <Eye className="size-3.5" aria-hidden="true" />
                      {t('templates.fields.markdownPreview')}
                    </>
                  )}
                </Button>
              </div>
            </div>
            {descPreview ? (
              <div className="min-h-[104px] rounded-md border border-border-subtle bg-elevated/40 p-3.5">
                {form.description.trim() ? (
                  <SimpleMarkdown text={form.description} />
                ) : (
                  <span className="text-sm text-muted">
                    {t('templates.fields.descriptionPlaceholder')}
                  </span>
                )}
              </div>
            ) : (
              <Textarea
                id="tpl-description"
                rows={10}
                value={form.description}
                onChange={(e) => onChange('description', e.target.value)}
                disabled={readOnly}
                placeholder={t('templates.fields.descriptionPlaceholder')}
              />
            )}
          </div>

          <div className="flex items-center gap-3 text-xs">
            <span className="font-medium text-secondary">{t('templates.fields.checkStatus')}:</span>
            <TemplateCheckStatusBadge checkStatus={checkStatus} />
          </div>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{t('templates.fields.urlTmp')}</CardTitle>
          <CardDescription>{t('templates.fields.urlTmpHint')}</CardDescription>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="flex flex-wrap items-center gap-4 text-xs text-secondary">
            <span className="inline-flex items-center gap-1.5">
              <code className="rounded bg-status-info-bg px-1.5 py-0.5 font-semibold text-status-info">
                {'{{key___subkey}}'}
              </code>
              {t('templates.fields.urlTmpLegendConfig')}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <code className="rounded bg-status-warn-bg px-1.5 py-0.5 font-semibold text-status-warn">
                {'{user_uuid}'}
              </code>
              {t('templates.fields.urlTmpLegendRuntime')}
            </span>
          </div>

          <div onDragOver={(e) => !readOnly && e.preventDefault()} onDrop={handleDrop}>
            <CodeEditor
              editorRef={urlEditorRef}
              value={form.url_tmp}
              onChange={(next) => onChange('url_tmp', next)}
              language="plain"
              minHeight="130px"
              readOnly={readOnly}
              extraExtensions={urlTemplateExtensions}
              ariaLabel={t('templates.fields.urlTmp')}
            />
          </div>

          {fieldErrors.url_tmp ? (
            <p className="text-xs text-status-error">{fieldErrors.url_tmp}</p>
          ) : null}

          <JsonKeyTreeBuilder
            urlTemplate={form.url_tmp}
            readOnly={readOnly}
            onInsertToken={(token) => urlEditorRef.current?.insertAtCursor(token)}
          />
        </CardContent>
      </Card>
    </div>
  );
}
