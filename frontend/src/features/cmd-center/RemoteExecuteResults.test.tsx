import {
  RemoteExecuteResults,
  type TargetExecutionOutcome,
} from '@/features/cmd-center/RemoteExecuteResults';
import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

const sampleTarget = {
  node_proto_id: 1,
  node_id: 1,
  tmp_id: 1,
  title: 'DE Frankfurt VLESS',
  node_title: 'eu-de-1',
  node_ip: '198.51.100.10',
  node_private_ip: '10.0.0.2',
  node_is_active: true,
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
  template_title: 'xray-vless-reality-tcp',
};

describe('RemoteExecuteResults', () => {
  // Ловит скрытие item.message при ok: false && !timedOut
  it('renders error message alert when command fails without timeout', () => {
    const outcomes: TargetExecutionOutcome[] = [
      {
        target: sampleTarget,
        ok: false,
        timedOut: false,
        message: 'Permission denied on unit xray',
        stdout: '',
        stderr: 'exit status 1',
      },
    ];
    render(<RemoteExecuteResults outcomes={outcomes} />);
    expect(screen.getByText('Permission denied on unit xray')).toBeInTheDocument();
  });

  // Ловит поломку отображения частичного stdout и бейджа таймаута при timed_out: true
  it('renders timed out badge and partial output when timedOut is true', () => {
    const outcomes: TargetExecutionOutcome[] = [
      {
        target: sampleTarget,
        ok: false,
        timedOut: true,
        message: 'Command timed out after 5s',
        stdout: 'partial line 1',
        stderr: '',
      },
    ];
    render(<RemoteExecuteResults outcomes={outcomes} />);
    expect(screen.getByText('Timed out — partial output captured')).toBeInTheDocument();
    expect(screen.getByText('Command timed out after 5s')).toBeInTheDocument();
    expect(screen.getByText('partial line 1')).toBeInTheDocument();
  });
});
