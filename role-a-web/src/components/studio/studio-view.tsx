"use client";
/**
 * Studio outfit (A9) — luồng Overview §4.1, nói chuyện với module của C qua /api/outfit/*.
 *
 *   ảnh mẫu ─(upload)─► decompose ─► món (bấm để khóa) ─► compose/shuffle (3 combo)
 *   ─► bảng phối đồ (hover = link mua) ─► mannequins/match (theo hồ sơ) ─► render (202) ─► hỏi lại mỗi 2s
 *   ─► ảnh trên hình nhân | flat-lay dự phòng ─► Lưu outfit (/api/outfits → Supabase)
 *
 * Bố cục (máy tính): sidebar | bảng phối đồ (khung dọc, viền gradient, nút shuffle tròn) | ảnh tham chiếu,
 * nhận xét của trợ lý, hộp chat ("đi làm, dưới 1 triệu"). Điện thoại: xếp dọc, sidebar thành ngăn kéo.
 * Bắt đầu từ thẻ sản phẩm ("Phối đồ với món này"): sản phẩm đó được khóa sẵn (C hỗ trợ item.product).
 */
import { Bookmark, BookmarkCheck, Download, ImageUp, Loader2, Lock, SendHorizontal, Shirt, Shuffle, Sparkles, Unlock, X } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { AppHeader } from "@/components/app-header";
import { buttonVariants } from "@/components/ui/button";
import { Chip, Skeleton } from "@/components/ui/misc";
import { useViewer } from "@/hooks/use-viewer";
import { ApiCallError, api } from "@/lib/api-client";
import { createSupabaseBrowser } from "@/lib/auth/supabase-browser";
import { renderStepKey, type Combo, type ComposeResponse, type DecomposeResponse, type GarmentItem, type Mannequin, type Occasion, type RenderJob } from "@/lib/contracts/outfit";
import { buyUrl, type Category, type ProductCard } from "@/lib/contracts/product";
import { guestStore } from "@/lib/guest-store";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import type { Profile, SavedOutfit } from "@/lib/store/types";
import { parseStudioPrompt } from "@/lib/studio-prompt";
import { cn, formatVnd } from "@/lib/utils";
import { piecesFromCombo, piecesFromItems, type BoardPiece } from "@/lib/studio-board";
import { Lookbook } from "./lookbook";
import { StudioSidebar } from "./studio-sidebar";

const MAX_BYTES = 5 * 1024 * 1024;
const POLL_MS = 2000;
const POLL_MAX = 45; // 45 lần × 2 giây = 90 giây thì thôi hỏi
const OCCASIONS: Occasion[] = ["casual", "work", "date", "party", "sport"];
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
  return mounted ? <Studio /> : <Skeleton className="m-4 h-96" />;
}

interface Seed {
  items: GarmentItem[];
  reference: string | null;
  seeded: boolean;
}

function seedItems(): Seed {
  const none = { items: [], reference: null, seeded: false };
  if (!new URLSearchParams(window.location.search).has("seed")) return none;
  try {
    const p = JSON.parse(sessionStorage.getItem(STUDIO_SEED_KEY) ?? "null") as ProductCard | null;
    if (!p?.category) return none;
    const cat = p.category as Category;
    const g = p.attributes?.gender;
    const gender = g === "male" || g === "female" || g === "unisex" ? g : null;
    const locked: GarmentItem = {
      id: `${cat}_0`, category: cat, locked: true, image_url: p.images[0] ?? null, color: (p.attributes?.color as string) ?? null,
      product: { id: p.id, source: p.source, title: p.title, brand: p.brand, category: cat, gender, price: p.price, url: p.url, affiliate_url: p.affiliate_url, images: p.images, attributes: p.attributes ?? {} },
    };
    const rest = (COMPANIONS[cat] ?? []).map((c, i) => ({ id: `${c}_${i + 1}`, category: c, locked: false }) as GarmentItem);
    return { items: [locked, ...rest], reference: p.images[0] ?? null, seeded: true };
  } catch {
    return none;
  }
}

type Busy = null | "upload" | "decompose" | "compose" | "render" | "save";
type Note = { kind: "info" | "error"; text: string; quota?: boolean } | null;

function Studio() {
  const t = useTranslations("studio");
  const ta = useTranslations("app");
  const tc = useTranslations("categories");
  const { info } = useViewer();
  const isUser = info?.viewer.kind === "user";
  const initial = useState(seedItems)[0];

  const [reference, setReference] = useState<string | null>(initial.reference);
  const [uploadedUrl, setUploadedUrl] = useState<string | null>(null);
  const [items, setItems] = useState<GarmentItem[]>(initial.items);
  const [budget, setBudget] = useState<number | null>(null);
  const [occasion, setOccasion] = useState<Occasion | null>(null);
  const [combos, setCombos] = useState<Combo[]>([]);
  const [relaxed, setRelaxed] = useState<string[]>([]);
  const [active, setActive] = useState(0);
  const [seed, setSeed] = useState(1);
  const [view, setView] = useState<"board" | "mannequin">("board");
  const [mannequin, setMannequin] = useState<Mannequin | null>(null);
  const [job, setJob] = useState<RenderJob | null>(null);
  const [busy, setBusy] = useState<Busy>(null);
  const [note, setNote] = useState<Note>(null);
  const [prompt, setPrompt] = useState("");
  const [saved, setSaved] = useState<SavedOutfit[] | null>(null);
  const [savedId, setSavedId] = useState<string | null>(null);
  const [drawer, setDrawer] = useState(false);
  const polls = useRef(0);

  const combo = combos[active] ?? null;
  const jobForCombo = job && combo && job.combo_id === combo.id ? job : null;

  const fail = (e: unknown) =>
    setNote({ kind: "error", text: e instanceof Error ? e.message : String(e), quota: e instanceof ApiCallError && e.status === 429 });

  // ---------- Outfit đã lưu ----------
  const loadSaved = useCallback(async () => {
    try {
      setSaved((await api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" })).items);
    } catch {
      setSaved([]);
    }
  }, []);
  useEffect(() => {
    // Gọi khi biết là user (đăng nhập/đăng xuất ở tab khác thì vào lại trang)
    if (isUser) void loadSaved(); // eslint-disable-line react-hooks/set-state-in-effect -- tải dữ liệu từ server
  }, [isUser, loadSaved]);

  // ---------- 1. Ảnh mẫu → tách món ----------
  async function onFile(file: File) {
    setNote(null);
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > MAX_BYTES) {
      setNote({ kind: "error", text: t("uploadHint") });
      return;
    }
    setReference(URL.createObjectURL(file));
    setCombos([]);
    setJob(null);
    setSavedId(null);
    setView("board");
    try {
      setBusy("upload");
      const imageUrl = await uploadImage(file);
      setUploadedUrl(imageUrl);
      setBusy("decompose");
      const res = await api<DecomposeResponse>("/api/outfit/decompose", { method: "POST", json: { image_url: imageUrl, gender: await genderHint() } });
      setItems(res.items.map((i) => ({ ...i, locked: false })));
      setNote({ kind: "info", text: t("decomposed", { n: res.items.length }) });
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  // ---------- 2. Shuffle ----------
  async function compose(nextSeed: number, over: { budget?: number | null; occasion?: Occasion | null; items?: GarmentItem[] } = {}) {
    const useItems = over.items ?? items;
    if (!useItems.length) {
      setNote({ kind: "info", text: t("needItems") });
      return;
    }
    if (useItems.every((i) => i.locked)) {
      setNote({ kind: "info", text: t("allLocked") });
      return;
    }
    setNote(null);
    setBusy("compose");
    setSavedId(null);
    try {
      const b = over.budget !== undefined ? over.budget : budget;
      const o = over.occasion !== undefined ? over.occasion : occasion;
      const res = await api<ComposeResponse>("/api/outfit/compose", {
        method: "POST",
        json: { items: useItems, constraints: { budget: b, occasion: o }, gender: await genderHint(), num_combos: 3, seed: nextSeed },
      });
      setCombos(res.combos);
      setRelaxed(res.relaxed_constraints ?? []);
      setActive(0);
      setSeed(nextSeed);
      setView("board");
      if (!res.combos.length) setNote({ kind: "info", text: t("noCombo") });
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }
  const shuffle = () => void compose(combos.length ? seed + 1 : seed);

  // Giữ/bỏ giữ: trên bảng combo → khóa đúng sản phẩm đó cho lần shuffle sau; trước khi có combo → khóa món trong ảnh
  function toggleLock(piece: BoardPiece) {
    if (combo) {
      const ci = combo.items[Number(piece.key.split("_").pop())];
      if (!ci) return;
      const lockNow = !ci.locked;
      setCombos((list) => list.map((c, i) => (i !== active ? c : { ...c, items: c.items.map((x) => (x === ci ? { ...x, locked: lockNow } : x)) })));
      setItems((list) => {
        const idx = list.findIndex((g) => g.category === ci.slot);
        const kept: GarmentItem = lockNow
          ? { id: ci.source_item?.id ?? `${ci.slot}_k`, category: ci.slot, locked: true, color: ci.source_item?.color ?? null, image_url: ci.product?.images?.[0] ?? ci.source_item?.image_url ?? null, product: ci.product ?? null }
          : { ...(ci.source_item ?? { id: `${ci.slot}_u`, category: ci.slot }), locked: false, product: null };
        if (idx < 0) return [...list, kept];
        return list.map((g, i) => (i === idx ? kept : g));
      });
    } else {
      setItems((list) => list.map((i) => (i.id === piece.key ? { ...i, locked: !i.locked } : i)));
    }
  }

  // ---------- 3. Render trên hình nhân ----------
  async function startRender(c: Combo) {
    setNote(null);
    setJob(null);
    setView("mannequin");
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
      const started = await api<RenderJob>("/api/outfit/render", { method: "POST", json: { combo_id: c.id, combo: c, mannequin_id: m.id } });
      polls.current = 0;
      setJob(started);
    } catch (e) {
      fail(e);
      setView("board");
    } finally {
      setBusy(null);
    }
  }

  // Hỏi lại trạng thái render mỗi 2 giây cho tới done/failed (C trả 202 + render_id)
  useEffect(() => {
    if (!job || job.status === "done" || job.status === "failed" || job.render_id === "saved") return;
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

  // ---------- 4. Lưu / mở / xóa outfit ----------
  async function save() {
    if (!combo) return;
    if (!isUser) {
      setNote({ kind: "info", text: t("savedLogin"), quota: true });
      return;
    }
    setBusy("save");
    try {
      const small = (u: string | null | undefined) => (u && (!u.startsWith("data:") || (u.startsWith("data:image/svg") && u.length <= 2048)) ? u : null);
      const renderUrl = jobForCombo?.status === "done" ? small(jobForCombo.image_url) : null;
      const out = await api<SavedOutfit>("/api/outfits", {
        method: "POST",
        json: {
          comboId: combo.id,
          items: combo.items.map((i) => ({ ...i, product: i.product ? { ...i.product, images: i.product.images.map(small).filter(Boolean).slice(0, 4) } : null, source_item: i.source_item ? { id: i.source_item.id, category: i.source_item.category, color: i.source_item.color ?? null, image_url: small(i.source_item.image_url) } : null })),
          totalPrice: Math.round(combo.total_price),
          reason: combo.reason?.slice(0, 500) || null,
          occasion,
          // Ảnh tải lên là ảnh cá nhân + URL ký có hạn 1 giờ → không lưu; ảnh sản phẩm (bắt đầu từ chat) thì lưu
          sourceImageUrl: uploadedUrl ? null : small(reference),
          flatlayUrl: small(combo.flatlay_url),
          renderUrl,
        },
      });
      setSaved((list) => [out, ...(list ?? [])]);
      setSavedId(out.id);
      setNote({ kind: "info", text: t("savedOk") });
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  function openSaved(o: SavedOutfit) {
    const c: Combo = {
      id: o.comboId, items: o.items, total_price: o.totalPrice, within_budget: true,
      score: { color: 0, formality: 0, occasion: 0, total: 0 }, reason: o.reason ?? "", flatlay_url: o.flatlayUrl,
    };
    setCombos([c]);
    setActive(0);
    setRelaxed([]);
    setSavedId(o.id);
    setOccasion(o.occasion);
    setReference(o.sourceImageUrl);
    setUploadedUrl(null);
    setItems(o.items.map((i, n) => (i.locked && i.product ? { id: `${i.slot}_${n}`, category: i.slot, locked: true, product: i.product, image_url: i.product.images?.[0] ?? null } : { id: `${i.slot}_${n}`, category: i.slot, locked: false })));
    setJob(o.renderUrl ? { render_id: "saved", status: "done", step: "done", mannequin_id: "", combo_id: o.comboId, image_url: o.renderUrl, ai_label: t("aiLabel") } : null);
    setView(o.renderUrl ? "mannequin" : "board");
    setNote(null);
    setDrawer(false);
  }

  async function deleteSaved(o: SavedOutfit) {
    if (!window.confirm(t("deleteConfirm"))) return;
    try {
      await api(`/api/outfits/${o.id}`, { method: "DELETE" });
      setSaved((list) => (list ?? []).filter((x) => x.id !== o.id));
      if (savedId === o.id) setSavedId(null);
    } catch (e) {
      fail(e);
    }
  }

  function startOver() {
    setReference(null);
    setUploadedUrl(null);
    setItems([]);
    setCombos([]);
    setJob(null);
    setSavedId(null);
    setBudget(null);
    setOccasion(null);
    setRelaxed([]);
    setNote(null);
    setView("board");
    setDrawer(false);
    window.history.replaceState(null, "", "/studio");
  }

  // ---------- Hộp chat ----------
  function onPrompt(e: FormEvent) {
    e.preventDefault();
    const text = prompt.trim();
    if (!text || busy) return;
    const p = parseStudioPrompt(text);
    if (!p.understood) {
      setNote({ kind: "info", text: t("promptHelp") });
      return;
    }
    const nextBudget = p.clearBudget ? null : (p.budget ?? budget);
    const nextOccasion = p.occasion ?? occasion;
    setBudget(nextBudget);
    setOccasion(nextOccasion);
    setPrompt("");
    void compose(combos.length ? seed + 1 : seed, { budget: nextBudget, occasion: nextOccasion });
  }

  function pickOccasion(o: Occasion) {
    const next = occasion === o ? null : o;
    setOccasion(next);
    if (combos.length) void compose(seed + 1, { occasion: next });
  }

  const pieces = combo ? piecesFromCombo(combo) : piecesFromItems(items);
  const sidebarProps = {
    combos, activeComboId: combo?.id ?? null, onPickCombo: (i: number) => { setActive(i); setView("board"); setDrawer(false); },
    saved: isUser ? saved : [], activeSavedId: savedId, onOpenSaved: openSaved, onDeleteSaved: (o: SavedOutfit) => void deleteSaved(o), onStartOver: startOver,
  };

  return (
    <div className="flex h-dvh overflow-hidden bg-canvas">
      <StudioSidebar {...sidebarProps} className="hidden lg:flex" />

      {/* Điện thoại / tablet: ngăn kéo */}
      {drawer && (
        <div className="fixed inset-0 z-40 flex lg:hidden" role="dialog" aria-modal="true">
          <StudioSidebar {...sidebarProps} className="shadow-2xl" />
          <button type="button" className="flex-1 bg-black/50" aria-label={ta("close")} onClick={() => setDrawer(false)} />
        </div>
      )}

      <div className="flex min-w-0 flex-1 flex-col">
        <div className="lg:hidden">
          <AppHeader onMenu={() => setDrawer(true)} />
        </div>

        <main className="grid min-h-0 flex-1 gap-6 overflow-y-auto p-4 pb-10 sm:p-6 lg:grid-cols-[minmax(0,1fr)_minmax(300px,400px)] lg:gap-10 lg:overflow-hidden lg:p-8">
          {/* ---------- Giữa: bảng phối đồ ---------- */}
          <section className="flex justify-center lg:min-h-0 lg:items-center">
            <div className="relative aspect-[9/16] w-full max-w-[380px] lg:h-full lg:max-h-[860px] lg:w-auto lg:max-w-none">
              <div className="bg-brand-gradient h-full rounded-[28px] p-[3px] shadow-[0_24px_60px_-20px_rgba(112,22,77,0.55)]">
                <div className="relative flex h-full flex-col rounded-[25px] bg-paper text-ink">
                  <BoardHeader
                    occasion={occasion}
                    combos={combos}
                    active={active}
                    onPick={(i) => { setActive(i); setView("board"); }}
                    view={view}
                    onView={setView}
                    hasRender={Boolean(jobForCombo)}
                  />
                  {view === "mannequin" && combo ? (
                    <MannequinView job={jobForCombo} busy={busy === "render"} mannequin={mannequin} flatlay={combo.flatlay_url ?? jobForCombo?.fallback_flatlay_url ?? null} onRetry={() => void startRender(combo)} />
                  ) : pieces.length ? (
                    <Lookbook pieces={pieces} onToggleLock={toggleLock} />
                  ) : (
                    <EmptyBoard busy={busy === "upload" || busy === "decompose"} onFile={(f) => void onFile(f)} />
                  )}
                  {busy === "compose" && (
                    <div className="absolute inset-0 flex items-center justify-center rounded-[25px] bg-paper/70 backdrop-blur-[2px]">
                      <Loader2 className="size-7 animate-spin text-plum" />
                    </div>
                  )}
                </div>
              </div>

              {/* Nút shuffle tròn (quả cầu gradient ở góc dưới trái) */}
              <button
                type="button"
                onClick={shuffle}
                disabled={busy !== null || !items.length}
                aria-label={combos.length ? t("reshuffle") : t("shuffle")}
                title={combos.length ? t("reshuffle") : t("shuffle")}
                className="bg-brand-gradient absolute -bottom-6 left-5 flex size-14 items-center justify-center rounded-full text-white shadow-[0_10px_30px_-6px_rgba(182,70,14,0.7)] ring-4 ring-canvas transition-transform hover:scale-105 active:scale-95 disabled:opacity-50 lg:-left-7 lg:bottom-8"
              >
                {busy === "compose" ? <Loader2 className="size-6 animate-spin" /> : <Shuffle className="size-6" />}
              </button>
            </div>
          </section>

          {/* ---------- Phải: tham chiếu · nhận xét · chat ---------- */}
          <section className="flex flex-col gap-4 pt-4 lg:min-h-0 lg:overflow-y-auto lg:pt-0">
            <Reference src={reference} busy={busy === "upload" || busy === "decompose"} onFile={(f) => void onFile(f)} seeded={initial.seeded && reference === initial.reference} />

            {items.length > 0 && (
              <div className="flex flex-col gap-2">
                <p className="text-xs font-medium text-muted-foreground">{t("items")}</p>
                <div className="flex flex-wrap gap-1.5">
                  {items.map((i) => (
                    <Chip key={i.id} active={i.locked} onClick={() => setItems((list) => list.map((x) => (x.id === i.id ? { ...x, locked: !x.locked } : x)))}>
                      {i.locked ? <Lock className="size-3" /> : <Unlock className="size-3" />}
                      {tc(i.category)}
                      {i.color ? ` · ${i.color}` : ""}
                      {i.product ? ` · ${i.product.title.slice(0, 18)}` : ""}
                    </Chip>
                  ))}
                </div>
              </div>
            )}

            {/* Hộp chữ: trợ lý nhận xét / trạng thái */}
            <div className={cn("rounded-2xl border bg-card p-4 text-sm shadow-sm", note?.kind === "error" ? "border-destructive/40" : "border-border")} aria-live="polite">
              <div className="flex gap-3">
                <span className="bg-brand-gradient mt-0.5 flex size-7 shrink-0 items-center justify-center rounded-full text-white">
                  <Sparkles className="size-3.5" />
                </span>
                <div className="min-w-0 flex-1 space-y-2">
                  {note ? (
                    <p className={note.kind === "error" ? "text-destructive" : ""}>
                      {note.text}
                      {note.quota && !isUser && (
                        <Link href="/login?next=/studio" className={cn(buttonVariants({ size: "sm" }), "ml-2 h-7")}>
                          {ta("login")}
                        </Link>
                      )}
                    </p>
                  ) : busy === "upload" || busy === "decompose" ? (
                    <p className="inline-flex items-center gap-2 text-muted-foreground"><Loader2 className="size-4 animate-spin" /> {t("analyzing")}</p>
                  ) : combo ? (
                    <p>{combo.reason || t("comboN", { n: active + 1 })}</p>
                  ) : (
                    <p className="text-muted-foreground">{initial.seeded ? t("seeded") : t("subtitle")}</p>
                  )}

                  {combo && (
                    <>
                      <p className="font-semibold">
                        {t("total", { total: formatVnd(combo.total_price) })}
                        {!combo.within_budget && <span className="ml-2 text-xs font-medium text-warning">{t("overBudget")}</span>}
                      </p>
                      {relaxed.length > 0 && <p className="text-xs text-warning">{t("relaxed", { list: relaxed.join(", ") })}</p>}
                      <BuyList combo={combo} />
                      <div className="flex flex-wrap gap-2 pt-1">
                        <button type="button" onClick={() => void startRender(combo)} disabled={busy !== null} className={cn(buttonVariants({ size: "sm" }), "bg-brand-gradient")}>
                          {busy === "render" ? <Loader2 className="animate-spin" /> : <Shirt />} {t("render")}
                        </button>
                        <button type="button" onClick={() => void save()} disabled={busy !== null || Boolean(savedId)} className={buttonVariants({ size: "sm", variant: "outline" })}>
                          {busy === "save" ? <Loader2 className="animate-spin" /> : savedId ? <BookmarkCheck /> : <Bookmark />}
                          {savedId ? t("savedDone") : t("save")}
                        </button>
                        {combo.flatlay_url && (
                          <a href={combo.flatlay_url} target="_blank" rel="noopener noreferrer" className={buttonVariants({ size: "sm", variant: "ghost" })}>
                            <Download /> {t("flatlayPng")}
                          </a>
                        )}
                      </div>
                    </>
                  )}
                </div>
              </div>
            </div>

            {/* Hộp chat */}
            <div className="mt-auto flex flex-col gap-2.5 rounded-3xl bg-ink p-3 text-white shadow-lg dark:bg-card dark:ring-1 dark:ring-white/10">
              <div className="flex flex-wrap gap-1.5">
                {OCCASIONS.map((o) => (
                  <button
                    key={o}
                    type="button"
                    onClick={() => pickOccasion(o)}
                    disabled={busy !== null}
                    aria-pressed={occasion === o}
                    className={cn(
                      "h-7 rounded-full border px-2.5 text-xs font-medium transition-colors disabled:opacity-50",
                      occasion === o ? "border-transparent bg-brand-gradient text-white" : "border-white/15 text-white/80 hover:bg-white/10",
                    )}
                  >
                    {t(`occasions.${o}`)}
                  </button>
                ))}
                {budget != null && (
                  <button
                    type="button"
                    onClick={() => { setBudget(null); if (combos.length) void compose(seed + 1, { budget: null }); }}
                    className="inline-flex h-7 items-center gap-1 rounded-full border border-white/15 px-2.5 text-xs font-medium text-white/90 hover:bg-white/10"
                    aria-label={t("clearBudget")}
                  >
                    ≤ {formatVnd(budget)} <X className="size-3" />
                  </button>
                )}
              </div>
              <form onSubmit={onPrompt} className="flex items-center gap-2">
                <input
                  value={prompt}
                  onChange={(e) => setPrompt(e.target.value)}
                  placeholder={t("promptPlaceholder")}
                  aria-label={t("promptPlaceholder")}
                  maxLength={200}
                  className="h-11 min-w-0 flex-1 rounded-2xl bg-white/10 px-4 text-sm text-white outline-none placeholder:text-white/45 focus-visible:ring-2 focus-visible:ring-rust"
                />
                <button
                  type="submit"
                  disabled={!prompt.trim() || busy !== null}
                  aria-label={t("send")}
                  className="bg-brand-gradient flex size-11 shrink-0 items-center justify-center rounded-2xl text-white transition-opacity disabled:opacity-40"
                >
                  <SendHorizontal className="size-4" />
                </button>
              </form>
            </div>
          </section>
        </main>
      </div>
    </div>
  );
}

function BoardHeader({
  occasion, combos, active, onPick, view, onView, hasRender,
}: {
  occasion: Occasion | null;
  combos: Combo[];
  active: number;
  onPick: (i: number) => void;
  view: "board" | "mannequin";
  onView: (v: "board" | "mannequin") => void;
  hasRender: boolean;
}) {
  const t = useTranslations("studio");
  return (
    <div className="flex items-start justify-between gap-2 px-4 pt-4">
      <div className="min-w-0">
        <p className="text-[9px] font-semibold uppercase tracking-[0.25em] text-ink/50">{occasion ? t(`occasions.${occasion}`) : t("boardKicker")}</p>
        <p className="text-xs font-semibold uppercase tracking-[0.18em] text-ink/80">
          {combos.length ? t("comboN", { n: active + 1 }) : t("boardTitle")}
        </p>
        {combos.length > 1 && (
          <div className="mt-1.5 flex gap-1">
            {combos.map((c, i) => (
              <button key={c.id} type="button" onClick={() => onPick(i)} aria-label={t("comboN", { n: i + 1 })} aria-pressed={i === active}
                className={cn("h-1.5 rounded-full transition-all", i === active ? "bg-brand-gradient w-6" : "w-1.5 bg-ink/20 hover:bg-ink/40")} />
            ))}
          </div>
        )}
      </div>
      {hasRender && (
        <div className="flex shrink-0 rounded-full bg-ink/5 p-0.5 text-[11px] font-medium">
          {(["board", "mannequin"] as const).map((v) => (
            <button key={v} type="button" onClick={() => onView(v)} aria-pressed={view === v}
              className={cn("rounded-full px-2.5 py-1 transition-colors", view === v ? "bg-ink text-white" : "text-ink/60 hover:text-ink")}>
              {t(v === "board" ? "viewBoard" : "viewMannequin")}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function EmptyBoard({ busy, onFile }: { busy: boolean; onFile: (f: File) => void }) {
  const t = useTranslations("studio");
  return (
    <div className="flex flex-1 flex-col items-center justify-center gap-3 px-8 text-center">
      {busy ? <Loader2 className="size-8 animate-spin text-plum" /> : <Shirt className="size-10 text-ink/25" strokeWidth={1.25} />}
      <p className="text-sm font-medium text-ink/70">{busy ? t("analyzing") : t("emptyTitle")}</p>
      {!busy && (
        <>
          <p className="text-xs leading-relaxed text-ink/50">{t("emptyHint")}</p>
          <label className="bg-brand-gradient mt-1 inline-flex h-9 cursor-pointer items-center gap-2 rounded-full px-4 text-xs font-semibold text-white shadow-md hover:opacity-90">
            <ImageUp className="size-4" /> {t("upload")}
            <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e) => { if (e.target.files?.[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
          </label>
        </>
      )}
    </div>
  );
}

function MannequinView({ job, busy, mannequin, flatlay, onRetry }: { job: RenderJob | null; busy: boolean; mannequin: Mannequin | null; flatlay: string | null; onRetry: () => void }) {
  const t = useTranslations("studio");
  const working = busy || !job || job.status === "queued" || job.status === "running";
  return (
    <div className="flex min-h-0 flex-1 flex-col items-center justify-center gap-2 px-4 pb-6">
      {working && (
        <div className="flex flex-col items-center gap-2 text-sm text-ink/60">
          <Loader2 className="size-7 animate-spin text-plum" />
          {t(`steps.${renderStepKey(job?.step ?? "queued")}`)}
        </div>
      )}
      {job?.status === "done" && job.image_url && (
        <figure className="flex min-h-0 flex-1 flex-col items-center">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={job.image_url} alt="" className="min-h-0 flex-1 rounded-2xl object-contain" />
          <figcaption className="mt-1 text-center text-[10px] text-ink/50">
            {job.ai_label}
            {mannequin ? ` · ${t("mannequin", { id: mannequin.id })}` : ""}
          </figcaption>
        </figure>
      )}
      {job?.status === "failed" && (
        <div className="flex min-h-0 flex-1 flex-col items-center gap-2">
          <p className="text-center text-xs text-warning">{t("fallback")}</p>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          {flatlay && <img src={flatlay} alt="" className="min-h-0 flex-1 rounded-xl object-contain" />}
          <button type="button" onClick={onRetry} className={buttonVariants({ size: "sm", variant: "outline" })}>
            {t("render")}
          </button>
        </div>
      )}
    </div>
  );
}

function Reference({ src, busy, onFile, seeded }: { src: string | null; busy: boolean; onFile: (f: File) => void; seeded: boolean }) {
  const t = useTranslations("studio");
  const [drag, setDrag] = useState(false);
  const input = (
    <input type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" onChange={(e) => { if (e.target.files?.[0]) onFile(e.target.files[0]); e.target.value = ""; }} />
  );
  const dropProps = {
    onDragOver: (e: React.DragEvent) => { e.preventDefault(); setDrag(true); },
    onDragLeave: () => setDrag(false),
    onDrop: (e: React.DragEvent) => { e.preventDefault(); setDrag(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f); },
  };

  if (!src) {
    return (
      <label {...dropProps} className={cn("flex cursor-pointer flex-col items-center justify-center gap-2 rounded-2xl border-2 border-dashed p-6 text-center transition-colors", drag ? "border-plum bg-secondary" : "border-border bg-card/60 hover:bg-card")}>
        <ImageUp className="size-7 text-plum dark:text-rust" />
        <span className="text-sm font-medium">{t("upload")}</span>
        <span className="text-xs text-muted-foreground">{t("uploadHint")}</span>
        {input}
      </label>
    );
  }
  return (
    <div className="flex items-end justify-end gap-3">
      <p className="hidden flex-1 self-center text-right text-xs text-muted-foreground sm:block">{seeded ? t("referenceSeeded") : t("reference")}</p>
      <div {...dropProps} className={cn("relative rounded-2xl bg-ink p-2 shadow-lg dark:bg-card dark:ring-1 dark:ring-white/10", drag && "ring-2 ring-rust")}>
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={src} alt={t("reference")} className="h-56 w-auto max-w-[220px] rounded-xl bg-white object-contain sm:h-64" />
        {busy && <div className="absolute inset-2 flex items-center justify-center rounded-xl bg-black/40"><Loader2 className="size-6 animate-spin text-white" /></div>}
        <label className="absolute -bottom-3 -left-3 flex cursor-pointer items-center gap-1 rounded-full bg-card px-2.5 py-1 text-[11px] font-medium text-card-foreground shadow-md ring-1 ring-border hover:bg-accent">
          <ImageUp className="size-3.5" /> {t("changeImage")}
          {input}
        </label>
      </div>
    </div>
  );
}

function BuyList({ combo }: { combo: Combo }) {
  const t = useTranslations("studio");
  const tc = useTranslations("categories");
  const buyable = combo.items.filter((i) => i.product && !i.owned);
  return (
    <details className="group rounded-xl bg-muted/60 px-3 py-2 text-xs">
      <summary className="cursor-pointer font-medium marker:text-muted-foreground">{t("buyList")} ({buyable.length})</summary>
      <ul className="mt-2 flex flex-col gap-1.5">
        {combo.items.map((i, n) => (
          <li key={`${i.slot}_${n}`} className="flex items-center justify-between gap-2">
            <span className="min-w-0 truncate"><span className="text-muted-foreground">{tc(i.slot)}:</span> {i.product?.title ?? t("kept")}</span>
            {i.owned ? (
              <span className="text-muted-foreground">{t("owned")}</span>
            ) : i.product ? (
              <a href={buyUrl({ url: i.product.url ?? "#", affiliate_url: i.product.affiliate_url })} target="_blank" rel="noopener noreferrer sponsored" className="shrink-0 font-semibold text-primary underline-offset-2 hover:underline">
                {formatVnd(i.product.price)} ↗
              </a>
            ) : (
              <span className="text-muted-foreground">{t("kept")}</span>
            )}
          </li>
        ))}
      </ul>
    </details>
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

/** Upload: Supabase signed URL nếu có; không thì data URL (chỉ dùng được khi chạy local — giới hạn body của nền tảng). */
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
