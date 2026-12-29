import { ApiError } from '@/api/errors';
import { ReinitResultPanel } from '@/features/nodes/ReinitResultPanel';
import { render, screen } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';

describe('ReinitResultPanel', () => {
  // Ловит потерю node_proto_id / field / reason и ссылок на vnode/шаблон при 422
  it('renders 422 template validation details and cross-links', () => {
    const error = new ApiError({
      status: 422,
      message: 'Validation failed on node client',
      details: {
        node_proto_id: 2,
        field: 'extractor_script',
        reason: 'Missing transform()',
      },
    });

    render(
      <MemoryRouter>
        <ReinitResultPanel
          result={null}
          error={error}
          vnodes={[
            {
              node_proto_id: 2,
              tmp_id: 24,
              sub_node_address: null,
              proto_port: 51820,
              metrics_port: 10086,
              user_visible: true,
              is_verified: false,
              title: 'DE AWG',
            },
          ]}
        />
      </MemoryRouter>,
    );

    expect(screen.getByText('Template validation failed on node client (422)')).toBeInTheDocument();
    expect(
      screen.getByText(/VNode #2 · field: extractor_script · reason: Missing transform\(\)/),
    ).toBeInTheDocument();
    expect(screen.getByRole('link', { name: /Open Instance #2/i })).toHaveAttribute(
      'href',
      '/vnodes/2',
    );
    expect(screen.getByRole('link', { name: /Template #24/i })).toHaveAttribute(
      'href',
      '/templates/24',
    );
  });

  // Ловит поломку структурированного итога 200 { registered, removed }
  it('renders registered and removed IDs on 200 success', () => {
    render(
      <MemoryRouter>
        <ReinitResultPanel
          result={{ success: true, registered: [1, 2], removed: [9] }}
          error={null}
          vnodes={[]}
        />
      </MemoryRouter>,
    );

    expect(screen.getByText('Reinit completed')).toBeInTheDocument();
    expect(screen.getByText('Registered IDs: 1, 2')).toBeInTheDocument();
    expect(screen.getByText(/Removed IDs: 9/)).toBeInTheDocument();
  });
});
