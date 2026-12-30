import { type UserDetail, useUpdateUserMeta } from '@/api/users';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { UserOnlineBadge } from '@/features/users/UserOnlineBadge';
import { buildUserMetaDiff } from '@/features/users/userSubHelpers';
import { formatDateTime } from '@/utils/format';
import { AlertCircle, Save } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface UserMetaCardProps {
  user: UserDetail;
}

export function UserMetaCard({ user }: UserMetaCardProps) {
  const { t } = useTranslation();
  const mutation = useUpdateUserMeta(user.user_id);
  const [tgUsername, setTgUsername] = useState(user.tg_username ?? '');
  const [tgId, setTgId] = useState(user.tg_id === null ? '' : String(user.tg_id));
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const dirty =
    tgUsername.trim() !== (user.tg_username ?? '') ||
    tgId.trim() !== (user.tg_id === null ? '' : String(user.tg_id));

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setErrorMsg(null);
    const built = buildUserMetaDiff(user, { tgUsername, tgId });
    if (!built.ok) {
      setErrorMsg(built.error);
      return;
    }
    if (built.isEmpty) {
      return;
    }
    try {
      await mutation.mutateAsync(built.payload);
      toast.success(t('users.toasts.metaSaved'));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
    }
  }

  return (
    <Card>
      <CardHeader>
        <CardTitle>{t('users.detail.metaTitle')}</CardTitle>
        <CardDescription>{t('users.detail.metaDescription')}</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="user-tg-username">{t('users.fields.tgUsername')}</Label>
              <Input
                id="user-tg-username"
                value={tgUsername}
                onChange={(e) => setTgUsername(e.target.value)}
              />
            </div>
            <div className="space-y-1.5">
              <Label htmlFor="user-tg-id">{t('users.fields.tgId')}</Label>
              <Input
                id="user-tg-id"
                className="font-mono text-xs"
                value={tgId}
                onChange={(e) => setTgId(e.target.value)}
                placeholder="123456789"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 gap-3 rounded-md border border-border-subtle bg-elevated/50 p-3 text-xs sm:grid-cols-3">
            <div>
              <span className="text-muted">{t('users.fields.onlineStatus')}</span>
              <div className="mt-1">
                <UserOnlineBadge status={user.online_status} />
              </div>
            </div>
            <div>
              <span className="text-muted">{t('users.fields.registeredAt')}</span>
              <div className="mt-1 font-mono text-primary tabular-nums">
                {formatDateTime(user.registered_at)}
              </div>
            </div>
            <div>
              <span className="text-muted">{t('users.fields.lastActivity')}</span>
              <div className="mt-1 font-mono text-primary tabular-nums">
                {formatDateTime(user.last_activity)}
              </div>
            </div>
          </div>

          {errorMsg ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <AlertDescription>{errorMsg}</AlertDescription>
            </Alert>
          ) : null}

          <div className="flex justify-end">
            <Button type="submit" size="sm" disabled={!dirty || mutation.isPending}>
              <Save className="size-3.5" aria-hidden="true" />
              {t('common.save')}
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
