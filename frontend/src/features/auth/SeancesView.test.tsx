import { TooltipProvider } from '@/components/ui/tooltip';
import { SeancesView } from '@/features/auth/SeancesView';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { describe, expect, it, vi } from 'vitest';

describe('SeancesView', () => {
  // Ловит пропажу отображения текущего и чужого сеансов, а также кнопки отзыва чужой сессии (B-10)
  it('renders sessions with revoke action only for non-current sessions', async () => {
    const user = userEvent.setup();
    const onRevoke = vi.fn().mockResolvedValue(undefined);

    render(
      <TooltipProvider>
        <SeancesView
          seances={[
            {
              session_id: 's-current',
              ip: '127.0.0.1',
              user_agent: 'Mozilla/5.0 Chromium',
              iat: '2026-12-15T10:00:00Z',
              exp: '2027-01-14T10:00:00Z',
              is_current: true,
            },
            {
              session_id: 's-other',
              ip: '198.51.100.20',
              user_agent: 'Firefox/135',
              iat: '2026-12-14T08:00:00Z',
              exp: '2027-01-13T08:00:00Z',
              is_current: false,
            },
          ]}
          isLoading={false}
          isFetching={false}
          isRevoking={false}
          error={null}
          onRetry={vi.fn()}
          onRevoke={onRevoke}
        />
      </TooltipProvider>,
    );

    expect(screen.getByText('127.0.0.1')).toBeInTheDocument();
    expect(screen.getByText('Current')).toBeInTheDocument();
    expect(screen.getByText('198.51.100.20')).toBeInTheDocument();
    const revokeButtons = screen.getAllByRole('button', { name: 'Revoke' });
    expect(revokeButtons).toHaveLength(1);

    await user.click(revokeButtons[0] as HTMLElement);
    await user.click(screen.getByRole('button', { name: 'Revoke session' }));
    expect(onRevoke).toHaveBeenCalledWith('s-other');
  });

  // Ловит отсутствие пустого состояния при пустом массиве сеансов
  it('renders empty state when backend returns no sessions', () => {
    render(
      <SeancesView
        seances={[]}
        isLoading={false}
        isFetching={false}
        isRevoking={false}
        error={null}
        onRetry={vi.fn()}
        onRevoke={vi.fn()}
      />,
    );

    expect(screen.getByText('No active sessions returned')).toBeInTheDocument();
  });

  // Ловит поломку error-состояния и кнопки Retry
  it('renders error alert and calls onRetry when Retry clicked', async () => {
    const user = userEvent.setup();
    const onRetry = vi.fn();

    render(
      <SeancesView
        seances={[]}
        isLoading={false}
        isFetching={false}
        isRevoking={false}
        error={new Error('Backend unavailable')}
        onRetry={onRetry}
        onRevoke={vi.fn()}
      />,
    );

    expect(screen.getByText('Failed to load sessions')).toBeInTheDocument();
    expect(screen.getByText('Backend unavailable')).toBeInTheDocument();

    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(onRetry).toHaveBeenCalledTimes(1);
  });
});
