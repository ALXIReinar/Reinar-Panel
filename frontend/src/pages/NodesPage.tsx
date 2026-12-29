import type { PhysicalNodeListItem } from '@/api/dto/nodes';
import { useDeleteNode, useNodesList } from '@/api/nodes';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { DataTable } from '@/components/common/DataTable';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Button } from '@/components/ui/button';
import { NodeDetailsDrawer } from '@/features/nodes/NodeDetailsDrawer';
import { NodeFormDialog } from '@/features/nodes/NodeFormDialog';
import { useNodesColumns } from '@/features/nodes/useNodesColumns';
import { cn } from '@/utils/cn';
import { Plus, RefreshCw } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { useSearchParams } from 'react-router';
import { toast } from 'sonner';

const PAGE_LIMIT = 25;

type ServerSummaryFilter = 'all' | 'healthy' | 'errors' | 'inactive';

function nodeHasProblem(n: PhysicalNodeListItem): boolean {
  const s = n.vnodes_summary;
  return Boolean(s && (s.failed > 0 || s.pending > 0));
}

export default function NodesPage() {
  const { t } = useTranslation();
  const [searchParams, setSearchParams] = useSearchParams();
  const [summaryFilter, setSummaryFilter] = useState<ServerSummaryFilter>('all');
  const [offset, setOffset] = useState(0);
  const [formOpen, setFormOpen] = useState(false);
  const [editingNode, setEditingNode] = useState<PhysicalNodeListItem | null>(null);
  const [deletingNode, setDeletingNode] = useState<PhysicalNodeListItem | null>(null);

  const serverParam = Number(searchParams.get('server'));
  const drawerNodeId = Number.isInteger(serverParam) && serverParam > 0 ? serverParam : null;

  const setDrawerNodeId = useCallback(
    (id: number | null) => {
      const next = new URLSearchParams(searchParams);
      if (id === null) next.delete('server');
      else next.set('server', String(id));
      setSearchParams(next, { replace: true });
    },
    [searchParams, setSearchParams],
  );

  const nodesQuery = useNodesList({ limit: PAGE_LIMIT, offset, isActive: null });
  const deleteNode = useDeleteNode();
  const nodes = nodesQuery.data ?? [];

  // Major-7: автооткат offset при удалении последней ноды на странице > 1
  useEffect(() => {
    if (!nodesQuery.isPending && !nodesQuery.isFetching && offset > 0 && nodes.length === 0) {
      setOffset((prev) => Math.max(0, prev - PAGE_LIMIT));
    }
  }, [nodesQuery.isPending, nodesQuery.isFetching, offset, nodes.length]);

  const counts = useMemo(() => {
    let healthy = 0;
    let errors = 0;
    let inactive = 0;
    for (const n of nodes) {
      if (!n.is_active) {
        inactive += 1;
        continue;
      }
      if (nodeHasProblem(n)) errors += 1;
      else healthy += 1;
    }
    return { all: nodes.length, healthy, errors, inactive };
  }, [nodes]);

  const filteredNodes = useMemo(() => {
    return nodes.filter((n) => {
      if (summaryFilter === 'all') return true;
      if (summaryFilter === 'inactive') return !n.is_active;
      const hasProblem = nodeHasProblem(n);
      if (summaryFilter === 'errors') return Boolean(n.is_active) && hasProblem;
      return Boolean(n.is_active) && !hasProblem;
    });
  }, [nodes, summaryFilter]);

  const openCreate = useCallback(() => {
    setEditingNode(null);
    setFormOpen(true);
  }, []);

  const openEdit = useCallback((node: PhysicalNodeListItem) => {
    setEditingNode(node);
    setFormOpen(true);
  }, []);

  const columns = useNodesColumns({
    onInspect: setDrawerNodeId,
    onEdit: openEdit,
    onDelete: setDeletingNode,
  });

  async function confirmDelete() {
    if (!deletingNode) {
      return;
    }
    try {
      await deleteNode.mutateAsync(deletingNode.id);
      toast.success(
        t('nodes.delete.success', { title: deletingNode.title ?? `#${deletingNode.id}` }),
        { duration: 3500 },
      );
      if (drawerNodeId === deletingNode.id) {
        setDrawerNodeId(null);
      }
      setDeletingNode(null);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 6000 });
    }
  }

  const pills: Array<{ id: ServerSummaryFilter; label: string; tone?: 'error' | 'ok' }> = [
    { id: 'all', label: t('nodes.summary.all', { count: counts.all }) },
    { id: 'healthy', label: t('nodes.summary.healthy', { count: counts.healthy }), tone: 'ok' },
    {
      id: 'errors',
      label: t('nodes.summary.withErrors', { count: counts.errors }),
      tone: counts.errors > 0 ? 'error' : undefined,
    },
    { id: 'inactive', label: t('nodes.summary.inactive', { count: counts.inactive }) },
  ];

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('nodes.title')}
        description={t('nodes.description')}
        actions={
          <>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={nodesQuery.isFetching}
              onClick={() => void nodesQuery.refetch()}
            >
              <RefreshCw
                className={nodesQuery.isFetching ? 'size-4 animate-spin' : 'size-4'}
                aria-hidden="true"
              />
              {t('common.refresh')}
            </Button>
            <Button type="button" size="sm" onClick={openCreate}>
              <Plus className="size-4" aria-hidden="true" />
              {t('nodes.addNode')}
            </Button>
          </>
        }
      />

      {/* Кликабельная Summary Strip (Вариант A) */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          {pills.map((pill) => {
            const active = summaryFilter === pill.id;
            return (
              <button
                key={pill.id}
                type="button"
                onClick={() => {
                  setSummaryFilter(pill.id);
                  setOffset(0);
                }}
                className={cn(
                  'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer tabular-nums',
                  active
                    ? 'border-brand-primary bg-brand-tint text-primary'
                    : pill.tone === 'error'
                      ? 'border-status-error/45 bg-status-error-bg/20 text-status-error hover:bg-status-error-bg/35'
                      : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
                )}
              >
                {pill.label}
              </button>
            );
          })}
        </div>

        <div className="flex items-center gap-2 text-sm text-secondary tabular-nums">
          <span>{t('nodes.pagination.showing', { offset, limit: PAGE_LIMIT })}</span>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={offset === 0}
            onClick={() => setOffset((prev) => Math.max(0, prev - PAGE_LIMIT))}
          >
            {t('nodes.pagination.previous')}
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={nodes.length < PAGE_LIMIT}
            onClick={() => setOffset((prev) => prev + PAGE_LIMIT)}
          >
            {t('nodes.pagination.next')}
          </Button>
        </div>
      </div>

      {nodesQuery.isError ? (
        <ErrorState
          title={t('nodes.errorTitle')}
          message={nodesQuery.error.message}
          onRetry={() => void nodesQuery.refetch()}
        />
      ) : (
        <DataTable
          columns={columns}
          data={filteredNodes}
          isLoading={nodesQuery.isPending}
          emptyTitle={t('nodes.emptyTitle')}
          emptyDescription={t('nodes.emptyDescription')}
          emptyAction={
            <Button type="button" size="sm" onClick={openCreate}>
              <Plus className="size-4" aria-hidden="true" />
              {t('nodes.addNode')}
            </Button>
          }
          onRowClick={(node) => setDrawerNodeId(node.id)}
          getRowId={(node) => String(node.id)}
        />
      )}

      <NodeDetailsDrawer nodeId={drawerNodeId} onClose={() => setDrawerNodeId(null)} />
      <NodeFormDialog open={formOpen} onOpenChange={setFormOpen} editingNode={editingNode} />

      <ConfirmDialog
        open={deletingNode !== null}
        onOpenChange={(open) => (!open ? setDeletingNode(null) : undefined)}
        title={t('nodes.delete.title', { title: deletingNode?.title ?? '' })}
        description={t('nodes.delete.description', {
          title: deletingNode?.title ?? '',
          count: deletingNode?.binded_vnodes_count ?? 0,
        })}
        confirmLabel={t('nodes.delete.confirm')}
        isPending={deleteNode.isPending}
        onConfirm={confirmDelete}
      />
    </div>
  );
}
