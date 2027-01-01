import { describe, expect, it, vi } from 'vitest';

import routes from '../routes/modules/ai-assistant';

vi.mock('#/locales', () => ({ $t: (key: string) => key }));

describe('ai assistant route', () => {
  it('enables keepAlive so tab switches do not abort ongoing chat streams', () => {
    const route = routes[0];
    expect(route?.name).toBe('AiAssistant');
    expect(route?.meta?.keepAlive).toBe(true);
  });
});
