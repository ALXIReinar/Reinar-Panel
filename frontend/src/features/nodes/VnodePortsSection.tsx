import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import type { OccupiedPortEntry } from '@/features/nodes/vnodePayload';
import { useTranslation } from 'react-i18next';

interface VnodePortsSectionProps {
  nodeTitle: string;
  protoPort: number;
  metricsPort: number | null;
  portsInvalid: boolean;
  occupiedPorts: OccupiedPortEntry[];
  disabled: boolean;
  onProtoPortChange: (port: number) => void;
  onMetricsPortChange: (port: number | null) => void;
}

export function VnodePortsSection({
  nodeTitle,
  protoPort,
  metricsPort,
  portsInvalid,
  occupiedPorts,
  disabled,
  onProtoPortChange,
  onMetricsPortChange,
}: VnodePortsSectionProps) {
  const { t } = useTranslation();

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-3">
      <div className="space-y-1.5">
        <Label htmlFor="vnode-proto-port">{t('vnodes.form.protoPortLabel')}</Label>
        <Input
          id="vnode-proto-port"
          type="number"
          className="font-mono tabular-nums"
          invalid={portsInvalid}
          disabled={disabled}
          value={Number.isNaN(protoPort) ? '' : protoPort}
          onChange={(e) => {
            const raw = e.target.value.trim();
            onProtoPortChange(raw === '' ? Number.NaN : Number(raw));
          }}
        />
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="vnode-metrics-port">{t('vnodes.form.metricsPortLabel')}</Label>
        <Input
          id="vnode-metrics-port"
          type="number"
          className="font-mono tabular-nums"
          invalid={portsInvalid}
          disabled={disabled}
          value={metricsPort === null || Number.isNaN(metricsPort) ? '' : metricsPort}
          onChange={(e) => {
            const raw = e.target.value.trim();
            onMetricsPortChange(raw === '' ? null : Number(raw));
          }}
        />
      </div>

      <div className="rounded-md border border-border-subtle bg-elevated/50 p-3 text-xs">
        <div className="font-medium text-secondary">
          {t('vnodes.form.occupiedPortsLabel', { nodeTitle })}
        </div>
        {occupiedPorts.length === 0 ? (
          <p className="mt-1 text-muted">{t('vnodes.form.noOccupiedPorts')}</p>
        ) : (
          <ul className="mt-1.5 space-y-1 font-mono tabular-nums">
            {occupiedPorts.map((entry) => (
              <li
                key={`${entry.vnodeId}-${entry.kind}`}
                className="flex items-center justify-between gap-2 text-primary"
              >
                <span>{entry.port}</span>
                <span className="truncate text-muted">
                  {entry.kind === 'proto'
                    ? t('vnodes.form.portKindProto')
                    : t('vnodes.form.portKindMetrics')}{' '}
                  · {entry.vnodeTitle}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
    </div>
  );
}
