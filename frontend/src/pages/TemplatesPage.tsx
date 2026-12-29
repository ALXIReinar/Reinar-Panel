import { useCoresList } from '@/api/cores';
import { isApiError } from '@/api/errors';
import { type TemplateListItem, useDeleteTemplate, useTemplatesList } from '@/api/templates';
import { ConfirmDialog } from '@/components/common/ConfirmDialog';
import { EmptyState } from '@/components/common/EmptyState';
import { ErrorState } from '@/components/common/ErrorState';
import { PageHeader } from '@/components/common/PageHeader';
import { Alert, AlertDescription } from '@/components/ui/alert';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card, CardContent } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Skeleton } from '@/components/ui/skeleton';
import {
  TemplateAcceptedBadge,
  TemplateCheckStatusBadge,
  TemplateOriginBadge,
} from '@/features/templates/TemplateBadges';
import { TemplateCreateDialog } from '@/features/templates/TemplateCreateDialog';
import { TemplateDuplicateDialog } from '@/features/templates/TemplateDuplicateDialog';
import { SYSTEM_TEMPLATE_STATUS } from '@/features/templates/templateValidation';
import { cn } from '@/utils/cn';
import {
  AlertCircle,
  ChevronLeft,
  ChevronRight,
  Copy,
  ExternalLink,
  LayoutGrid,
  List,
  Plus,
  RefreshCw,
  Search,
  Trash2,
} from 'lucide-react';
import { useEffect, useMemo, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { Link } from 'react-router';
import { toast } from 'sonner';

type OriginFilter = 'all' | 'custom' | 'system';

const PAGE_LIMIT = 24;

function extractProtocolChips(title: string): string[] {
  const parts = title.split(/[-_]/).filter(Boolean);
  return parts.slice(0, 4);
}

export default function TemplatesPage() {
  const { t } = useTranslation();
  const [searchInput, setSearchInput] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [selectedCoreId, setSelectedCoreId] = useState<number | null>(null);
  const [originFilter, setOriginFilter] = useState<OriginFilter>('all');
  const [cursorStack, setCursorStack] = useState<(number | null)[]>([null]);
  const [viewMode, setViewMode] = useState<'cards' | 'table'>('cards');
  const [createOpen, setCreateOpen] = useState(false);
  const [dupTarget, setDupTarget] = useState<TemplateListItem | null>(null);
  const [deleteTarget, setDeleteTarget] = useState<TemplateListItem | null>(null);
  const [deleteError, setDeleteError] = useState<string | null>(null);

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setDebouncedSearch(searchInput.trim());
      setCursorStack([null]);
    }, 220);
    return () => window.clearTimeout(timer);
  }, [searchInput]);

  const currentLastId = cursorStack[cursorStack.length - 1] ?? null;
  const pageIndex = cursorStack.length;
  const statusParam = originFilter === 'system' ? 1 : originFilter === 'custom' ? 2 : null;

  const coresQuery = useCoresList();
  const query = useTemplatesList({
    search: debouncedSearch,
    coreId: selectedCoreId,
    status: statusParam,
    limit: PAGE_LIMIT,
    lastId: currentLastId,
    sortBy: 'desc',
  });
  const deleteMutation = useDeleteTemplate();

  const templates = query.data?.templates ?? [];
  const total = query.data?.total ?? 0;
  const countsByCore = query.data?.counts_by_core ?? {};
  const cores = coresQuery.data ?? [];

  const allCoresCount = useMemo(() => {
    const vals = Object.values(countsByCore);
    if (vals.length === 0) return total;
    return vals.reduce((acc, n) => acc + n, 0);
  }, [countsByCore, total]);

  const hasNextPage = pageIndex * PAGE_LIMIT < total && templates.length === PAGE_LIMIT;
  const hasPrevPage = cursorStack.length > 1;

  // Major-7: автооткат cursorStack при удалении последнего шаблона на странице > 1
  useEffect(() => {
    if (!query.isPending && !query.isFetching && templates.length === 0 && cursorStack.length > 1) {
      setCursorStack((prev) => prev.slice(0, -1));
    }
  }, [query.isPending, query.isFetching, templates.length, cursorStack.length]);

  function handleSelectCore(nextCoreId: number | null) {
    setSelectedCoreId(nextCoreId);
    setCursorStack([null]);
  }

  function handleToggleOrigin(next: OriginFilter) {
    setOriginFilter(next);
    setCursorStack([null]);
  }

  function handleNextPage() {
    const tail = templates.at(-1);
    if (!tail || !hasNextPage) return;
    setCursorStack((prev) => [...prev, tail.id]);
  }

  function handlePrevPage() {
    if (!hasPrevPage) return;
    setCursorStack((prev) => prev.slice(0, -1));
  }

  async function handleConfirmDelete() {
    if (!deleteTarget) return;
    setDeleteError(null);
    try {
      await deleteMutation.mutateAsync(deleteTarget.id);
      toast.success(t('templates.toasts.deleted', { title: deleteTarget.title }));
      setDeleteTarget(null);
    } catch (err) {
      const msg =
        isApiError(err) && err.status === 409
          ? t('templates.errors.deleteInUse', { message: err.message })
          : err instanceof Error
            ? err.message
            : t('errors.generic');
      setDeleteError(msg);
      setDeleteTarget(null);
    }
  }

  const paginationBar =
    total > PAGE_LIMIT || hasPrevPage ? (
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-secondary tabular-nums">
        <span>
          {t('templates.list.pageIndicator', { page: pageIndex })} · {templates.length} / {total}
        </span>
        <div className="flex items-center gap-1.5">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!hasPrevPage || query.isFetching}
            onClick={handlePrevPage}
          >
            <ChevronLeft className="size-4" aria-hidden="true" />
            {t('nodes.pagination.previous')}
          </Button>
          <Button
            type="button"
            variant="secondary"
            size="sm"
            disabled={!hasNextPage || query.isFetching}
            onClick={handleNextPage}
          >
            {t('nodes.pagination.next')}
            <ChevronRight className="size-4" aria-hidden="true" />
          </Button>
        </div>
      </div>
    ) : null;

  return (
    <div className="space-y-4">
      <PageHeader
        title={t('templates.title')}
        description={t('templates.description')}
        actions={
          <div className="flex items-center gap-2">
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
            <Button type="button" size="sm" onClick={() => setCreateOpen(true)}>
              <Plus className="size-4" aria-hidden="true" />
              {t('templates.actions.create')}
            </Button>
          </div>
        }
      />

      {deleteError ? (
        <Alert variant="error">
          <AlertCircle className="size-4" aria-hidden="true" />
          <AlertDescription>{deleteError}</AlertDescription>
        </Alert>
      ) : null}

      {/* Фасетная панель по справочнику ядер nodes_cores + Origin + Серверный поиск с wildcard * */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-1.5">
          <button
            type="button"
            onClick={() => handleSelectCore(null)}
            className={cn(
              'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer tabular-nums',
              selectedCoreId === null
                ? 'border-brand-primary bg-brand-tint text-primary'
                : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
            )}
          >
            {t('templates.filters.allCores', { count: allCoresCount })}
          </button>
          {cores.map((core) => {
            const count = countsByCore[String(core.id)] ?? 0;
            return (
              <button
                key={core.id}
                type="button"
                onClick={() => handleSelectCore(core.id)}
                className={cn(
                  'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer tabular-nums',
                  selectedCoreId === core.id
                    ? 'border-brand-primary bg-brand-tint text-primary'
                    : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
                )}
              >
                {core.title} ({count})
              </button>
            );
          })}
          <span className="mx-1 text-border-strong">|</span>
          <button
            type="button"
            onClick={() => handleToggleOrigin(originFilter === 'custom' ? 'all' : 'custom')}
            className={cn(
              'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer',
              originFilter === 'custom'
                ? 'border-status-ok bg-status-ok-bg/30 text-status-ok'
                : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
            )}
          >
            {t('templates.filters.customOnly')}
          </button>
          <button
            type="button"
            onClick={() => handleToggleOrigin(originFilter === 'system' ? 'all' : 'system')}
            className={cn(
              'rounded-md border px-3 py-1.5 text-sm font-medium transition-colors cursor-pointer',
              originFilter === 'system'
                ? 'border-status-info bg-status-info-bg/30 text-status-info'
                : 'border-border-subtle bg-surface text-secondary hover:bg-hover hover:text-primary',
            )}
          >
            {t('templates.filters.systemOnly')}
          </button>
        </div>

        <div className="flex items-center gap-2">
          <div className="relative w-72">
            <Search
              className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted"
              aria-hidden="true"
            />
            <Input
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder={t('templates.filters.searchPlaceholder')}
              className="pl-9"
            />
          </div>
          <div className="flex items-center rounded-md border border-border-subtle bg-surface p-0.5">
            <button
              type="button"
              aria-label={t('templates.view.cards')}
              onClick={() => setViewMode('cards')}
              className={cn(
                'rounded p-1.5 transition-colors cursor-pointer',
                viewMode === 'cards' ? 'bg-elevated text-primary' : 'text-muted hover:text-primary',
              )}
            >
              <LayoutGrid className="size-4" />
            </button>
            <button
              type="button"
              aria-label={t('templates.view.table')}
              onClick={() => setViewMode('table')}
              className={cn(
                'rounded p-1.5 transition-colors cursor-pointer',
                viewMode === 'table' ? 'bg-elevated text-primary' : 'text-muted hover:text-primary',
              )}
            >
              <List className="size-4" />
            </button>
          </div>
        </div>
      </div>

      {paginationBar}

      {query.isError ? (
        <ErrorState
          title={t('templates.errors.loadList')}
          message={query.error.message}
          onRetry={() => void query.refetch()}
        />
      ) : query.isPending ? (
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {['1', '2', '3', '4', '5', '6', '7', '8'].map((k) => (
            <Skeleton key={k} className="h-40 w-full" />
          ))}
        </div>
      ) : templates.length === 0 ? (
        <EmptyState
          title={t('templates.list.emptyTitle')}
          description={t('templates.list.emptyDescription')}
        />
      ) : viewMode === 'cards' ? (
        <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
          {templates.map((tpl) => {
            const isSystem = tpl.status === SYSTEM_TEMPLATE_STATUS;
            const chips = extractProtocolChips(tpl.title);
            return (
              <Card
                key={tpl.id}
                className="flex flex-col justify-between transition-colors hover:border-border-strong"
              >
                <CardContent className="p-4 space-y-3">
                  <div className="flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 font-mono text-xs text-muted tabular-nums">
                        <span>#{tpl.id}</span>
                        <Badge variant="info" className="text-xs font-sans">
                          {tpl.core_title}
                        </Badge>
                      </div>
                      <Link
                        to={`/templates/${tpl.id}`}
                        className="mt-1 block truncate text-sm font-semibold text-primary hover:text-brand-primary hover:underline"
                        title={tpl.title}
                      >
                        {tpl.title}
                      </Link>
                    </div>
                    <TemplateOriginBadge status={tpl.status} />
                  </div>

                  <div className="flex flex-wrap items-center gap-1.5">
                    {chips.map((c) => (
                      <Badge key={c} variant="neutral" className="font-mono text-xs">
                        {c}
                      </Badge>
                    ))}
                  </div>

                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    <TemplateAcceptedBadge isAccepted={tpl.is_accepted} />
                    <TemplateCheckStatusBadge checkStatus={tpl.check_status} />
                  </div>
                </CardContent>

                <div className="flex items-center justify-between gap-2 border-t border-border-subtle bg-elevated/30 px-4 py-2.5">
                  <Button type="button" variant="secondary" size="sm" asChild>
                    <Link to={`/templates/${tpl.id}`}>
                      <ExternalLink className="size-3.5" aria-hidden="true" />
                      {t('templates.actions.open')}
                    </Link>
                  </Button>
                  <div className="flex items-center gap-1">
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => setDupTarget(tpl)}
                    >
                      <Copy className="size-3.5" aria-hidden="true" />
                      {t('templates.actions.duplicate')}
                    </Button>
                    {!isSystem ? (
                      <Button
                        type="button"
                        variant="ghost"
                        size="iconSm"
                        aria-label={t('common.delete')}
                        onClick={() => setDeleteTarget(tpl)}
                      >
                        <Trash2 className="size-3.5 text-status-error" aria-hidden="true" />
                      </Button>
                    ) : null}
                  </div>
                </div>
              </Card>
            );
          })}
        </div>
      ) : (
        <div className="overflow-hidden rounded-lg border border-border-subtle bg-surface">
          <div className="w-full overflow-x-auto">
            <table className="w-full border-collapse text-left text-sm">
              <thead>
                <tr className="border-b border-border-subtle bg-elevated text-xs font-semibold uppercase tracking-wide text-secondary">
                  <th className="h-10 px-4">{t('templates.columns.id')}</th>
                  <th className="h-10 px-4">{t('templates.columns.title')}</th>
                  <th className="h-10 px-4">{t('templates.columns.core')}</th>
                  <th className="h-10 px-4">{t('templates.columns.origin')}</th>
                  <th className="h-10 px-4">{t('templates.columns.accepted')}</th>
                  <th className="h-10 px-4">{t('templates.columns.checkStatus')}</th>
                  <th className="h-10 px-4 text-right">{t('common.actions')}</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border-subtle">
                {templates.map((tpl) => {
                  const isSystem = tpl.status === SYSTEM_TEMPLATE_STATUS;
                  return (
                    <tr key={tpl.id} className="h-11 hover:bg-hover/60">
                      <td className="px-4 font-mono text-sm text-muted tabular-nums">#{tpl.id}</td>
                      <td className="px-4 font-medium text-primary whitespace-nowrap">
                        <Link
                          to={`/templates/${tpl.id}`}
                          className="hover:text-brand-primary hover:underline"
                        >
                          {tpl.title}
                        </Link>
                      </td>
                      <td className="px-4">
                        <Badge variant="info">{tpl.core_title}</Badge>
                      </td>
                      <td className="px-4">
                        <TemplateOriginBadge status={tpl.status} />
                      </td>
                      <td className="px-4">
                        <TemplateAcceptedBadge isAccepted={tpl.is_accepted} />
                      </td>
                      <td className="px-4">
                        <TemplateCheckStatusBadge checkStatus={tpl.check_status} />
                      </td>
                      <td className="px-4 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1">
                          <Button type="button" variant="ghost" size="sm" asChild>
                            <Link to={`/templates/${tpl.id}`}>
                              <ExternalLink className="size-3.5" aria-hidden="true" />
                              {t('templates.actions.open')}
                            </Link>
                          </Button>
                          <Button
                            type="button"
                            variant="ghost"
                            size="sm"
                            onClick={() => setDupTarget(tpl)}
                          >
                            <Copy className="size-3.5" aria-hidden="true" />
                            {t('templates.actions.duplicate')}
                          </Button>
                          {!isSystem ? (
                            <Button
                              type="button"
                              variant="ghost"
                              size="iconSm"
                              aria-label={t('common.delete')}
                              onClick={() => setDeleteTarget(tpl)}
                            >
                              <Trash2 className="size-3.5 text-status-error" aria-hidden="true" />
                            </Button>
                          ) : null}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {paginationBar}

      <TemplateCreateDialog open={createOpen} onOpenChange={setCreateOpen} />
      <TemplateDuplicateDialog
        open={Boolean(dupTarget)}
        onOpenChange={(open) => !open && setDupTarget(null)}
        sourceId={dupTarget?.id ?? null}
        sourceTitle={dupTarget?.title ?? ''}
      />
      <ConfirmDialog
        open={Boolean(deleteTarget)}
        onOpenChange={(open) => !open && setDeleteTarget(null)}
        title={t('templates.dialogs.deleteTitle', { title: deleteTarget?.title ?? '' })}
        description={t('templates.dialogs.deleteDescription')}
        isPending={deleteMutation.isPending}
        onConfirm={handleConfirmDelete}
      />
    </div>
  );
}
