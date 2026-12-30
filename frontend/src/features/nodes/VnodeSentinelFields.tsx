import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { RotateCcw, Trash2 } from 'lucide-react';
import { useTranslation } from 'react-i18next';

interface VnodeSentinelFieldsProps {
  nodeIp: string;
  subNodeAddress: string;
  clearSubNodeAddress: boolean;
  onSubNodeAddressChange: (value: string) => void;
  onToggleClearSubNodeAddress: () => void;
  reloadCoreCommand: string;
  clearReloadCoreCommand: boolean;
  onReloadCoreCommandChange: (value: string) => void;
  onToggleClearReloadCoreCommand: () => void;
  metricsCommand: string;
  clearMetricsCommand: boolean;
  onMetricsCommandChange: (value: string) => void;
  onToggleClearMetricsCommand: () => void;
  subError?: string | null;
  disabled: boolean;
}

export function VnodeSentinelFields({
  nodeIp,
  subNodeAddress,
  clearSubNodeAddress,
  onSubNodeAddressChange,
  onToggleClearSubNodeAddress,
  reloadCoreCommand,
  clearReloadCoreCommand,
  onReloadCoreCommandChange,
  onToggleClearReloadCoreCommand,
  metricsCommand,
  clearMetricsCommand,
  onMetricsCommandChange,
  onToggleClearMetricsCommand,
  subError,
  disabled,
}: VnodeSentinelFieldsProps) {
  const { t } = useTranslation();

  return (
    <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
      {/* sub_node_address: 0 = не менять, null = очистить (использовать IP ноды) */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="vnode-sub-address">{t('vnodes.form.subAddressLabel')}</Label>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={disabled}
            onClick={onToggleClearSubNodeAddress}
            className="h-7 px-2 text-xs"
          >
            {clearSubNodeAddress ? (
              <>
                <RotateCcw className="size-3" aria-hidden="true" />
                {t('vnodes.form.undoClear')}
              </>
            ) : (
              <>
                <Trash2 className="size-3" aria-hidden="true" />
                {t('vnodes.form.clearUseNodeIp')}
              </>
            )}
          </Button>
        </div>
        <Input
          id="vnode-sub-address"
          className="font-mono"
          disabled={disabled || clearSubNodeAddress}
          value={clearSubNodeAddress ? '' : subNodeAddress}
          placeholder={t('vnodes.form.subAddressPlaceholder')}
          invalid={Boolean(subError)}
          onChange={(e) => onSubNodeAddressChange(e.target.value)}
        />
        {clearSubNodeAddress ? (
          <p className="text-xs text-status-warn">
            {t('vnodes.form.subAddressCleared', { ip: nodeIp })}
          </p>
        ) : subError ? (
          <p className="text-xs text-status-error">{subError}</p>
        ) : null}
      </div>

      {/* reload_core_command: 0 = не менять, null = функциональный NULL на нод-клиенте */}
      <div className="space-y-1.5">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="vnode-reload-cmd">{t('vnodes.form.reloadCmdLabel')}</Label>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={disabled}
            onClick={onToggleClearReloadCoreCommand}
            className="h-7 px-2 text-xs"
          >
            {clearReloadCoreCommand ? (
              <>
                <RotateCcw className="size-3" aria-hidden="true" />
                {t('vnodes.form.undoClear')}
              </>
            ) : (
              <>
                <Trash2 className="size-3" aria-hidden="true" />
                {t('vnodes.form.clearSetNull')}
              </>
            )}
          </Button>
        </div>
        <Input
          id="vnode-reload-cmd"
          className="font-mono"
          disabled={disabled || clearReloadCoreCommand}
          value={clearReloadCoreCommand ? '' : reloadCoreCommand}
          placeholder={t('vnodes.form.reloadCmdPlaceholder')}
          onChange={(e) => onReloadCoreCommandChange(e.target.value)}
        />
        {clearReloadCoreCommand ? (
          <p className="text-xs text-status-warn">{t('vnodes.form.reloadCmdCleared')}</p>
        ) : null}
      </div>

      {/* metrics_command: опускается при сохранении (default 0), null = очистить (B-12) */}
      <div className="space-y-1.5 md:col-span-2">
        <div className="flex items-center justify-between gap-2">
          <Label htmlFor="vnode-metrics-cmd">{t('vnodes.form.metricsCmdLabel')}</Label>
          <Button
            type="button"
            variant="ghost"
            size="sm"
            disabled={disabled}
            onClick={onToggleClearMetricsCommand}
            className="h-7 px-2 text-xs"
          >
            {clearMetricsCommand ? (
              <>
                <RotateCcw className="size-3" aria-hidden="true" />
                {t('vnodes.form.undoClear')}
              </>
            ) : (
              <>
                <Trash2 className="size-3" aria-hidden="true" />
                {t('vnodes.form.clearSetNull')}
              </>
            )}
          </Button>
        </div>
        <Input
          id="vnode-metrics-cmd"
          className="font-mono"
          disabled={disabled || clearMetricsCommand}
          value={clearMetricsCommand ? '' : metricsCommand}
          placeholder={t('vnodes.form.metricsCmdPlaceholder')}
          onChange={(e) => onMetricsCommandChange(e.target.value)}
        />
        {clearMetricsCommand ? (
          <p className="text-xs text-status-warn">{t('vnodes.form.metricsCmdCleared')}</p>
        ) : null}
      </div>
    </div>
  );
}
