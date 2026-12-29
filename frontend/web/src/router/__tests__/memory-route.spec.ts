import { describe, expect, it, vi } from 'vitest';

import routes from '../routes/modules/agent-center';

vi.mock('#/locales', () => ({ $t: (key: string) => key }));

describe('shared memory route', () => {
  it('registers a lazy-loaded memory route under agent-center for signed-in users', () => {
    const children = routes[0]?.children ?? [];
    const memoryRoute = children.find((item) => item.name === 'SharedMemory');
    expect(memoryRoute).toBeDefined();
    expect(memoryRoute?.path).toBe('memory');
    expect(typeof memoryRoute?.component).toBe('function');
    expect(memoryRoute?.meta?.title).toBe('page.memory.title');
    expect(memoryRoute?.meta?.authority).toBeUndefined();
  });
});
