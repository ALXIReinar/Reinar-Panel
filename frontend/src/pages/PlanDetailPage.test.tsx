import { apiClient } from '@/api/client';
import PlanDetailPage from '@/pages/PlanDetailPage';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { RouterProvider, createMemoryRouter } from 'react-router';
import { afterEach, describe, expect, it, vi } from 'vitest';

const samplePlan = {
  sub_plan_id: 5,
  title: 'Pro EU',
  description: 'Fast servers',
  is_active: true,
  hide_config_settings: false,
  position: 1,
  offers: [],
  vnodes: [{ node_proto_id: 1, title: 'DE VLESS' }],
};

const sampleVnodes = {
  protocols: [
    {
      node_proto_id: 1,
      node_id: 1,
      tmp_id: 1,
      title: 'DE VLESS',
      node_title: 'eu-de-1',
      node_ip: '198.51.100.10',
      node_private_ip: '10.0.0.2',
      api_port: 8443,
      proto_port: 443,
      metrics_port: 10085,
      user_visible: true,
      is_active: true,
      is_verified: true,
      reg_status: 2,
      has_config_link: true,
      country_code: 'DE',
      core_title: 'Xray',
      template_title: 'xray-vless',
    },
    {
      node_proto_id: 2,
      node_id: 1,
      tmp_id: 2,
      title: 'NL VLESS',
      node_title: 'eu-de-1',
      node_ip: '198.51.100.10',
      node_private_ip: '10.0.0.2',
      api_port: 8443,
      proto_port: 8443,
      metrics_port: 10086,
      user_visible: true,
      is_active: true,
      is_verified: true,
      reg_status: 2,
      has_config_link: true,
      country_code: 'NL',
      core_title: 'Xray',
      template_title: 'xray-vless',
    },
  ],
  total: 2,
  summary: { total: 2, healthy: 2, failed: 0, pending: 0, hidden: 0 },
};

function renderPlanDetail() {
  const qc = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const router = createMemoryRouter(
    [
      { path: '/plans/:planId', element: <PlanDetailPage /> },
      { path: '/plans', element: <div>Plans List Screen</div> },
    ],
    { initialEntries: ['/plans/5'] },
  );
  return render(
    <QueryClientProvider client={qc}>
      <RouterProvider router={router} />
    </QueryClientProvider>,
  );
}

describe('PlanDetailPage (Blocker-1 & Major-10)', () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  // Ловит проглатывание ошибки и сброс selectedLocs при успехе PUT /plans/{id} и сбое PUT /plans/{id}/locations
  it('shows partial save error and preserves dirty location selection when locations update fails', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'GET').mockImplementation((path: string) => {
      if (path === '/api/v1/private/subscriptions/plans/{plan_id}') {
        return Promise.resolve({
          data: { plan: samplePlan },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      return Promise.resolve({
        data: sampleVnodes,
        response: new Response(null, { status: 200 }),
      }) as never;
    });

    vi.spyOn(apiClient, 'PUT').mockImplementation((path: string) => {
      if (path === '/api/v1/private/subscriptions/plans/{plan_id}') {
        return Promise.resolve({
          data: { success: true, message: 'ok' },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      return Promise.resolve({
        error: { detail: 'Location attach conflict' },
        response: new Response(null, { status: 409 }),
      }) as never;
    });

    renderPlanDetail();

    const titleInput = await screen.findByLabelText('Plan title');
    await user.clear(titleInput);
    await user.type(titleInput, 'Pro EU Updated');

    const nlCheckbox = await screen.findByRole('checkbox', { name: /#2 NL VLESS/i });
    await user.click(nlCheckbox);
    expect(nlCheckbox).toBeChecked();

    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(
      await screen.findByText(/Plan settings were saved, but updating locations failed/i),
    ).toBeInTheDocument();
    // Локация #2 остаётся выбранной (dirty) для повторной попытки
    expect(screen.getByRole('checkbox', { name: /#2 NL VLESS/i })).toBeChecked();
  });

  // Ловит исчезновение баннера attach_job_id/detach_job_id после сохранения локаций
  it('keeps location sync job IDs banner visible after successful save', async () => {
    const user = userEvent.setup();
    vi.spyOn(apiClient, 'GET').mockImplementation((path: string) => {
      if (path === '/api/v1/private/subscriptions/plans/{plan_id}') {
        return Promise.resolve({
          data: { plan: samplePlan },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      return Promise.resolve({
        data: sampleVnodes,
        response: new Response(null, { status: 200 }),
      }) as never;
    });

    vi.spyOn(apiClient, 'PUT').mockResolvedValue({
      data: { success: true, attach_job_id: 'job-attach-123', detach_job_id: null },
      response: new Response(null, { status: 200 }),
    } as never);

    renderPlanDetail();

    const nlCheckbox = await screen.findByRole('checkbox', { name: /#2 NL VLESS/i });
    await user.click(nlCheckbox);
    await user.click(screen.getByRole('button', { name: 'Save changes' }));

    expect(await screen.findByText(/job-attach-123/)).toBeInTheDocument();
  });

  // Ловит блокировку перехода на /plans через UnsavedChangesGuard после удаления dirty-плана (Major-10)
  it('navigates to /plans after deleting a dirty plan without triggering UnsavedChangesGuard', async () => {
    const user = userEvent.setup();
    // Обходим jsdom/Node22 несовместимость AbortSignal внутри react-router createMemoryRouter
    const NativeRequest = globalThis.Request;
    vi.stubGlobal(
      'Request',
      class PatchedRequest extends NativeRequest {
        constructor(input: RequestInfo | URL, init?: RequestInit) {
          const { signal: _ignored, ...rest } = init ?? {};
          super(input, rest);
        }
      },
    );

    vi.spyOn(apiClient, 'GET').mockImplementation((path: string) => {
      if (path === '/api/v1/private/subscriptions/plans/{plan_id}') {
        return Promise.resolve({
          data: { plan: samplePlan },
          response: new Response(null, { status: 200 }),
        }) as never;
      }
      return Promise.resolve({
        data: sampleVnodes,
        response: new Response(null, { status: 200 }),
      }) as never;
    });

    vi.spyOn(apiClient, 'DELETE').mockResolvedValue({
      data: { success: true, message: 'deleted' },
      response: new Response(null, { status: 200 }),
    } as never);

    renderPlanDetail();

    const titleInput = await screen.findByLabelText('Plan title');
    await user.type(titleInput, ' dirty');

    await user.click(screen.getByRole('button', { name: 'Delete' }));
    const confirmButtons = screen.getAllByRole('button', { name: 'Delete' });
    const dialogConfirm = confirmButtons[confirmButtons.length - 1];
    if (dialogConfirm) {
      await user.click(dialogConfirm);
    }

    await waitFor(() => {
      expect(screen.getByText('Plans List Screen')).toBeInTheDocument();
    });
    expect(screen.queryByText('Discard unsaved changes?')).not.toBeInTheDocument();
    vi.unstubAllGlobals();
  });
});
