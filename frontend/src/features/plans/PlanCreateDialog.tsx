import { isApiError } from '@/api/errors';
import { useCreatePlan } from '@/api/plans';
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
import { AlertCircle } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useNavigate } from 'react-router';
import { toast } from 'sonner';

interface PlanCreateDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function PlanCreateDialog({ open, onOpenChange }: PlanCreateDialogProps) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const mutation = useCreatePlan();
  const [title, setTitle] = useState('');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  function handleClose(next: boolean) {
    if (!next) {
      setTitle('');
      setErrorMsg(null);
    }
    onOpenChange(next);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = title.trim();
    if (!trimmed) return;
    setErrorMsg(null);
    try {
      const res = await mutation.mutateAsync(trimmed);
      toast.success(t('plans.toasts.created', { title: trimmed }));
      handleClose(false);
      navigate(`/plans/${res.plan}`);
    } catch (err) {
      if (isApiError(err) && err.status === 409) {
        setErrorMsg(t('plans.errors.duplicateTitle'));
      } else {
        setErrorMsg(err instanceof Error ? err.message : t('errors.generic'));
      }
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleClose}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('plans.dialogs.createTitle')}</DialogTitle>
          <DialogDescription>{t('plans.dialogs.createDescription')}</DialogDescription>
        </DialogHeader>
        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-4">
          <div className="space-y-1.5">
            <Label htmlFor="plan-create-title">{t('plans.fields.title')}</Label>
            <Input
              id="plan-create-title"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder={t('plans.fields.titlePlaceholder')}
              autoFocus
            />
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
              disabled={mutation.isPending}
              onClick={() => handleClose(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button type="submit" disabled={mutation.isPending || !title.trim()}>
              {t('common.create')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
