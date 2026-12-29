import { StatusBadge } from '@/components/common/StatusBadge';
import { Badge, type BadgeVariant } from '@/components/ui/badge';
import { SYSTEM_TEMPLATE_STATUS } from '@/features/templates/templateValidation';
import { Lock } from 'lucide-react';
import { useTranslation } from 'react-i18next';

export function TemplateOriginBadge({ status }: { status: number }) {
  const { t } = useTranslation();
  if (status === SYSTEM_TEMPLATE_STATUS) {
    return (
      <Badge variant="info">
        <Lock className="size-3" aria-hidden="true" />
        {t('templates.badges.system')}
      </Badge>
    );
  }
  return <Badge variant="neutral">{t('templates.badges.custom')}</Badge>;
}

export function TemplateAcceptedBadge({ isAccepted }: { isAccepted: boolean | null }) {
  const { t } = useTranslation();
  if (isAccepted) {
    return <StatusBadge variant="ok" label={t('templates.badges.accepted')} />;
  }
  return <StatusBadge variant="neutral" label={t('templates.badges.draft')} />;
}

export function TemplateCheckStatusBadge({ checkStatus }: { checkStatus: string | null }) {
  if (!checkStatus) {
    return <span className="text-xs text-muted">—</span>;
  }
  const normalized = checkStatus.toLowerCase();
  let variant: BadgeVariant = 'neutral';
  if (normalized.includes('ok') || normalized.includes('pass') || normalized.includes('valid')) {
    variant = 'ok';
  } else if (normalized.includes('pend') || normalized.includes('warn')) {
    variant = 'warn';
  } else if (normalized.includes('fail') || normalized.includes('err')) {
    variant = 'error';
  }
  return <StatusBadge variant={variant} label={checkStatus} />;
}
