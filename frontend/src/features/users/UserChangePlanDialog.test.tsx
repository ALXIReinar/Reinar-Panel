import type { UserSubscription } from '@/api/users';
import { UserChangePlanDialog } from '@/features/users/UserChangePlanDialog';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';

const sampleSub: UserSubscription = {
  user_sub_id: 10,
  order_id: null,
  b64_id: 'demo-sub-reinar-panel-0000000001',
  uuid: '00000000-0000-4000-8000-000000000101',
  traffic_used_day_mb: 0,
  traffic_limit_day: null,
  traffic_used_mb: 0,
  traffic_limit_mb: null,
  infinite_traffic: true,
  expire_date: null,
  infinite_expire: true,
  is_active: true,
  is_limited: false,
  sub_bought_at: '2026-12-15T12:00:00Z',
  sub_plan_id: 1,
  sub_plan_title: 'Plan A',
  sub_plan_active: true,
};

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

describe('UserChangePlanDialog (P0 #5)', () => {
  // Ловит возможность сменить план на другой уже имеющийся у пользователя план (удаление без вставки)
  it('disables submit and shows notice when user is already subscribed to all plans', () => {
    render(
      wrap(
        <UserChangePlanDialog
          open
          onOpenChange={vi.fn()}
          userId={1}
          subscription={sampleSub}
          existingPlanIds={[1, 2]}
          plans={[
            { id: 1, title: 'Plan A', is_active: true },
            { id: 2, title: 'Plan B', is_active: true },
          ]}
        />,
      ),
    );

    expect(screen.getByText('All plans are already assigned to this user.')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Change Plan' })).toBeDisabled();
  });

  // Ловит выбор неактивного плана раньше активного по умолчанию
  it('defaults to first active non-subscribed plan over hidden plans', () => {
    render(
      wrap(
        <UserChangePlanDialog
          open
          onOpenChange={vi.fn()}
          userId={1}
          subscription={sampleSub}
          existingPlanIds={[1, 2]}
          plans={[
            { id: 1, title: 'Plan A', is_active: true },
            { id: 2, title: 'Plan B', is_active: true },
            { id: 3, title: 'Hidden Plan', is_active: false },
            { id: 4, title: 'Active Plan C', is_active: true },
          ]}
        />,
      ),
    );

    expect(screen.getByRole('combobox')).toHaveTextContent('Active Plan C');
    expect(screen.getByRole('button', { name: 'Change Plan' })).not.toBeDisabled();
  });
});
