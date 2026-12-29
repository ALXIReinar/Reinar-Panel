import { remoteExecuteResponseSchema, whitelistAllResponseSchema } from '@/api/dto/ops';
import { describe, expect, it } from 'vitest';

describe('ops DTO schemas (Major-9)', () => {
  // Ловит падение Zod при HTTP 200 timed_out: true с отсутствующими stdout/stderr
  it('accepts timed_out remote_execute response with omitted stdout/stderr', () => {
    const parsed = remoteExecuteResponseSchema.parse({
      success: false,
      timed_out: true,
      message: 'Command timed out after 5s',
    });
    expect(parsed).toEqual({
      success: false,
      stdout: '',
      stderr: '',
      timed_out: true,
      message: 'Command timed out after 5s',
    });
  });

  // Ловит падение загрузки всего /whitelist/all при category: null из БД
  it('defaults null or empty whitelist category to general', () => {
    const parsed = whitelistAllResponseSchema.parse({
      commands: [
        { id: 1, command: 'uptime', is_active: true, category: null },
        { id: 2, command: 'df', is_active: false, category: '  ' },
      ],
    });
    expect(parsed.commands[0]?.category).toBe('general');
    expect(parsed.commands[1]?.category).toBe('general');
  });
});
