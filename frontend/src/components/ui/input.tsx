import { cn } from '@/utils/cn';
import type { InputHTMLAttributes } from 'react';

interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  invalid?: boolean;
}

export function Input({ className, type = 'text', invalid, ...props }: InputProps) {
  return (
    <input
      type={type}
      aria-invalid={invalid || undefined}
      className={cn(
        'flex h-9 w-full rounded-md border bg-elevated px-3 py-1.5 text-sm text-primary placeholder:text-muted transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary/50 disabled:cursor-not-allowed disabled:opacity-50',
        invalid
          ? 'border-status-error ring-1 ring-status-error/45 focus-visible:ring-status-error/60'
          : 'border-border-strong',
        className,
      )}
      {...props}
    />
  );
}
