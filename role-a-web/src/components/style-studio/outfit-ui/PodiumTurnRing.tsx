"use client";

import { useEffect, useMemo, useRef, useState } from "react";

export type PodiumTurnRingProps = {
  /** Current outfit yaw in degrees */
  angle: number;
  onLiveYaw: (deg: number) => void;
  onSpringReturn: () => void;
};

const CX = 380;
const CY = 102;
const OUTER_RX = 336;
const OUTER_RY = 72;

/**
 * Generates an SVG elliptical arc + soft rounded arrowhead along the podium rim.
 * Note: On the bottom front arc (PI/2), decreasing `t` moves RIGHT (+X),
 * and increasing `t` moves LEFT (-X).
 */
function buildEllipticalArrow(
  cx: number,
  cy: number,
  rx: number,
  ry: number,
  startRad: number,
  endRad: number
): { arcPath: string; headPath: string } {
  const steps = 32;
  const pts: Array<[number, number]> = [];
  for (let i = 0; i <= steps; i++) {
    const t = startRad + ((endRad - startRad) * i) / steps;
    pts.push([cx + rx * Math.cos(t), cy + ry * Math.sin(t)]);
  }
  const arcPath = pts
    .map(([x, y], idx) => `${idx === 0 ? "M" : "L"} ${x.toFixed(1)} ${y.toFixed(1)}`)
    .join(" ");

  const [ex, ey] = pts[pts.length - 1];
  const [px, py] = pts[pts.length - 2];
  const tx = ex - px;
  const ty = ey - py;
  const len = Math.hypot(tx, ty) || 1;
  const ux = tx / len;
  const uy = ty / len;
  const nx = -uy;
  const ny = ux;

  const headLen = 13;
  const headHalfW = 7.5;
  const lx = ex - ux * headLen + nx * headHalfW;
  const ly = ey - uy * headLen + ny * headHalfW;
  const rxp = ex - ux * headLen - nx * headHalfW;
  const ryp = ey - uy * headLen - ny * headHalfW;

  const headPath = `M ${lx.toFixed(1)} ${ly.toFixed(1)} Q ${(ex - ux * 2).toFixed(1)} ${(ey - uy * 2).toFixed(1)} ${ex.toFixed(1)} ${ey.toFixed(1)} Q ${(ex - ux * 2).toFixed(1)} ${(ey - uy * 2).toFixed(1)} ${rxp.toFixed(1)} ${ryp.toFixed(1)}`;
  return { arcPath, headPath };
}

/**
 * Single outer podium ring with a soft rounded arrow that moves in the exact
 * same direction as the user's mouse drag, allows continuous dragging past the
 * back of the outfit, and springs both the arrow and outfit smoothly back to 0°
 * on release.
 */
export function PodiumTurnRing({ angle, onLiveYaw, onSpringReturn }: PodiumTurnRingProps) {
  const dragRef = useRef<{ id: number; startX: number; startPos: number; started: boolean; samples: { x: number; time: number }[] } | null>(null);
  const springRafRef = useRef<number | null>(null);
  const dragDxRef = useRef(0);
  const [dragDx, setDragDx] = useState(0);
  const [isDragging, setIsDragging] = useState(false);

  useEffect(() => {
    return () => {
      if (springRafRef.current !== null) cancelAnimationFrame(springRafRef.current);
    };
  }, []);

  // Direction follows mouse 1:1 (dragging right -> +1, dragging left -> -1)
  const moveDir: 1 | -1 = dragDx < -2 ? -1 : 1;

  // On bottom arc (PI/2), moving right (+dx) DECREASES theta so arrow glides RIGHT with mouse!
  const centerTheta = Math.PI * 0.5 - dragDx * 0.0055;
  const halfSpan = 0.44;
  // Arrowhead sits at the leading edge matching mouse direction
  const startRad = centerTheta + moveDir * halfSpan;
  const endRad = centerTheta - moveDir * halfSpan;

  const outerArrow = useMemo(
    () => buildEllipticalArrow(CX, CY, OUTER_RX, OUTER_RY, startRad, endRad),
    [startRad, endRad]
  );

  const cancelSpring = () => {
    if (springRafRef.current !== null) {
      cancelAnimationFrame(springRafRef.current);
      springRafRef.current = null;
    }
  };

  const handlePointerDown = (event: React.PointerEvent<HTMLDivElement>) => {
    if (dragRef.current || event.button !== 0) return;
    const interrupted = springRafRef.current !== null;
    cancelSpring();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      id: event.pointerId, startX: event.clientX, startPos: interrupted ? dragDxRef.current : angle / .9,
      started: interrupted, samples: [{ x: event.clientX, time: event.timeStamp }],
    };
    setIsDragging(true);
  };

  const handlePointerMove = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.id !== event.pointerId) return;
    const offset = event.clientX - drag.startX;
    if (!drag.started && Math.abs(offset) < 8) return;
    drag.started = true;
    drag.samples.push({ x: event.clientX, time: event.timeStamp });
    drag.samples = drag.samples.filter((sample) => event.timeStamp - sample.time <= 90);
    const position = drag.startPos + offset;
    dragDxRef.current = position;
    setDragDx(position);
    onLiveYaw(Math.round(position * .9));
  };

  const handlePointerRelease = (event: React.PointerEvent<HTMLDivElement>) => {
    const drag = dragRef.current;
    if (!drag || drag.id !== event.pointerId) return;
    dragRef.current = null;
    setIsDragging(false);
    if (!drag.started) return;
    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      dragDxRef.current = 0;
      setDragDx(0);
      onSpringReturn();
      return;
    }

    let pos = dragDxRef.current;
    const first = drag.samples[0];
    const last = drag.samples.at(-1);
    const canCarryVelocity = event.type === "pointerup" && first && last &&
      last.time > first.time && event.timeStamp - last.time < 60;
    let vel = canCarryVelocity ? Math.max(-1600, Math.min(1600, (last.x - first.x) * 1000 / (last.time - first.time))) : 0;
    const stiffness = 170;
    const damping = 25;
    let lastTime = performance.now();

    const step = (now: number) => {
      const dt = Math.min(0.032, (now - lastTime) / 1000);
      lastTime = now;

      const force = -stiffness * pos;
      const damp = -damping * vel;
      vel += (force + damp) * dt;
      pos += vel * dt;

      if (Math.abs(pos) < 0.6 && Math.abs(vel) < 1.5) {
        dragDxRef.current = 0;
        setDragDx(0);
        springRafRef.current = null;
        onSpringReturn();
        return;
      }

      dragDxRef.current = pos;
      setDragDx(pos);
      onLiveYaw(Math.round(pos * 0.9));
      springRafRef.current = requestAnimationFrame(step);
    };

    springRafRef.current = requestAnimationFrame(step);
  };

  return (
    <div
      className={[
        "podium-turn-ring",
        isDragging ? "podium-turn-ring--dragging" : "podium-turn-ring--spring"
      ].join(" ")}
      role="slider"
      tabIndex={0}
      aria-label="Kéo vòng tròn quanh bục để xoay xem mặt sau outfit, thả ra để tự bật về mặt trước"
      aria-valuemin={-360}
      aria-valuemax={360}
      aria-valuenow={Math.round(angle % 360)}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerRelease}
      onPointerCancel={handlePointerRelease}
      onLostPointerCapture={handlePointerRelease}
      onKeyDown={(event) => {
        if (!["Home", "ArrowLeft", "ArrowRight"].includes(event.key)) return;
        event.preventDefault();
        cancelSpring();
        if (event.key === "Home") {
          dragDxRef.current = 0;
          setDragDx(0);
          onSpringReturn();
          return;
        }
        const next = angle + (event.key === "ArrowLeft" ? -30 : 30);
        dragDxRef.current = (next % 360) / .9;
        setDragDx(dragDxRef.current);
        onLiveYaw(next % 360);
      }}
    >
      <svg className="podium-turn-svg" viewBox="0 0 760 204" fill="none" aria-hidden="true">
        <ellipse
          className="podium-track-outer"
          cx={CX}
          cy={CY}
          rx={OUTER_RX}
          ry={OUTER_RY}
          stroke="currentColor"
          strokeWidth="1.35"
          strokeDasharray="4 7"
        />

        <g className="podium-outer-arrow">
          <path
            d={outerArrow.arcPath}
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            opacity="0.88"
          />
          <path
            d={outerArrow.headPath}
            stroke="currentColor"
            strokeWidth="2.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </g>
      </svg>
    </div>
  );
}
