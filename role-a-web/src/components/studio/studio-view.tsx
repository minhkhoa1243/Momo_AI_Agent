"use client";
/**
 * Studio outfit (A9) — luồng Overview §4.1, nói chuyện với module của C qua /api/outfit/*.
 *
 *   ảnh mẫu ─(upload)─► decompose ─► chip món (bấm để khóa) ─► compose/shuffle (3 combo)
 *   ─► chọn combo ─► mannequins/match (theo hồ sơ) ─► render (202) ─► hỏi lại mỗi 2s ─► ảnh | flat-lay dự phòng
 *
 * Bắt đầu từ thẻ sản phẩm ("Phối đồ với món này"): sản phẩm đó được khóa sẵn (C hỗ trợ item.product).
 */
import { ExternalLink, Loader2, Lock, RefreshCw, Shuffle, Unlock, Upload } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { AppHeader } from "@/components/app-header";
import { Button, buttonVariants } from "@/components/ui/button";
import { Chip, Input, Skeleton } from "@/components/ui/misc";
import { useViewer } from "@/hooks/use-viewer";
import { ApiCallError, api } from "@/lib/api-client";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";
import { renderStepKey, type Combo, type ComposeResponse, type DecomposeResponse, type GarmentItem, type Mannequin, type Occasion, type RenderJob } from "@/lib/contracts/outfit";
import { buyUrl, type Category, type ProductCard } from "@/lib/contracts/product";
import { guestStore } from "@/lib/guest-store";
import type { Profile } from "@/lib/store/types";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import { cn, formatVnd } from "@/lib/utils";

const MAX_BYTES = 5 * 1024 * 1024;
const POLL_MS = 2000;
const POLL_MAX = 45; // 45 lần × 2 giây = 90 giây thì thôi hỏi
const OCCASIONS: (Occasion | "any")[] = ["any", "casual", "work", "date", "party", "sport"];
const COMPANIONS: Record<Category, Category[]> = {
  outerwear: ["tops", "bottoms", "shoes"],
  tops: ["bottoms", "shoes"],
  bottoms: ["tops", "shoes"],
  dresses: ["shoes", "bags"],
  shoes: ["tops", "bottoms"],
  bags: ["tops", "bottoms", "shoes"],
  accessories: ["tops", "bottoms", "shoes"],
};

const noop = () => () => {};

export function StudioView() {
  // Đọc sessionStorage/localStorage → chỉ render phần chính sau khi mount (tránh lệch HTML server/client)
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  return (
    <div className="flex min-h-dvh flex-col">
      <AppHeader />
      {mounted ? <Studio /> : <Skeleton className="m-4 h-96" />}
    </div>
  );
}

function seedItems(): { items: GarmentItem[]; seeded: boolean } {
  if (!new URLSearchParams(window.location.search).has("seed")) return { items: [], seeded: false };
  try {
    const p = JSON.parse(sessionStorage.getItem(STUDIO_SEED_KEY) ?? "null") as ProductCard | null;
    if (!p?.category) return { items: [], seeded: false };
    const cat = p.category as Category;
    const g = p.attributes?.gender;
    const gender = g === "male" || g === "female" || g === "unisex" ? g : null;
    const locked: GarmentItem = {
      id: `${cat}_0`, category: cat, locked: true, image_url: p.images[0] ?? null, color: (p.attributes?.color as string) ?? null,
      product: { id: p.id, source: p.source, title: p.title, brand: p.brand, category: cat, gender, price: p.price, url: p.url, affiliate_url: p.affiliate_url, images: p.images, attributes: p.attributes ?? {} },
    };
    const rest = (COMPANIONS[cat] ?? []).map((c, i) => ({ id: `${c}_${i + 1}`, category: c, locked: false }) as GarmentItem);
    return { items: [locked, ...rest], seeded: true };
  } catch {
    return { items: [], seeded: false };
  }
}

function Studio() {
  const t = useTranslations("studio");
  const tc = useTranslations("categories");
  const ta = useTranslations("app");
  const { info } = useViewer();
  const initial = useState(seedItems)[0];
  const [preview, setPreview] = useState<string | null>(null);
  const [items, setItems] = useState<GarmentItem[]>(initial.items);
  const [budget, setBudget] = useState<string>("");
  const [occasion, setOccasion] = useState<Occasion | "any">("any");
  const [combos, setCombos] = useState<Combo[]>([]);
  const [seed, setSeed] = useState(1);
  const [chosen, setChosen] = useState<Combo | null>(null);
  const [mannequin, setMannequin] = useState<Mannequin | null>(null);
  const [job, setJob] = useState<RenderJob | null>(null);
  const [busy, setBusy] = useState<null | "upload" | "decompose" | "compose" | "render">(null);
  const [error, setError] = useState<{ message: string; quota?: boolean } | null>(null);
  const polls = useRef(0);

  const fail = (e: unknown) =>
    setError({ message: e instanceof Error ? e.message : String(e), quota: e instanceof ApiCallError && e.status === 429 });

  async function onFile(file: File) {
    setError(null);
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > MAX_BYTES) {
      setError({ message: t("uploadHint") });
      return;
    }
    setPreview(URL.createObjectURL(file));
    setCombos([]);
    setChosen(null);
    setJob(null);
    try {
      setBusy("upload");
      const imageUrl = await uploadImage(file);
      setBusy("decompose");
      const res = await api<DecomposeResponse>("/api/outfit/decompose", { method: "POST", json: { image_url: imageUrl, gender: await genderHint() } });
      setItems(res.items.map((i) => ({ ...i, locked: false })));
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  async function compose(nextSeed: number) {
    setError(null);
    setBusy("compose");
    setChosen(null);
    setJob(null);
    try {
      const res = await api<ComposeResponse>("/api/outfit/compose", {
        method: "POST",
        json: {
          items,
          constraints: { budget: budget ? Number(budget) : null, occasion: occasion === "any" ? null : occasion },
          gender: await genderHint(),
          num_combos: 3,
          seed: nextSeed,
        },
      });
      setCombos(res.combos);
      setSeed(nextSeed);
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  async function startRender(combo: Combo) {
    setError(null);
    setChosen(combo);
    setJob(null);
    setBusy("render");
    try {
      const p = await loadProfile();
      const q = new URLSearchParams();
      if (p.gender) q.set("gender", p.gender);
      if (p.height_cm) q.set("height_cm", String(p.height_cm));
      if (p.weight_kg) q.set("weight_kg", String(p.weight_kg));
      if (p.size) q.set("size", p.size);
      const m = await api<Mannequin>(`/api/outfit/mannequins/match?${q}`);
      setMannequin(m);
      // Gửi kèm combo đầy đủ: không phụ thuộc combo còn trong store của C (TTL 2 giờ / nhiều worker)
      const started = await api<RenderJob>("/api/outfit/render", { method: "POST", json: { combo_id: combo.id, combo, mannequin_id: m.id } });
      polls.current = 0;
      setJob(started);
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  // Hỏi lại trạng thái render mỗi 2 giây cho tới done/failed (C trả 202 + render_id)
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed") return;
    const id = setTimeout(async () => {
      if (++polls.current > POLL_MAX) {
        setJob({ ...job, status: "failed", error: "timeout" });
        return;
      }
      try {
        setJob(await api<RenderJob>(`/api/outfit/render/${job.render_id}`, { cache: "no-store" }));
      } catch (e) {
        setJob({ ...job, status: "failed", error: e instanceof Error ? e.message : String(e) });
      }
    }, POLL_MS);
    return () => clearTimeout(id);
  }, [job]);

  const toggleLock = (id: string) => setItems((list) => list.map((i) => (i.id === id ? { ...i, locked: !i.locked } : i)));
  const flatlay = chosen?.flatlay_url ?? job?.fallback_flatlay_url ?? null;

  return (
    <main className="mx-auto flex w-full max-w-5xl flex-col gap-6 p-3 sm:p-4">
      <header>
        <h1 className="text-xl font-semibold">{t("title")}</h1>
        <p className="text-sm text-muted-foreground">{t("subtitle")}</p>
      </header>

      {/* 1. Ảnh mẫu */}
      <section className="flex flex-col gap-3 sm:flex-row sm:items-start">
        <label className={cn(buttonVariants({ variant: "outline" }), "cursor-pointer self-start")}>
          <Upload /> {t("upload")}
          <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e) => e.target.files?.[0] && void onFile(e.target.files[0])} />
        </label>
        <p className="text-xs text-muted-foreground sm:pt-3">{initial.seeded && !preview ? t("seeded") : t("uploadHint")}</p>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        {preview && <img src={preview} alt="" className="max-h-64 w-auto rounded-xl border border-border object-contain" />}
      </section>

      {(busy === "upload" || busy === "decompose") && (
        <p className="inline-flex items-center gap-2 text-sm text-muted-foreground">
          <Loader2 className="size-4 animate-spin" /> {t("analyzing")}
        </p>
      )}

      {/* 2. Món đồ + ràng buộc */}
      {items.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-sm font-medium">{t("items")}</h2>
          <div className="flex flex-wrap gap-2">
            {items.map((i) => (
              <Chip key={i.id} active={i.locked} onClick={() => toggleLock(i.id)}>
                {i.locked ? <Lock className="size-3" /> : <Unlock className="size-3" />}
                {tc(i.category)}
                {i.color ? ` · ${i.color}` : ""}
                {i.product ? ` · ${i.product.title.slice(0, 24)}` : ""}
              </Chip>
            ))}
          </div>
          <div className="flex flex-wrap items-end gap-3">
            <label className="text-sm">
              {t("budget")}
              <Input inputMode="numeric" className="mt-1 h-9 w-44" value={budget} onChange={(e) => setBudget(e.target.value.replace(/\D/g, ""))} placeholder="1200000" />
            </label>
            <label className="text-sm">
              {t("occasion")}
              <select className="mt-1 block h-9 rounded-lg border border-input bg-background px-2" value={occasion} onChange={(e) => setOccasion(e.target.value as Occasion | "any")}>
                {OCCASIONS.map((o) => (
                  <option key={o} value={o}>
                    {t(`occasions.${o}`)}
                  </option>
                ))}
              </select>
            </label>
            <Button onClick={() => void compose(combos.length ? seed + 1 : seed)} disabled={busy !== null || items.every((i) => i.locked)}>
              {busy === "compose" ? <Loader2 className="animate-spin" /> : <Shuffle />}
              {combos.length ? t("reshuffle") : t("shuffle")}
            </Button>
          </div>
        </section>
      )}

      {/* 3. Combo */}
      {combos.length > 0 && (
        <section className="flex flex-col gap-3">
          <h2 className="text-sm font-medium">{t("combos")}</h2>
          <div className="grid gap-3 sm:grid-cols-3">
            {combos.map((c) => (
              <button
                key={c.id}
                type="button"
                onClick={() => void startRender(c)}
                disabled={busy !== null}
                className={cn("flex flex-col gap-2 rounded-xl border p-3 text-left hover:bg-accent", chosen?.id === c.id ? "border-ring ring-2 ring-ring" : "border-border")}
              >
                <ComboImage combo={c} />
                <p className="text-xs text-muted-foreground">{c.reason}</p>
                <p className="text-sm font-semibold">
                  {t("total", { total: formatVnd(c.total_price) })}
                  {!c.within_budget && <span className="ml-2 text-xs text-warning">{t("overBudget")}</span>}
                </p>
                <span className={cn(buttonVariants({ size: "sm" }), "self-start")}>{t("render")}</span>
              </button>
            ))}
          </div>
        </section>
      )}

      {/* 4. Render + danh sách mua */}
      {chosen && (
        <section className="grid gap-4 sm:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
          <div className="flex flex-col gap-2">
            {mannequin && <p className="text-xs text-muted-foreground">{t("mannequin", { id: mannequin.id })}</p>}
            {(!job || job.status === "queued" || job.status === "running") && (
              <div className="flex aspect-[2/3] flex-col items-center justify-center gap-2 rounded-xl border border-dashed border-border bg-muted text-sm text-muted-foreground" aria-live="polite">
                <Loader2 className="size-6 animate-spin" />
                {t(`steps.${renderStepKey(job?.step ?? "queued")}`)}
              </div>
            )}
            {job?.status === "done" && job.image_url && (
              <figure>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img src={job.image_url} alt="" className="w-full rounded-xl border border-border" />
                <figcaption className="mt-1 text-[11px] text-muted-foreground">{job.ai_label}</figcaption>
              </figure>
            )}
            {job?.status === "failed" && (
              <div className="flex flex-col gap-2">
                <p className="text-sm text-warning">{t("fallback")}</p>
                {flatlay ? (
                  // eslint-disable-next-line @next/next/no-img-element
                  <img src={flatlay} alt="" className="w-full rounded-xl border border-border" />
                ) : (
                  <ComboImage combo={chosen} />
                )}
                <Button variant="outline" size="sm" onClick={() => void startRender(chosen)} className="self-start">
                  <RefreshCw /> {t("render")}
                </Button>
              </div>
            )}
          </div>
          <BuyList combo={chosen} />
        </section>
      )}

      {error && (
        <div className="rounded-xl border border-destructive/40 bg-destructive/5 p-3 text-sm" role="alert">
          {error.message}
          {error.quota && (
            <Link href="/login" className={cn(buttonVariants({ size: "sm" }), "ml-3")}>
              {ta("login")}
            </Link>
          )}
        </div>
      )}
      {!info && <Skeleton className="h-4 w-32" />}
    </main>
  );
}

function ComboImage({ combo }: { combo: Combo }) {
  if (combo.flatlay_url) {
    // eslint-disable-next-line @next/next/no-img-element
    return <img src={combo.flatlay_url} alt="" className="aspect-square w-full rounded-lg bg-muted object-contain" />;
  }
  // Chưa có flat-lay (mock) → lưới ảnh từng món
  return (
    <div className="grid aspect-square grid-cols-2 gap-1 rounded-lg bg-muted p-1">
      {combo.items.map((i) => {
        const src = i.product?.images?.[0] ?? i.source_item?.image_url;
        // eslint-disable-next-line @next/next/no-img-element
        return src ? <img key={i.slot} src={src} alt={i.slot} className="size-full rounded object-cover" /> : <div key={i.slot} className="rounded bg-background" />;
      })}
    </div>
  );
}

function BuyList({ combo }: { combo: Combo }) {
  const t = useTranslations("studio");
  const tc = useTranslations("categories");
  return (
    <div className="flex flex-col gap-2 rounded-xl border border-border p-3">
      <h3 className="text-sm font-semibold">{t("buyList")}</h3>
      <ul className="flex flex-col gap-2">
        {combo.items.map((i) => (
          <li key={i.slot} className="flex items-center justify-between gap-2 text-sm">
            <span className="min-w-0 truncate">
              <span className="text-muted-foreground">{tc(i.slot)}:</span> {i.product?.title ?? t("kept")}
            </span>
            {i.owned ? (
              <span className="text-xs text-muted-foreground">{t("owned")}</span>
            ) : i.product ? (
              <a href={buyUrl({ url: i.product.url ?? "#", affiliate_url: i.product.affiliate_url })} target="_blank" rel="noopener noreferrer sponsored" className={buttonVariants({ size: "sm", variant: "outline" })}>
                {formatVnd(i.product.price)} <ExternalLink />
              </a>
            ) : (
              <span className="text-xs text-muted-foreground">{t("kept")}</span>
            )}
          </li>
        ))}
      </ul>
      <p className="border-t border-border pt-2 text-sm font-semibold">{t("total", { total: formatVnd(combo.total_price) })}</p>
      <p className="text-[11px] text-muted-foreground">{t("reasons")}: {combo.reason}</p>
    </div>
  );
}

async function loadProfile(): Promise<Partial<Profile>> {
  try {
    return await api<Profile>("/api/profile");
  } catch {
    return guestStore.getProfile();
  }
}

async function genderHint(): Promise<string | null> {
  return (await loadProfile()).gender ?? null;
}

/** Upload: Supabase signed URL nếu có; không thì data URL (chỉ dùng được khi chạy local — Vercel giới hạn body). */
async function uploadImage(file: File): Promise<string> {
  try {
    const signed = await api<{ path: string; token: string; readUrl: string }>("/api/upload", { method: "POST", json: { contentType: file.type, size: file.size } });
    const sb = createSupabaseBrowser();
    if (!sb) throw new Error("no supabase client");
    const up = await sb.storage.from("user-uploads").uploadToSignedUrl(signed.path, signed.token, file, { contentType: file.type });
    if (up.error) throw up.error;
    return signed.readUrl;
  } catch (e) {
    if (e instanceof ApiCallError && e.status !== 501) throw e;
    return await new Promise<string>((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result));
      r.onerror = () => reject(r.error);
      r.readAsDataURL(file);
    });
  }
}
