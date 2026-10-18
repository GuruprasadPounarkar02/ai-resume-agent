import { useEffect, useRef, useState } from "react";

/** Seconds since `running` became true; resets to 0 when it stops. */
export function useElapsed(running: boolean): number {
  const [seconds, setSeconds] = useState(0);
  const started = useRef(0);
  useEffect(() => {
    if (!running) {
      setSeconds(0);
      return;
    }
    started.current = Date.now();
    const timer = window.setInterval(() => setSeconds(Math.floor((Date.now() - started.current) / 1000)), 1000);
    return () => window.clearInterval(timer);
  }, [running]);
  return seconds;
}
