import { type CoreItem, useCoresList, useCreateCore } from '@/api/cores';
import { isApiError } from '@/api/errors';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/utils/cn';
import { Check, ChevronDown, Plus, Search, X } from 'lucide-react';
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import { toast } from 'sonner';

interface CoreComboboxProps {
  id?: string;
  value: number | null;
  onChange: (coreId: number) => void;
  disabled?: boolean;
  placeholder?: string;
}

function slugifyCore(title: string): string {
  return title
    .toLowerCase()
    .trim()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
    .slice(0, 32);
}

export function CoreCombobox({
  id,
  value,
  onChange,
  disabled = false,
  placeholder,
}: CoreComboboxProps) {
  const { t } = useTranslation();
  const coresQuery = useCoresList();
  const createCore = useCreateCore();
  const cores = coresQuery.data ?? [];

  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState('');
  const [creating, setCreating] = useState(false);
  const [newTitle, setNewTitle] = useState('');
  const [newSlug, setNewSlug] = useState('');
  const [slugTouched, setSlugTouched] = useState(false);
  const [createError, setCreateError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement | null>(null);

  const selected = useMemo(() => cores.find((c) => c.id === value) ?? null, [cores, value]);

  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    if (!q) return cores;
    return cores.filter(
      (c) => c.title.toLowerCase().includes(q) || c.slug.toLowerCase().includes(q),
    );
  }, [cores, filter]);

  useEffect(() => {
    if (!open) return;
    function handleOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
        setCreating(false);
      }
    }
    document.addEventListener('mousedown', handleOutside);
    return () => document.removeEventListener('mousedown', handleOutside);
  }, [open]);

  function handleSelect(core: CoreItem) {
    onChange(core.id);
    setOpen(false);
    setCreating(false);
    setFilter('');
  }

  async function handleCreateSubmit() {
    const title = newTitle.trim();
    const slug = (newSlug.trim() || slugifyCore(title)).toLowerCase();
    if (!title) {
      setCreateError(t('templates.core.titleRequired'));
      return;
    }
    if (!/^[a-z0-9][a-z0-9_-]{0,31}$/.test(slug)) {
      setCreateError(t('templates.core.slugInvalid'));
      return;
    }
    setCreateError(null);
    try {
      const created = await createCore.mutateAsync({ slug, title });
      toast.success(t('templates.core.addedToast', { title: created.title }));
      onChange(created.id);
      setNewTitle('');
      setNewSlug('');
      setSlugTouched(false);
      setCreating(false);
      setOpen(false);
    } catch (err) {
      if (isApiError(err) && err.status === 409) {
        setCreateError(t('templates.core.duplicateSlug', { slug }));
      } else {
        setCreateError(err instanceof Error ? err.message : t('templates.core.createFailed'));
      }
    }
  }

  // Major-11: перехватываем Enter в полях создания ядра, чтобы не сабмитить внешнюю <form>
  function handleCreateInputKeyDown(e: KeyboardEvent<HTMLInputElement>) {
    if (e.key === 'Enter') {
      e.preventDefault();
      e.stopPropagation();
      if (!createCore.isPending) {
        void handleCreateSubmit();
      }
    }
  }

  return (
    <div ref={containerRef} className="relative">
      <button
        id={id}
        type="button"
        disabled={disabled}
        aria-expanded={open}
        onClick={() => !disabled && setOpen((prev) => !prev)}
        className={cn(
          'flex h-9 w-full items-center justify-between rounded-md border border-border-subtle bg-elevated px-3 text-sm text-primary transition-colors',
          disabled
            ? 'cursor-not-allowed opacity-60'
            : 'cursor-pointer hover:border-border-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-primary',
        )}
      >
        <span className={cn('truncate', !selected && 'text-muted')}>
          {selected ? (
            <span className="inline-flex items-center gap-2">
              <span>{selected.title}</span>
              <span className="font-mono text-xs text-muted">{selected.slug}</span>
            </span>
          ) : coresQuery.isPending ? (
            t('templates.core.loading')
          ) : (
            (placeholder ?? t('templates.core.placeholder'))
          )}
        </span>
        <ChevronDown className="size-4 shrink-0 text-muted" aria-hidden="true" />
      </button>

      {open ? (
        <div className="absolute left-0 right-0 z-50 mt-1 rounded-md border border-border-strong bg-surface shadow-lg">
          {!creating ? (
            <>
              <div className="border-b border-border-subtle p-2">
                <div className="relative">
                  <Search
                    className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted"
                    aria-hidden="true"
                  />
                  <Input
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter') {
                        e.preventDefault();
                        e.stopPropagation();
                      }
                    }}
                    placeholder={t('templates.core.filterPlaceholder')}
                    className="h-8 pl-8 text-sm"
                    autoFocus
                  />
                </div>
              </div>

              <div className="max-h-52 overflow-y-auto p-1">
                {filtered.length === 0 ? (
                  <div className="px-3 py-2 text-sm text-muted">
                    {t('templates.core.noMatches')}
                  </div>
                ) : (
                  filtered.map((core) => {
                    const isSelected = core.id === value;
                    return (
                      <button
                        key={core.id}
                        type="button"
                        onClick={() => handleSelect(core)}
                        className={cn(
                          'flex w-full items-center justify-between rounded px-2.5 py-1.5 text-left text-sm transition-colors cursor-pointer',
                          isSelected
                            ? 'bg-brand-tint text-primary font-medium'
                            : 'text-primary hover:bg-hover',
                        )}
                      >
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="truncate">{core.title}</span>
                          <span className="font-mono text-xs text-muted">{core.slug}</span>
                        </div>
                        {isSelected ? (
                          <Check className="size-3.5 shrink-0 text-brand-primary" />
                        ) : null}
                      </button>
                    );
                  })
                )}
              </div>

              <div className="border-t border-border-subtle p-1">
                <button
                  type="button"
                  onClick={() => {
                    setCreating(true);
                    setNewTitle(filter.trim());
                    setNewSlug(slugifyCore(filter.trim()));
                    setSlugTouched(false);
                    setCreateError(null);
                  }}
                  className="flex w-full items-center gap-1.5 rounded px-2.5 py-1.5 text-sm font-medium text-brand-primary hover:bg-brand-tint/60 cursor-pointer"
                >
                  <Plus className="size-3.5" aria-hidden="true" />
                  {t('templates.core.addNew')}
                </button>
              </div>
            </>
          ) : (
            <div className="space-y-2.5 p-3">
              <div className="flex items-center justify-between">
                <span className="text-sm font-semibold text-primary">
                  {t('templates.core.addNewTitle')}
                </span>
                <button
                  type="button"
                  onClick={() => {
                    setCreating(false);
                    setCreateError(null);
                  }}
                  className="rounded p-0.5 text-muted hover:text-primary cursor-pointer"
                  aria-label={t('common.cancel')}
                >
                  <X className="size-3.5" />
                </button>
              </div>
              <div className="space-y-1">
                <label htmlFor="new-core-title" className="text-xs text-secondary">
                  {t('templates.core.titleLabel')}
                </label>
                <Input
                  id="new-core-title"
                  value={newTitle}
                  onChange={(e) => {
                    setNewTitle(e.target.value);
                    if (!slugTouched) setNewSlug(slugifyCore(e.target.value));
                  }}
                  onKeyDown={handleCreateInputKeyDown}
                  placeholder={t('templates.core.titlePlaceholder')}
                  className="h-8 text-sm"
                  autoFocus
                />
              </div>
              <div className="space-y-1">
                <label htmlFor="new-core-slug" className="text-xs text-secondary">
                  {t('templates.core.slugLabel')}
                </label>
                <Input
                  id="new-core-slug"
                  value={newSlug}
                  onChange={(e) => {
                    setSlugTouched(true);
                    setNewSlug(e.target.value.toLowerCase());
                  }}
                  onKeyDown={handleCreateInputKeyDown}
                  placeholder={t('templates.core.slugPlaceholder')}
                  className="h-8 font-mono text-sm"
                />
              </div>
              {createError ? <p className="text-xs text-status-error">{createError}</p> : null}
              <div className="flex justify-end gap-1.5 pt-1">
                <Button
                  type="button"
                  size="sm"
                  variant="ghost"
                  disabled={createCore.isPending}
                  onClick={() => setCreating(false)}
                >
                  {t('common.cancel')}
                </Button>
                <Button
                  type="button"
                  size="sm"
                  disabled={createCore.isPending || !newTitle.trim()}
                  onClick={() => void handleCreateSubmit()}
                >
                  {createCore.isPending
                    ? t('templates.core.adding')
                    : t('templates.core.createButton')}
                </Button>
              </div>
            </div>
          )}
        </div>
      ) : null}
    </div>
  );
}
