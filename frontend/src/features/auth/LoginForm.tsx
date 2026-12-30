import { type ApiError, isApiError } from '@/api/errors';
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { zodResolver } from '@hookform/resolvers/zod';
import { AlertCircle, Clock, LogIn } from 'lucide-react';
import { useMemo } from 'react';
import { useForm } from 'react-hook-form';
import { useTranslation } from 'react-i18next';
import { z } from 'zod';

export interface LoginFormValues {
  login: string;
  passw: string;
}

interface LoginFormProps {
  onSubmit: (values: LoginFormValues) => Promise<void>;
  isSubmitting: boolean;
  serverError: Error | null;
}

export function LoginForm({ onSubmit, isSubmitting, serverError }: LoginFormProps) {
  const { t } = useTranslation();

  const schema = useMemo(
    () =>
      z.object({
        login: z
          .string()
          .trim()
          .min(3, t('auth.login.validation.loginMin'))
          .max(128, t('auth.login.validation.loginMax')),
        passw: z.string().min(1, t('auth.login.validation.passwordRequired')),
      }),
    [t],
  );

  const {
    register,
    handleSubmit,
    setError,
    formState: { errors },
  } = useForm<LoginFormValues>({
    resolver: zodResolver(schema),
    defaultValues: {
      login: '',
      passw: '',
    },
  });

  async function handleFormSubmit(values: LoginFormValues) {
    try {
      await onSubmit(values);
    } catch (err) {
      if (isApiError(err) && err.fieldErrors) {
        if (err.fieldErrors.login) {
          setError('login', { message: err.fieldErrors.login });
        }
        if (err.fieldErrors.passw) {
          setError('passw', { message: err.fieldErrors.passw });
        }
      }
    }
  }

  const apiErr: ApiError | null = isApiError(serverError) ? serverError : null;
  const isRateLimited = apiErr?.status === 429;
  const isInvalidCreds = apiErr?.status === 401;

  return (
    <form onSubmit={handleSubmit(handleFormSubmit)} className="space-y-4" noValidate>
      {serverError ? (
        <Alert variant={isRateLimited ? 'warn' : 'error'}>
          {isRateLimited ? (
            <Clock className="size-4" aria-hidden="true" />
          ) : (
            <AlertCircle className="size-4" aria-hidden="true" />
          )}
          <div>
            <AlertTitle>
              {isRateLimited
                ? t('errors.rateLimited')
                : isInvalidCreds
                  ? t('auth.login.invalidCredentials')
                  : t('errors.generic')}
            </AlertTitle>
            <AlertDescription>
              {isRateLimited ? t('auth.login.rateLimited') : serverError.message}
            </AlertDescription>
          </div>
        </Alert>
      ) : null}

      <div className="space-y-1.5">
        <Label htmlFor="login">{t('auth.login.loginLabel')}</Label>
        <Input
          id="login"
          autoComplete="username"
          placeholder={t('auth.login.loginPlaceholder')}
          invalid={Boolean(errors.login)}
          disabled={isSubmitting}
          {...register('login')}
        />
        {errors.login ? (
          <p className="text-xs font-medium text-status-error">{errors.login.message}</p>
        ) : null}
      </div>

      <div className="space-y-1.5">
        <Label htmlFor="passw">{t('auth.login.passwordLabel')}</Label>
        <Input
          id="passw"
          type="password"
          autoComplete="current-password"
          placeholder={t('auth.login.passwordPlaceholder')}
          invalid={Boolean(errors.passw)}
          disabled={isSubmitting}
          {...register('passw')}
        />
        {errors.passw ? (
          <p className="text-xs font-medium text-status-error">{errors.passw.message}</p>
        ) : null}
      </div>

      <Button type="submit" className="w-full" disabled={isSubmitting}>
        <LogIn className="size-4" aria-hidden="true" />
        {isSubmitting ? t('auth.login.submitting') : t('auth.login.submit')}
      </Button>
    </form>
  );
}
