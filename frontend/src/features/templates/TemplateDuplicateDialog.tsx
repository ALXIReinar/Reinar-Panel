import { isApiError } from '@/api/errors';
import {
  type TemplateDetail,
  fetchTemplateDetail,
  useCreateTemplate,
  useUpdateTemplate,
  useUpdateTemplateInjectors,
} from '@/api/templates';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { buildDuplicatePayload } from '@/features/templates/templateValidation';
import { AlertCircle } from 'lucide-react';
import { type FormEvent, useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link, useNavigate } from 'react-router';
import { toast } from 'sonner';

interface TemplateDuplicateDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  sourceId: number | null;
  sourceTitle: string;
  sourceDetail?: TemplateDetail;
}

function suggestCopyTitle(title: string): string {
  const suffix = '-copy';
  const maxBase = 32 - suffix.length;
  return `${title.slice(0, maxBase)}${suffix}`;
}

export function TemplateDuplicateDialog({
  open,
  onOpenChange,
  sourceId,
  sourceTitle,
  sourceDetail,
}: TemplateDuplicateDialogProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const createMutation = useCreateTemplate();
  const updateMutation = useUpdateTemplate();
  const injectorsMutation = useUpdateTemplateInjectors();

  const [title, setTitle] = useState('');
  const [busy, setBusy] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [partialId, setPartialId] = useState<number | null>(null);

  useEffect(() => {
    if (open && sourceTitle) {
      setTitle(suggestCopyTitle(sourceTitle));
      setErrorMsg(null);
      setPartialId(null);
    }
  }, [open, sourceTitle]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (!sourceId) return;
    const trimmed = title.trim();
    if (trimmed.length < 1 || trimmed.length > 32) {
      setErrorMsg(t('templates.dialogs.titleLengthError'));
      return;
    }

    setBusy(true);
    setErrorMsg(null);
    setPartialId(null);
    let createdId: number | null = null;

    try {
      const detail = sourceDetail ?? (await fetchTemplateDetail(sourceId));
      const created = await createMutation.mutateAsync({
        title: trimmed,
        core_id: detail.core_id,
      });
      createdId = created.template_id;

      const payload = buildDuplicatePayload(detail);
      if (Object.keys(payload).length > 0) {
        await updateMutation.mutateAsync({ tmpId: createdId, payload });
      }

      if (detail.user_injectors.length > 0) {
        await injectorsMutation.mutateAsync({
          tmpId: createdId,
          body: {
            user_injectors: detail.user_injectors.map((inj) => ({
              flatten_array_cursor: inj.flatten_array_cursor,
              extractor_script: inj.extractor_script,
              libs: inj.libs,
            })),
          },
        });
      }

      toast.success(t('templates.toasts.duplicated', { title: trimmed }));
      onOpenChange(false);
      navigate(`/templates/${createdId}`);
    } catch (err) {
      if (createdId !== null) {
        setPartialId(createdId);
      }
      if (isApiError(err) && err.status === 409) {
        setErrorMsg(t('templates.dialogs.duplicateTitleError'));
      } else {
        setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('templates.dialogs.duplicateTitle')}</DialogTitle>
          <DialogDescription>
            {t('templates.dialogs.duplicateDescription', { title: sourceTitle })}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="tpl-dup-title">{t('templates.fields.newTitle')}</Label>
            <Input
              id="tpl-dup-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={32}
              autoFocus
            />
            <p className="text-xs text-muted">{t('templates.dialogs.titleHint')}</p>
          </div>
          {errorMsg ? (
            <Alert variant={partialId ? 'warn' : 'error'}>
              <AlertCircle className="size-4" aria-hidden="true" />
              <div className="space-y-1">
                {partialId ? (
                  <AlertTitle>
                    {t('templates.dialogs.partialCopyTitle', { id: partialId })}
                  </AlertTitle>
                ) : null}
                <AlertDescription>{errorMsg}</AlertDescription>
                {partialId ? (
                  <Link
                    to={`/templates/${partialId}`}
                    onClick={() => onOpenChange(false)}
                    className="inline-block text-xs font-medium text-brand-primary underline"
                  >
                    {t('templates.dialogs.openPartialCopy', { id: partialId })}
                  </Link>
                ) : null}
              </div>
            </Alert>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              disabled={busy}
              onClick={() => onOpenChange(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={busy || title.trim().length === 0}>
              {t('templates.actions.duplicate')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
