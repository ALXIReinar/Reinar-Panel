import { apiClient } from '@/api/client';
import { NodeVitalsCard } from '@/features/nodes/NodeVitalsCard';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

describe('NodeVitalsCard (Major-12)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // Ловит отсутствие кнопки Retry при 502 от недоступной ноды
  it('shows unavailable card with working Retry button on 502 error', async () => {
    const user = userEvent.setup();
    const getSpy = vi
      .spyOn(apiClient, 'GET')
      .mockResolvedValueOnce({
        error: { detail: 'Node client timeout' },
        response: new Response(null, { status: 502 }),
      } as never)
      .mockResolvedValueOnce({
        data: {
          cpu_pct: 12.5,
          ram_pct: 40.0,
          ram_used_mb: 1024,
          ram_total_mb: 2560,
          uptime_sec: 7200,
          load_avg: [0.1, 0.2, 0.3],
          online_peers: 5,
          vnodes_count: 2,
        },
        response: new Response(null, { status: 200 }),
      } as never);

    render(wrap(<NodeVitalsCard nodeId={1} enabled />));

    expect(await screen.findByText(/Live vitals unavailable/i)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));

    expect(await screen.findByText('Live Server Vitals')).toBeInTheDocument();
    expect(getSpy).toHaveBeenCalledTimes(2);
  });
});
