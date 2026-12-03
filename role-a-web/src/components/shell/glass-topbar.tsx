"use client";
/**
 * Thanh trên cùng editorial CỐ ĐỊNH dùng chung mọi trang (nằm trong layout gốc → không bị dựng lại khi chuyển tab).
 *   - Trái: nút mở/thu lịch sử (chỉ ở tab Chat) + wordmark serif "ViseShoper".
 *   - Giữa: thanh tab không viền, nền đá nhạt trượt dưới tab đang mở.
 *   - Phải: sáng/tối, VI/EN, ảnh đại diện tròn.
 *   - Đồng bộ <html data-room> theo URL (globals.css dùng để chọn ảnh nền từng phòng).
 * usePathname có thể "treo" khi prerender route có tham số động (/c/[id]) → bọc Suspense, fallback là
 * cùng thanh tab nhưng chưa đánh dấu tab nào.
 */
import { LogIn, LogOut, Monitor, Moon, PanelLeft, Sun, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useCallback, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore, type CSSProperties, type ReactNode } from "react";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";
import { setLocale, useLocaleSetting } from "@/lib/i18n";
import { roomFor, TABS, type Room } from "./rooms";

const noopSubscribe = () => () => {};
/** Studio / trang Đã lưu phát sự kiện này khi thêm/xóa outfit → số trên tab "Đã lưu" cập nhật. */
export const SAVED_CHANGED_EVENT = "momo-saved-changed";
/** Nút ở thanh trên cùng phát sự kiện này → ChatApp mở/thu ngăn lịch sử. */
export const TOGGLE_HISTORY_EVENT = "momo-toggle-history";

export function GlassTopbar() {
  return (
    <Suspense fallback={<Topbar pathname={null} />}>
      <TopbarWithPath />
    </Suspense>
  );
}

function TopbarWithPath() {
  const pathname = usePathname();
  // Đổi phòng ngay trong commit của lượt điều hướng (trước khi trình duyệt chụp trạng thái mới cho view transition)
  useLayoutEffect(() => {
    document.documentElement.setAttribute("data-room", roomFor(pathname));
  }, [pathname]);
  return <Topbar pathname={pathname} />;
}

const ROOM_BACKDROPS = ["store-backdrop-3d", "chat-lounge-3d", "saved-wardrobe-3d", "login-entrance-3d"] as const;

function usePreloadRoomBackdrops() {
  useEffect(() => {
    const conn = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (conn?.saveData) return;
    const preload = () => {
      const isDark = document.documentElement.classList.contains("dark");
      const suffix = isDark ? "-dark.webp" : ".webp";
      for (const name of ROOM_BACKDROPS) {
        const img = new Image();
        img.decoding = "async";
        img.src = `/blender-icons/${name}${suffix}`;
        if (typeof img.decode === "function") void img.decode().catch(() => undefined);
      }
    };
    const w = window as Window & { requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number; cancelIdleCallback?: (id: number) => void };
    if (typeof w.requestIdleCallback === "function") {
      const id = w.requestIdleCallback(preload, { timeout: 2500 });
      return () => w.cancelIdleCallback?.(id);
    }
    const timer = window.setTimeout(preload, 900);
    return () => window.clearTimeout(timer);
  }, []);
}

function Topbar({ pathname }: { pathname: string | null }) {
  const t = useTranslations("nav");
  const room: Room | null = pathname === null ? null : roomFor(pathname);
  const active = TABS.find((tab) => tab.id === room)?.id ?? null;
  const savedCount = useSavedCount();
  usePreloadRoomBackdrops();

  return (
    <header className="momo-topbar">
      <div className="momo-topbar__left">
        {room === "chat" && <HistoryToggle />}
        <Link href="/" prefetch className="momo-brand" aria-label={t("home")}>
          Vise<span>Shoper</span>
        </Link>
      </div>
      <SlidingNav active={active}>
        {TABS.map((tab) => (
          <Link key={tab.id} href={tab.href} prefetch data-tab={tab.id} className="momo-nav__item" aria-current={active === tab.id ? "page" : undefined}>
            {t(tab.id)}
            {tab.id === "saved" && savedCount > 0 && <span className="momo-nav__count">{savedCount}</span>}
          </Link>
        ))}
      </SlidingNav>
      <div className="momo-topbar__right">
        <ThemeToggle />
        <LocaleToggle />
        <Account next={pathname ?? "/"} />
      </div>
    </header>
  );
}

/** Đo vị trí tab đang mở → CSS vars cho viên kính trượt (transform + width chuyển động lò xo). */
function SlidingNav({ active, children }: { active: string | null; children: ReactNode }) {
  const ref = useRef<HTMLElement>(null);
  const [ind, setInd] = useState<{ x: number; w: number; on: boolean; ready: boolean }>({ x: 0, w: 0, on: false, ready: false });
  const locale = useLocaleSetting();

  const measure = useCallback(() => {
    const nav = ref.current;
    const el = active ? nav?.querySelector<HTMLElement>(`[data-tab="${active}"]`) : null;
    setInd((prev) => (el ? { x: el.offsetLeft, w: el.offsetWidth, on: true, ready: prev.ready } : { ...prev, on: false }));
  }, [active]);

  useLayoutEffect(() => {
    measure();
  }, [measure, locale]);

  useEffect(() => {
    // Lần đo đầu không chạy hiệu ứng (tránh viên kính bay từ mép trái vào)
    const id = requestAnimationFrame(() => setInd((p) => (p.ready ? p : { ...p, ready: true })));
    const ro = new ResizeObserver(measure);
    if (ref.current) ro.observe(ref.current);
    document.fonts?.ready.then(measure).catch(() => undefined);
    return () => {
      cancelAnimationFrame(id);
      ro.disconnect();
    };
  }, [measure]);

  const style = { "--ind-x": `${ind.x}px`, "--ind-w": `${ind.w}px`, "--ind-o": ind.on ? 1 : 0 } as CSSProperties;
  return (
    <nav ref={ref} className="momo-nav" style={style} data-ready={ind.ready} aria-label="ViseShoper">
      <span className="momo-nav__indicator" aria-hidden />
      {children}
    </nav>
  );
}

function HistoryToggle() {
  const ta = useTranslations("app");
  return (
    <button type="button" className="momo-icon-btn" onClick={() => window.dispatchEvent(new Event(TOGGLE_HISTORY_EVENT))} aria-label={ta("history")} title={ta("history")}>
      <PanelLeft />
    </button>
  );
}

function ThemeToggle() {
  const tt = useTranslations("theme");
  const mounted = useSyncExternalStore(noopSubscribe, () => true, () => false);
  const { theme, setTheme } = useTheme();
  const next = theme === "light" ? "dark" : theme === "dark" ? "system" : "light";
  const Icon = !mounted ? Monitor : theme === "light" ? Sun : theme === "dark" ? Moon : Monitor;
  const label = mounted ? `${tt("toggle")}: ${tt(theme === "light" ? "light" : theme === "dark" ? "dark" : "system")}` : tt("toggle");
  return (
    <button type="button" className="momo-icon-btn momo-hide-sm" onClick={() => setTheme(next)} aria-label={label} title={label}>
      <Icon />
    </button>
  );
}

function LocaleToggle() {
  const tl = useTranslations("lang");
  const locale = useLocaleSetting();
  return (
    <button type="button" className="momo-account momo-hide-sm" onClick={() => setLocale(locale === "vi" ? "en" : "vi")} aria-label={tl("label")}>
      {locale === "vi" ? "EN" : "VI"}
    </button>
  );
}

function Account({ next }: { next: string }) {
  const t = useTranslations("app");
  const { info, refresh } = useViewer();
  const router = useRouter();
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const user = info?.viewer.kind === "user" ? info.viewer : null;

  useEffect(() => {
    if (!open) return;
    const close = (e: PointerEvent) => {
      if (!box.current?.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    window.addEventListener("pointerdown", close);
    window.addEventListener("keydown", esc);
    return () => {
      window.removeEventListener("pointerdown", close);
      window.removeEventListener("keydown", esc);
    };
  }, [open]);

  async function logout() {
    setOpen(false);
    if (info?.auth === "supabase") await createSupabaseBrowser()?.auth.signOut();
    else await api("/api/dev-login", { method: "DELETE" });
    await refresh();
    router.push("/");
    router.refresh();
  }

  if (!user) {
    const href = next.startsWith("/login") ? "/login" : `/login?next=${encodeURIComponent(next)}`;
    return (
      <Link href={href} className="momo-account momo-account--solid">
        <LogIn className="mr-1.5 size-3.5 sm:hidden" />
        <span className="hidden sm:inline">{t("login")}</span>
      </Link>
    );
  }

  const initials = (user.name ?? user.email ?? "?").slice(0, 2).toUpperCase();
  return (
    <div ref={box} className="relative">
      <button type="button" className="momo-avatar" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu" aria-label={t("profile")} title={user.email ?? ""}>
        {initials}
      </button>
      {open && (
        <div role="menu" className="glass-strong animate-glass-rise absolute right-0 top-11 z-10 w-60 rounded-2xl p-1.5 text-sm">
          <p className="truncate border-b border-hairline px-3 pb-2.5 pt-1.5 text-xs text-muted-foreground">{user.email}</p>
          <Link role="menuitem" href="/profile" onClick={() => setOpen(false)} className="mt-1 flex items-center gap-2 rounded-xl px-3 py-2 hover:bg-accent">
            <UserRound className="size-4" /> {t("profile")}
          </Link>
          <button role="menuitem" type="button" onClick={() => void logout()} className="flex w-full items-center gap-2 rounded-xl px-3 py-2 text-left hover:bg-accent">
            <LogOut className="size-4" /> {t("logout")}
          </button>
        </div>
      )}
    </div>
  );
}

/** Số outfit đã lưu (chỉ với tài khoản) — làm mới khi Studio/Đã lưu báo thay đổi. */
function useSavedCount(): number {
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";
  const [count, setCount] = useState(0);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const bump = () => setVersion((v) => v + 1);
    window.addEventListener(SAVED_CHANGED_EVENT, bump);
    return () => window.removeEventListener(SAVED_CHANGED_EVENT, bump);
  }, []);
  useEffect(() => {
    if (!isUser) return;
    let alive = true;
    api<{ items: unknown[] }>("/api/outfits", { cache: "no-store" })
      .then((d) => alive && setCount(d.items.length))
      .catch(() => undefined);
    return () => {
      alive = false;
    };
  }, [isUser, version]);
  return isUser ? count : 0;
}
