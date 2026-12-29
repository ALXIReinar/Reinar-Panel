import { cn } from '@/utils/cn';
import { type VariantProps, cva } from 'class-variance-authority';
import type { HTMLAttributes } from 'react';

const alertVariants = cva(
  'relative flex items-start gap-3 rounded-lg border px-4 py-3 text-sm [&>svg]:mt-0.5 [&>svg]:size-4 [&>svg]:shrink-0',
  {
    variants: {
      variant: {
        info: 'border-status-info/35 bg-status-info-bg text-primary [&>svg]:text-status-info',
        ok: 'border-status-ok/35 bg-status-ok-bg text-primary [&>svg]:text-status-ok',
        warn: 'border-status-warn/35 bg-status-warn-bg text-primary [&>svg]:text-status-warn',
        error: 'border-status-error/45 bg-status-error-bg text-primary [&>svg]:text-status-error',
      },
    },
    defaultVariants: {
      variant: 'info',
    },
  },
);

interface AlertProps extends HTMLAttributes<HTMLDivElement>, VariantProps<typeof alertVariants> {}

export function Alert({ className, variant, ...props }: AlertProps) {
  return <div role="alert" className={cn(alertVariants({ variant }), className)} {...props} />;
}

export function AlertTitle({ className, ...props }: HTMLAttributes<HTMLParagraphElement>) {
  return <p className={cn('font-semibold leading-snug text-primary', className)} {...props} />;
}

export function AlertDescription({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={cn('mt-0.5 text-sm text-secondary', className)} {...props} />;
}
