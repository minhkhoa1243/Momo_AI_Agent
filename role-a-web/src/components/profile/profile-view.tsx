"use client";
/**
 * Hồ sơ + onboarding 3 câu (A8): vóc dáng (giới tính + size hoặc chiều cao/cân nặng), phong cách, ngân sách & sàn.
 * User: lưu bảng profiles (agent của B đọc bằng tool get_user_profile). Khách: lưu trên trình duyệt.
 * KHÔNG hiển thị BMI hay nhãn vóc dáng (Overview §4.2) — chỉ module C dùng để chọn hình nhân.
 */
import { Check } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRouter } from "next/navigation";
import { useEffect, useState, useSyncExternalStore } from "react";
import { Button } from "@/components/ui/button";
import { Chip, Input, Skeleton } from "@/components/ui/misc";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { useLastChatPath } from "@/lib/chat-route";
import { SOURCES } from "@/lib/contracts/product";
import { guestStore } from "@/lib/guest-store";
import { UserPreferencesSchema } from "@/lib/contracts/profile";
import { EMPTY_PROFILE, type Profile } from "@/lib/store/types";

const STYLES = ["casual", "street", "smart_casual", "formal", "sporty", "minimal"] as const;
const SIZES = ["S", "M", "L", "XL"] as const;
const noop = () => () => {};

export function ProfileView() {
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  const { info } = useViewer();
  return (
    <div className="flex flex-col px-4 py-8">
      {mounted && info ? <ProfileForm isUser={info.viewer.kind === "user"} /> : <Skeleton className="surface mx-auto h-96 w-full max-w-xl rounded-[32px]" />}
    </div>
  );
}

function ProfileForm({ isUser }: { isUser: boolean }) {
  const t = useTranslations("profile");
  const chatPath = useLastChatPath();
  const ts = useTranslations("sources");
  const router = useRouter();
  const [p, setP] = useState<Profile>(() => ({ ...EMPTY_PROFILE, ...(isUser ? {} : guestStore.getProfile()) }));
  const [likedColors, setLikedColors] = useState((p.liked_colors ?? []).join(", "));
  const [avoidedColors, setAvoidedColors] = useState((p.avoided_colors ?? []).join(", "));
  const [loading, setLoading] = useState(isUser);
  const [saved, setSaved] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!isUser) return;
    let alive = true;
    api<Profile>("/api/profile")
      .then((v) => {
        if (!alive) return;
        setP(v);
        setLikedColors((v.liked_colors ?? []).join(", "));
        setAvoidedColors((v.avoided_colors ?? []).join(", "));
        setLoading(false);
      })
      .catch((e) => alive && setErr(String(e)));
    return () => {
      alive = false;
    };
  }, [isUser]);

  const num = (v: string) => (v ? Number(v.replace(/[^\d.]/g, "")) || null : null);
  const toggle = <T extends string>(list: T[], v: T) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

  async function save(done = true) {
    const colors = (text: string) => [...new Set(text.split(",").map((color) => color.trim().toLowerCase()).filter(Boolean))];
    const next = { ...p, liked_colors: colors(likedColors), avoided_colors: colors(avoidedColors), onboarded: done || p.onboarded };
    if (!UserPreferencesSchema.safeParse(next).success) {
      setErr(t("invalidPreferences"));
      return;
    }
    setErr(null);
    try {
      if (isUser) setP(await api<Profile>("/api/profile", { method: "PUT", json: next }));
      else guestStore.saveProfile(next);
      setSaved(true);
      setTimeout(() => router.push(chatPath), 600);
    } catch (e) {
      setErr(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <main className="surface-strong animate-surface-rise mx-auto flex w-full max-w-xl flex-col gap-6 rounded-[32px] p-6 sm:p-8">
      <header>
        <p className="eyebrow-label">{t("eyebrow")}</p>
        <h1 className="mt-1 text-3xl font-bold">{t("title")}</h1>
        <p className="text-sm text-muted-foreground">{t("subtitle")}</p>
        {!isUser && <p className="mt-1 text-xs text-warning">{t("guestNote")}</p>}
      </header>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">{t("q1")}</h2>
        <div className="flex gap-2" role="group" aria-label={t("gender")}>
          {(["male", "female"] as const).map((g) => (
            <Chip key={g} active={p.gender === g} onClick={() => setP({ ...p, gender: p.gender === g ? null : g })}>
              {t(g)}
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t("size")}>
          <span className="w-full text-sm text-muted-foreground">{t("size")}</span>
          {SIZES.map((s) => (
            <Chip key={s} active={p.size === s} onClick={() => setP({ ...p, size: p.size === s ? null : s })}>
              {s}
            </Chip>
          ))}
        </div>
        <div className="grid grid-cols-2 gap-3">
          {(["top_size", "bottom_size"] as const).map((field) => (
            <label key={field} className="text-sm">
              {t(field)}
              <Input className="mt-1 h-9" maxLength={16} value={p[field] ?? ""} onChange={(e) => setP({ ...p, [field]: e.target.value || null })} />
            </label>
          ))}
        </div>
        <div className="flex gap-3">
          <label className="flex-1 text-sm">
            {t("height")}
            <Input inputMode="numeric" className="mt-1 h-9" value={p.height_cm ?? ""} onChange={(e) => setP({ ...p, height_cm: num(e.target.value) })} />
          </label>
          <label className="flex-1 text-sm">
            {t("weight")}
            <Input inputMode="numeric" className="mt-1 h-9" value={p.weight_kg ?? ""} onChange={(e) => setP({ ...p, weight_kg: num(e.target.value) })} />
          </label>
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">{t("q2")}</h2>
        <div className="grid gap-3 sm:grid-cols-2">
          <label className="text-sm">{t("likedColors")}<Input className="mt-1" value={likedColors} onChange={(e) => setLikedColors(e.target.value)} placeholder={t("colorExample")} /></label>
          <label className="text-sm">{t("avoidedColors")}<Input className="mt-1" value={avoidedColors} onChange={(e) => setAvoidedColors(e.target.value)} placeholder={t("colorExample")} /></label>
        </div>
        <div className="flex flex-wrap gap-2">
          {STYLES.map((s) => (
            <Chip key={s} active={p.styles.includes(s)} onClick={() => setP({ ...p, styles: toggle(p.styles, s) })}>
              {t(`styleOptions.${s}`)}
            </Chip>
          ))}
        </div>
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="font-semibold">{t("q3")}</h2>
        <label className="text-sm">
          {t("budget")}
          <Input inputMode="numeric" className="mt-1 h-9" value={p.default_budget ?? ""} onChange={(e) => setP({ ...p, default_budget: num(e.target.value) })} />
        </label>
        <div className="flex flex-wrap gap-2" role="group" aria-label={t("sources")}>
          <span className="w-full text-sm text-muted-foreground">{t("sources")}</span>
          {SOURCES.map((s) => (
            <Chip key={s} active={p.preferred_sources.includes(s)} onClick={() => setP({ ...p, preferred_sources: toggle(p.preferred_sources, s) })}>
              {ts(s)}
            </Chip>
          ))}
        </div>
      </section>

      <p className="rounded-2xl bg-muted p-3.5 text-xs text-muted-foreground">{t("privacy")}</p>
      {err && (
        <p className="text-sm text-destructive" role="alert">
          {err}
        </p>
      )}
      <div className="flex gap-2">
        <Button disabled={loading || saved} onClick={() => void save(true)}>{saved ? <Check /> : null}{saved ? t("saved") : t("save")}</Button>
        {!p.onboarded && (
          <Button variant="ghost" onClick={() => router.push(chatPath)}>
            {t("skip")}
          </Button>
        )}
      </div>
    </main>
  );
}
