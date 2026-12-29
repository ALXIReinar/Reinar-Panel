import { StatusBadge } from '@/components/common/StatusBadge';
import { useTranslation } from 'react-i18next';

export function UserOnlineBadge({ status }: { status: number }) {
  const { t } = useTranslation();
  if (status === 3) {
    return <StatusBadge variant="ok" label={t('users.online.online')} />;
  }
  if (status === 2) {
    return <StatusBadge variant="neutral" label={t('users.online.offline')} />;
  }
  return <StatusBadge variant="info" label={t('users.online.never')} />;
}
