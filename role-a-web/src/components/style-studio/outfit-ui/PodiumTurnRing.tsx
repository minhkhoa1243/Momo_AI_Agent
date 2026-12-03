"use client";

import { useEffect, useMemo, useRef, useState } from "react";

export type PodiumTurnRingProps = {
  /** Current outfit yaw in degrees */
  angle: number;
  onLiveYaw: (deg: number) => void;
  onSpringReturn: () => void;
  /** Nhãn cho trình đọc màn hình (đã dịch). */
  label: string;
  /** Góc xoay tối đa mỗi bên (độ). */
  maxAngle?: number;
};

const CX = 380;
/**
 * Vùng kéo xoay = khung bao TOÀN BỘ món đồ (+ rail phụ kiện + vòng sàn), nới thêm ZONE_PAD px mỗi phía.
 * - Chỗ trống trong vùng: nhấn là bắt đầu kéo ngay.
 * - Trên món đồ / nút (INTERACTIVE): nhấn-thả tại chỗ vẫn là BẤM như cũ; chỉ khi kéo NGANG quá DRAG_SLOP px
 *   mới thành xoay (và cú click sau đó bị nuốt để không mở nhầm ô tìm). Kéo dọc → để trang cuộn.
 * - NEVER_DRAG (ô nhập, ô tìm, danh sách gợi ý…): không bao giờ xoay, để gõ/cuộn/chọn chữ bình thường.
 */
const ZONE_PAD = 40;
const DRAG_SLOP = 8;
const NEVER_DRAG = [
  "input", "textarea", "select", "[contenteditable]",
  ".garment-drawer", ".insert-popover", ".search-line", ".edge-shuffle",
].join(",");
const INTERACTIVE = ["button", "a", "label", "[role=button]", ".garment-center", ".insert-zone", ".side-left-rail"].join(",");
const OUTFIT_PARTS = ".garment-snap-tile, .side-left-rail";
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
 * Vòng sàn quanh chân bộ đồ: mũi tên chạy theo hướng kéo chuột, thả ra thì bộ đồ (và mũi tên) bật về 0°.
 * Bản thân vòng không nhận chuột (pointer-events: none); việc kéo bắt từ `.look-stage` qua ZONE_PAD.
 */
export function PodiumTurnRing({ angle, onLiveYaw, onSpringReturn, label, maxAngle = 50 }: PodiumTurnRingProps) {
  const minAngle = -maxAngle;
  const dragRef = useRef<{
    id: number; startX: number; startPos: number; started: boolean; samples: { x: number; time: number }[];
    /** Kéo bắt đầu trên món đồ/nút → nuốt cú click ngay sau khi thả. */
    swallowClick?: boolean;
  } | null>(null);
  const springRafRef = useRef<number | null>(null);
  const dragDxRef = useRef(0);
  const [dragDx, setDragDx] = useState(0);
  const [isDragging, setIsDragging] = useState(false);
  const ringRef = useRef<HTMLDivElement>(null);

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

  // Bắt kéo ở `.look-stage` (xem chú thích ZONE_PAD). Ref để listener gắn một lần vẫn đọc được góc hiện tại.
  const angleRef = useRef(angle);
  useEffect(() => { angleRef.current = angle; }, [angle]);

  useEffect(() => {
    const ring = ringRef.current;
    const zone = ring?.closest<HTMLElement>(".look-stage") ?? ring?.parentElement;
    if (!ring || !zone) return;

    /** Khung bao toàn bộ món đồ + vòng sàn, nới ZONE_PAD. Tính lại mỗi lần vì bộ đồ đổi/xoay. */
    const outfitBox = () => {
      // Lấy đúng hình elip của vòng (khung div của vòng rộng hơn hình vẽ nhiều).
      const ringShape = ring.querySelector<SVGGraphicsElement>(".podium-track-outer") ?? ring;
      const rects = [ringShape, ...zone.querySelectorAll<HTMLElement>(OUTFIT_PARTS)]
        .map((el) => el.getBoundingClientRect())
        .filter((r) => r.width > 0 && r.height > 0);
      return {
        left: Math.min(...rects.map((r) => r.left)) - ZONE_PAD,
        right: Math.max(...rects.map((r) => r.right)) + ZONE_PAD,
        top: Math.min(...rects.map((r) => r.top)) - ZONE_PAD,
        bottom: Math.max(...rects.map((r) => r.bottom)) + ZONE_PAD,
      };
    };
    const inBox = (x: number, y: number) => {
      const b = outfitBox();
      return x >= b.left && x <= b.right && y >= b.top && y <= b.bottom;
    };

    const begin = (pointerId: number, startX: number, timeStamp: number, fromItem: boolean) => {
      const interrupted = springRafRef.current !== null;
      if (springRafRef.current !== null) {
        cancelAnimationFrame(springRafRef.current);
        springRafRef.current = null;
      }
      try { ring.setPointerCapture(pointerId); } catch { return; } // move/up sau đó về handler của vòng
      dragRef.current = {
        id: pointerId, startX, startPos: interrupted ? dragDxRef.current : angleRef.current / .9,
        started: interrupted || fromItem, samples: [{ x: startX, time: timeStamp }], swallowClick: fromItem,
      };
      zone.classList.add("turn-zone--dragging");
      zone.classList.remove("turn-zone--hover");
      setIsDragging(true);
    };

    // Nhấn trên món đồ/nút: chờ xem là bấm hay kéo ngang.
    let pending: { id: number; x: number; y: number } | null = null;

    const onDown = (event: PointerEvent) => {
      if (dragRef.current || event.button !== 0) return;
      const target = event.target as Element | null;
      if (!target || target.closest(NEVER_DRAG) || !inBox(event.clientX, event.clientY)) return;
      if (target.closest(INTERACTIVE)) {
        pending = { id: event.pointerId, x: event.clientX, y: event.clientY };
        return;
      }
      event.preventDefault(); // chỗ trống: kéo ngay, không bôi đen chữ
      begin(event.pointerId, event.clientX, event.timeStamp, false);
    };
    const onMove = (event: PointerEvent) => {
      if (pending && event.pointerId === pending.id) {
        const dx = event.clientX - pending.x;
        const dy = event.clientY - pending.y;
        if (Math.abs(dy) > DRAG_SLOP && Math.abs(dy) > Math.abs(dx)) pending = null; // kéo dọc: để cuộn
        else if (Math.abs(dx) > DRAG_SLOP) {
          const startX = pending.x;
          pending = null;
          begin(event.pointerId, startX, event.timeStamp, true);
        }
        return;
      }
      if (event.pointerType === "mouse" && !dragRef.current) {
        const target = event.target as Element | null;
        const free = !!target && !target.closest(NEVER_DRAG) && !target.closest(INTERACTIVE);
        zone.classList.toggle("turn-zone--hover", free && inBox(event.clientX, event.clientY));
      }
    };
    const onEnd = (event: PointerEvent) => {
      if (pending && event.pointerId === pending.id) pending = null;
    };
    const onLeave = () => zone.classList.remove("turn-zone--hover");

    zone.addEventListener("pointerdown", onDown);
    zone.addEventListener("pointermove", onMove);
    zone.addEventListener("pointerleave", onLeave);
    window.addEventListener("pointerup", onEnd);
    window.addEventListener("pointercancel", onEnd);
    return () => {
      zone.removeEventListener("pointerdown", onDown);
      zone.removeEventListener("pointermove", onMove);
      zone.removeEventListener("pointerleave", onLeave);
      window.removeEventListener("pointerup", onEnd);
      window.removeEventListener("pointercancel", onEnd);
      zone.classList.remove("turn-zone--hover", "turn-zone--dragging");
    };
  }, []);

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
    ringRef.current?.closest(".look-stage")?.classList.remove("turn-zone--dragging");
    if (drag.swallowClick && drag.started) {
      // Kéo bắt đầu trên món đồ: nuốt cú click ngay sau khi thả để không mở/đóng ô tìm.
      const swallow = (e: MouseEvent) => { e.preventDefault(); e.stopPropagation(); };
      window.addEventListener("click", swallow, { capture: true, once: true });
      window.setTimeout(() => window.removeEventListener("click", swallow, { capture: true }), 0);
    }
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
      ref={ringRef}
      className={[
        "podium-turn-ring",
        isDragging ? "podium-turn-ring--dragging" : "podium-turn-ring--spring"
      ].join(" ")}
      role="slider"
      tabIndex={0}
      aria-label={label}
      aria-valuemin={minAngle}
      aria-valuemax={maxAngle}
      aria-valuenow={Math.round(angle)}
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
        const next = Math.max(-maxAngle, Math.min(maxAngle, angle + (event.key === "ArrowLeft" ? -30 : 30)));
        dragDxRef.current = next / .9;
        setDragDx(dragDxRef.current);
        onLiveYaw(next);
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
