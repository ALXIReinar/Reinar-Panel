import { useAdminSeances, useRevokeSeance } from '@/api/auth';
import { apiClient, unwrapApiResponse } from '@/api/client';
import { basicMessageResponseSchema } from '@/api/dto/nodes';
import { SeancesView } from '@/features/auth/SeancesView';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

export default function SeancesPage() {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const query = useAdminSeances();
  const revokeMutation = useRevokeSeance();
  const [revokingAll, setRevokingAll] = useState(false);

  async function handleRevoke(sessionId: string): Promise<boolean> {
    try {
      await revokeMutation.mutateAsync(sessionId);
      toast.success(t('seances.revokeSuccess'), { duration: 3000 });
      return true;
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 6000 });
      return false;
    }
  }

  async function handleRevokeAllOthers(): Promise<boolean> {
    const others = (query.data ?? []).filter((s) => !s.is_current);
    if (others.length === 0) return true;
    setRevokingAll(true);
    try {
      const settled = await Promise.allSettled(
        others.map(async (s) => {
          const res = await apiClient.DELETE('/api/v1/private/admins/seances/{session_id}', {
            params: { path: { session_id: s.session_id } },
          });
          return unwrapApiResponse(res, basicMessageResponseSchema);
        }),
      );
      await queryClient.invalidateQueries({ queryKey: ['auth', 'seances'] });
      const revoked = settled.filter((r) => r.status === 'fulfilled').length;
      const failed = settled.length - revoked;
      if (failed === 0) {
        toast.success(t('seances.revokeAllSuccess', { count: revoked }), { duration: 3500 });
        return true;
      }
      if (revoked > 0) {
        toast.warning(t('seances.revokeAllPartial', { revoked, failed }), { duration: 5000 });
        return true;
      }
      const firstReason = settled.find((r) => r.status === 'rejected');
      const msg =
        firstReason && firstReason.status === 'rejected' && firstReason.reason instanceof Error
          ? firstReason.reason.message
          : t('errors.generic');
      toast.error(msg, { duration: 6000 });
      return false;
    } finally {
      setRevokingAll(false);
    }
  }

  return (
    <SeancesView
      seances={query.data ?? []}
      isLoading={query.isPending}
      isFetching={query.isFetching}
      isRevoking={revokeMutation.isPending || revokingAll}
      error={query.error}
      onRetry={() => void query.refetch()}
      onRevoke={handleRevoke}
      onRevokeAllOthers={handleRevokeAllOthers}
    />
  );
}
