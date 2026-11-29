"use client";
/**
 * Đăng nhập (A2): Google + email/mật khẩu (xác minh email, quên mật khẩu) qua Supabase Auth.
 * Chưa cấu hình Supabase → đăng nhập dev bằng email (chỉ để thử luồng; tắt ở production).
 * Đăng nhập xong: GuestHistoryMerge (components/providers.tsx) tự gộp lịch sử khách vào tài khoản.
 */
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { AppHeader } from "@/components/app-header";
import { Button } from "@/components/ui/button";
import { Input, Skeleton } from "@/components/ui/misc";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";
import { safeNextPath } from "@/lib/http";

export function LoginView() {
  const t = useTranslations("login");
  const { info, refresh } = useViewer();
  const router = useRouter();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  const [busy, setBusy] = useState(false);

  const callback = (next: string) => `${window.location.origin}/auth/callback?next=${encodeURIComponent(next)}`;
  // ?next=/studio → đăng nhập xong quay lại đúng trang. Chỉ nhận đường dẫn nội bộ (chống open redirect).
  const nextPath = () => safeNextPath(new URLSearchParams(window.location.search).get("next"));

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      setMsg({ ok: false, text: `${t("error")}: ${e instanceof Error ? e.message : String(e)}` });
    } finally {
      setBusy(false);
    }
  }

  const sb = info?.auth === "supabase" ? createSupabaseBrowser() : null;

  async function after() {
    await refresh();
    router.push(nextPath());
    router.refresh();
  }

  return (
    <div className="flex min-h-dvh flex-col">
      <AppHeader />
      <main className="mx-auto flex w-full max-w-sm flex-col gap-4 p-4 pt-10">
        <header>
          <h1 className="text-xl font-semibold">{t("title")}</h1>
          <p className="text-sm text-muted-foreground">{t("subtitle")}</p>
        </header>

        {!info && <Skeleton className="h-40" />}

        {info?.auth === "supabase" && sb && (
          <>
            <Button variant="outline" disabled={busy} onClick={() => run(async () => {
              const { error } = await sb.auth.signInWithOAuth({ provider: "google", options: { redirectTo: callback(nextPath()) } });
              if (error) throw error;
            })}>
              {t("google")}
            </Button>
            <p className="text-center text-xs text-muted-foreground">— {t("or")} —</p>
            <form className="flex flex-col gap-2" onSubmit={(e) => {
              e.preventDefault();
              void run(async () => {
                const { error } = await sb.auth.signInWithPassword({ email, password });
                if (error) throw error;
                await after();
              });
            }}>
              <Input type="email" required autoComplete="email" placeholder={t("email")} value={email} onChange={(e) => setEmail(e.target.value)} />
              <Input type="password" required minLength={8} autoComplete="current-password" placeholder={t("password")} value={password} onChange={(e) => setPassword(e.target.value)} />
              <Button type="submit" disabled={busy}>{t("signIn")}</Button>
              <div className="flex justify-between">
                <Button variant="link" size="sm" disabled={busy || !email || password.length < 8} onClick={() => run(async () => {
                  const { error } = await sb.auth.signUp({ email, password, options: { emailRedirectTo: callback("/profile") } });
                  if (error) throw error;
                  setMsg({ ok: true, text: t("checkEmail") });
                })}>
                  {t("signUp")}
                </Button>
                <Button variant="link" size="sm" disabled={busy || !email} onClick={() => run(async () => {
                  const { error } = await sb.auth.resetPasswordForEmail(email, { redirectTo: callback("/profile") });
                  if (error) throw error;
                  setMsg({ ok: true, text: t("checkEmail") });
                })}>
                  {t("forgot")}
                </Button>
              </div>
            </form>
          </>
        )}

        {info?.auth === "dev" && (
          <form className="flex flex-col gap-2 rounded-xl border border-dashed border-warning p-3" onSubmit={(e) => {
            e.preventDefault();
            void run(async () => {
              await api("/api/dev-login", { method: "POST", json: { email } });
              await after();
            });
          }}>
            <p className="text-sm font-medium">{t("devTitle")}</p>
            <p className="text-xs text-muted-foreground">{t("devHint")}</p>
            <Input type="email" required placeholder={t("email")} value={email} onChange={(e) => setEmail(e.target.value)} />
            <Button type="submit" disabled={busy}>{t("devButton")}</Button>
          </form>
        )}

        {info?.auth === "none" && <p className="text-sm text-muted-foreground">{t("unavailable")}</p>}
        {msg && <p className={msg.ok ? "text-sm text-success" : "text-sm text-destructive"} role="status">{msg.text}</p>}
      </main>
    </div>
  );
}
