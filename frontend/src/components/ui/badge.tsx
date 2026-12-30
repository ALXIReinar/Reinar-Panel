import { cn } from '@/utils/cn';
import { type VariantProps, cva } from 'class-variance-authority';
import type { HTMLAttributes } from 'react';

const badgeVariants = cva(
  'inline-flex items-center gap-1.5 rounded-md border px-2 py-0.5 text-[13px] font-medium whitespace-nowrap',
  {
    variants: {
      variant: {
        neutral: 'border-border-subtle bg-elevated text-secondary',
        brand: 'border-brand-primary/30 bg-brand-tint text-brand-primary',
        ok: 'border-status-ok/30 bg-status-ok-bg text-status-ok',
        warn: 'border-status-warn/30 bg-status-warn-bg text-status-warn',
        error: 'border-status-error/30 bg-status-error-bg text-status-error',
        info: 'border-status-info/30 bg-status-info-bg text-status-info',
      },
    },
    defaultVariants: {
      variant: 'neutral',
    },
  },
);

export type BadgeVariant = NonNullable<VariantProps<typeof badgeVariants>['variant']>;

interface BadgeProps extends HTMLAttributes<HTMLSpanElement>, VariantProps<typeof badgeVariants> {}

export function Badge({ className, variant, ...props }: BadgeProps) {
  return <span className={cn(badgeVariants({ variant }), className)} {...props} />;
}
