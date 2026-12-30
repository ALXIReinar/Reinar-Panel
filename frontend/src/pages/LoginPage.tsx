import { useAdminProfile, useLogin } from '@/api/auth';
import { Button } from '@/components/ui/button';
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from '@/components/ui/card';
import { LoginForm, type LoginFormValues } from '@/features/auth/LoginForm';
import { useTheme } from '@/utils/theme';
import { Moon, Shield, Sun } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import { Navigate, useNavigate, useSearchParams } from 'react-router';
import { toast } from 'sonner';

function sanitizeNextPath(raw: string | null): string {
  if (
    !raw ||
    !raw.startsWith('/') ||
    raw.startsWith('//') ||
    raw.startsWith('/\\') ||
    raw.startsWith('/login')
  ) {
    return '/';
  }
  return raw;
}

export default function LoginPage() {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const { theme, toggleTheme } = useTheme();
  const loginMutation = useLogin();
  const profileQuery = useAdminProfile();
  const nextPath = sanitizeNextPath(searchParams.get('next'));

  // Если у администратора уже есть валидная сессия в cookie — сразу возвращаем в панель (H-01)
  if (profileQuery.isSuccess && profileQuery.data) {
    return <Navigate to={nextPath} replace />;
  }

  async function handleSubmit(values: LoginFormValues) {
    await loginMutation.mutateAsync(values);
    toast.success(t('auth.login.success', { login: values.login }), { duration: 3000 });
    navigate(nextPath, { replace: true });
  }

  return (
    <div className="relative flex min-h-full w-full flex-col items-center justify-center overflow-hidden bg-canvas px-4 py-10">
      {/* Деликатное брендовое свечение на фоне */}
      <div
        aria-hidden="true"
        className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_at_top,var(--brand-tint),transparent_60%)]"
      />

      <div className="absolute right-5 top-5 z-10">
        <Button
          type="button"
          variant="ghost"
          size="sm"
          onClick={toggleTheme}
          aria-label={theme === 'dark' ? t('theme.switchToLight') : t('theme.switchToDark')}
          className="gap-1.5 text-xs text-secondary hover:text-primary"
        >
          {theme === 'dark' ? (
            <>
              <Sun className="size-4" aria-hidden="true" />
              <span>{t('theme.light')}</span>
            </>
          ) : (
            <>
              <Moon className="size-4" aria-hidden="true" />
              <span>{t('theme.dark')}</span>
            </>
          )}
        </Button>
      </div>

      <div className="relative z-10 w-full max-w-md space-y-6">
        <div className="flex items-center justify-center gap-3">
          <div className="flex size-11 items-center justify-center rounded-xl bg-brand-primary text-brand-on-primary shadow-sm">
            <Shield className="size-6" aria-hidden="true" />
          </div>
          <div>
            <div className="text-xl font-semibold tracking-tight text-primary">{t('app.name')}</div>
            <div className="text-xs text-muted">{t('app.subtitle')}</div>
          </div>
        </div>

        <Card className="border-border-strong/70 shadow-lg">
          <CardHeader>
            <CardTitle className="text-lg">{t('auth.login.title')}</CardTitle>
            <CardDescription>{t('auth.login.description')}</CardDescription>
          </CardHeader>
          <CardContent>
            <LoginForm
              onSubmit={handleSubmit}
              isSubmitting={loginMutation.isPending}
              serverError={loginMutation.error}
            />
          </CardContent>
        </Card>

        <p className="text-center text-xs text-muted">
          {t('app.name')} · {t('app.subtitle')}
        </p>
      </div>
    </div>
  );
}
