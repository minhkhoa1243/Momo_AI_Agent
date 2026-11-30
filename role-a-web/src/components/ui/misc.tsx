import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function Badge({ className, ...props }: ComponentProps<"span">) {
  return <span className={cn("inline-flex items-center rounded-md border border-border px-1.5 py-0.5 text-[11px] font-medium leading-none", className)} {...props} />;
}

export function Skeleton({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("animate-pulse rounded-2xl bg-muted", className)} {...props} />;
}

export function Input({ className, ...props }: ComponentProps<"input">) {
  return (
    <input
      className={cn(
        "glass-pill h-11 w-full rounded-2xl px-4 text-sm text-foreground outline-none transition-shadow placeholder:text-muted-foreground focus-visible:ring-2 focus-visible:ring-ring/70",
        className,
      )}
      {...props}
    />
  );
}

/** Chip chọn/bỏ chọn — dùng cho chip tiêu chí, chip trả lời nhanh, chip món đồ. */
export function Chip({ active, className, type = "button", ...props }: ComponentProps<"button"> & { active?: boolean }) {
  return (
    <button
      type={type}
      aria-pressed={active}
      className={cn(
        "inline-flex h-8 shrink-0 items-center gap-1.5 rounded-full px-3.5 text-xs font-semibold transition-[transform,background,color] duration-200 hover:-translate-y-px disabled:pointer-events-none disabled:opacity-50",
        active ? "ink-pill" : "glass-pill text-foreground",
        className,
      )}
      {...props}
    />
  );
}
