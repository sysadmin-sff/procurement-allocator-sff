import { act, renderHook } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import { useLiveRefresh } from './useLiveRefresh';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

it('refreshes a changed revision once and waits for editing to finish', async () => {
  vi.useFakeTimers();
  let revision = 1;
  const reload = vi.fn();
  vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ revision }) })));
  const { unmount } = renderHook(() => useLiveRefresh('installation', reload));
  const tick = () => act(async () => { await vi.advanceTimersByTimeAsync(2000); });
  await tick();
  expect(reload).not.toHaveBeenCalled();
  const edit = document.createElement('input');
  edit.dataset.editing = 'true';
  document.body.append(edit);
  revision++;
  await tick();
  expect(reload).not.toHaveBeenCalled();
  edit.remove();
  await tick();
  await tick();
  expect(reload).toHaveBeenCalledTimes(1);
  unmount();
});
