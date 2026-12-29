import type { PlanDetail } from '@/api/plans';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Switch } from '@/components/ui/switch';
import { Textarea } from '@/components/ui/textarea';
import { useTranslation } from 'react-i18next';

export interface PlanMetaDraft {
  title: string;
  description: string;
  position: string;
  isActive: boolean;
  hideConfigSettings: boolean;
}

export function planToMetaDraft(plan: PlanDetail): PlanMetaDraft {
  return {
    title: plan.title,
    description: plan.description ?? '',
    position: plan.position === null ? '' : String(plan.position),
    isActive: Boolean(plan.is_active),
    hideConfigSettings: Boolean(plan.hide_config_settings),
  };
}

interface PlanMetaFormProps {
  draft: PlanMetaDraft;
  onChange: (patch: Partial<PlanMetaDraft>) => void;
}

export function PlanMetaForm({ draft, onChange }: PlanMetaFormProps) {
  const { t } = useTranslation();

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('plans.detail.metaTitle')}</CardTitle>
        <CardDescription>{t('plans.detail.metaDescription')}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="grid grid-cols-1 gap-4 md:grid-cols-[2fr_1fr_auto] md:items-end">
          <div className="space-y-1.5">
            <Label htmlFor="plan-title">{t('plans.fields.title')}</Label>
            <Input
              id="plan-title"
              value={draft.title}
              onChange={(e) => onChange({ title: e.target.value })}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="plan-position">{t('plans.fields.position')}</Label>
            <Input
              id="plan-position"
              type="number"
              min={0}
              value={draft.position}
              onChange={(e) => onChange({ position: e.target.value })}
              placeholder="0"
            />
          </div>
          <div className="flex h-9 items-center gap-2 rounded-md border border-border-subtle bg-elevated/60 px-3">
            <Switch
              id="plan-active"
              checked={draft.isActive}
              onCheckedChange={(checked) => onChange({ isActive: checked })}
            />
            <Label htmlFor="plan-active" className="text-xs font-normal">
              {t('plans.fields.isActive')}
            </Label>
          </div>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-border-subtle bg-elevated/50 px-3.5 py-2.5">
          <div className="space-y-0.5">
            <Label htmlFor="plan-hide-config">{t('plans.fields.hideConfigSettings')}</Label>
            <p className="text-sm text-muted">{t('plans.fields.hideConfigSettingsHint')}</p>
          </div>
          <Switch
            id="plan-hide-config"
            checked={draft.hideConfigSettings}
            onCheckedChange={(checked) => onChange({ hideConfigSettings: checked })}
          />
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="plan-description">{t('plans.fields.description')}</Label>
          <Textarea
            id="plan-description"
            rows={2}
            value={draft.description}
            onChange={(e) => onChange({ description: e.target.value })}
            placeholder={t('plans.fields.descriptionPlaceholder')}
          />
        </div>
      </CardContent>
    </Card>
  );
}
