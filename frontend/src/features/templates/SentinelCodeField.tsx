import { CodeEditor, type CodeLanguage } from '@/components/common/CodeEditor';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Label } from '@/components/ui/label';
import { Eraser, Plus } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface SentinelCodeFieldProps {
  label: string;
  description?: string;
  value: string | null;
  onChange: (next: string | null) => void;
  language?: CodeLanguage;
  minHeight?: string;
  readOnly?: boolean;
  error?: string;
  defaultTemplate?: string;
}

export function SentinelCodeField({
  label,
  description,
  value,
  onChange,
  language = 'python',
  minHeight = '180px',
  readOnly = false,
  error,
  defaultTemplate = '',
}: SentinelCodeFieldProps) {
  const { t } = useTranslation();
  const isNull = value === null;

  return (
    <div className="space-y-1.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Label>{label}</Label>
          {isNull ? <Badge variant="neutral">NULL</Badge> : null}
        </div>
        {!readOnly ? (
          isNull ? (
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => onChange(defaultTemplate)}
            >
              <Plus className="size-3.5" aria-hidden="true" />
              {t('templates.editor.initialize')}
            </Button>
          ) : (
            <Button type="button" variant="ghost" size="sm" onClick={() => onChange(null)}>
              <Eraser className="size-3.5" aria-hidden="true" />
              {t('templates.editor.clearNull')}
            </Button>
          )
        ) : null}
      </div>
      {description ? <p className="text-xs text-muted">{description}</p> : null}
      {isNull ? (
        <div className="rounded-md border border-dashed border-border-strong bg-canvas/50 px-3 py-4 text-xs text-muted">
          {t('templates.editor.notConfigured')}
        </div>
      ) : (
        <CodeEditor
          value={value}
          onChange={(next) => onChange(next)}
          language={language}
          minHeight={minHeight}
          readOnly={readOnly}
          ariaLabel={label}
        />
      )}
      {error ? <p className="text-xs text-status-error">{error}</p> : null}
    </div>
  );
}
