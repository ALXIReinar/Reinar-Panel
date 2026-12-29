import { useCoresList } from '@/api/cores';
import { isApiError } from '@/api/errors';
import { useCreateTemplate } from '@/api/templates';
import { Alert, AlertDescription } from '@/components/ui/alert';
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
import { CoreCombobox } from '@/features/templates/CoreCombobox';
import { AlertCircle } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { toast } from 'sonner';

interface TemplateCreateDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function TemplateCreateDialog({ open, onOpenChange }: TemplateCreateDialogProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const coresQuery = useCoresList();
  const createMutation = useCreateTemplate();
  const [title, setTitle] = useState('');
  const [coreId, setCoreId] = useState<number | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const effectiveCoreId = coreId ?? coresQuery.data?.[0]?.id ?? null;

  function handleClose(nextOpen: boolean) {
    if (!nextOpen) {
      setTitle('');
      setCoreId(null);
      setErrorMsg(null);
    }
    onOpenChange(nextOpen);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = title.trim();
    if (trimmed.length < 1 || trimmed.length > 32) {
      setErrorMsg(t('templates.dialogs.titleLengthError'));
      return;
    }
    if (!effectiveCoreId) {
      setErrorMsg(t('templates.core.selectRequired'));
      return;
    }
    setErrorMsg(null);
    try {
      const res = await createMutation.mutateAsync({ title: trimmed, core_id: effectiveCoreId });
      toast.success(t('templates.toasts.created', { title: trimmed }));
      handleClose(false);
      navigate(`/templates/${res.template_id}`);
    } catch (err) {
      if (isApiError(err) && err.status === 409) {
        setErrorMsg(t('templates.dialogs.duplicateTitleError'));
      } else {
        setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
      }
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('templates.dialogs.createTitle')}</DialogTitle>
          <DialogDescription>{t('templates.dialogs.createDescription')}</DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="tpl-create-core">{t('templates.fields.core')}</Label>
            <CoreCombobox
              id="tpl-create-core"
              value={effectiveCoreId}
              onChange={(next) => setCoreId(next)}
            />
          </div>
          <div className="space-y-1.5">
            <Label htmlFor="tpl-create-title">{t('templates.fields.title')}</Label>
            <Input
              id="tpl-create-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              maxLength={32}
              placeholder={t('templates.dialogs.titlePlaceholder')}
              autoFocus
            />
            <p className="text-xs text-muted">{t('templates.dialogs.titleHint')}</p>
          </div>
          {errorMsg ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <AlertDescription>{errorMsg}</AlertDescription>
            </Alert>
          ) : null}
          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              disabled={createMutation.isPending}
              onClick={() => handleClose(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button
              type="submit"
              disabled={createMutation.isPending || title.trim().length === 0 || !effectiveCoreId}
            >
              {t('common.create')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
