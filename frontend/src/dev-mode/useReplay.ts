import { useCallback, useEffect, useState } from 'react';

/**
 * Replays recorded steps in order. Each step is "running" for a time scaled from its real duration
 * (bounded so a fast step is still visible), then settles to its recorded status.
 * With reduced motion the replay moves through the steps without waiting.
 */
export function useReplay(durations: (number | null)[], speed: number) {
  const [index, setIndex] = useState(-1);          // step being worked on (-1 = not started)
  const [phase, setPhase] = useState<'idle' | 'running' | 'settled'>('idle');
  const [playing, setPlaying] = useState(false);
  const n = durations.length;
  const reduced = typeof window !== 'undefined' && !!window.matchMedia?.('(prefers-reduced-motion: reduce)').matches;
  const runTime = (i: number) => (reduced ? 1 : Math.min(1800, Math.max(550, (durations[i] ?? 0) * 3)) / speed);

  useEffect(() => {
    if (!playing) return;
    if (phase === 'running') {
      const t = window.setTimeout(() => setPhase('settled'), runTime(index));
      return () => window.clearTimeout(t);
    }
    if (index >= n - 1 && phase === 'settled') { setPlaying(false); return; }
    const t = window.setTimeout(() => { setIndex(index + 1); setPhase('running'); }, phase === 'settled' && !reduced ? 220 / speed : 0);
    return () => window.clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [playing, index, phase, n, speed, reduced]);

  const pause = useCallback(() => setPlaying(false), []);
  const play = () => { if (index >= n - 1 && phase === 'settled') { setIndex(-1); setPhase('idle'); } setPlaying(true); };
  const restart = () => { setPlaying(false); setIndex(-1); setPhase('idle'); };
  const stepForward = () => {
    setPlaying(false);
    if (phase === 'running') setPhase('settled');
    else if (index < n - 1) { setIndex(index + 1); setPhase('settled'); }
  };
  const jump = (i: number) => { setPlaying(false); setIndex(i); setPhase('settled'); };
  const finish = () => { setPlaying(false); setIndex(n - 1); setPhase('settled'); };

  return { index, phase, playing, play, pause, restart, stepForward, jump, finish };
}


