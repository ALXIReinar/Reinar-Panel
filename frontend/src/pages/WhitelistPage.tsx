import type { WhitelistCommand } from '@/api/dto/ops';
import { useWhitelistAll, useWhitelistBulkDelete, useWhitelistBulkUpdate } from '@/api/ops';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { DataTable } from '@/components/common/DataTable';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Checkbox } from '@/components/ui/checkbox';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import { WHITELIST_CATEGORIES, WhitelistAddDialog } from '@/features/whitelist/WhitelistAddDialog';
import { cn } from '@/utils/cn';
import type { ColumnDef } from '@tanstack/react-table';
import { AlertTriangle, Loader2, Plus, RefreshCw, Save, Trash2 } from 'lucide-react';
import { useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

const WHITELIST_CATEGORY_KEYS = {
  diagnostics: 'whitelist.categories.diagnostics',
  services: 'whitelist.categories.services',
  core: 'whitelist.categories.core',
  network: 'whitelist.categories.network',
  general: 'whitelist.categories.general',
} as const;

export default function WhitelistPage() {
  const { t } = useTranslation();
  const query = useWhitelistAll();
  const updateMutation = useWhitelistBulkUpdate();
  const deleteMutation = useWhitelistBulkDelete();

  const [addOpen, setAddOpen] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const [categoryFilter, setCategoryFilter] = useState<string>('all');
  const [selectedIds, setSelectedIds] = useState<number[]>([]);
  // Хранит локально изменённые переключатели (id -> is_active) и категории (id -> category)
  const [pendingStatus, setPendingStatus] = useState<Record<number, boolean>>({});
  const [pendingCategories, setPendingCategories] = useState<Record<number, string>>({});

  const commands = query.data ?? [];

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = { all: commands.length };
    for (const cat of WHITELIST_CATEGORIES) {
      counts[cat] = 0;
    }
    for (const cmd of commands) {
      const cat = cmd.category || 'general';
      counts[cat] = (counts[cat] ?? 0) + 1;
    }
    return counts;
  }, [commands]);

  const visibleCommands = useMemo(() => {
    if (categoryFilter === 'all') return commands;
    return commands.filter((c) => (c.category || 'general') === categoryFilter);
  }, [commands, categoryFilter]);

  const pendingEntries = useMemo(() => {
    const byId = new Map(commands.map((c) => [c.id, c]));
    const setActive: number[] = [];
    const setInactive: number[] = [];
    const setCategories: Record<string, string> = {};

    for (const [rawId, nextVal] of Object.entries(pendingStatus)) {
      const id = Number(rawId);
      const current = byId.get(id);
      if (!current || current.is_active === nextVal) {
        continue;
      }
      if (nextVal) {
        setActive.push(id);
      } else {
        setInactive.push(id);
      }
    }

    for (const [rawId, nextCat] of Object.entries(pendingCategories)) {
      const id = Number(rawId);
      const current = byId.get(id);
      if (!current || (current.category || 'general') === nextCat) {
        continue;
      }
      setCategories[String(id)] = nextCat;
    }

    const catCount = Object.keys(setCategories).length;
    return {
      setActive,
      setInactive,
      setCategories,
      total: setActive.length + setInactive.length + catCount,
    };
  }, [commands, pendingStatus, pendingCategories]);

  async function handleSaveChanges() {
    if (pendingEntries.total === 0) {
      return;
    }
    try {
      const res = await updateMutation.mutateAsync({
        set_as_active: pendingEntries.setActive,
        set_as_inactive: pendingEntries.setInactive,
        set_categories: pendingEntries.setCategories,
      });
      const catNote =
        res.category_updated_count > 0
          ? t('whitelist.recategorizedSuffix', { count: res.category_updated_count })
          : '';
      toast.success(
        `${t('whitelist.updateSuccess', { active: res.active_count, inactive: res.inactive_count })}${catNote}`,
        { duration: 3500 },
      );
      setPendingStatus({});
      setPendingCategories({});
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 6000 });
    }
  }

  async function handleConfirmDelete() {
    if (selectedIds.length === 0) {
      return;
    }
    try {
      await deleteMutation.mutateAsync(selectedIds);
      toast.success(t('whitelist.delete.success', { count: selectedIds.length }), {
        duration: 3500,
      });
      setSelectedIds([]);
      setDeleteOpen(false);
    } catch (err) {
      toast.error(err instanceof Error ? err.message : t('errors.generic'), { duration: 6000 });
    }
  }

  const allSelected =
    visibleCommands.length > 0 && visibleCommands.every((c) => selectedIds.includes(c.id));
  const rowControlsDisabled = updateMutation.isPending || deleteMutation.isPending;

  const columns = useMemo<ColumnDef<WhitelistCommand, unknown>[]>(
    () => [
      {
        id: 'select',
        header: () => (
          <Checkbox
            checked={allSelected}
            disabled={rowControlsDisabled}
            aria-label={t('whitelist.aria.selectAll')}
            onCheckedChange={(val) =>
              setSelectedIds(val === true ? visibleCommands.map((c) => c.id) : [])
            }
          />
        ),
        cell: ({ row }) => (
          <Checkbox
            checked={selectedIds.includes(row.original.id)}
            disabled={rowControlsDisabled}
            aria-label={t('whitelist.aria.selectRow', { command: row.original.command })}
            onCheckedChange={(val) =>
              setSelectedIds((prev) =>
                val === true
                  ? [...prev, row.original.id]
                  : prev.filter((id) => id !== row.original.id),
              )
            }
          />
        ),
      },
      {
        accessorKey: 'id',
        header: t('whitelist.columns.id'),
        cell: ({ row }) => (
          <span className="font-mono text-sm text-muted tabular-nums">#{row.original.id}</span>
        ),
      },
      {
        accessorKey: 'command',
        header: t('whitelist.columns.command'),
        cell: ({ row }) => (
          <span className="font-mono text-sm font-medium text-primary">{row.original.command}</span>
        ),
      },
      {
        accessorKey: 'category',
        header: t('whitelist.columns.category'),
        cell: ({ row }) => {
          const baseCat = row.original.category || 'general';
          const value = pendingCategories[row.original.id] ?? baseCat;
          const catOptions = (WHITELIST_CATEGORIES as readonly string[]).includes(value)
            ? [...WHITELIST_CATEGORIES]
            : [...WHITELIST_CATEGORIES, value];
          return (
            <div className="w-36">
              <Select
                value={value}
                disabled={rowControlsDisabled}
                onValueChange={(next) =>
                  setPendingCategories((prev) => {
                    const copy = { ...prev };
                    if (next === baseCat) {
                      delete copy[row.original.id];
                    } else {
                      copy[row.original.id] = next;
                    }
                    return copy;
                  })
                }
              >
                <SelectTrigger
                  aria-label={t('whitelist.aria.categoryFor', { command: row.original.command })}
                  className="h-8 text-sm"
                >
                  <SelectValue />
                </SelectTrigger>
                <SelectContent>
                  {catOptions.map((cat) => (
                    <SelectItem key={cat} value={cat}>
                      {cat in WHITELIST_CATEGORY_KEYS
                        ? t(WHITELIST_CATEGORY_KEYS[cat as keyof typeof WHITELIST_CATEGORY_KEYS])
                        : cat}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
          );
        },
      },
      {
        accessorKey: 'is_active',
        header: t('whitelist.columns.active'),
        cell: ({ row }) => {
          const override = pendingStatus[row.original.id];
          const checked = override !== undefined ? override : row.original.is_active;
          return (
            <Switch
              checked={checked}
              disabled={rowControlsDisabled}
              aria-label={t('whitelist.aria.toggleRow', { command: row.original.command })}
              onCheckedChange={(next) =>
                setPendingStatus((prev) => {
                  const copy = { ...prev };
                  if (next === row.original.is_active) {
                    delete copy[row.original.id];
                  } else {
                    copy[row.original.id] = next;
                  }
                  return copy;
                })
              }
            />
          );
        },
      },
    ],
    [
      allSelected,
      visibleCommands,
      pendingStatus,
      pendingCategories,
      selectedIds,
      rowControlsDisabled,
      t,
    ],
  );

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('whitelist.title')}
        description={t('whitelist.description')}
        actions={
          <>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={query.isFetching}
              onClick={() => void query.refetch()}
            >
              <RefreshCw
                className={query.isFetching ? 'size-4 animate-spin' : 'size-4'}
                aria-hidden="true"
              />
              {t('common.refresh')}
            </Button>
            <Button type="button" size="sm" onClick={() => setAddOpen(true)}>
              <Plus className="size-4" aria-hidden="true" />
              {t('whitelist.addCommands')}
            </Button>
          </>
        }
      />

      {/* Фильтр по категориям (F-19) */}
      {commands.length > 0 ? (
        <div className="flex flex-wrap items-center gap-1.5">
          {(['all', ...WHITELIST_CATEGORIES] as const).map((cat) => (
            <button
              key={cat}
              type="button"
              onClick={() => {
                setCategoryFilter(cat);
                setSelectedIds([]);
              }}
              className={cn(
                'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer tabular-nums',
                categoryFilter === cat
                  ? 'border-brand-primary bg-brand-tint text-primary'
                  : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
              )}
            >
              {cat === 'all'
                ? t('whitelist.allCategories')
                : cat in WHITELIST_CATEGORY_KEYS
                  ? t(WHITELIST_CATEGORY_KEYS[cat as keyof typeof WHITELIST_CATEGORY_KEYS])
                  : cat}{' '}
              ({categoryCounts[cat] ?? 0})
            </button>
          ))}
        </div>
      ) : null}

      {/* Критическое предупреждение безопасности при пустом whitelist */}
      {!query.isPending && !query.isError && commands.length === 0 ? (
        <Alert variant="error">
          <AlertTriangle className="size-4" aria-hidden="true" />
          <div className="flex flex-1 flex-wrap items-center justify-between gap-3">
            <div>
              <AlertTitle>{t('whitelist.emptyDangerTitle')}</AlertTitle>
              <AlertDescription>{t('whitelist.emptyDangerDescription')}</AlertDescription>
            </div>
            <Button type="button" size="sm" onClick={() => setAddOpen(true)}>
              <Plus className="size-4" aria-hidden="true" />
              {t('whitelist.addBaseCta')}
            </Button>
          </div>
        </Alert>
      ) : null}

      {pendingEntries.total > 0 || selectedIds.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 rounded-lg border border-border-subtle bg-elevated/70 px-4 py-2.5">
          {pendingEntries.total > 0 ? (
            <Button
              type="button"
              size="sm"
              disabled={updateMutation.isPending}
              onClick={() => void handleSaveChanges()}
            >
              {updateMutation.isPending ? (
                <Loader2 className="size-4 animate-spin" aria-hidden="true" />
              ) : (
                <Save className="size-4" aria-hidden="true" />
              )}
              {updateMutation.isPending
                ? t('whitelist.saving')
                : t('whitelist.saveStatusChanges', { count: pendingEntries.total })}
            </Button>
          ) : null}
          {selectedIds.length > 0 ? (
            <Button
              type="button"
              variant="destructive"
              size="sm"
              disabled={deleteMutation.isPending}
              onClick={() => setDeleteOpen(true)}
            >
              <Trash2 className="size-4" aria-hidden="true" />
              {t('whitelist.deleteSelected', { count: selectedIds.length })}
            </Button>
          ) : null}
        </div>
      ) : null}

      {query.isError ? (
        <ErrorState
          title={t('whitelist.errorTitle')}
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : (
        <DataTable
          columns={columns}
          data={visibleCommands}
          isLoading={query.isPending}
          emptyTitle={t('whitelist.emptyTitle')}
          emptyDescription={t('whitelist.emptyDescription')}
          getRowId={(row) => String(row.id)}
        />
      )}

      <WhitelistAddDialog open={addOpen} onOpenChange={setAddOpen} />

      <ConfirmDialog
        open={deleteOpen}
        onOpenChange={setDeleteOpen}
        title={t('whitelist.delete.title', { count: selectedIds.length })}
        description={t('whitelist.delete.description')}
        confirmLabel={t('whitelist.delete.confirm')}
        isPending={deleteMutation.isPending}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
