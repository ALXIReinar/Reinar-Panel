import { Button } from '@/components/ui/button';
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { FileCode2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface VnodePortSyncDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onOpenConfigEditor: () => void;
}

export function VnodePortSyncDialog({
  open,
  onOpenChange,
  onOpenConfigEditor,
}: VnodePortSyncDialogProps) {
  const { t } = useTranslation();

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{t('vnodes.form.portSyncDialogTitle')}</DialogTitle>
          <DialogDescription>{t('vnodes.form.portSyncDialogDescription')}</DialogDescription>
        </DialogHeader>
        <DialogFooter>
          <Button type="button" variant="secondary" onClick={() => onOpenChange(false)}>
            {t('vnodes.form.portSyncLater')}
          </Button>
          <Button type="button" onClick={onOpenConfigEditor}>
            <FileCode2 className="size-4" aria-hidden="true" />
            {t('vnodes.form.portSyncOpenConfig')}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
