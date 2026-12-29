import { apiClient } from '@/api/client';
import { CoreCombobox } from '@/features/templates/CoreCombobox';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, it, vi } from 'vitest';

function wrap(ui: React.ReactNode) {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return <QueryClientProvider client={qc}>{ui}</QueryClientProvider>;
}

describe('CoreCombobox (Major-11)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // Ловит сабмит родительской формы TemplateCreateDialog по Enter в полях "+ Add new core"
  it('creates new core on Enter without submitting parent form and auto-selects it', async () => {
    const user = userEvent.setup();
    const onParentSubmit = vi.fn((e: React.FormEvent) => e.preventDefault());
    const onChange = vi.fn();

    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: { cores: [{ id: 1, slug: 'xray', title: 'Xray' }] },
      response: new Response(null, { status: 200 }),
    } as never);
    vi.spyOn(apiClient, 'POST').mockResolvedValue({
      data: { success: true, core: { id: 2, slug: 'tuic', title: 'Tuic' } },
      response: new Response(null, { status: 201 }),
    } as never);

    render(
      wrap(
        <form onSubmit={onParentSubmit}>
          <CoreCombobox value={1} onChange={onChange} />
        </form>,
      ),
    );

    const trigger = await screen.findByRole('button', { name: /Xray/i });
    await user.click(trigger);
    await user.click(screen.getByRole('button', { name: /Add new core/i }));

    const titleInput = screen.getByLabelText('Title');
    await user.type(titleInput, 'Tuic{Enter}');

    await waitFor(() => expect(onChange).toHaveBeenCalledWith(2));
    expect(onParentSubmit).not.toHaveBeenCalled();
  });

  // Ловит потерю inline-ошибки 409 при дубликате slug
  it('shows inline 409 duplicate slug error', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'GET').mockResolvedValue({
      data: { cores: [{ id: 1, slug: 'xray', title: 'Xray' }] },
      response: new Response(null, { status: 200 }),
    } as never);
    vi.spyOn(apiClient, 'POST').mockResolvedValue({
      error: { detail: 'Already exists' },
      response: new Response(null, { status: 409 }),
    } as never);

    render(wrap(<CoreCombobox value={1} onChange={vi.fn()} />));

    await user.click(await screen.findByRole('button', { name: /Xray/i }));
    await user.click(screen.getByRole('button', { name: /Add new core/i }));
    await user.type(screen.getByLabelText('Title'), 'Xray');
    await user.click(screen.getByRole('button', { name: 'Create core' }));

    expect(await screen.findByText('Core with slug "xray" already exists.')).toBeInTheDocument();
  });
});
