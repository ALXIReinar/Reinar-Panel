import { cn } from '@/utils/cn';
import type { TextareaHTMLAttributes } from 'react';

interface TextareaProps extends TextareaHTMLAttributes<HTMLTextAreaElement> {
  invalid?: boolean;
}

export function Textarea({ className, invalid, ...props }: TextareaProps) {
  return (
    <textarea
      aria-invalid={invalid || undefined}
      className={cn(
        'flex min-h-24 w-full rounded-md border bg-elevated px-3 py-2 text-sm text-primary placeholder:text-muted transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/50 disabled:cursor-not-allowed disabled:opacity-50',
        invalid ? 'border-status-error focus-visible:ring-status-error/40' : 'border-border-strong',
        className,
      )}
      {...props}
    />
  );
}
