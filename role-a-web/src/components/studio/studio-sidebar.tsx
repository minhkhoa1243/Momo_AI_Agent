"use client";
/**
 * Sidebar của Studio: điều hướng · combo đang xem · outfit đã lưu · tài khoản/giao diện.
 * Máy tính: cột cố định bên trái. Điện thoại: mở dạng ngăn kéo từ nút menu của AppHeader.
 */
import { Bookmark, LogIn, MessageSquare, Monitor, Moon, RotateCcw, Shirt, Sun, Trash2, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import Link from "next/link";
import { useSyncExternalStore } from "react";
import { useViewer } from "@/hooks/use-viewer";
import type { Combo } from "@/lib/contracts/outfit";
import { setLocale, useLocaleSetting } from "@/lib/i18n";
import type { SavedOutfit } from "@/lib/store/types";
import { cn, formatVnd } from "@/lib/utils";

const noop = () => () => {};

interface Props {
  combos: Combo[];
  activeComboId: string | null;
  onPickCombo: (index: number) => void;
  saved: SavedOutfit[] | null; // null = đang tải
  activeSavedId: string | null;
  onOpenSaved: (o: SavedOutfit) => void;
  onDeleteSaved: (o: SavedOutfit) => void;
  onStartOver: () => void;
  className?: string;
}

function thumb(items: Combo["items"]): string | null {
  for (const i of items) {
    const src = i.product?.images?.[0] ?? i.source_item?.image_url;
    if (src) return src;
  }
  return null;
}

export function StudioSidebar({ combos, activeComboId, onPickCombo, saved, activeSavedId, onOpenSaved, onDeleteSaved, onStartOver, className }: Props) {
  const t = useTranslations("studio");
  const ta = useTranslations("app");
  const tt = useTranslations("theme");
  const { info } = useViewer();
  const user = info?.viewer.kind === "user" ? info.viewer : null;
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  const { theme, setTheme } = useTheme();
  const locale = useLocaleSetting();
  const nextTheme = theme === "light" ? "dark" : theme === "dark" ? "system" : "light";
  const ThemeIcon = !mounted ? Monitor : theme === "light" ? Sun : theme === "dark" ? Moon : Monitor;

  const navItem = "flex h-10 items-center gap-2.5 rounded-xl px-3 text-sm font-medium transition-colors";

  return (
    <aside className={cn("flex h-full w-64 shrink-0 flex-col gap-5 bg-sidebar p-3 text-sidebar-foreground", className)}>
      <Link href="/" className="flex items-baseline gap-2 px-2 pt-1">
        <span className="bg-brand-gradient bg-clip-text text-xl font-bold tracking-tight text-transparent [filter:brightness(1.6)]">{ta("name")}</span>
        <span className="text-[11px] text-sidebar-muted">{t("title")}</span>
      </Link>

      <nav className="flex flex-col gap-1.5">
        <Link href="/" className={cn(navItem, "bg-sidebar-accent/60 hover:bg-sidebar-accent")}>
          <MessageSquare className="size-4" /> {t("navChat")}
        </Link>
        <span aria-current="page" className={cn(navItem, "bg-brand-gradient text-white shadow-md")}>
          <Shirt className="size-4" /> {ta("studio")}
        </span>
        <button type="button" onClick={onStartOver} className={cn(navItem, "text-sidebar-muted hover:bg-sidebar-accent hover:text-sidebar-foreground")}>
          <RotateCcw className="size-4" /> {t("startOver")}
        </button>
      </nav>

      <div className="flex min-h-0 flex-1 flex-col gap-5 overflow-y-auto pr-1">
        {combos.length > 0 && (
          <section className="flex flex-col gap-1.5">
            <h2 className="px-2 text-[11px] font-semibold uppercase tracking-wider text-sidebar-muted">{t("combos")}</h2>
            {combos.map((c, i) => (
              <button
                key={c.id}
                type="button"
                onClick={() => onPickCombo(i)}
                aria-pressed={c.id === activeComboId}
                className={cn(
                  "flex items-center gap-2.5 rounded-xl p-1.5 text-left transition-colors hover:bg-sidebar-accent",
                  c.id === activeComboId && "bg-sidebar-accent ring-1 ring-rust/70",
                )}
              >
                <Thumb src={thumb(c.items)} />
                <span className="min-w-0">
                  <span className="block text-sm font-medium">{t("comboN", { n: i + 1 })}</span>
                  <span className="block truncate text-xs text-sidebar-muted">{formatVnd(c.total_price)}</span>
                </span>
              </button>
            ))}
          </section>
        )}

        <section className="flex flex-col gap-1.5">
          <h2 className="flex items-center gap-1.5 px-2 text-[11px] font-semibold uppercase tracking-wider text-sidebar-muted">
            <Bookmark className="size-3" /> {t("saved")}
          </h2>
          {!user ? (
            <p className="px-2 text-xs leading-relaxed text-sidebar-muted">
              <Link href="/login?next=/studio" className="font-medium text-sidebar-foreground underline underline-offset-2">
                {ta("login")}
              </Link>{" "}
              {t("savedLogin")}
            </p>
          ) : saved === null ? (
            <p className="px-2 text-xs text-sidebar-muted">…</p>
          ) : saved.length === 0 ? (
            <p className="px-2 text-xs text-sidebar-muted">{t("savedEmpty")}</p>
          ) : (
            saved.map((o) => (
              <div key={o.id} className={cn("group flex items-center gap-1 rounded-xl hover:bg-sidebar-accent", o.id === activeSavedId && "bg-sidebar-accent ring-1 ring-rust/70")}>
                <button type="button" onClick={() => onOpenSaved(o)} className="flex min-w-0 flex-1 items-center gap-2.5 p-1.5 text-left">
                  <Thumb src={o.renderUrl ?? thumb(o.items)} />
                  <span className="min-w-0">
                    <span className="block truncate text-sm font-medium">{o.reason ?? t("comboN", { n: "" })}</span>
                    <span className="block truncate text-xs text-sidebar-muted">
                      {formatVnd(o.totalPrice)} · {new Date(o.createdAt).toLocaleDateString(locale === "vi" ? "vi-VN" : "en-US")}
                    </span>
                  </span>
                </button>
                <button
                  type="button"
                  onClick={() => onDeleteSaved(o)}
                  aria-label={t("deleteSaved")}
                  className="mr-1 rounded-lg p-1.5 text-sidebar-muted opacity-100 hover:bg-white/10 hover:text-sidebar-foreground lg:opacity-0 lg:group-hover:opacity-100 lg:focus-visible:opacity-100"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            ))
          )}
        </section>
      </div>

      <div className="flex items-center gap-1 rounded-2xl bg-sidebar-accent/70 p-1.5">
        {user ? (
          <Link href="/profile" className="flex min-w-0 flex-1 items-center gap-2 rounded-xl px-2 py-1.5 hover:bg-white/5" title={user.email ?? ""}>
            <span className="bg-brand-gradient flex size-7 shrink-0 items-center justify-center rounded-full text-xs font-semibold uppercase text-white">
              {(user.name ?? user.email ?? "?").slice(0, 1)}
            </span>
            <span className="min-w-0 truncate text-sm">{user.name ?? user.email}</span>
          </Link>
        ) : (
          <Link href="/login?next=/studio" className="flex flex-1 items-center gap-2 rounded-xl px-2 py-1.5 text-sm font-medium hover:bg-white/5">
            <LogIn className="size-4" /> {ta("login")}
          </Link>
        )}
        {user && (
          <Link href="/profile" className="rounded-lg p-2 hover:bg-white/10" aria-label={ta("profile")}>
            <UserRound className="size-4" />
          </Link>
        )}
        <button type="button" onClick={() => setTheme(nextTheme)} className="rounded-lg p-2 hover:bg-white/10" aria-label={tt("toggle")}>
          <ThemeIcon className="size-4" />
        </button>
        <button type="button" onClick={() => setLocale(locale === "vi" ? "en" : "vi")} className="rounded-lg px-2 py-1.5 text-xs font-semibold hover:bg-white/10">
          {locale === "vi" ? "EN" : "VI"}
        </button>
      </div>
    </aside>
  );
}

function Thumb({ src }: { src: string | null }) {
  return (
    <span className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-lg bg-paper">
      {/* eslint-disable-next-line @next/next/no-img-element */}
      {src ? <img src={src} alt="" className="size-full object-contain mix-blend-multiply" /> : <Shirt className="size-4 text-ink/40" />}
    </span>
  );
}
