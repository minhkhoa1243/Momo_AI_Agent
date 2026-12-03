"use client";
import { LogIn, LogOut, Monitor, Moon, SlidersHorizontal, Sun, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useLayoutEffect, useRef, useState, useSyncExternalStore } from "react";
import { useCart } from "@/hooks/use-cart";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";
import { guestOutfits } from "@/lib/guest-outfits";
import { setLocale, useLocaleSetting } from "@/lib/i18n";
import { buttonVariants } from "@/components/ui/button";
import { CountBadge, SegmentedControl, segmentClass } from "@/components/ui/design";
import { cn } from "@/lib/utils";
import { useLastChatPath } from "@/lib/chat-route";
import { BrandWordmark } from "./brand-mark";
import { roomFor, TABS, type Room } from "./rooms";

const noopSubscribe = () => () => {};
/** Studio / trang Giỏ hàng phát sự kiện này khi thêm/xóa outfit → số trên tab "Giỏ hàng" cập nhật. */
export const SAVED_CHANGED_EVENT = "momo-saved-changed";

export function Topbar() {
  return (
    <Suspense fallback={<Navigation pathname={null} />}>
      <TopbarWithPath />
    </Suspense>
  );
}

function TopbarWithPath() {
  const pathname = usePathname();
  // Keep the scroll region in sync with the active route.
  useLayoutEffect(() => {
    document.documentElement.setAttribute("data-room", roomFor(pathname));
  }, [pathname]);
  return <Navigation pathname={pathname} />;
}

function Navigation({ pathname }: { pathname: string | null }) {
  const t = useTranslations("nav");
  const room: Room | null = pathname === null ? null : roomFor(pathname);
  const active = TABS.find((tab) => tab.id === room)?.id ?? null;
  const savedCount = useSavedCount();
  const { items } = useCart();
  // Tab Chat và logo mở lại đúng cuộc trò chuyện đang dở (không reset về "/").
  const chatPath = useLastChatPath();

  return (
    <header className="momo-topbar">
      <Link href={chatPath} prefetch className="momo-brand" aria-label={t("home")}>
        <BrandWordmark />
      </Link>
      <nav className="momo-nav" aria-label={t("brandLabel")}>
        <SegmentedControl className="w-full">
          {TABS.map((tab) => (
            <Link key={tab.id} href={tab.id === "chat" ? chatPath : tab.href} prefetch data-tab={tab.id} className={segmentClass} aria-current={active === tab.id ? "page" : undefined}>
              {t(tab.id)}
              {tab.id === "saved" && savedCount + items.length > 0 && <CountBadge>{savedCount + items.length}</CountBadge>}
            </Link>
          ))}
        </SegmentedControl>
      </nav>
      <div className="momo-topbar__right">
        <Link href="/profile" className="icon-control surface-pill pressable" aria-label={t("personalize")} title={t("personalize")}><SlidersHorizontal /></Link>
        <ThemeToggle />
        <LocaleToggle />
        <Account next={pathname ?? "/"} />
      </div>
    </header>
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
    <button type="button" className="icon-control surface-pill pressable momo-theme-toggle" onClick={() => setTheme(next)} aria-label={label} title={label}>
      <Icon />
    </button>
  );
}

function LocaleToggle() {
  const tl = useTranslations("lang");
  const locale = useLocaleSetting();
  return (
    <button type="button" className={cn(buttonVariants({ variant: "outline" }), "momo-account momo-hide-sm")} onClick={() => setLocale(locale === "vi" ? "en" : "vi")} aria-label={tl("label")}>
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
      <Link href={href} className={cn(buttonVariants({ variant: "outline" }), "momo-account")} aria-label={t("login")}>
        <LogIn aria-hidden />
        <span className="momo-account__label">{t("login")}</span>
      </Link>
    );
  }

  const initials = (user.name ?? user.email ?? "?").slice(0, 2).toUpperCase();
  return (
    <div ref={box} className="relative">
      <button type="button" className="icon-control surface-pill pressable text-sm font-bold" onClick={() => setOpen((o) => !o)} aria-expanded={open} aria-haspopup="menu" aria-label={t("profile")} title={user.email ?? ""}>
        {initials}
      </button>
      {open && (
        <div role="menu" className="surface-strong animate-surface-rise absolute right-0 top-11 z-10 w-60 rounded-2xl p-2 text-sm">
          <p className="truncate px-3 pb-2 pt-1 text-xs text-muted-foreground">{user.email}</p>
          <Link role="menuitem" href="/profile" onClick={() => setOpen(false)} className="flex items-center gap-2 rounded-xl px-3 py-2 hover:bg-accent">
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

function subscribeToGuestOutfits(onChange: () => void) {
  window.addEventListener(SAVED_CHANGED_EVENT, onChange);
  window.addEventListener("storage", onChange);
  return () => {
    window.removeEventListener(SAVED_CHANGED_EVENT, onChange);
    window.removeEventListener("storage", onChange);
  };
}
function useSavedCount(): number {
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";
  const guestCount = useSyncExternalStore(subscribeToGuestOutfits, () => guestOutfits.list().length, () => 0);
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
  return isUser ? count : guestCount;
}
