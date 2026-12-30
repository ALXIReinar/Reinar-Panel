import { usePlansList } from '@/api/plans';
import { useBulkDeleteUsers, useUserDetail } from '@/api/users';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Button } from '@/components/ui/button';
import { Skeleton } from '@/components/ui/skeleton';
import { UserMetaCard } from '@/features/users/UserMetaCard';
import { UserSubscriptionsCard } from '@/features/users/UserSubscriptionsCard';
import { parseFocusedSubId } from '@/features/users/userSubHelpers';
import { ArrowLeft, Trash2 } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate, useParams, useSearchParams } from 'react-router';
import { toast } from 'sonner';

export default function UserDetailPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const { userId: rawId } = useParams();
  const [searchParams] = useSearchParams();
  const userId = rawId && /^\d+$/.test(rawId) ? Number(rawId) : null;
  const focusedSubId = parseFocusedSubId(searchParams.get('fsub'));

  const query = useUserDetail(userId);
  const plansQuery = usePlansList({ limit: 100, offset: 0, staleTime: 60_000 });
  const deleteMutation = useBulkDeleteUsers();
  const [deleteOpen, setDeleteOpen] = useState(false);

  if (userId === null) {
    return (
      <ErrorState title={t('users.errors.invalidId')} message={t('users.errors.invalidIdHint')} />
    );
  }

  if (query.isPending) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-10 w-64" />
        <Skeleton className="h-56 w-full" />
        <Skeleton className="h-72 w-full" />
      </div>
    );
  }

  if (query.isError || !query.data) {
    return (
      <ErrorState
        title={t('users.errors.loadDetail')}
        message={query.error?.message ?? t('errors.notFound')}
        onRetry={() => void query.refetch()}
      />
    );
  }

  const { user, subscriptions } = query.data;
  const displayName = user.tg_username
    ? `@${user.tg_username}`
    : t('users.fallbackName', { id: user.user_id });

  async function handleConfirmDelete() {
    try {
      await deleteMutation.mutateAsync([user.user_id]);
      toast.success(t('users.toasts.bulkDeleted', { count: 1 }));
      setDeleteOpen(false);
      navigate('/users');
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title={displayName}
        description={t('users.detail.idLabel', { id: user.user_id })}
        actions={
          <div className="flex items-center gap-2">
            <Button
              type="button"
              variant="outline"
              size="sm"
              className="border-status-error/40 text-status-error hover:bg-status-error-bg hover:text-status-error"
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2 className="size-3.5" aria-hidden="true" />
              {t('common.delete')}
            </Button>
            <Button type="button" variant="secondary" size="sm" asChild>
              <Link to="/users">
                <ArrowLeft className="size-4" aria-hidden="true" />
                {t('common.back')}
              </Link>
            </Button>
          </div>
        }
      />

      <UserMetaCard key={`${user.user_id}-${query.dataUpdatedAt}`} user={user} />

      <UserSubscriptionsCard
        userId={user.user_id}
        subscriptions={subscriptions}
        plans={plansQuery.data ?? []}
        focusedSubId={focusedSubId}
      />

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t('users.dialogs.bulkDeleteTitle', { count: 1 })}
        description={t('users.dialogs.bulkDeleteDescription')}
        isPending={deleteMutation.isPending}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
