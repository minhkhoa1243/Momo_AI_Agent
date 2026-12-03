import { useId } from "react";

/**
 * Biểu tượng ViseShoper (hướng A · Móc treo đan): móc treo = tủ đồ ảo, móc cong = nửa chữ "s",
 * cổ áo = chữ "v" luồn trên hai cạnh móc rồi dưới thanh ngang.
 * Nền trong suốt: khe hở ở chỗ đan được cắt bằng mask nên đặt trên nền nào cũng được.
 * Màu lấy từ --brand-mark-line / --brand-mark-accent (globals.css) → tự đổi theo sáng/tối.
 */
const HOOK = "M60 44 V34 A11 11 0 1 0 49 23";
const HANGER = "M60 44 L14 90 H106 Z";
const V = "M28 60 L60 108 L92 60";
const BAR = "M33 90 H87";

/** `weight`: độ dày nét (đơn vị viewBox 120). 7 cho cỡ lớn; cỡ ≤ 32 px dùng 8 (dày hơn nữa thì khe đan ăn mất chữ v). */
export function BrandMark({ className, title, weight = 7 }: { className?: string; title?: string; weight?: number }) {
  // useId có thể chứa ký tự không hợp lệ trong url(#…) → chỉ giữ chữ, số.
  const id = `bm${useId().replace(/[^a-zA-Z0-9]/g, "")}`;
  const gap = weight + 8; // khe hở 4 đơn vị mỗi bên chỗ nét đan
  return (
    <svg
      viewBox="0 0 120 120"
      className={className}
      role={title ? "img" : undefined}
      aria-label={title}
      aria-hidden={title ? undefined : true}
      focusable="false"
    >
      <defs>
        <mask id={`${id}h`} maskUnits="userSpaceOnUse" x="0" y="0" width="120" height="120">
          <rect width="120" height="120" fill="#fff" />
          <path d={V} fill="none" stroke="#000" strokeWidth={gap} strokeLinecap="round" strokeLinejoin="round" />
          <path d={BAR} stroke="#fff" strokeWidth={weight} />
        </mask>
        <mask id={`${id}v`} maskUnits="userSpaceOnUse" x="0" y="0" width="120" height="120">
          <rect width="120" height="120" fill="#fff" />
          <path d={BAR} stroke="#000" strokeWidth={gap} />
        </mask>
      </defs>
      <g fill="none" strokeLinecap="round" strokeLinejoin="round" strokeWidth={weight}>
        <g mask={`url(#${id}h)`} style={{ stroke: "var(--brand-mark-line)" }}>
          <path d={HOOK} />
          <path d={HANGER} />
        </g>
        <path mask={`url(#${id}v)`} d={V} style={{ stroke: "var(--brand-mark-accent)" }} />
      </g>
    </svg>
  );
}
