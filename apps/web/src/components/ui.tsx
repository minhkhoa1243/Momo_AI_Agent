"use client";

import { type ButtonHTMLAttributes, type ReactNode } from "react";

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement> & {
  tone?: "primary" | "quiet" | "round";
  children: ReactNode;
};

export function Button({ tone = "primary", className = "", children, ...props }: ButtonProps) {
  return <button className={`button button--${tone} ${className}`} {...props}>{children}</button>;
}

export function IconButton({ label, children, ...props }: ButtonProps & { label: string }) {
  return <Button tone="round" aria-label={label} title={label} {...props}>{children}</Button>;
}

export function Pill({ children, active = false }: { children: ReactNode; active?: boolean }) {
  return <span className={`pill ${active ? "pill--active" : ""}`}>{children}</span>;
}
