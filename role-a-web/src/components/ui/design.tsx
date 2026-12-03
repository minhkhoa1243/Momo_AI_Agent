import type { ComponentProps } from "react";
import { cn } from "@/lib/utils";

export function SectionHeading({ eyebrow, title, subtitle, className }: {
  eyebrow?: string; title: string; subtitle?: string; className?: string;
}) {
  return (
    <header className={cn("section-heading", className)}>
      {eyebrow && <p className="eyebrow-label">{eyebrow}</p>}
      <h1 className="section-heading__title">{title}</h1>
      {subtitle && <p className="section-heading__subtitle">{subtitle}</p>}
    </header>
  );
}

export function SegmentedControl({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("segmented", className)} {...props} />;
}

export const segmentClass = "segmented__item pressable";

export function GlassToolbar({ className, ...props }: ComponentProps<"div">) {
  return <div className={cn("glass-toolbar", className)} {...props} />;
}

export function CountBadge({ className, ...props }: ComponentProps<"span">) {
  return <span className={cn("count-badge", className)} {...props} />;
}

export function Card({ className, ...props }: ComponentProps<"article">) {
  return <article className={cn("system-card", className)} {...props} />;
}
