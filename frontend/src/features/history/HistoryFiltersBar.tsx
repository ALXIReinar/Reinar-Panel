import type { GlobalVNodeItem } from '@/api/nodes';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import type { FormEvent } from 'react';
import { useTranslation } from 'react-i18next';

interface HistoryFiltersBarProps {
  draftCmd: string;
  onDraftCmdChange: (value: string) => void;
  appliedCmd: string;
  statusFilter: string;
  onStatusFilterChange: (value: string) => void;
  vnodeFilter: string;
  onVnodeFilterChange: (value: string) => void;
  vnodes: GlobalVNodeItem[];
  sortBy: 'asc' | 'desc';
  onSortByChange: (value: 'asc' | 'desc') => void;
  canPrev: boolean;
  canNext: boolean;
  onPrev: () => void;
  onNext: () => void;
  onApply: (event: FormEvent) => void;
  onReset: () => void;
}

export function HistoryFiltersBar({
  draftCmd,
  onDraftCmdChange,
  appliedCmd,
  statusFilter,
  onStatusFilterChange,
  vnodeFilter,
  onVnodeFilterChange,
  vnodes,
  sortBy,
  onSortByChange,
  canPrev,
  canNext,
  onPrev,
  onNext,
  onApply,
  onReset,
}: HistoryFiltersBarProps) {
  const { t } = useTranslation();
  const hasFilters = Boolean(appliedCmd) || statusFilter !== 'all' || vnodeFilter !== 'all';

  return (
    <form onSubmit={onApply} className="flex flex-wrap items-center justify-between gap-2.5">
      <div className="flex flex-wrap items-center gap-2">
        <Input
          className="w-56 font-mono text-xs"
          placeholder={t('history.filterCommandPlaceholder')}
          value={draftCmd}
          onChange={(e) => onDraftCmdChange(e.target.value)}
        />
        <div className="w-40">
          <Select value={statusFilter} onValueChange={onStatusFilterChange}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('history.filterStatusAll')}</SelectItem>
              <SelectItem value="1">{t('history.statuses.pending')}</SelectItem>
              <SelectItem value="2">{t('history.statuses.success')}</SelectItem>
              <SelectItem value="3">{t('history.statuses.nodeError')}</SelectItem>
              <SelectItem value="4">{t('history.statuses.panelError')}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="w-48">
          <Select value={vnodeFilter} onValueChange={onVnodeFilterChange}>
            <SelectTrigger>
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">{t('history.filterVnodeAll')}</SelectItem>
              {vnodes.map((v) => (
                <SelectItem key={v.node_proto_id} value={String(v.node_proto_id)}>
                  #{v.node_proto_id} {v.title}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <Button type="submit" variant="secondary" size="sm">
          {t('history.filterApply')}
        </Button>
        {hasFilters ? (
          <Button type="button" variant="ghost" size="sm" onClick={onReset}>
            {t('history.filterReset')}
          </Button>
        ) : null}
      </div>

      <div className="flex items-center gap-2">
        <div className="w-52">
          <Select
            value={sortBy}
            onValueChange={(val) => onSortByChange(val === 'asc' ? 'asc' : 'desc')}
          >
            <SelectTrigger aria-label={t('history.sortLabel')} className="whitespace-nowrap">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="desc">{t('history.sortDesc')}</SelectItem>
              <SelectItem value="asc">{t('history.sortAsc')}</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <Button type="button" variant="secondary" size="sm" disabled={!canPrev} onClick={onPrev}>
          {t('history.previousPage')}
        </Button>
        <Button type="button" variant="secondary" size="sm" disabled={!canNext} onClick={onNext}>
          {t('history.nextPage')}
        </Button>
      </div>
    </form>
  );
}
