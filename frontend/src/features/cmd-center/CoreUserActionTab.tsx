import { isApiError } from '@/api/errors';
import { useGlobalVnodes } from '@/api/nodes';
import { useCoreUserAction } from '@/api/ops';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { AlertCircle, Loader2, Send } from 'lucide-react';
import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface CoreUserActionTabProps {
  initialUserSubId?: string;
  initialUuid?: string;
}

export function CoreUserActionTab({
  initialUserSubId = '',
  initialUuid = '',
}: CoreUserActionTabProps) {
  const { t } = useTranslation();
  const targetsQuery = useGlobalVnodes();
  const actionMutation = useCoreUserAction();

  const [nodeProtoId, setNodeProtoId] = useState<string>('');
  const [userSubId, setUserSubId] = useState(initialUserSubId);
  const [uuid, setUuid] = useState(initialUuid);
  const [action, setAction] = useState<'add' | 'delete'>('add');
  const [clientError, setClientError] = useState<string | null>(null);

  const targets = targetsQuery.data ?? [];

  async function handleSubmit(event: React.FormEvent) {
    event.preventDefault();
    setClientError(null);
    actionMutation.reset();

    const parsedNpId = Number(nodeProtoId);
    const parsedSubId = Number(userSubId);
    const trimmedUuid = uuid.trim();

    if (
      !Number.isInteger(parsedNpId) ||
      parsedNpId <= 0 ||
      !Number.isInteger(parsedSubId) ||
      parsedSubId <= 0 ||
      trimmedUuid.length === 0 ||
      trimmedUuid.length > 36
    ) {
      setClientError(t('cmdCenter.userAction.validationError'));
      return;
    }

    try {
      const res = await actionMutation.mutateAsync({
        node_proto_id: parsedNpId,
        user_sub_id: parsedSubId,
        uuid: trimmedUuid,
        action,
      });
      toast.success(t('cmdCenter.userAction.success', { jobId: res.job_id }), { duration: 4000 });
    } catch {
      // Серверная ошибка (409 / 422) отображается красным алертом
    }
  }

  const apiErr = isApiError(actionMutation.error) ? actionMutation.error : null;

  return (
    <Card className="max-w-2xl">
      <CardHeader>
        <CardTitle>{t('cmdCenter.userAction.title')}</CardTitle>
        <CardDescription>{t('cmdCenter.userAction.description')}</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          {clientError ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <AlertDescription>{clientError}</AlertDescription>
            </Alert>
          ) : null}

          {actionMutation.error ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <div>
                <AlertTitle>
                  {apiErr?.status === 409
                    ? t('cmdCenter.userAction.conflictTitle')
                    : t('errors.generic')}
                </AlertTitle>
                <AlertDescription>{actionMutation.error.message}</AlertDescription>
              </div>
            </Alert>
          ) : null}

          <div className="space-y-1.5">
            <Label>{t('cmdCenter.userAction.vnodeLabel')}</Label>
            <Select value={nodeProtoId} onValueChange={setNodeProtoId}>
              <SelectTrigger>
                <SelectValue placeholder={t('cmdCenter.userAction.vnodePlaceholder')} />
              </SelectTrigger>
              <SelectContent>
                {targets.map((item) => (
                  <SelectItem key={item.node_proto_id} value={String(item.node_proto_id)}>
                    #{item.node_proto_id} {item.title} ({item.node_title ?? `#${item.node_id}`})
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div className="space-y-1.5">
              <Label htmlFor="core-action-sub-id">{t('cmdCenter.userAction.userSubIdLabel')}</Label>
              <Input
                id="core-action-sub-id"
                type="number"
                className="font-mono tabular-nums"
                value={userSubId}
                onChange={(e) => setUserSubId(e.target.value)}
              />
            </div>

            <div className="space-y-1.5">
              <Label>{t('cmdCenter.userAction.actionLabel')}</Label>
              <Select value={action} onValueChange={(v) => setAction(v as 'add' | 'delete')}>
                <SelectTrigger>
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  <SelectItem value="add">{t('cmdCenter.userAction.add')}</SelectItem>
                  <SelectItem value="delete">{t('cmdCenter.userAction.delete')}</SelectItem>
                </SelectContent>
              </Select>
            </div>
          </div>

          <div className="space-y-1.5">
            <Label htmlFor="core-action-uuid">{t('cmdCenter.userAction.uuidLabel')}</Label>
            <Input
              id="core-action-uuid"
              className="font-mono"
              maxLength={36}
              placeholder={t('cmdCenter.userAction.uuidPlaceholder')}
              value={uuid}
              onChange={(e) => setUuid(e.target.value)}
            />
          </div>

          <Button type="submit" disabled={actionMutation.isPending}>
            {actionMutation.isPending ? (
              <Loader2 className="size-4 animate-spin" aria-hidden="true" />
            ) : (
              <Send className="size-4" aria-hidden="true" />
            )}
            {actionMutation.isPending
              ? t('cmdCenter.userAction.submitting')
              : t('cmdCenter.userAction.submit')}
          </Button>
        </form>
      </CardContent>
    </Card>
  );
}
