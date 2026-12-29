import { EmptyState } from '@/components/common/EmptyState';
import { Button } from '@/components/ui/button';
import { FileQuestion } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

export default function NotFoundPage() {
  const { t } = useTranslation();

  return (
    <div className="py-12">
      <EmptyState
        icon={<FileQuestion className="size-5" aria-hidden="true" />}
        title={t('common.notFoundTitle')}
        description={t('common.notFoundDescription')}
        action={
          <Button asChild size="sm">
            <Link to="/">{t('common.goHome')}</Link>
          </Button>
        }
      />
    </div>
  );
}
