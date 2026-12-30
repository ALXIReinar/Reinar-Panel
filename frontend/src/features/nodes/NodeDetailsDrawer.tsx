import { useNodeDetail, useNodeVnodes, useReinitNode } from '@/api/nodes';
import { CopyButton } from '@/components/common/CopyButton';
import { CountryFlag } from '@/components/common/CountryFlag';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import {
  Sheet,
  SheetBody,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet';
import { Skeleton } from '@/components/ui/skeleton';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { NodeVitalsCard } from '@/features/nodes/NodeVitalsCard';
import { ReinitResultPanel } from '@/features/nodes/ReinitResultPanel';
import { VnodeCardItem } from '@/features/nodes/VnodeCardItem';
import { getCountryName } from '@/utils/countries';
import { formatDateTime, formatRelativeTime } from '@/utils/format';
import { AlertTriangle, RefreshCw } from 'lucide-react';
import { useEffect, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface NodeDetailsDrawerProps {
  nodeId: number | null;
  onClose: () => void;
}

export function NodeDetailsDrawer({ nodeId, onClose }: NodeDetailsDrawerProps) {
  const { t } = useTranslation();
  const nodeQuery = useNodeDetail(nodeId);
  const vnodesQuery = useNodeVnodes(nodeId, 30, 0);
  const reinitMutation = useReinitNode();
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  const [trackedNodeId, setTrackedNodeId] = useState<number | null>(nodeId);

  if (nodeId !== trackedNodeId) {
    setTrackedNodeId(nodeId);
    setSelectedIds([]);
  }

  useEffect(() => {
    if (nodeId === null) {
      reinitMutation.reset();
    }
  }, [nodeId, reinitMutation.reset]);

  const node = nodeQuery.data;
  const vnodes = vnodesQuery.data ?? [];
  const hasPrivateIp = Boolean(node?.private_ip);

  function toggleSelection(vnodeId: number, checked: boolean) {
    setSelectedIds((prev) =>
      checked ? [...prev, vnodeId] : prev.filter((item) => item !== vnodeId),
    );
  }

  async function handleReinit(ids: number[]) {
    if (!nodeId) {
      return;
    }
    try {
      const res = await reinitMutation.mutateAsync({ nodeId, nodeProtoIds: ids });
      toast.success(t('nodes.drawer.reinitSuccessToast', { count: res.registered.length }), {
        duration: 3500,
      });
      setSelectedIds([]);
    } catch {
      // Ошибка выводится в ReinitResultPanel
    }
  }

  return (
    <Sheet open={nodeId !== null} onOpenChange={(open) => (!open ? onClose() : undefined)}>
      <SheetContent>
        <SheetHeader>
          {node ? (
            <div className="space-y-1.5">
              <div className="flex items-center gap-2.5">
                <span title={getCountryName(node.country_code) ?? undefined}>
                  <CountryFlag code={node.country_code} />
                </span>
                <SheetTitle>{node.title ?? `#${node.node_id}`}</SheetTitle>
                <StatusBadge
                  variant={node.is_active ? 'ok' : 'neutral'}
                  label={node.is_active ? t('nodes.status.active') : t('nodes.status.inactive')}
                />
              </div>
              <SheetDescription className="flex flex-wrap items-center gap-2 font-mono text-xs tabular-nums">
                <span>{t('nodes.drawer.nodeId', { id: node.node_id })}</span>
                <span>·</span>
                <span>{node.ip}</span>
                <CopyButton value={node.ip} compact />
              </SheetDescription>
            </div>
          ) : (
            <div className="space-y-2">
              <Skeleton className="h-5 w-44" />
              <Skeleton className="h-4 w-32" />
            </div>
          )}
        </SheetHeader>

        <SheetBody className="space-y-5 pb-20">
          {nodeQuery.isError ? (
            <ErrorState
              message={nodeQuery.error.message}
              onRetry={() => void nodeQuery.refetch()}
            />
          ) : node ? (
            <>
              <div className="grid grid-cols-2 gap-3 rounded-lg border border-border-subtle bg-elevated/50 p-3.5 text-xs">
                <div>
                  <div className="text-muted">{t('nodes.drawer.privateApi')}</div>
                  <div className="mt-0.5 font-mono text-sm text-primary tabular-nums">
                    {node.private_ip ? `${node.private_ip}:${node.api_port}` : '—'}
                  </div>
                </div>
                <div>
                  <div className="text-muted">{t('nodes.drawer.updatedAt')}</div>
                  <Tooltip>
                    <TooltipTrigger asChild>
                      <div className="mt-0.5 text-sm text-primary tabular-nums">
                        {formatRelativeTime(node.updated_at)}
                      </div>
                    </TooltipTrigger>
                    <TooltipContent>{formatDateTime(node.updated_at)}</TooltipContent>
                  </Tooltip>
                </div>
              </div>

              <NodeVitalsCard nodeId={nodeId} enabled={nodeId !== null && hasPrivateIp} />
            </>
          ) : null}

          <div className="space-y-3">
            <h3 className="text-sm font-semibold text-primary">
              {t('nodes.drawer.vnodesHeading', { count: vnodes.length })}
            </h3>

            {node && !hasPrivateIp ? (
              <Alert variant="warn">
                <AlertTriangle className="size-4" aria-hidden="true" />
                <AlertDescription>{t('nodes.drawer.reinitNoPrivateIp')}</AlertDescription>
              </Alert>
            ) : null}

            <ReinitResultPanel
              result={reinitMutation.data ?? null}
              error={reinitMutation.error}
              vnodes={vnodes}
            />
          </div>

          {vnodesQuery.isPending ? (
            <div className="space-y-3">
              <Skeleton className="h-28 w-full" />
              <Skeleton className="h-28 w-full" />
            </div>
          ) : vnodesQuery.isError ? (
            <ErrorState
              message={vnodesQuery.error.message}
              onRetry={() => void vnodesQuery.refetch()}
            />
          ) : vnodes.length === 0 ? (
            <EmptyState
              title={t('nodes.drawer.noVnodesTitle')}
              description={t('nodes.drawer.noVnodesDescription')}
            />
          ) : (
            <div className="space-y-3">
              {vnodes.map((vnode) => (
                <VnodeCardItem
                  key={vnode.node_proto_id}
                  vnode={vnode}
                  nodeId={nodeId ?? 0}
                  nodeIp={node?.ip ?? '—'}
                  checked={selectedIds.includes(vnode.node_proto_id)}
                  onToggleChecked={(checked) => toggleSelection(vnode.node_proto_id, checked)}
                  onNavigateAway={onClose}
                />
              ))}
            </div>
          )}
        </SheetBody>

        {/* Липкая нижняя панель перезагрузки — ездит за пользователем и не путает All / Selected (H-01) */}
        {vnodes.length > 0 ? (
          <div className="sticky bottom-0 z-10 flex items-center justify-between gap-3 border-t border-border-subtle bg-surface px-6 py-3">
            {selectedIds.length > 0 ? (
              <>
                <button
                  type="button"
                  onClick={() => setSelectedIds([])}
                  className="text-xs text-secondary hover:text-primary cursor-pointer"
                >
                  {t('cmdCenter.clearTargets')} ({selectedIds.length})
                </button>
                <Button
                  type="button"
                  size="sm"
                  disabled={!hasPrivateIp || reinitMutation.isPending}
                  onClick={() => void handleReinit(selectedIds)}
                >
                  <RefreshCw
                    className={reinitMutation.isPending ? 'size-3.5 animate-spin' : 'size-3.5'}
                    aria-hidden="true"
                  />
                  {reinitMutation.isPending
                    ? t('nodes.drawer.reinitRunning')
                    : t('nodes.drawer.reinitSelected', { count: selectedIds.length })}
                </Button>
              </>
            ) : (
              <>
                <span className="text-xs text-muted">
                  {t('nodes.drawer.vnodesHeading', { count: vnodes.length })}
                </span>
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  disabled={!hasPrivateIp || reinitMutation.isPending}
                  onClick={() => void handleReinit([])}
                >
                  <RefreshCw
                    className={reinitMutation.isPending ? 'size-3.5 animate-spin' : 'size-3.5'}
                    aria-hidden="true"
                  />
                  {reinitMutation.isPending
                    ? t('nodes.drawer.reinitRunning')
                    : t('nodes.drawer.reinitAll')}
                </Button>
              </>
            )}
          </div>
        ) : null}
      </SheetContent>
    </Sheet>
  );
}
