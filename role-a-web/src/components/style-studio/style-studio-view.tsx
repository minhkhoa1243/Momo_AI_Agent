"use client";
/**
 * /studio — MoMo Style Studio (giao diện ở apps/web) chạy trong web A, nối với dữ liệu thật qua BFF:
 *
 *   OutfitStage (UI của apps/web, giữ nguyên) ── ports ──┬─ productInfo: giá + link mua khi hover từng món
 *                                                       ├─ chatBot: trợ lý (dịp mặc, ngân sách, gợi ý hàng thật của C, lưu)
 *                                                       └─ splat3D: dựng 3D ngay trong trình duyệt
 *   tìm món (SearchLine)  → POST /api/search (B)      gợi ý cả bộ → POST /api/outfit/compose (C)
 *   Lưu / Đã lưu          → /api/outfits (Supabase)   bắt đầu từ chat ("Phối đồ với món này") → sessionStorage
 *
 * Trình duyệt KHÔNG gọi thẳng agent nữa (bản apps/web gọi NEXT_PUBLIC_AGENT_API_URL): trên cloud agent cần
 * AGENT_API_KEY, chỉ BFF giữ được bí mật đó.
 */
import { useLocale, useTranslations } from "next-intl";
import { useTheme } from "next-themes";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { OutfitStage, type OutfitItemData, type OutfitSlot, type ProductInfoPortContext } from "@/components/style-studio/outfit-ui";
import { useViewer } from "@/hooks/use-viewer";
import { ApiCallError, api } from "@/lib/api-client";
import type { ComposeResponse, GarmentItem as CGarment, Occasion, OutfitPhotoReference, OutfitReference, ProductCutoutResponse } from "@/lib/contracts/outfit";
import type { ProductCard, SearchResponse } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import type { SavedOutfit } from "@/lib/store/types";
import { FALLBACK_CATALOG, OUTFIT_STYLES, getItemsBySubkind, getRecommendations, type ItemSubkind } from "@/lib/style-studio/outfit-catalog";
import {
  buildDemoSlots, catalogToUi, comboItemToSlot, filterUsableProducts, formatVnd, isStudioGarment,
  isUsableProductImage, outfitTotal, productToUi, rotatePoolItem, slotToCategory, slotToComboItem,
  studioSuggestions, subkindOf, toSlot, upsertSlot, SUBKIND_ROTATE_QUERY, SUBKIND_TO_CATEGORY, type StudioSuggestion,
} from "@/lib/style-studio/layers";
import { momoSplat3DProvider } from "@/lib/style-studio/splat3d-provider";
import { parseStudioPrompt } from "@/lib/studio-prompt";
import "./style-studio.css";
import "./style-studio-ports.css";

const FONTS = "https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Manrope:wght@400;500;600;700;800&family=Playfair+Display:ital,wght@0,500;0,600;1,500&display=swap";
const OCCASIONS: Occasion[] = ["casual", "work", "date", "party", "sport"];
/** Dịp mặc → style (theme, chữ, màu nền) có sẵn trong outfit-catalog. */
const OCCASION_STYLE: Record<Occasion, string> = { casual: "weekend", work: "minimal-office", date: "smart-casual", party: "monochrome", sport: "street-denim" };
const OUTFIT_REFERENCE_QUERY: Record<Occasion, string> = {
  casual: "casual outfit", work: "work", date: "date night outfit", party: "party outfit", sport: "athleisure",
};
const STYLING_AUDIENCES = ["male", "female"] as const;
type StylingAudience = (typeof STYLING_AUDIENCES)[number];
const OCCASION_SEARCH_HINT: Record<Occasion, string> = {
  casual: "đi chơi hàng ngày",
  work: "đi làm công sở lịch sự",
  date: "hẹn hò",
  party: "dự tiệc sang trọng",
  sport: "thể thao vận động",
};
const STYLE_OCCASION: Record<string, Occasion> = { weekend: "casual", "minimal-office": "work", "smart-casual": "date", monochrome: "party", "street-denim": "sport" };

const noop = () => () => {};

export function StyleStudioView() {
  // Đọc sessionStorage (món từ chat) → chỉ render sau khi mount để HTML server/client không lệch
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  return (
    <div className="momo-style-studio">
      <link rel="stylesheet" href={FONTS} precedence="default" />
      {mounted ? <StudioFromUrl /> : null}
    </div>
  );
}

/**
 * Đọc ?style / ?seed / ?outfit bằng useSearchParams, KHÔNG dùng window.location: khi bấm Link từ trang khác,
 * Studio render trước lúc trình duyệt đổi URL → window.location vẫn là URL cũ (mở sai bộ).
 * key = query → đổi URL thì dựng lại Studio với đúng tham số mới.
 */
function StudioFromUrl() {
  const params = useSearchParams();
  return <Studio key={params.toString()} params={params} />;
}

type UrlParams = Pick<URLSearchParams, "get" | "has">;

/** /studio?style=<id> (từ khung "Outfit mẫu" bên chat) → mở đúng bộ mẫu đó. */
function initialStyleIndex(params: UrlParams): number {
  const id = params.get("style");
  return Math.max(0, OUTFIT_STYLES.findIndex((s) => s.id === id));
}

function readSeedProduct(params: UrlParams): ProductCard | null {
  if (!params.has("seed")) return null;
  try {
    const p = JSON.parse(sessionStorage.getItem(STUDIO_SEED_KEY) ?? "null") as ProductCard | null;
    return p?.title && isStudioGarment(p.title, p.category) ? p : null;
  } catch {
    return null;
  }
}

type Note = {
  kind: "info" | "error";
  text: string;
  login?: boolean;
  references?: OutfitReference[];
  referencePhoto?: OutfitPhotoReference | null;
} | null;

function Studio({ params }: { params: UrlParams }) {
  const t = useTranslations("styleStudio");
  const locale = useLocale();
  const { info } = useViewer();
  const user = info?.viewer.kind === "user" ? info.viewer : null;

  const [styleIndex, setStyleIndex] = useState(() => initialStyleIndex(params));
  const [pickedProduct] = useState(() => readSeedProduct(params));
  const [slots, setSlots] = useState<OutfitSlot[]>(() => {
    const base = buildDemoSlots(initialStyleIndex(params));
    return pickedProduct ? upsertSlot(base, toSlot(productToUi(pickedProduct))) : base;
  });
  const pickedImage = pickedProduct?.images?.[0];
  const [cutoutState, setCutoutState] = useState<"working" | "unavailable" | null>(() =>
    /^https?:\/\//i.test(pickedImage ?? "") ? "working" : null,
  );
  const [title, setTitle] = useState<string | null>(null); // tiêu đề riêng của outfit đã lưu (mặc định: tên style)
  const [pulse, setPulse] = useState(false);
  const [budget, setBudget] = useState<number | null>(null);
  const [occasion, setOccasion] = useState<Occasion | null>(null);
  const [styleKeyword, setStyleKeyword] = useState<string | null>(null);
  const [audience, setAudience] = useState<StylingAudience | null>(null);
  const [locked, setLocked] = useState<Set<string>>(() => new Set());
  const [busy, setBusy] = useState<null | "compose" | "save">(null);
  const [note, setNote] = useState<Note>(null);
  const [suggestions, setSuggestions] = useState<StudioSuggestion[]>([]);
  const [selectedCombo, setSelectedCombo] = useState<string>();
  const [savedId, setSavedId] = useState<string | null>(null);
  const seed = useRef(1);
  const realPoolRef = useRef<Partial<Record<ItemSubkind, OutfitItemData[]>>>({});
  const rotatingRef = useRef<Set<string>>(new Set());
  const cutoutCacheRef = useRef<Map<string, ProductCutoutResponse>>(new Map());
  const cutoutInFlightRef = useRef<Set<string>>(new Set());

  // Khi người dùng đổi giới tính, dịp mặc, ngân sách hoặc từ khóa style → xóa pool xoay cũ để ‹ › luôn đúng ngữ cảnh
  useEffect(() => {
    realPoolRef.current = {};
  }, [audience, occasion, budget, styleKeyword]);

  const style = OUTFIT_STYLES[styleIndex] ?? OUTFIT_STYLES[0];
  const pickStyle = (id: string) => setStyleIndex(Math.max(0, OUTFIT_STYLES.findIndex((s) => s.id === id)));
  const changed = () => setSavedId(null);

  const fail = (e: unknown) =>
    setNote({ kind: "error", text: e instanceof Error ? e.message : String(e), login: e instanceof ApiCallError && (e.status === 401 || e.status === 429) && !user });

  // Tự động cắt nền (/api/outfit/product-cutout) cho MỌI ảnh sản phẩm thật đang lên sân khấu (từ chat, tìm kiếm, xoay hoặc compose).
  useEffect(() => {
    const slotEntries = slots.filter((s) => {
      const url = s.item.image;
      return (
        isUsableProductImage(url) &&
        /^https?:\/\//i.test(url) &&
        !url.includes("/product-cutouts/")
      );
    });
    if (!slotEntries.length) return;
    let alive = true;
    for (const entry of slotEntries) {
      const url = entry.item.image;
      const sub = subkindOf(entry.item);
      const cat = SUBKIND_TO_CATEGORY[sub];
      const extra = entry.item.productMeta?.extra as { source?: string; candidateUrls?: string[] } | undefined;
      const candidateUrls = Array.isArray(extra?.candidateUrls) ? extra.candidateUrls : [];
      const cacheKey = `${cat}|${url}|${candidateUrls.slice(0, 3).join(",")}`;

      if (cutoutCacheRef.current.has(cacheKey)) {
        const cached = cutoutCacheRef.current.get(cacheKey);
        if (cached?.image_url) {
          Promise.resolve().then(() => {
            if (!alive) return;
            setSlots((cur) =>
              cur.map((s) =>
                s.item.image === url
                  ? {
                      ...s,
                      item: {
                        ...s.item,
                        image: cached.image_url!,
                        renderAsPair: typeof cached.render_as_pair === "boolean" ? cached.render_as_pair : s.item.renderAsPair,
                      },
                    }
                  : s,
              ),
            );
          });
        }
        continue;
      }
      if (cutoutInFlightRef.current.has(cacheKey)) continue;
      cutoutInFlightRef.current.add(cacheKey);
      void api<ProductCutoutResponse>("/api/outfit/product-cutout", {
        method: "POST",
        json: {
          image_url: url,
          candidate_urls: candidateUrls,
          slot: cat,
          title: entry.item.name,
          product_id: extra?.source && extra.source !== "demo" ? entry.item.id : null,
        },
      })
        .then((res) => {
          cutoutCacheRef.current.set(cacheKey, res);
          if (!alive) return;
          if (res.image_url) {
            setSlots((cur) =>
              cur.map((s) =>
                s.item.image === url
                  ? {
                      ...s,
                      item: {
                        ...s.item,
                        image: res.image_url!,
                        renderAsPair: typeof res.render_as_pair === "boolean" ? res.render_as_pair : s.item.renderAsPair,
                      },
                    }
                  : s,
              ),
            );
          }
          if (url === pickedImage) setCutoutState(res.image_url ? null : "unavailable");
        })
        .catch(() => {
          cutoutCacheRef.current.set(cacheKey, { image_url: null });
          if (alive && url === pickedImage) setCutoutState("unavailable");
        })
        .finally(() => {
          cutoutInFlightRef.current.delete(cacheKey);
        });
    }
    return () => {
      alive = false;
    };
  }, [slots, pickedImage]);

  // Màu nhấn + mực của style hiện tại → thanh tab chung (globals.css: --room-accent/--room-ink chuyển dần).
  // Mực của style là màu TỐI (cho nền sáng) → chế độ tối thì KHÔNG đè, giữ --room-ink sáng của .dark
  // (style inline trên <html> thắng mọi rule CSS → chữ thanh tab đen trùng nền tối).
  const { resolvedTheme } = useTheme();
  const dark = resolvedTheme === "dark";
  useEffect(() => {
    const root = document.documentElement.style;
    root.setProperty("--room-accent", style.theme.accent);
    if (style.theme.ink && !dark) root.setProperty("--room-ink", style.theme.ink);
    else root.removeProperty("--room-ink");
    return () => {
      root.removeProperty("--room-accent");
      root.removeProperty("--room-ink");
    };
  }, [style.theme.accent, style.theme.ink, dark]);

  async function save() {
    if (!user) {
      setNote({ kind: "info", text: t("loginToSave"), login: true });
      return;
    }
    setBusy("save");
    try {
      const out = await api<SavedOutfit>("/api/outfits", {
        method: "POST",
        json: {
          comboId: `studio:${style.id}`, items: slots.map(slotToComboItem), totalPrice: Math.round(outfitTotal(slots)),
          reason: (title ?? style.title).slice(0, 500), occasion, sourceImageUrl: null, flatlayUrl: null, renderUrl: null,
        },
      });
      setSavedId(out.id);
      window.dispatchEvent(new Event(SAVED_CHANGED_EVENT));
      setNote({ kind: "info", text: t("saved") });
    } catch (e) {
      fail(e);
    } finally {
      setBusy(null);
    }
  }

  function openSaved(o: SavedOutfit) {
    const next = o.items.map(comboItemToSlot).filter((s): s is OutfitSlot => s !== null);
    if (!next.length) return;
    pickStyle(o.comboId.startsWith("studio:") ? o.comboId.slice(7) : OCCASION_STYLE[o.occasion ?? "casual"]);
    setSlots(next);
    setTitle(o.reason);
    setOccasion(o.occasion);
    setLocked(new Set());
    setSavedId(o.id);
    setNote({ kind: "info", text: t("openedSaved", { title: o.reason ?? "Outfit" }) });
  }

  // ---------- Mở outfit đã lưu: /studio?outfit=<id> (từ tab "Đã lưu") ----------
  const openedRef = useRef<string | null>(null);
  useEffect(() => {
    const id = params.get("outfit");
    if (!user || !id || openedRef.current === id) return;
    openedRef.current = id;
    api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" })
      .then((d) => {
        const o = d.items.find((x) => x.id === id);
        if (o) openSaved(o);
      })
      .catch(fail);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ mở 1 lần khi biết là user
  }, [user]);

  // ---------- Gợi ý cả bộ từ hàng thật (C: /api/outfit/compose, sản phẩm lấy từ kho của B) ----------
  function showSuggestion(option: StudioSuggestion) {
    setSlots((current) => option.slots.map((slot) =>
      locked.has(slot.slotId) ? current.find((existing) => existing.slotId === slot.slotId) ?? slot : slot,
    ));
    setSelectedCombo(option.combo.id);
    setTitle(null);
    changed();
    setPulse(true);
    setTimeout(() => setPulse(false), 280);
  }

  async function compose(over: {
    budget?: number | null; occasion?: Occasion | null; fallbackDemoIndex?: number; styleQuery?: string;
  } = {}) {
    const b = over.budget !== undefined ? over.budget : budget;
    const o = over.occasion !== undefined ? over.occasion : occasion;
    if (slots.every((s) => locked.has(s.slotId))) {
      setNote({ kind: "info", text: t("allLocked") });
      return;
    }
    setBusy("compose");
    setNote(null);
    setSuggestions([]);
    setSelectedCombo(undefined);
    try {
      const present = new Set(slots.map((s) => s.slotId));
      const missing = buildDemoSlots(styleIndex).filter((s) => !s.removable && !present.has(s.slotId));
      const planned = [...slots, ...missing];
      const empty = new Set(missing.map((s) => s.slotId));
      const req: CGarment[] = planned.map((s) => {
        const cat = SUBKIND_TO_CATEGORY[subkindOf(s.item)];
        const keep = !empty.has(s.slotId) && locked.has(s.slotId);
        return {
          id: s.slotId, category: cat, locked: keep,
          image_url: !empty.has(s.slotId) && /^https?:/.test(s.item.image) ? s.item.image : null,
          product: empty.has(s.slotId) ? null : slotToComboItem(s).product ?? null,
        };
      });
      const res = await api<ComposeResponse>("/api/outfit/compose", {
        method: "POST",
        json: {
          items: req, constraints: { budget: b, occasion: o }, num_combos: over.styleQuery ? 4 : 3, seed: seed.current++,
          style_query: over.styleQuery, gender: audience, locale: locale === "en" ? "en" : "vi",
          include_flatlay: false, fast_mode: true,
        },
      });
      const options = studioSuggestions(planned, locked, res.combos, res.unavailable_slot_ids, empty);
      const first = options[0];
      if (!first) {
        if (res.reference_status === "unavailable") {
          setNote({ kind: "info", text: t("noStyleReference") });
        } else if (res.reference_status === "used") {
          setNote({ kind: "info", text: t("noStyleProducts"), references: res.references, referencePhoto: res.reference_photo });
        } else if (over.fallbackDemoIndex !== undefined) {
          setSlots(buildDemoSlots(over.fallbackDemoIndex));
          setTitle(null);
          changed();
        } else {
          setNote({ kind: "info", text: t("noCombo") });
        }
        return;
      }
      if (over.styleQuery) setSuggestions(options);
      showSuggestion(first);
      if (o && over.fallbackDemoIndex === undefined) pickStyle(OCCASION_STYLE[o]);
      setNote({
        kind: "info",
        references: res.references,
        referencePhoto: res.reference_photo,
        text: [res.style_summary || first.combo.reason, first.combo.within_budget ? "" : t("overBudget"),
          res.relaxed_constraints?.length ? t(over.styleQuery ? "stylePartial" : "relaxed") : ""].filter(Boolean).join(" · "),
      });
    } catch (e) {
      if (over.fallbackDemoIndex !== undefined) {
        setSlots(buildDemoSlots(over.fallbackDemoIndex));
        setTitle(null);
        changed();
      } else {
        fail(e);
      }
    } finally {
      setBusy(null);
    }
  }

  // ---------- Xoay từng món bằng mũi tên ‹ › qua kho sản phẩm thật (POST /api/search, cache theo subkind) ----------
  const rotateSlotReal = useCallback(async (slotId: string, direction: -1 | 1) => {
    const target = slots.find((s) => s.slotId === slotId);
    if (!target || rotatingRef.current.has(slotId)) return;
    const sub = subkindOf(target.item);
    const fallbackRotate = () => {
      const demoPool = getItemsBySubkind(FALLBACK_CATALOG, sub).map(catalogToUi);
      const nextItem = rotatePoolItem(demoPool, target.item.id, direction);
      if (!nextItem) return;
      setSlots((prev) => prev.map((s) => (s.slotId === slotId ? toSlot(nextItem, sub) : s)));
      changed();
    };

    const cached = realPoolRef.current[sub];
    if (cached && cached.length > 0) {
      const nextItem = rotatePoolItem(cached, target.item.id, direction);
      if (nextItem) {
        setSlots((prev) => prev.map((s) => (s.slotId === slotId ? toSlot(nextItem, sub) : s)));
        changed();
        return;
      }
    }

    rotatingRef.current.add(slotId);
    try {
      const activeOcc = occasion ?? STYLE_OCCASION[style.id];
      const contextQuery = [
        SUBKIND_ROTATE_QUERY[sub],
        styleKeyword ?? "",
        activeOcc ? OCCASION_SEARCH_HINT[activeOcc] : "",
      ].filter(Boolean).join(" ");
      const slotMaxPrice = budget ? Math.max(50_000, Math.round(budget * 0.78)) : undefined;
      const res = await api<SearchResponse>("/api/search", {
        method: "POST",
        json: {
          query: contextQuery,
          intent: { category: SUBKIND_TO_CATEGORY[sub], gender: audience },
          filters: slotMaxPrice ? { price_max: slotMaxPrice } : {},
          limit: 16,
        },
      });
      const realItems = filterUsableProducts(res.items ?? [])
        .filter((p) => isStudioGarment(p.title, p.category, sub))
        .map((p) => productToUi(p, sub));
      if (realItems.length > 0) {
        realPoolRef.current[sub] = realItems;
        const nextItem = rotatePoolItem(realItems, target.item.id, direction);
        if (nextItem) {
          setSlots((prev) => prev.map((s) => (s.slotId === slotId ? toSlot(nextItem, sub) : s)));
          changed();
          return;
        }
      }
      fallbackRotate();
    } catch {
      fallbackRotate();
    } finally {
      rotatingRef.current.delete(slotId);
    }
  }, [slots, occasion, style.id, styleKeyword, budget, audience]);

  function onPrompt(text: string): boolean {
    const p = parseStudioPrompt(text);
    const nb = p.clearBudget ? null : (p.budget ?? budget);
    const no = p.occasion ?? occasion;
    const keyword = text
      .replace(/(?:bỏ ngân sách|không giới hạn|no budget)/giu, " ")
      .replace(/(?:dưới|dưới mức|trên|under|below|over|tối đa|ngân sách|budget)?\s*\d+(?:[.,]\d+)?\s*(?:k|nghìn|ngàn|triệu|tr|vnd|million|m)\b/giu, " ")
      .replace(/^[\s,.-]+|[\s,.-]+$/g, "");
    const query = keyword || styleKeyword || OUTFIT_REFERENCE_QUERY[no ?? STYLE_OCCASION[style.id] ?? "casual"];
    if (keyword) setStyleKeyword(keyword);
    setBudget(nb);
    setOccasion(no);
    void compose({ budget: nb, occasion: no, styleQuery: query });
    return true;
  }

  // ---------- Hành vi gốc của apps/web (catalog demo) + tìm món thật qua BFF ----------
  const findCatalog = (id: string) => FALLBACK_CATALOG.find((i) => i.id === id);

  const remoteSearch = useCallback(async (query: string, slotOrZone: string): Promise<OutfitItemData[]> => {
    const q = query.trim();
    const sub = (slotOrZone in SUBKIND_TO_CATEGORY ? (slotOrZone as ItemSubkind) : undefined);
    if (!q && sub && realPoolRef.current[sub]?.length) {
      return realPoolRef.current[sub]!.slice(0, 6);
    }
    const activeOcc = occasion ?? STYLE_OCCASION[style.id];
    const baseTerm = q || (sub ? SUBKIND_ROTATE_QUERY[sub] : "phụ kiện thời trang");
    const effectiveQuery = q
      ? baseTerm
      : [baseTerm, styleKeyword ?? "", activeOcc ? OCCASION_SEARCH_HINT[activeOcc] : ""].filter(Boolean).join(" ");
    const slotMaxPrice = budget ? Math.max(50_000, Math.round(budget * 0.78)) : undefined;
    try {
      const category = slotToCategory(slotOrZone);
      const res = await api<SearchResponse>("/api/search", {
        method: "POST",
        json: {
          query: effectiveQuery,
          intent: category ? { category, gender: audience } : (audience ? { gender: audience } : null),
          filters: slotMaxPrice ? { price_max: slotMaxPrice } : {},
          limit: 10,
        },
      });
      const usable = filterUsableProducts(res.items ?? [])
        .filter((p) => isStudioGarment(p.title, p.category, slotOrZone))
        .map((p) => productToUi(p, slotOrZone === "gap-top" ? undefined : slotOrZone));
      if (!q && sub && usable.length > 0) {
        realPoolRef.current[sub] = usable;
      }
      return usable.slice(0, 6);
    } catch {
      return []; // SearchLine vẫn hiện gợi ý từ catalog demo
    }
  }, [occasion, style.id, styleKeyword, budget, audience]);

  const productInfo = {
    renderHoverBadge: ({ item }: ProductInfoPortContext) => <BuyBadge item={item} />,
  };

  const chatBot = {
    dockPosition: "bottom-right" as const,
    renderTab: () => (
      <Assistant
        slots={slots}
        locked={locked}
        onToggleLock={(id) => setLocked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; })}
        occasion={occasion}
        onOccasion={(o) => { const next = occasion === o ? null : o; setOccasion(next); setStyleKeyword(null); if (next) pickStyle(OCCASION_STYLE[next]); }}
        audience={audience}
        onAudience={(choice) => setAudience((current) => current === choice ? null : choice)}
        budget={budget}
        onClearBudget={() => setBudget(null)}
        busy={busy}
        note={note}
        suggestions={suggestions}
        selectedCombo={selectedCombo}
        onSuggestion={showSuggestion}
        onPrompt={onPrompt}
        onCompose={() => void compose({ styleQuery: styleKeyword || OUTFIT_REFERENCE_QUERY[occasion ?? STYLE_OCCASION[style.id] ?? "casual"] })}
        onSave={() => void save()}
        savedDone={Boolean(savedId)}
      />
    ),
  };

  return (
    <main className="app-shell">
      <div className="studio-layout" id="studio">
        <OutfitStage
          eyebrow={style.eyebrow}
          title={title ?? style.title}
          theme={style.theme}
          slots={slots}
          shufflePulse={pulse}
          ports={{ splat3D: momoSplat3DProvider, productInfo, chatBot }}
          onRemoteSearch={remoteSearch}
          getSlotRecommendations={(slot, query) => {
            const current = findCatalog(slot.item.id);
            const kind = current?.kind ?? (["top", "bottom", "shoes", "bag"].includes(slot.slotId) ? (slot.slotId as "top") : "accessory");
            return getRecommendations(FALLBACK_CATALOG, kind, query, slot.item.id).map(catalogToUi);
          }}
          getGapRecommendations={(afterLayer, beforeLayer, query) => {
            const upper = beforeLayer <= 30;
            return getRecommendations(FALLBACK_CATALOG, upper ? "upper-accessory" : "accessory", query, undefined, upper && slots.some((s) => s.slotId === "hat") && afterLayer >= 10).map(catalogToUi);
          }}
          onSelectSlotItem={(slotId, item) => {
            const sub = findCatalog(item.id)?.subkind ?? (slotId in SUBKIND_TO_CATEGORY ? (slotId as ItemSubkind) : subkindOf(item));
            setSlots((prev) => upsertSlot(prev, toSlot(item, sub)));
            changed();
          }}
          onRotateSlot={(slotId, direction) => {
            void rotateSlotReal(slotId, direction);
          }}
          onRemoveSlot={(slotId) => {
            setSlots((prev) => prev.filter((s) => s.slotId !== slotId));
            changed();
          }}
          onInsertFromGap={(_a, _b, item) => {
            setSlots((prev) => upsertSlot(prev, toSlot(item, findCatalog(item.id)?.subkind ?? subkindOf(item))));
            changed();
          }}
          onScrambleOutfit={(direction) => {
            const next = (styleIndex + direction + OUTFIT_STYLES.length) % OUTFIT_STYLES.length;
            const nextStyle = OUTFIT_STYLES[next] ?? OUTFIT_STYLES[0];
            const nextOccasion = STYLE_OCCASION[nextStyle.id] ?? "casual";
            setStyleIndex(next);
            setOccasion(nextOccasion);
            setTitle(null);
            setPulse(true);
            setTimeout(() => setPulse(false), 280);
            void compose({ occasion: nextOccasion, fallbackDemoIndex: next });
          }}
        />
        {cutoutState && slots.some((slot) => slot.item.id === pickedProduct?.id && slot.item.image === pickedImage) && (
          <p className="studio-cutout-status" role="status">
            {t(cutoutState === "working" ? "preparingCutout" : "cutoutUnavailable")}
          </p>
        )}
      </div>
    </main>
  );
}

/** ProductInfoPort — hiện trên thanh xoay Liquid Glass khi hover món: giá + link mua (nếu có). */
function BuyBadge({ item }: { item: OutfitItemData }) {
  const t = useTranslations("styleStudio");
  const meta = item.productMeta;
  const price = meta?.price || (meta?.priceAmount ? formatVnd(meta.priceAmount) : "");
  if (meta?.buyUrl) {
    return (
      <a className="studio-buy-badge" href={meta.buyUrl} target="_blank" rel="noopener noreferrer sponsored" onClick={(e) => e.stopPropagation()} title={t("buyOn", { source: String(meta.extra?.source ?? "") })}>
        {price && <span>{price}</span>}
        <strong>{t("buy")} ↗</strong>
      </a>
    );
  }
  return price ? (
    <span className="studio-buy-badge studio-buy-badge--demo" title={t("demoHint")}>
      <span>{price}</span>
      <em>{t("demo")}</em>
    </span>
  ) : null;
}

function Assistant(props: {
  slots: OutfitSlot[];
  locked: Set<string>;
  onToggleLock: (slotId: string) => void;
  occasion: Occasion | null;
  onOccasion: (o: Occasion) => void;
  audience: StylingAudience | null;
  onAudience: (choice: StylingAudience) => void;
  budget: number | null;
  onClearBudget: () => void;
  busy: null | "compose" | "save";
  note: Note;
  suggestions: StudioSuggestion[];
  selectedCombo?: string;
  onSuggestion: (option: StudioSuggestion) => void;
  onPrompt: (text: string) => boolean;
  onCompose: () => void;
  onSave: () => void;
  savedDone: boolean;
}) {
  const t = useTranslations("styleStudio");
  const to = useTranslations("studio.occasions");
  const [open, setOpen] = useState(true);
  const [text, setText] = useState("");
  const total = outfitTotal(props.slots);
  const ordered = [...props.slots].sort((a, b) => a.layer - b.layer);
  const photo = props.note?.referencePhoto;
  const photoLink = photo?.url.startsWith("https://") && photo.image_url.startsWith("https://") ? photo : null;
  const refs = props.note?.references?.filter((ref) => ref.url.startsWith("https://") && ref.url !== photoLink?.url);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (text.trim() && !props.busy && props.onPrompt(text.trim())) setText("");
  }

  if (!open) {
    return (
      <button type="button" className="studio-assistant-pill" onClick={() => setOpen(true)} aria-label={t("openAssistant")}>
        ✦ {t("assistant")}
        {total > 0 && <span>{formatVnd(total)}</span>}
      </button>
    );
  }

  return (
    <section className="studio-assistant" aria-label={t("assistant")}>
      <header>
        <strong>✦ {t("assistant")}</strong>
        <button type="button" onClick={() => setOpen(false)} aria-label={t("collapse")}>–</button>
      </header>

      <p className={`studio-assistant__note${props.note?.kind === "error" ? " is-error" : ""}`} aria-live="polite">
        {props.busy === "compose" ? t("composing") : (props.note?.text ?? t("intro"))}
        {props.note?.login && (
          <Link href="/login?next=/studio" className="studio-assistant__login">
            {t("login")}
          </Link>
        )}
      </p>

      {photoLink && (
        <a className="studio-assistant__photo" href={photoLink.url} target="_blank" rel="noopener noreferrer">
          {/* The source photo can come from any public publisher returned by image search. */}
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={photoLink.image_url} alt={photoLink.title} loading="lazy" referrerPolicy="no-referrer"
            onError={(event) => { event.currentTarget.hidden = true; }} />
          <span>
            <strong>{t(photoLink.provider === "google_images" ? "googlePhoto" : "editorialPhoto")} ↗</strong>
            <small>{photoLink.query}</small>
          </span>
        </a>
      )}

      {refs?.length ? (
        <ul className="studio-assistant__references" aria-label={t("styleReferences")}>
          {refs.map((ref) => (
            <li key={ref.url}><a href={ref.url} target="_blank" rel="noopener noreferrer">{ref.title} ↗</a></li>
          ))}
        </ul>
      ) : null}

      {props.suggestions.length > 1 ? (
        <div className="studio-assistant__chips" role="group" aria-label={t("outfitOptions")}>
          {props.suggestions.map((option, index) => {
            const selected = option.combo.id === props.selectedCombo;
            const price = formatVnd(option.combo.total_price);
            return (
              <button key={option.combo.id} type="button" aria-pressed={selected} className={selected ? "is-on" : ""}
                onClick={() => props.onSuggestion(option)} disabled={props.busy !== null}>
                {t("outfitOption", { number: index + 1 })}{price ? ` · ${price}` : ""}
              </button>
            );
          })}
        </div>
      ) : props.suggestions.length === 1 ? <p className="studio-assistant__note">{t("onlyOneOutfit")}</p> : null}

      <details className="studio-assistant__list">
        <summary>
          {t("buyList")} · <b>{total > 0 ? formatVnd(total) : "—"}</b>
        </summary>
        <ul>
          {ordered.map((s) => (
            <li key={s.slotId}>
              <button type="button" className={props.locked.has(s.slotId) ? "is-locked" : ""} onClick={() => props.onToggleLock(s.slotId)} aria-pressed={props.locked.has(s.slotId)} title={t("lockHint")}>
                {props.locked.has(s.slotId) ? "●" : "○"}
              </button>
              <span>{s.label}: {s.item.name}</span>
              {s.item.productMeta?.buyUrl ? (
                <a href={s.item.productMeta.buyUrl} target="_blank" rel="noopener noreferrer sponsored">{s.item.productMeta.price || t("buy")} ↗</a>
              ) : (
                <em>{s.item.productMeta?.price || ""}</em>
              )}
            </li>
          ))}
        </ul>
      </details>

      <div className="studio-assistant__chips" role="group" aria-label={t("audience")}>
        {STYLING_AUDIENCES.map((choice) => (
          <button key={choice} type="button" aria-pressed={props.audience === choice} className={props.audience === choice ? "is-on" : ""} onClick={() => props.onAudience(choice)} disabled={props.busy !== null}>
            {t(choice === "male" ? "men" : "women")}
          </button>
        ))}
      </div>

      <div className="studio-assistant__chips">
        {OCCASIONS.map((o) => (
          <button key={o} type="button" aria-pressed={props.occasion === o} className={props.occasion === o ? "is-on" : ""} onClick={() => props.onOccasion(o)} disabled={props.busy !== null}>
            {to(o)}
          </button>
        ))}
        {props.budget != null && (
          <button type="button" className="is-on" onClick={props.onClearBudget} aria-label={t("clearBudget")}>
            ≤ {formatVnd(props.budget)} ×
          </button>
        )}
      </div>

      <form onSubmit={submit} className="studio-assistant__form">
        <input value={text} onChange={(e) => setText(e.target.value)} placeholder={t("placeholder")} aria-label={t("placeholder")} maxLength={200} />
        <button type="submit" disabled={!text.trim() || props.busy !== null} aria-label={t("send")}>➤</button>
      </form>

      <div className="studio-assistant__actions">
        <button type="button" onClick={props.onCompose} disabled={props.busy !== null}>
          {props.busy === "compose" ? "…" : t("compose")}
        </button>
        <button type="button" onClick={props.onSave} disabled={props.busy !== null || props.savedDone}>
          {props.savedDone ? t("savedShort") : props.busy === "save" ? "…" : t("save")}
        </button>
      </div>
    </section>
  );
}
