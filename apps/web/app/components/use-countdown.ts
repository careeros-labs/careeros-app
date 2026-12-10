import { useEffect, useRef, useState } from "react";

/** Whole seconds left, counted from the real clock (so a background tab cannot slow it); calls onZero once. */
export function useCountdown(seconds: number, onZero?: () => void): number {
  const [left, setLeft] = useState(seconds);
  const zero = useRef(onZero);
  useEffect(() => {
    zero.current = onZero;
  });
  useEffect(() => {
    const end = Date.now() + seconds * 1000;
    const id = setInterval(() => {
      const now = Math.max(0, Math.ceil((end - Date.now()) / 1000));
      setLeft(now);
      if (now === 0) {
        clearInterval(id);
        zero.current?.();
      }
    }, 250);
    return () => clearInterval(id);
  }, [seconds]);
  return left;
}
