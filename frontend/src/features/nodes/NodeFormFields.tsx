import { CountryFlag } from '@/components/common/CountryFlag';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select';
import { Switch } from '@/components/ui/switch';
import type { NodeFormValues } from '@/features/nodes/vnodePayload';
import { COUNTRIES, getCountryName } from '@/utils/countries';
import { type Control, Controller, type FieldErrors, type UseFormRegister } from 'react-hook-form';
import { useTranslation } from 'react-i18next';

interface NodeFormFieldsProps {
  register: UseFormRegister<NodeFormValues>;
  control: Control<NodeFormValues>;
  errors: FieldErrors<NodeFormValues>;
  disabled: boolean;
}

export function NodeFormFields({ register, control, errors, disabled }: NodeFormFieldsProps) {
  const { t } = useTranslation();

  return (
    <>
      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="node-title">{t('nodes.form.titleLabel')}</Label>
          <Input
            id="node-title"
            placeholder={t('nodes.form.titlePlaceholder')}
            invalid={Boolean(errors.title)}
            disabled={disabled}
            {...register('title')}
          />
          <p className="text-xs text-muted">{t('nodes.form.titleHint')}</p>
          {errors.title ? (
            <p className="text-xs text-status-error">{errors.title.message}</p>
          ) : null}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="node-country">{t('nodes.form.countryLabel')}</Label>
          <Controller
            control={control}
            name="country_code"
            render={({ field }) => {
              const normalized = field.value?.trim().toUpperCase() ?? '';
              const hasCustomCountry =
                Boolean(normalized) && !COUNTRIES.some((c) => c.code === normalized);
              return (
                <Select
                  value={normalized || '__none__'}
                  onValueChange={(val) => field.onChange(val === '__none__' ? '' : val)}
                  disabled={disabled}
                >
                  <SelectTrigger id="node-country">
                    <SelectValue placeholder={t('nodes.form.countryUnspecified')} />
                  </SelectTrigger>
                  <SelectContent>
                    <SelectItem value="__none__">
                      <span className="inline-flex items-center gap-2">
                        <CountryFlag code={null} />
                        <span>{t('nodes.form.countryUnspecified')}</span>
                      </span>
                    </SelectItem>
                    {hasCustomCountry ? (
                      <SelectItem value={normalized}>
                        <span className="inline-flex items-center gap-2">
                          <CountryFlag code={normalized} />
                          <span>
                            {getCountryName(normalized) ?? normalized} ({normalized})
                          </span>
                        </span>
                      </SelectItem>
                    ) : null}
                    {COUNTRIES.map((c) => (
                      <SelectItem key={c.code} value={c.code}>
                        <span className="inline-flex items-center gap-2">
                          <CountryFlag code={c.code} />
                          <span>
                            {c.name} ({c.code})
                          </span>
                        </span>
                      </SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              );
            }}
          />
          {errors.country_code ? (
            <p className="text-xs text-status-error">{errors.country_code.message}</p>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
        <div className="space-y-1.5">
          <Label htmlFor="node-ip">{t('nodes.form.ipLabel')}</Label>
          <Input
            id="node-ip"
            className="font-mono tabular-nums"
            placeholder={t('nodes.form.ipPlaceholder')}
            invalid={Boolean(errors.ip)}
            disabled={disabled}
            {...register('ip')}
          />
          {errors.ip ? <p className="text-xs text-status-error">{errors.ip.message}</p> : null}
        </div>

        <div className="space-y-1.5">
          <Label htmlFor="node-private-ip">{t('nodes.form.privateIpLabel')}</Label>
          <Input
            id="node-private-ip"
            className="font-mono tabular-nums"
            placeholder={t('nodes.form.privateIpPlaceholder')}
            invalid={Boolean(errors.private_ip)}
            disabled={disabled}
            {...register('private_ip')}
          />
          {errors.private_ip ? (
            <p className="text-xs text-status-error">{errors.private_ip.message}</p>
          ) : null}
        </div>
      </div>

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 items-center">
        <div className="space-y-1.5">
          <Label htmlFor="node-api-port">{t('nodes.form.apiPortLabel')}</Label>
          <Input
            id="node-api-port"
            type="number"
            className="font-mono tabular-nums"
            invalid={Boolean(errors.api_port)}
            disabled={disabled}
            {...register('api_port', { valueAsNumber: true })}
          />
          {errors.api_port ? (
            <p className="text-xs text-status-error">{errors.api_port.message}</p>
          ) : null}
        </div>

        <div className="flex items-center justify-between rounded-md border border-border-subtle bg-elevated/50 px-3 py-2.5 mt-4 sm:mt-5">
          <div>
            <Label htmlFor="node-active">{t('nodes.form.activeLabel')}</Label>
            <p className="text-xs text-muted">{t('nodes.form.activeHint')}</p>
          </div>
          <Controller
            control={control}
            name="is_active"
            render={({ field }) => (
              <Switch
                id="node-active"
                checked={field.value}
                onCheckedChange={field.onChange}
                disabled={disabled}
              />
            )}
          />
        </div>
      </div>
    </>
  );
}
