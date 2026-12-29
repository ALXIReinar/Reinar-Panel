import { apiClient } from '@/api/client';
import { CommandPalette } from '@/components/common/CommandPalette';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { MemoryRouter } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return (
    <MemoryRouter>
      <QueryClientProvider client={qc}>{ui}</QueryClientProvider>
    </MemoryRouter>
  );
}

describe('CommandPalette (P1 #9 & Major-5)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // Ловит отказ Ctrl+K в русской раскладке (e.key === 'л', но e.code === 'KeyK')
  it('toggles via Ctrl+K physical KeyK code regardless of keyboard layout', () => {
    const onOpenChange = vi.fn();
    render(wrap(<CommandPalette open={false} onOpenChange={onOpenChange} />));

    fireEvent.keyDown(window, { ctrlKey: true, key: 'л', code: 'KeyK' });
    expect(onOpenChange).toHaveBeenCalledWith(true);
  });

  // Ловит молчаливое скрытие 500-ошибки /search под видом "No matching results"
  it('renders error banner with Retry button when global search fails', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      error: { detail: 'Search backend unavailable' },
      response: new Response(null, { status: 500 }),
    } as never);

    render(wrap(<CommandPalette open onOpenChange={vi.fn()} />));

    const input = screen.getByPlaceholderText(/Jump to instance/i);
    await user.type(input, 'zz_nonexistent_query');

    expect(await screen.findByText(/Search failed/i)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument();
    expect(screen.queryByText('No matching results')).not.toBeInTheDocument();
  });
});
