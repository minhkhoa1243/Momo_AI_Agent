"use client";

import { useEffect, useRef } from "react";

export type EdgeShuffleControlsProps = {
  onScramble: (direction: -1 | 1) => void;
  hoverDelayMs?: number;
  cooldownMs?: number;
};

export function EdgeShuffleControls({
  onScramble,
  hoverDelayMs = 420,
  cooldownMs = 1000
}: EdgeShuffleControlsProps) {
  const hoverTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const lastShuffleRef = useRef<number>(0);

  useEffect(() => {
    return () => {
      if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    };
  }, []);

  const handleEdgeHover = (direction: -1 | 1) => {
    const now = Date.now();
    if (now - lastShuffleRef.current < cooldownMs) return;
    if (hoverTimerRef.current) clearTimeout(hoverTimerRef.current);
    hoverTimerRef.current = setTimeout(() => {
      lastShuffleRef.current = Date.now();
      onScramble(direction);
    }, hoverDelayMs);
  };

  const cancelHover = () => {
    if (hoverTimerRef.current) {
      clearTimeout(hoverTimerRef.current);
      hoverTimerRef.current = null;
    }
  };

  return (
    <>
      <button
        type="button"
        className="edge-shuffle edge-shuffle--left"
        aria-label="Shuffle toàn bộ outfit trước"
        title="Rê sát rìa trái hoặc bấm để đổi cả bộ outfit"
        onClick={() => {
          cancelHover();
          onScramble(-1);
        }}
        onMouseEnter={() => handleEdgeHover(-1)}
        onMouseLeave={cancelHover}
      >
        <img src="/blender-icons/shuffle-orb-3d.png" alt="" className="edge-orb" aria-hidden="true" />
        <img src="/blender-icons/arrow-left-3d.png" alt="" className="edge-arrow" aria-hidden="true" />
      </button>

      <button
        type="button"
        className="edge-shuffle edge-shuffle--right"
        aria-label="Shuffle toàn bộ outfit mới"
        title="Rê sát rìa phải hoặc bấm để scramble outfit mới"
        onClick={() => {
          cancelHover();
          onScramble(1);
        }}
        onMouseEnter={() => handleEdgeHover(1)}
        onMouseLeave={cancelHover}
      >
        <img src="/blender-icons/shuffle-orb-3d.png" alt="" className="edge-orb" aria-hidden="true" />
        <img src="/blender-icons/arrow-right-3d.png" alt="" className="edge-arrow" aria-hidden="true" />
      </button>
    </>
  );
}
