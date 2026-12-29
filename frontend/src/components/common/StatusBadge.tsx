import { Badge, type BadgeVariant } from '@/components/ui/badge';
import { AlertTriangle, CheckCircle2, Info, Lock, MinusCircle, XCircle } from 'lucide-react';
import type { ReactNode } from 'react';

interface StatusBadgeProps {
  variant: BadgeVariant;
  label: string;
  icon?: ReactNode;
  className?: string;
}

function defaultIcon(variant: BadgeVariant): ReactNode {
  switch (variant) {
    case 'ok':
      return <CheckCircle2 className="size-3.5" aria-hidden="true" />;
    case 'warn':
      return <AlertTriangle className="size-3.5" aria-hidden="true" />;
    case 'error':
      return <XCircle className="size-3.5" aria-hidden="true" />;
    case 'info':
      return <Info className="size-3.5" aria-hidden="true" />;
    case 'brand':
      return <Lock className="size-3.5" aria-hidden="true" />;
    default:
      return <MinusCircle className="size-3.5" aria-hidden="true" />;
  }
}

export function StatusBadge({ variant, label, icon, className }: StatusBadgeProps) {
  return (
    <Badge variant={variant} className={className}>
      {icon ?? defaultIcon(variant)}
      <span>{label}</span>
    </Badge>
  );
}
