import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { type TemplateCliCmd, createRowId } from '@/features/templates/templateValidation';
import { Plus, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface TemplateCliCmdsSectionProps {
  commands: TemplateCliCmd[];
  readOnly: boolean;
  error?: string;
  onChange: (next: TemplateCliCmd[]) => void;
}

export function TemplateCliCmdsSection({
  commands,
  readOnly,
  error,
  onChange,
}: TemplateCliCmdsSectionProps) {
  const { t } = useTranslation();

  function updateRow(index: number, patch: Partial<TemplateCliCmd>) {
    const next = commands.map((row, i) => (i === index ? { ...row, ...patch } : row));
    onChange(next);
  }

  function removeRow(index: number) {
    onChange(commands.filter((_, i) => i !== index));
  }

  return (
    <Card>
      <CardHeader className="flex flex-row flex-wrap items-start justify-between gap-3">
        <div>
          <CardTitle>{t('templates.sections.cliTitle')}</CardTitle>
          <CardDescription>{t('templates.sections.cliDescription')}</CardDescription>
        </div>
        {!readOnly ? (
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={() =>
              onChange([...commands, { id: createRowId('cli'), title: '', command: '' }])
            }
          >
            <Plus className="size-3.5" aria-hidden="true" />
            {t('templates.cli.add')}
          </Button>
        ) : null}
      </CardHeader>
      <CardContent className="space-y-3">
        {commands.length === 0 ? (
          <p className="rounded-md border border-dashed border-border-strong bg-canvas/50 px-4 py-6 text-center text-xs text-muted">
            {t('templates.cli.empty')}
          </p>
        ) : (
          commands.map((row, idx) => (
            <div
              key={row.id}
              className="grid grid-cols-1 gap-3 rounded-md border border-border-subtle bg-elevated/50 p-3 md:grid-cols-[1fr_2fr_auto] md:items-end"
            >
              <div className="space-y-1">
                <Label className="text-xs">{t('templates.cli.cmdTitle')}</Label>
                <Input
                  value={row.title}
                  onChange={(e) => updateRow(idx, { title: e.target.value })}
                  disabled={readOnly}
                  maxLength={256}
                  placeholder={t('templates.cli.titlePlaceholder')}
                />
              </div>
              <div className="space-y-1">
                <Label className="text-xs">{t('templates.cli.cmdBody')}</Label>
                <Input
                  className="font-mono text-sm"
                  value={row.command}
                  onChange={(e) => updateRow(idx, { command: e.target.value })}
                  disabled={readOnly}
                  placeholder={t('templates.cli.commandPlaceholder')}
                />
              </div>
              {!readOnly ? (
                <Button
                  type="button"
                  variant="ghost"
                  size="icon"
                  aria-label={t('common.delete')}
                  onClick={() => removeRow(idx)}
                >
                  <Trash2 className="size-4 text-status-error" aria-hidden="true" />
                </Button>
              ) : null}
            </div>
          ))
        )}
        {error ? <p className="text-xs text-status-error">{error}</p> : null}
      </CardContent>
    </Card>
  );
}
