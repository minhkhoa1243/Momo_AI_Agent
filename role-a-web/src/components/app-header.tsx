"use client";
/** Thanh trên cùng: menu (mobile), logo, điều hướng, sáng/tối, ngôn ngữ, tài khoản. Dùng chung mọi trang. */
import { LogIn, LogOut, Menu, Monitor, Moon, Shirt, Sun, UserRound } from "lucide-react";
import { useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSyncExternalStore, type ReactNode } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { setLocale, useLocaleSetting } from "@/lib/i18n";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";

const noopSubscribe = () => () => {};

export function AppHeader({ onMenu, extra }: { onMenu?: () => void; extra?: ReactNode }) {
  const t = useTranslations("app");
  const tt = useTranslations("theme");
  const tl = useTranslations("lang");
  // next-themes chỉ biết theme ở client → đợi mount để icon không lệch giữa HTML server và client
  const mounted = useSyncExternalStore(noopSubscribe, () => true, () => false);
  const { theme, setTheme } = useTheme();
  const locale = useLocaleSetting();
  const { info, refresh } = useViewer();
  const router = useRouter();
  const user = info?.viewer.kind === "user" ? info.viewer : null;

  const nextTheme = theme === "light" ? "dark" : theme === "dark" ? "system" : "light";
  const ThemeIcon = !mounted ? Monitor : theme === "light" ? Sun : theme === "dark" ? Moon : Monitor;

  async function logout() {
    if (info?.auth === "supabase") await createSupabaseBrowser()?.auth.signOut();
    else await api("/api/dev-login", { method: "DELETE" });
    await refresh();
    router.push("/");
    router.refresh();
  }

  return (
    <header className="flex h-14 shrink-0 items-center gap-1 border-b border-border px-2 sm:px-3">
      {onMenu && (
        <Button variant="ghost" size="icon" className="lg:hidden" onClick={onMenu} aria-label={t("menu")}>
          <Menu />
        </Button>
      )}
      <Link href="/" className="mr-auto flex items-baseline gap-2 px-1">
        <span className="text-lg font-bold tracking-tight text-primary">{t("name")}</span>
        <span className="hidden text-xs text-muted-foreground md:inline">{t("tagline")}</span>
      </Link>
      {extra}
      <Link href="/studio" className={buttonVariants({ variant: "ghost", size: "sm" })} aria-label={t("studio")}>
        <Shirt />
        <span className="hidden sm:inline">{t("studio")}</span>
      </Link>
      <Button variant="ghost" size="icon-sm" onClick={() => setTheme(nextTheme)} aria-label={mounted ? `${tt("toggle")}: ${tt(theme === "light" ? "light" : theme === "dark" ? "dark" : "system")}` : tt("toggle")}>
        <ThemeIcon />
      </Button>
      <Button variant="ghost" size="sm" onClick={() => setLocale(locale === "vi" ? "en" : "vi")} aria-label={tl("label")}>
        {locale === "vi" ? "EN" : "VI"}
      </Button>
      {user ? (
        <>
          <Link href="/profile" className={buttonVariants({ variant: "ghost", size: "icon-sm" })} aria-label={t("profile")} title={user.email ?? ""}>
            <UserRound />
          </Link>
          <Button variant="ghost" size="icon-sm" onClick={logout} aria-label={t("logout")}>
            <LogOut />
          </Button>
        </>
      ) : (
        <Link href="/login" className={buttonVariants({ size: "sm" })}>
          <LogIn />
          <span className="hidden sm:inline">{t("login")}</span>
        </Link>
      )}
    </header>
  );
}
