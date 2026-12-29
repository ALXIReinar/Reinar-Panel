import { useWhitelistBulkAdd } from '@/api/ops';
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
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Textarea } from '@/components/ui/textarea';
import { parseWhitelistBulkInput } from '@/features/cmd-center/commandSafety';
import { AlertCircle, Loader2, Plus } from 'lucide-react';
import { type FormEvent, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

export const WHITELIST_CATEGORIES = [
  'diagnostics',
  'services',
  'core',
  'network',
  'general',
] as const;

interface WhitelistAddDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

export function WhitelistAddDialog({ open, onOpenChange }: WhitelistAddDialogProps) {
  const { t } = useTranslation();
  const addMutation = useWhitelistBulkAdd();
  const [rawText, setRawText] = useState('');
  const [category, setCategory] = useState<string>('general');
  const [validationError, setValidationError] = useState<string | null>(null);

  function handleOpenChange(next: boolean) {
    if (!next) {
      addMutation.reset();
      setValidationError(null);
    }
    onOpenChange(next);
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setValidationError(null);
    const commands = parseWhitelistBulkInput(rawText);
    if (commands.length === 0) {
      return;
    }
    const invalid = commands.filter((cmd) => /\s/.test(cmd));
    if (invalid.length > 0) {
      setValidationError(t('whitelist.addModal.spacesError', { invalid: invalid.join(', ') }));
      return;
    }
    try {
      const res = await addMutation.mutateAsync(commands.map((command) => ({ command, category })));
      const added = res.insertedIds.length;
      const skipped = Math.max(0, res.requestedCount - added);
      if (res.status === 202 || skipped > 0) {
        toast.warning(t('whitelist.addModal.partialAdded', { added, skipped }), { duration: 5000 });
      } else {
        toast.success(t('whitelist.addModal.allAdded', { count: added }), { duration: 3500 });
      }
      setRawText('');
      setCategory('general');
      handleOpenChange(false);
    } catch {
      // Ошибка показана красным алертом
    }
  }

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('whitelist.addModal.title')}</DialogTitle>
          <DialogDescription>{t('whitelist.addModal.description')}</DialogDescription>
        </DialogHeader>

        <form onSubmit={handleSubmit} className="space-y-4">
          {validationError || addMutation.error ? (
            <Alert variant="error">
              <AlertCircle className="size-4" aria-hidden="true" />
              <AlertDescription>{validationError ?? addMutation.error?.message}</AlertDescription>
            </Alert>
          ) : null}

          <div className="space-y-1.5">
            <Label htmlFor="wl-add-category">{t('whitelist.addModal.categoryLabel')}</Label>
            <Select value={category} onValueChange={setCategory} disabled={addMutation.isPending}>
              <SelectTrigger id="wl-add-category">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {WHITELIST_CATEGORIES.map((cat) => (
                  <SelectItem key={cat} value={cat}>
                    {t(`whitelist.categories.${cat}`)}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>

          <Textarea
            rows={6}
            className="font-mono text-sm"
            placeholder={t('whitelist.addModal.placeholder')}
            value={rawText}
            disabled={addMutation.isPending}
            onChange={(e) => {
              setRawText(e.target.value);
              setValidationError(null);
            }}
          />

          <DialogFooter>
            <Button
              type="button"
              variant="secondary"
              disabled={addMutation.isPending}
              onClick={() => handleOpenChange(false)}
            >
              {t('common.cancel')}
            </Button>
            <Button
              type="submit"
              disabled={addMutation.isPending || parseWhitelistBulkInput(rawText).length === 0}
            >
              {addMutation.isPending ? (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              ) : (
                <Plus className="size-4" aria-hidden="true" />
              )}
              {t('whitelist.addModal.submit')}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  );
}
