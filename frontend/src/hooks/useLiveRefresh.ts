import { useEffect, useRef } from 'react';
import { BASE_URL } from '../api/client';

// Keep the existing two-minute reload as a fallback if the revision endpoint is unavailable.
export function useLiveRefresh(section: 'gantt' | 'installation', reload: () => void) {
  const callback = useRef(reload);
  useEffect(() => { callback.current = reload; }, [reload]);

  useEffect(() => {
    const controller = new AbortController();
    let previous: string | null | undefined;
    let pending = false;
    async function check() {
      if (pending || document.visibilityState !== 'visible') return;
      pending = true;
      try {
        const response = await fetch(BASE_URL + '/' + section + '/revision', {
          credentials: 'include', cache: 'no-store', signal: controller.signal,
        });
        if (!response.ok) return;
        const { revision } = await response.json();
        if (controller.signal.aborted) return;
        if (previous !== undefined && revision !== previous) {
          if (document.querySelector('[data-editing]') || document.visibilityState !== 'visible') return;
          callback.current();
        }
        previous = revision;
      } catch {
        // A lost connection is retried on the next tick.
      } finally {
        pending = false;
      }
    }
    void check();
    const timer = window.setInterval(check, 2000);
    document.addEventListener('visibilitychange', check);
    return () => {
      controller.abort();
      window.clearInterval(timer);
      document.removeEventListener('visibilitychange', check);
    };
  }, [section]);
}
