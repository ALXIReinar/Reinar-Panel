import type { NodeVnodeItem } from '@/api/dto/nodes';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import {
  AlertTriangle,
  ExternalLink,
  Eye,
  EyeOff,
  FileCode2,
  Globe,
  Network,
  ShieldCheck,
  Sliders,
} from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';

interface VnodeCardItemProps {
  vnode: NodeVnodeItem;
  nodeId: number;
  nodeIp: string;
  checked: boolean;
  onToggleChecked: (checked: boolean) => void;
  onNavigateAway: () => void;
}

export function VnodeCardItem({
  vnode,
  nodeId,
  nodeIp,
  checked,
  onToggleChecked,
  onNavigateAway,
}: VnodeCardItemProps) {
  const { t } = useTranslation();
  const isFailed = vnode.reg_status === 3;
  const isPending = vnode.reg_status === 1;
  const fromQuery = `?fromServer=${nodeId}`;
  const templateLabel =
    vnode.template_title ??
    (vnode.tmp_id !== null ? t('nodes.drawer.openTemplate', { id: vnode.tmp_id }) : null);

  return (
    <div
      className={
        isFailed
          ? 'rounded-lg border border-status-error/50 bg-status-error-bg/10 p-4 space-y-3'
          : 'rounded-lg border border-border-subtle bg-elevated/40 p-4 space-y-3'
      }
    >
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-2.5 min-w-0">
          <Checkbox
            checked={checked}
            aria-label={t('nodes.drawer.selectVnode', { title: vnode.title })}
            onCheckedChange={(val) => onToggleChecked(val === true)}
            className="mt-0.5"
          />
          <div className="flex flex-wrap items-center gap-1.5 min-w-0">
            <span className="font-mono text-xs text-muted tabular-nums">
              #{vnode.node_proto_id}
            </span>
            <Link
              to={`/vnodes/${vnode.node_proto_id}${fromQuery}`}
              onClick={onNavigateAway}
              className="truncate text-sm font-semibold text-primary hover:text-brand-primary transition-colors"
            >
              {vnode.title}
            </Link>
            {vnode.core_title ? <Badge variant="info">{vnode.core_title}</Badge> : null}
          </div>
        </div>
        <div className="flex shrink-0 items-center gap-1.5">
          {vnode.is_verified ? (
            <Tooltip>
              <TooltipTrigger asChild>
                <span
                  className="inline-flex items-center text-status-ok"
                  aria-label={t('vnodes.verify.verified')}
                >
                  <ShieldCheck className="size-4" />
                </span>
              </TooltipTrigger>
              <TooltipContent>{t('vnodes.verify.instanceVerified')}</TooltipContent>
            </Tooltip>
          ) : null}
          {isFailed ? (
            <StatusBadge
              variant="error"
              label={t('vnodes.regStatus.failed')}
              icon={<AlertTriangle className="size-3.5" aria-hidden="true" />}
            />
          ) : isPending ? (
            <StatusBadge variant="warn" label={t('vnodes.regStatus.pending')} />
          ) : null}
          <StatusBadge
            variant={vnode.user_visible ? 'ok' : 'neutral'}
            label={vnode.user_visible ? t('nodes.drawer.visible') : t('nodes.drawer.hidden')}
            icon={
              vnode.user_visible ? (
                <Eye className="size-3.5" aria-hidden="true" />
              ) : (
                <EyeOff className="size-3.5" aria-hidden="true" />
              )
            }
          />
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-md border border-border-subtle/70 bg-surface px-3 py-2 text-xs">
        <div className="flex items-center gap-1.5">
          <Network className="size-3.5 text-muted shrink-0" aria-hidden="true" />
          <span className="text-muted">{t('nodes.drawer.protoPort')}:</span>
          <span className="font-mono font-medium text-primary tabular-nums">
            {vnode.proto_port ?? '—'}
          </span>
        </div>
        <div className="flex items-center gap-1.5">
          <Sliders className="size-3.5 text-muted shrink-0" aria-hidden="true" />
          <span className="text-muted">{t('nodes.drawer.metricsPort')}:</span>
          <span className="font-mono font-medium text-primary tabular-nums">
            {vnode.metrics_port ?? '—'}
          </span>
        </div>
        <div className="flex items-center gap-1.5 min-w-0">
          <Globe className="size-3.5 text-muted shrink-0" aria-hidden="true" />
          <span className="truncate font-mono text-primary tabular-nums">
            {vnode.sub_node_address ?? t('nodes.drawer.fallbackNodeIp', { ip: nodeIp })}
          </span>
        </div>
      </div>

      {/* Кнопки вынесены в одну строку, шаблон обрезан с тултипом чтобы не промахиваться (H-01) */}
      <div className="flex items-center justify-between gap-2">
        {vnode.tmp_id !== null && templateLabel ? (
          <Tooltip>
            <TooltipTrigger asChild>
              <Link
                to={`/templates/${vnode.tmp_id}`}
                onClick={onNavigateAway}
                className="inline-flex min-w-0 max-w-[180px] items-center gap-1.5 rounded px-1.5 py-1 text-xs text-secondary hover:bg-hover hover:text-primary"
              >
                <FileCode2 className="size-3.5 shrink-0" aria-hidden="true" />
                <span className="truncate font-mono">{templateLabel}</span>
              </Link>
            </TooltipTrigger>
            <TooltipContent>{templateLabel}</TooltipContent>
          </Tooltip>
        ) : (
          <span />
        )}

        <div className="flex shrink-0 items-center gap-2">
          <Button asChild size="sm" variant="secondary">
            <Link to={`/vnodes/${vnode.node_proto_id}/config${fromQuery}`} onClick={onNavigateAway}>
              {t('nodes.drawer.editConfig')}
            </Link>
          </Button>
          <Button asChild size="sm" variant="outline">
            <Link to={`/vnodes/${vnode.node_proto_id}${fromQuery}`} onClick={onNavigateAway}>
              {t('nodes.drawer.openVnode')}
              <ExternalLink className="size-3.5" aria-hidden="true" />
            </Link>
          </Button>
        </div>
      </div>
    </div>
  );
}
