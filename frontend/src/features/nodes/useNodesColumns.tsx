import type { PhysicalNodeListItem } from '@/api/dto/nodes';
import { CopyButton } from '@/components/common/CopyButton';
import { CountryFlag } from '@/components/common/CountryFlag';
import { StatusBadge } from '@/components/common/StatusBadge';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Tooltip, TooltipContent, TooltipTrigger } from '@/components/ui/tooltip';
import { getCountryName } from '@/utils/countries';
import { formatDateTime, formatRelativeTime } from '@/utils/format';
import type { ColumnDef } from '@tanstack/react-table';
import { AlertTriangle, Pencil, RefreshCw, Trash2 } from 'lucide-react';
import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';

interface NodesColumnHandlers {
  onInspect: (nodeId: number) => void;
  onEdit: (node: PhysicalNodeListItem) => void;
  onDelete: (node: PhysicalNodeListItem) => void;
}

export function useNodesColumns({
  onInspect,
  onEdit,
  onDelete,
}: NodesColumnHandlers): ColumnDef<PhysicalNodeListItem, unknown>[] {
  const { t } = useTranslation();

  return useMemo<ColumnDef<PhysicalNodeListItem, unknown>[]>(
    () => [
      {
        accessorKey: 'id',
        header: t('nodes.columns.id'),
        cell: ({ row }) => (
          <span className="font-mono text-sm text-muted tabular-nums">#{row.original.id}</span>
        ),
      },
      {
        accessorKey: 'title',
        header: t('nodes.columns.title'),
        cell: ({ row }) => {
          const code = row.original.country_code;
          const countryName = getCountryName(code);
          return (
            <div className="flex items-center gap-2 min-w-0">
              <span
                className="inline-flex shrink-0"
                title={countryName ?? t('nodes.columns.unknownCountry')}
              >
                <CountryFlag code={code} />
              </span>
              <span className="truncate font-medium text-primary">
                {row.original.title ?? `#${row.original.id}`}
              </span>
            </div>
          );
        },
      },
      {
        accessorKey: 'ip',
        header: t('nodes.columns.ip'),
        cell: ({ row }) => (
          <div
            className="flex items-center gap-1"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => e.stopPropagation()}
          >
            <span className="font-mono text-sm tabular-nums">{row.original.ip}</span>
            <CopyButton value={row.original.ip} compact />
          </div>
        ),
      },
      {
        id: 'private_endpoint',
        header: t('nodes.columns.privateEndpoint'),
        cell: ({ row }) => (
          <span className="font-mono text-sm text-secondary tabular-nums">
            {row.original.private_ip
              ? `${row.original.private_ip}:${row.original.api_port}`
              : `—:${row.original.api_port}`}
          </span>
        ),
      },
      {
        accessorKey: 'is_active',
        header: t('nodes.columns.status'),
        cell: ({ row }) => (
          <StatusBadge
            variant={row.original.is_active ? 'ok' : 'neutral'}
            label={row.original.is_active ? t('nodes.status.active') : t('nodes.status.inactive')}
          />
        ),
      },
      {
        accessorKey: 'binded_vnodes_count',
        header: t('nodes.columns.vnodes'),
        cell: ({ row }) => {
          const summary = row.original.vnodes_summary;
          const failedCount = summary?.failed ?? 0;
          const pendingCount = summary?.pending ?? 0;
          const okCount = summary?.ok ?? 0;
          const total = summary?.total ?? row.original.binded_vnodes_count;
          const uniquePorts = Array.from(new Set(summary?.ports ?? []));

          return (
            <div className="flex flex-wrap items-center gap-1.5 tabular-nums">
              {failedCount > 0 ? (
                <StatusBadge
                  variant="error"
                  label={t('nodes.summary.failedRatio', { failed: failedCount, total })}
                  icon={<AlertTriangle className="size-3" aria-hidden="true" />}
                />
              ) : pendingCount > 0 ? (
                <StatusBadge
                  variant="warn"
                  label={t('nodes.summary.pendingRatio', { pending: pendingCount, total })}
                />
              ) : total === 0 ? (
                <Badge variant="neutral">{t('nodes.summary.noInstances')}</Badge>
              ) : (
                <Badge variant="ok">{t('nodes.summary.okRatio', { ok: okCount, total })}</Badge>
              )}
              {uniquePorts.slice(0, 3).map((port) => (
                <span
                  key={port}
                  className="rounded border border-border-subtle bg-elevated px-1.5 py-0.5 font-mono text-[13px] text-secondary"
                >
                  :{port}
                </span>
              ))}
              {uniquePorts.length > 3 ? (
                <span className="text-xs text-muted">+{uniquePorts.length - 3}</span>
              ) : null}
            </div>
          );
        },
      },
      {
        accessorKey: 'updated_at',
        header: t('nodes.columns.updatedAt'),
        cell: ({ row }) => (
          <Tooltip>
            <TooltipTrigger asChild>
              <span className="text-sm text-secondary tabular-nums whitespace-nowrap">
                {formatRelativeTime(row.original.updated_at)}
              </span>
            </TooltipTrigger>
            <TooltipContent>{formatDateTime(row.original.updated_at)}</TooltipContent>
          </Tooltip>
        ),
      },
      {
        id: 'actions',
        header: t('common.actions'),
        cell: ({ row }) => (
          <div
            className="flex items-center justify-end gap-1"
            onClick={(e) => e.stopPropagation()}
            onKeyDown={(e) => e.stopPropagation()}
          >
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={() => onInspect(row.original.id)}
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              {t('nodes.actions.reinit')}
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="iconSm"
              aria-label={`${t('nodes.actions.edit')} ${row.original.title ?? row.original.id}`}
              onClick={() => onEdit(row.original)}
            >
              <Pencil className="size-3.5" aria-hidden="true" />
            </Button>
            <Button
              type="button"
              variant="ghost"
              size="iconSm"
              aria-label={`${t('nodes.actions.delete')} ${row.original.title ?? row.original.id}`}
              className="text-secondary hover:text-status-error"
              onClick={() => onDelete(row.original)}
            >
              <Trash2 className="size-3.5" aria-hidden="true" />
            </Button>
          </div>
        ),
      },
    ],
    [t, onInspect, onEdit, onDelete],
  );
}
