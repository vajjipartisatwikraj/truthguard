import { useCallback, useEffect, useRef, useState } from 'react';

/** Full screen for one element (the browser's own Fullscreen API). Esc leaves it. `supported` is false where the browser has none, such as iPhone Safari. */
export function useFullscreen<T extends HTMLElement>() {
  const ref = useRef<T>(null);
  const [active, setActive] = useState(false);
  const supported = typeof document !== 'undefined' && !!document.fullscreenEnabled;

  useEffect(() => {
    const sync = () => setActive(!!ref.current && document.fullscreenElement === ref.current);
    document.addEventListener('fullscreenchange', sync);
    return () => document.removeEventListener('fullscreenchange', sync);
  }, []);

  const toggle = useCallback(() => {
    if (document.fullscreenElement) void document.exitFullscreen();
    else ref.current?.requestFullscreen?.()?.catch(() => undefined);
  }, []);

  return { ref, active, supported, toggle };
}
