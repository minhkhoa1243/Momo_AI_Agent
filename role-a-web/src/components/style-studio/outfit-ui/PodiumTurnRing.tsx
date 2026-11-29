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
  const dragRef = useRef<{ startX: number; active: boolean } | null>(null);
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

  const handlePointerDown = (e: React.PointerEvent<HTMLDivElement>) => {
    cancelSpring();
    e.currentTarget.setPointerCapture(e.pointerId);
    dragRef.current = { startX: e.clientX - dragDxRef.current, active: true };
    setIsDragging(true);
  };

  const handlePointerMove = (e: React.PointerEvent<HTMLDivElement>) => {
    if (!dragRef.current?.active) return;
    const dx = e.clientX - dragRef.current.startX;
    dragDxRef.current = dx;
    setDragDx(dx);
    // Continuous rotation — user can keep dragging smoothly past ±180° (back side) and beyond
    onLiveYaw(Math.round(dx * 0.9));
  };

  const handlePointerRelease = () => {
    if (!dragRef.current?.active) return;
    dragRef.current = null;
    setIsDragging(false);

    // Damped spring animation returning both the arrow and outfit smoothly back to 0°
    let pos = dragDxRef.current;
    let vel = 0;
    const stiffness = 170;
    const damping = 18;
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
      aria-valuenow={angle}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerRelease}
      onPointerCancel={handlePointerRelease}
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
