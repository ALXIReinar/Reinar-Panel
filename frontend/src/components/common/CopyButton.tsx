import { Button } from '@/components/ui/button';
import { cn } from '@/utils/cn';
import { Check, Copy } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface CopyButtonProps {
  value: string;
  label?: string;
  compact?: boolean;
  className?: string;
}

export function CopyButton({ value, label, compact = false, className }: CopyButtonProps) {
  const { t } = useTranslation();
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(value);
      setCopied(true);
      toast.success(t('common.copiedToast'), { duration: 2500 });
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
      timerRef.current = window.setTimeout(() => {
        setCopied(false);
        timerRef.current = null;
      }, 1800);
    } catch {
      toast.error(t('common.copyFailed'), { duration: 4000 });
    }
  }

  return (
    <Button
      type="button"
      variant="ghost"
      size={compact ? 'sm' : 'sm'}
      onClick={handleCopy}
      aria-label={copied ? t('common.copied') : (label ?? t('common.copy'))}
      className={cn(
        'h-7 gap-1.5 px-2 text-xs font-medium',
        copied ? 'text-status-ok hover:text-status-ok' : 'text-secondary hover:text-primary',
        className,
      )}
    >
      {copied ? (
        <>
          <Check className="size-3.5 text-status-ok" aria-hidden="true" />
          <span>{t('common.copied')}</span>
        </>
      ) : (
        <>
          <Copy className="size-3.5" aria-hidden="true" />
          {!compact ? <span>{label ?? t('common.copy')}</span> : null}
        </>
      )}
    </Button>
  );
}
