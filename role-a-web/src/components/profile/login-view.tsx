"use client";
/**
 * Đăng nhập (A2): Google + email/mật khẩu (xác minh email, quên mật khẩu) qua Supabase Auth.
 *   /login?mode=reset   đặt mật khẩu mới (link "Quên mật khẩu" → /auth/callback → đây, đã có phiên tạm)
 *   /login?error=<khóa> lỗi do /auth/callback chuyển về (link hết hạn, hủy Google…) — lib/auth/errors.ts
 *   Đang đăng nhập      thẻ "Bạn đã đăng nhập" (Tiếp tục / Đăng xuất) thay cho form
 * Chưa cấu hình Supabase → đăng nhập dev bằng email (chỉ để thử luồng; tắt ở production).
 * Đăng nhập xong: GuestHistoryMerge (components/providers.tsx) tự gộp lịch sử khách vào tài khoản.
 *
 * Giao diện: thẻ Liquid Glass đứng trước "cửa phòng thử" của nền boutique (login-entrance-3d, dựng bằng Blender).
 */
import { ArrowRight, Eye, EyeOff, History, Lock, LogOut, Mail, Shirt, Sparkles } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type ReactNode } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Input, Skeleton } from "@/components/ui/misc";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { RESET_PATH, authErrorKey, isAuthErrorKey } from "@/lib/auth/errors";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";
import { safeNextPath } from "@/lib/http";
import { cn } from "@/lib/utils";

type Mode = "signin" | "signup" | "reset";
type Msg = { ok: boolean; text: string } | null;

export function LoginView() {
  const t = useTranslations("login");
  const { info, refresh } = useViewer();
  const router = useRouter();
  const params = useSearchParams();
  const [mode, setMode] = useState<Mode>(params.get("mode") === "reset" ? "reset" : "signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [showPw, setShowPw] = useState(false);
  // Lỗi do /auth/callback chuyển về (?error=linkExpired …) → hiện ngay khi mở trang
  const [msg, setMsg] = useState<Msg>(() => {
    const e = params.get("error");
    return e ? { ok: false, text: t(`errors.${isAuthErrorKey(e) ? e : "unknown"}`) } : null;
  });
  /** Email đang chờ xác nhận → hiện nút "Gửi lại thư xác nhận". */
  const [pendingEmail, setPendingEmail] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const callback = (next: string) => `${window.location.origin}/auth/callback?next=${encodeURIComponent(next)}`;
  // ?next=/studio → đăng nhập xong quay lại đúng trang. Chỉ nhận đường dẫn nội bộ (chống open redirect).
  const nextPath = safeNextPath(params.get("next"));
  const user = info?.viewer.kind === "user" ? info.viewer : null;
  const sb = info?.auth === "supabase" ? createSupabaseBrowser() : null;

  async function run(fn: () => Promise<void>) {
    setBusy(true);
    setMsg(null);
    try {
      await fn();
    } catch (e) {
      const key = authErrorKey(e);
      if (key === "emailNotConfirmed") setPendingEmail(email);
      const raw = key === "unknown" && e instanceof Error && e.message ? ` (${e.message})` : "";
      setMsg({ ok: false, text: t(`errors.${key}`) + raw });
    } finally {
      setBusy(false);
    }
  }

  async function after() {
    await refresh();
    router.push(nextPath);
    router.refresh();
  }

  function switchMode(m: Mode) {
    setMode(m);
    setMsg(null);
    setPendingEmail(null);
  }

  function submitPassword() {
    if (!sb) return;
    void run(async () => {
      if (mode === "signin") {
        const { error } = await sb.auth.signInWithPassword({ email, password });
        if (error) throw error;
        await after();
        return;
      }
      const { data, error } = await sb.auth.signUp({ email, password, options: { emailRedirectTo: callback("/profile") } });
      if (error) throw error;
      // Project tắt "Confirm email" → có phiên ngay
      if (data.session) return after();
      // Email đã có tài khoản: Supabase vẫn trả "thành công" (chống dò email) nhưng identities rỗng
      if (data.user && data.user.identities?.length === 0) {
        setMsg({ ok: false, text: t("errors.emailExists") });
        return;
      }
      setPendingEmail(email);
      setMsg({ ok: true, text: t("checkEmail") });
    });
  }

  function resend() {
    if (!sb || !pendingEmail) return;
    void run(async () => {
      const { error } = await sb.auth.resend({ type: "signup", email: pendingEmail, options: { emailRedirectTo: callback("/profile") } });
      if (error) throw error;
      setMsg({ ok: true, text: t("resent") });
    });
  }

  function submitReset() {
    if (!sb) return;
    if (password !== confirm) {
      setMsg({ ok: false, text: t("errors.passwordMismatch") });
      return;
    }
    void run(async () => {
      const { error } = await sb.auth.updateUser({ password });
      if (error) throw error;
      setPassword("");
      setConfirm("");
      setMode("signin"); // đang có phiên → hiện thẻ "Bạn đã đăng nhập" kèm thông báo
      setMsg({ ok: true, text: t("resetDone") });
    });
  }

  async function signOut() {
    setBusy(true);
    if (info?.auth === "supabase") await sb?.auth.signOut();
    else await api("/api/dev-login", { method: "DELETE" }).catch(() => undefined);
    await refresh();
    router.refresh();
    setMsg(null);
    setBusy(false);
  }

  const heading = mode === "reset" ? t("resetTitle") : user ? t("signedInTitle") : mode === "signup" ? t("signUpTitle") : t("title");

  return (
    <main className="flex min-h-[calc(100dvh-var(--topbar-h))] items-center justify-center px-4 py-8">
      <div className="grid w-full max-w-4xl items-center gap-8 lg:grid-cols-[1fr_400px]">
        {/* Lời chào + quyền lợi (ẩn trên điện thoại để form nằm ngay màn hình đầu) */}
        <section className="hidden flex-col gap-5 lg:flex">
          <p className="eyebrow-label">{t("eyebrow")}</p>
          <h1 className="font-display text-5xl font-medium italic leading-[1.05] tracking-tight">{t("heroTitle")}</h1>
          <p className="max-w-sm text-sm text-muted-foreground">{t("subtitle")}</p>
          <ul className="flex flex-col gap-2.5">
            <Perk icon={<History />} text={t("perkHistory")} delay={80} />
            <Perk icon={<Shirt />} text={t("perkOutfits")} delay={150} />
            <Perk icon={<Sparkles />} text={t("perkUnlimited")} delay={220} />
          </ul>
        </section>

        <section className="glass-strong animate-glass-rise mx-auto flex w-full max-w-[400px] flex-col gap-4 rounded-[32px] p-6 sm:p-7" aria-labelledby="login-title">
          <header className="flex flex-col items-center gap-1 text-center">
            <span className="mb-1 grid size-12 place-items-center rounded-full bg-[radial-gradient(circle_at_32%_28%,#ffffff_0%,#e7f1e9_45%,#a9c9b1_100%)] font-display text-xl italic text-[#1f342c] shadow-[inset_0_1px_0_#fff,0_10px_22px_-10px_rgba(20,34,28,0.45)]">
              m
            </span>
            <h1 id="login-title" className="font-display text-[28px] font-medium italic leading-tight">
              {heading}
            </h1>
            {!user && mode !== "reset" && <p className="text-xs text-muted-foreground lg:hidden">{t("subtitle")}</p>}
          </header>

          {!info && <Skeleton className="h-64" />}

          {/* ---- Đặt mật khẩu mới (mở từ link "Quên mật khẩu" trong email) ---- */}
          {info && mode === "reset" && (
            user && sb ? (
              <form className="flex flex-col gap-2.5" onSubmit={(e) => { e.preventDefault(); submitReset(); }}>
                <p className="text-center text-xs text-muted-foreground">{t("resetSubtitle", { email: user.email ?? "" })}</p>
                <PasswordField value={password} onChange={setPassword} placeholder={t("newPassword")} label={t("newPassword")} autoComplete="new-password" show={showPw} onToggle={() => setShowPw((v) => !v)} toggleLabels={[t("showPassword"), t("hidePassword")]} />
                <PasswordField value={confirm} onChange={setConfirm} placeholder={t("confirmPassword")} label={t("confirmPassword")} autoComplete="new-password" show={showPw} />
                <Button type="submit" size="lg" disabled={busy} className="mt-1 w-full">
                  {t("resetButton")}
                  <ArrowRight />
                </Button>
              </form>
            ) : (
              <div className="flex flex-col gap-3">
                <p className="glass-pill rounded-2xl px-4 py-3 text-center text-sm text-muted-foreground">{t("resetNeedsLink")}</p>
                <Button variant="outline" size="lg" className="w-full" onClick={() => switchMode("signin")}>
                  {t("backToSignIn")}
                </Button>
              </div>
            )
          )}

          {/* ---- Đã đăng nhập (mở /login khi đang có phiên) ---- */}
          {info && mode !== "reset" && user && (
            <div className="flex flex-col gap-3">
              <p className="text-center text-sm text-muted-foreground">{t("signedInAs", { email: user.email ?? user.name ?? "" })}</p>
              <Link href={nextPath} className={cn(buttonVariants({ size: "lg" }), "w-full")}>
                {t("continue")}
                <ArrowRight />
              </Link>
              <Button variant="outline" size="lg" disabled={busy} className="w-full" onClick={() => void signOut()}>
                <LogOut />
                {t("signOut")}
              </Button>
            </div>
          )}

          {info?.auth === "supabase" && sb && mode !== "reset" && !user && (
            <>
              <ModeSwitch mode={mode === "signup" ? "signup" : "signin"} onChange={switchMode} labels={{ signin: t("signIn"), signup: t("signUp") }} />
              <Button
                variant="outline"
                size="lg"
                disabled={busy}
                className="w-full"
                onClick={() => run(async () => {
                  const { error } = await sb.auth.signInWithOAuth({ provider: "google", options: { redirectTo: callback(nextPath) } });
                  if (error) throw error;
                })}
              >
                <GoogleMark />
                {t("google")}
              </Button>
              <Divider label={t("or")} />
              <form className="flex flex-col gap-2.5" onSubmit={(e) => { e.preventDefault(); submitPassword(); }}>
                <Field icon={<Mail />}>
                  <Input type="email" required autoComplete="email" placeholder={t("email")} aria-label={t("email")} value={email} onChange={(e) => setEmail(e.target.value)} className="pl-11" />
                </Field>
                <PasswordField
                  value={password}
                  onChange={setPassword}
                  placeholder={mode === "signin" ? t("password") : t("passwordNew")}
                  label={t("password")}
                  autoComplete={mode === "signin" ? "current-password" : "new-password"}
                  show={showPw}
                  onToggle={() => setShowPw((v) => !v)}
                  toggleLabels={[t("showPassword"), t("hidePassword")]}
                />
                <Button type="submit" size="lg" disabled={busy} className="mt-1 w-full">
                  {mode === "signin" ? t("signIn") : t("signUp")}
                  <ArrowRight />
                </Button>
                {mode === "signin" && (
                  <button
                    type="button"
                    disabled={busy || !email}
                    className="self-center text-xs font-medium text-muted-foreground underline-offset-4 hover:text-foreground hover:underline disabled:opacity-50"
                    onClick={() => run(async () => {
                      const { error } = await sb.auth.resetPasswordForEmail(email, { redirectTo: callback(RESET_PATH) });
                      if (error) throw error;
                      setMsg({ ok: true, text: t("checkEmailReset") });
                    })}
                    title={!email ? t("forgotHint") : undefined}
                  >
                    {t("forgot")}
                  </button>
                )}
              </form>
            </>
          )}

          {info?.auth === "dev" && mode !== "reset" && !user && (
            <form
              className="flex flex-col gap-2.5"
              onSubmit={(e) => {
                e.preventDefault();
                void run(async () => {
                  await api("/api/dev-login", { method: "POST", json: { email } });
                  await after();
                });
              }}
            >
              <div className="rounded-2xl border border-dashed border-warning/60 bg-warning/5 px-3.5 py-2.5">
                <p className="eyebrow-label text-warning">{t("devTitle")}</p>
                <p className="mt-1 text-xs text-muted-foreground">{t("devHint")}</p>
              </div>
              <Field icon={<Mail />}>
                <Input type="email" required placeholder={t("email")} aria-label={t("email")} value={email} onChange={(e) => setEmail(e.target.value)} className="pl-11" />
              </Field>
              <Button type="submit" size="lg" disabled={busy} className="w-full">
                {t("devButton")}
                <ArrowRight />
              </Button>
            </form>
          )}

          {info?.auth === "none" && !user && <p className="glass-pill rounded-2xl px-4 py-3 text-center text-sm text-muted-foreground">{t("unavailable")}</p>}
          {msg && (
            <div className={cn("flex flex-col gap-2 rounded-2xl px-3.5 py-2.5 text-sm", msg.ok ? "bg-success/10 text-success" : "bg-destructive/10 text-destructive")} role={msg.ok ? "status" : "alert"}>
              <p>{msg.text}</p>
              {pendingEmail && sb && (
                <button type="button" disabled={busy} onClick={resend} className="self-start text-xs font-semibold underline underline-offset-4 disabled:opacity-50">
                  {t("resend")}
                </button>
              )}
            </div>
          )}

          {!user && (
            <footer className="flex flex-col items-center gap-1 border-t border-border pt-4 text-center">
              <Link href="/" className="text-xs font-semibold text-foreground underline-offset-4 hover:underline">
                {t("guest")} →
              </Link>
              <p className="text-[11px] text-muted-foreground">{t("guestHint")}</p>
            </footer>
          )}
        </section>
      </div>
    </main>
  );
}

/** Ô mật khẩu có nút hiện/ẩn (nút chỉ gắn ở ô đầu khi có 2 ô — 2 ô dùng chung trạng thái hiện/ẩn). */
function PasswordField(props: {
  value: string;
  onChange: (v: string) => void;
  placeholder: string;
  label: string;
  autoComplete: string;
  show: boolean;
  onToggle?: () => void;
  toggleLabels?: [string, string];
}) {
  return (
    <Field icon={<Lock />}>
      <Input
        type={props.show ? "text" : "password"}
        required
        minLength={8}
        autoComplete={props.autoComplete}
        placeholder={props.placeholder}
        aria-label={props.label}
        value={props.value}
        onChange={(e) => props.onChange(e.target.value)}
        className="px-11"
      />
      {props.onToggle && props.toggleLabels && (
        <button
          type="button"
          onClick={props.onToggle}
          className="absolute right-3 top-1/2 grid size-7 -translate-y-1/2 place-items-center rounded-full text-muted-foreground hover:text-foreground"
          aria-label={props.show ? props.toggleLabels[1] : props.toggleLabels[0]}
          aria-pressed={props.show}
        >
          {props.show ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
        </button>
      )}
    </Field>
  );
}

/** Công tắc 2 nấc kiểu side-switch "Trước | Sau" của Studio, viên kính trượt giữa 2 nấc. */
type SwitchMode = Exclude<Mode, "reset">;
function ModeSwitch({ mode, onChange, labels }: { mode: SwitchMode; onChange: (m: SwitchMode) => void; labels: Record<SwitchMode, string> }) {
  return (
    <div className="relative grid grid-cols-2 rounded-full bg-muted p-1 shadow-[inset_0_1px_3px_rgba(20,34,28,0.1)]" role="tablist">
      <span
        className="glass-strong absolute inset-y-1 left-1 w-[calc(50%-4px)] rounded-full transition-transform duration-500 ease-[cubic-bezier(0.34,1.32,0.5,1)]"
        style={{ transform: mode === "signup" ? "translateX(100%)" : "translateX(0)" }}
        aria-hidden
      />
      {(["signin", "signup"] as const).map((m) => (
        <button
          key={m}
          type="button"
          role="tab"
          aria-selected={mode === m}
          onClick={() => onChange(m)}
          className={cn("relative z-10 h-8 rounded-full font-mono text-[10.5px] uppercase tracking-wider transition-colors", mode === m ? "text-foreground" : "text-muted-foreground hover:text-foreground")}
        >
          {labels[m]}
        </button>
      ))}
    </div>
  );
}

function Field({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <div className="relative [&>svg]:pointer-events-none [&>svg]:absolute [&>svg]:left-4 [&>svg]:top-1/2 [&>svg]:z-10 [&>svg]:size-4 [&>svg]:-translate-y-1/2 [&>svg]:text-muted-foreground">
      {icon}
      {children}
    </div>
  );
}

function Divider({ label }: { label: string }) {
  return (
    <div className="flex items-center gap-3" role="separator">
      <span className="h-px flex-1 bg-border" />
      <span className="eyebrow-label text-[9px]">{label}</span>
      <span className="h-px flex-1 bg-border" />
    </div>
  );
}

function Perk({ icon, text, delay }: { icon: ReactNode; text: string; delay: number }) {
  return (
    <li className="glass-pill animate-glass-rise flex items-center gap-3 self-start rounded-full py-2 pl-2 pr-4 text-sm" style={{ animationDelay: `${delay}ms` }}>
      <span className="grid size-7 place-items-center rounded-full bg-secondary text-foreground [&>svg]:size-3.5">{icon}</span>
      {text}
    </li>
  );
}

/** Logo "G" nhiều màu theo hướng dẫn nút đăng nhập của Google. */
function GoogleMark() {
  return (
    <svg viewBox="0 0 48 48" aria-hidden className="size-4">
      <path fill="#EA4335" d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z" />
      <path fill="#4285F4" d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z" />
      <path fill="#FBBC05" d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z" />
      <path fill="#34A853" d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z" />
    </svg>
  );
}
