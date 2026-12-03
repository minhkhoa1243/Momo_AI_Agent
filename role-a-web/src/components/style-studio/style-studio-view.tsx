"use client";
/**
 * /studio — ViseShoper Style Studio (giao diện ở apps/web) chạy trong web A, nối với dữ liệu thật qua BFF:
 *
 *   OutfitStage ── ports ──┬─ productInfo: nút giỏ hàng nhỏ gọn ở góc từng món
 *                          └─ chatBot: trợ lý phối đồ dạng cửa sổ nổi kéo thả (dịp mặc, ngân sách, gợi ý hàng thật, lưu)
 *   Đã bỏ xem 360°/3D và thử đồ trên mannequin. Mỗi món bật bộ tìm kiếm bằng một cú bấm (không dùng hover).
 *   tìm món (SearchLine)  → POST /api/search (B)      gợi ý cả bộ → POST /api/outfit/compose (C)
 *   Lưu / Đã lưu          → /api/outfits (Supabase)   bắt đầu từ chat ("Phối đồ với món này") → sessionStorage
 *
 * Trình duyệt KHÔNG gọi thẳng agent nữa (bản apps/web gọi NEXT_PUBLIC_AGENT_API_URL): trên cloud agent cần
 * AGENT_API_KEY, chỉ BFF giữ được bí mật đó.
 */
import { Check, GripHorizontal, ShoppingBag, ShoppingCart, Sparkles, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent, type KeyboardEvent, type PointerEvent as ReactPointerEvent } from "react";
import { createPortal } from "react-dom";
import { BrandMark } from "@/components/shell/brand-mark";
import { Button } from "@/components/ui/button";
import { CountBadge } from "@/components/ui/design";
import { SAVED_CHANGED_EVENT } from "@/components/shell/glass-topbar";
import { OutfitStage, type OutfitItemData, type OutfitSlot, type ProductInfoPortContext } from "@/components/style-studio/outfit-ui";
import { useCart } from "@/hooks/use-cart";
import { useViewer } from "@/hooks/use-viewer";
import { ApiCallError, api } from "@/lib/api-client";
import type {
  ComposeResponse,
  GarmentItem as CGarment,
  Occasion,
  StylingTheme,
  OutfitPhotoReference,
  OutfitReference,
  ProductCutoutBatchResponse,
  ProductCutoutResponse,
} from "@/lib/contracts/outfit";
import { productSlot, type ProductCard, type SearchResponse } from "@/lib/contracts/product";
import type { SavedItem } from "@/lib/contracts/cart";
import { guestOutfits } from "@/lib/guest-outfits";
import { guestStore } from "@/lib/guest-store";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import type { SavedOutfit } from "@/lib/store/types";
import { FALLBACK_CATALOG, OUTFIT_STYLES, getItemsBySubkind, getRecommendations, type ItemSubkind } from "@/lib/style-studio/outfit-catalog";
import {
  applySlotCutouts, buildDemoSlots, catalogToUi, chatSeedSlot, comboItemToSlot, filterUsableProducts, formatVnd, isCurrentCutoutUrl,
  isStudioGarment, isUsableProductImage, outfitTotal, productToUi, rankPoolForOutfit, rotatePoolItem, slotToCategory, slotToComboItem,
  scopedStudioSuggestions, slotToCartProduct, studioSuggestions, subkindOf, toSlot, upsertSlot, SUBKIND_ROTATE_QUERY, SUBKIND_TO_CATEGORY, type StudioSuggestion,
} from "@/lib/style-studio/layers";
import { parseStudioPrompt } from "@/lib/studio-prompt";
import "./style-studio.css";
import "./style-studio-ports.css";
import "./studio-workspace.css";

const OCCASIONS: Occasion[] = ["casual", "work", "date", "party", "sport"];
/** Match each occasion to its default outfit. */
const OCCASION_STYLE: Record<Occasion, string> = { casual: "weekend", work: "minimal-office", date: "smart-casual", party: "monochrome", sport: "street-denim" };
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

const cutoutKeyForSlot = (entry: OutfitSlot): {
  url: string;
  cat: string;
  candidateUrls: string[];
  productId: string | null;
  cacheKey: string;
} => {
  const url = entry.item.originalImage || entry.item.image;
  const sub = subkindOf(entry.item);
  const cat = SUBKIND_TO_CATEGORY[sub];
  const extra = entry.item.productMeta?.extra as { source?: string; candidateUrls?: string[] } | undefined;
  const candidateUrls = Array.isArray(extra?.candidateUrls) ? extra.candidateUrls : [];
  const productId = extra?.source && extra.source !== "demo" ? entry.item.id : null;
  const cacheKey = `${cat}|${url}|${candidateUrls.slice(0, 3).join(",")}`;
  return { url, cat, candidateUrls, productId, cacheKey };
};

export function StyleStudioView() {
  // Đọc sessionStorage (món từ chat) → chỉ render sau khi mount để HTML server/client không lệch
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  return (
    <div className="momo-style-studio">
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
  const seed = params.get("seed");
  if (!seed) return null;
  try {
    const p = JSON.parse(sessionStorage.getItem(STUDIO_SEED_KEY) ?? "null") as ProductCard | null;
    return p?.title && (seed === "1" || seed === p.id) && isStudioGarment(p.title, p.category) ? p : null;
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

function inferProductAudience(p: ProductCard | null): StylingAudience | null {
  if (!p) return null;
  const g = typeof p.attributes?.gender === "string" ? p.attributes.gender.toLowerCase() : "";
  if (g === "male" || g === "female") return g;
  const t = p.title.toLowerCase();
  if (/(nữ|váy|đầm|women|female|blouse)/.test(t)) return "female";
  if (/(\bnam\b|\bmen\b|male)/.test(t)) return "male";
  return null;
}

function Studio({ params }: { params: UrlParams }) {
  const t = useTranslations("styleStudio");
  const locale = useLocale();
  const { info } = useViewer();
  const user = info?.viewer.kind === "user" ? info.viewer : null;
  const cart = useCart();
  const tc = useTranslations("cart");

  const [cartOpen, setCartOpen] = useState(() => params.has("cart"));
  const [styleIndex, setStyleIndex] = useState(() => initialStyleIndex(params));
  const [pickedProduct] = useState(() => readSeedProduct(params));
  const [pickedSlot] = useState(() => pickedProduct ? chatSeedSlot(pickedProduct) : null);
  const pickedSlotId = pickedSlot?.slotId;
  const [slots, setSlots] = useState<OutfitSlot[]>(() => {
    const base = params.has("cart") ? [] : buildDemoSlots(initialStyleIndex(params));
    return pickedSlot ? upsertSlot(base, pickedSlot) : base;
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
  const [activeStyling, setActiveStyling] = useState<StylingTheme | null>(null);
  const [activeStylingLabel, setActiveStylingLabel] = useState<string | null>(null);
  const [audience, setAudience] = useState<StylingAudience | null>(() => inferProductAudience(pickedProduct));
  // Khóa sẵn món được chuyển từ Chat ("Phối đồ với món này") để gợi ý bộ không ghi đè mất món người dùng vừa chọn
  const [locked, setLocked] = useState<Set<string>>(() => (pickedSlotId ? new Set([pickedSlotId]) : new Set()));
  const [busy, setBusy] = useState<null | "compose" | "save">(null);
  const [note, setNote] = useState<Note>(null);
  const [suggestions, setSuggestions] = useState<StudioSuggestion[]>([]);
  const [selectedCombo, setSelectedCombo] = useState<string>();
  const [savedId, setSavedId] = useState<string | null>(null);
  const seed = useRef(1);
  const realPoolRef = useRef<Record<string, OutfitItemData[]>>({});
  const rotatingRef = useRef<Set<string>>(new Set());
  const cutoutCacheRef = useRef<Map<string, ProductCutoutResponse>>(new Map());
  const cutoutInFlightRef = useRef<Set<string>>(new Set());
  const rejectedProductIdsRef = useRef<Set<string>>(new Set());
  const comboDeckRef = useRef<Map<string, StudioSuggestion[]>>(new Map());
  const prefetchingKeysRef = useRef<Set<string>>(new Set());
  const composeSeqRef = useRef(0);
  const composeAbortRef = useRef<AbortController | null>(null);

  const lockedSig = [...locked].sort().join(",");
  const poolKey = (o: Occasion | null | undefined, sub: ItemSubkind) => `${o ?? "any"}|${sub}`;
  const deckKey = (o: Occasion | null, a: StylingAudience | null, b: number | null, sq?: string | null) =>
    `${o ?? "any"}|${a ?? "any"}|${b ?? "any"}|${sq ?? ""}`;

  // ONLY invalidate cached shuffle decks when audience, budget, styleKeyword, or locked slots change —
  // NEVER wipe comboDeckRef when Shuffle changes `occasion`, because comboDeckRef is keyed per occasion!
  useEffect(() => {
    realPoolRef.current = {};
    comboDeckRef.current.clear();
    prefetchingKeysRef.current.clear();
  }, [audience, budget, styleKeyword, lockedSig]);

  useEffect(() => {
    return () => {
      composeAbortRef.current?.abort();
    };
  }, []);

  const style = OUTFIT_STYLES[styleIndex] ?? OUTFIT_STYLES[0];
  const pickStyle = (id: string) => setStyleIndex(Math.max(0, OUTFIT_STYLES.findIndex((s) => s.id === id)));
  const changed = () => setSavedId(null);

  const fail = (e: unknown) =>
    setNote({ kind: "error", text: e instanceof Error ? e.message : String(e), login: e instanceof ApiCallError && (e.status === 401 || e.status === 429) && !user });

  const applyCachedCutoutsToSlots = useCallback((inputSlots: OutfitSlot[]): OutfitSlot[] =>
    applySlotCutouts(inputSlots, (slot) => {
      if (!isUsableProductImage(slot.item.image) || !/^https?:\/\//i.test(slot.item.image) || isCurrentCutoutUrl(slot.item.image)) {
        return;
      }
      return cutoutCacheRef.current.get(cutoutKeyForSlot(slot).cacheKey);
    }), []);

  const prewarmSlotItems = useCallback((items: OutfitItemData[], sub: ItemSubkind) => {
    const batchEntries: Array<{
      slot: OutfitSlot;
      url: string;
      cat: string;
      candidateUrls: string[];
      productId: string | null;
      cacheKey: string;
    }> = [];
    const seen = new Set<string>();
    for (const item of items.slice(0, 6)) {
      const s = toSlot(item, sub);
      const url = s.item.image;
      if (isCurrentCutoutUrl(url) && typeof window !== "undefined") {
        const img = new window.Image();
        img.src = url;
        continue;
      }
      if (!isUsableProductImage(url) || !/^https?:\/\//i.test(url) || isCurrentCutoutUrl(url)) continue;
      const meta = cutoutKeyForSlot(s);
      if (seen.has(meta.cacheKey) || cutoutCacheRef.current.has(meta.cacheKey) || cutoutInFlightRef.current.has(meta.cacheKey)) {
        continue;
      }
      seen.add(meta.cacheKey);
      batchEntries.push({ slot: s, ...meta });
      if (batchEntries.length >= 6) break;
    }
    if (!batchEntries.length) return;
    for (const entry of batchEntries) cutoutInFlightRef.current.add(entry.cacheKey);
    void api<ProductCutoutBatchResponse>("/api/outfit/product-cutout/batch", {
      method: "POST",
      json: {
        fast_only: true,
        items: batchEntries.map((e) => ({
          image_url: e.url,
          candidate_urls: e.candidateUrls,
          slot: e.cat,
          title: e.slot.item.name,
          product_id: e.productId,
        })),
      },
    })
      .then((res) => {
        const results = res.results ?? [];
        batchEntries.forEach((entry, idx) => {
          const out = results[idx] ?? { image_url: null };
          cutoutCacheRef.current.set(entry.cacheKey, out);
          if (out.image_url && typeof window !== "undefined") {
            const img = new window.Image();
            img.src = out.image_url;
          } else if (!out.image_url) {
            rejectedProductIdsRef.current.add(entry.slot.item.id);
          }
        });
      })
      .catch(() => {
        /* ignore background prewarm errors */
      })
      .finally(() => {
        for (const entry of batchEntries) cutoutInFlightRef.current.delete(entry.cacheKey);
      });
  }, []);

  const prewarmCutouts = useCallback((options: StudioSuggestion[]) => {
    const batchEntries: Array<{
      slot: OutfitSlot;
      url: string;
      cat: string;
      candidateUrls: string[];
      productId: string | null;
      cacheKey: string;
    }> = [];
    const seen = new Set<string>();
    for (const opt of options.slice(0, 4)) {
      for (const s of opt.slots) {
        const url = s.item.image;
        if (isCurrentCutoutUrl(url) && typeof window !== "undefined") {
          const img = new window.Image();
          img.src = url;
          continue;
        }
        if (!isUsableProductImage(url) || !/^https?:\/\//i.test(url) || isCurrentCutoutUrl(url)) continue;
        const meta = cutoutKeyForSlot(s);
        if (seen.has(meta.cacheKey) || cutoutCacheRef.current.has(meta.cacheKey) || cutoutInFlightRef.current.has(meta.cacheKey)) {
          continue;
        }
        seen.add(meta.cacheKey);
        batchEntries.push({ slot: s, ...meta });
        if (batchEntries.length >= 8) break;
      }
      if (batchEntries.length >= 8) break;
    }
    if (!batchEntries.length) return;
    for (const item of batchEntries) cutoutInFlightRef.current.add(item.cacheKey);
    void api<ProductCutoutBatchResponse>("/api/outfit/product-cutout/batch", {
      method: "POST",
      json: {
        fast_only: true,
        items: batchEntries.map((e) => ({
          image_url: e.url,
          candidate_urls: e.candidateUrls,
          slot: e.cat,
          title: e.slot.item.name,
          product_id: e.productId,
        })),
      },
    })
      .then((res) => {
        const results = res.results ?? [];
        batchEntries.forEach((entry, idx) => {
          const out = results[idx] ?? { image_url: null };
          cutoutCacheRef.current.set(entry.cacheKey, out);
          if (out.image_url && typeof window !== "undefined") {
            const img = new window.Image();
            img.src = out.image_url;
          } else if (!out.image_url) {
            rejectedProductIdsRef.current.add(entry.slot.item.id);
          }
        });
      })
      .catch(() => {
        /* ignore background prewarm errors */
      })
      .finally(() => {
        for (const item of batchEntries) cutoutInFlightRef.current.delete(item.cacheKey);
      });
  }, []);

  // Tách nền theo lô. Kết quả ảnh không thay đổi sản phẩm đang phối.
  useEffect(() => {
    const slotEntries = slots.filter((s) => {
      const url = s.item.image;
      return isUsableProductImage(url) && /^https?:\/\//i.test(url) && !isCurrentCutoutUrl(url);
    });
    if (!slotEntries.length) return;
    let alive = true;

    const toFetch: Array<{
      entry: OutfitSlot;
      url: string;
      cat: string;
      candidateUrls: string[];
      productId: string | null;
      cacheKey: string;
    }> = [];
    const cachedResults = new Map<string, ProductCutoutResponse>();
    const pickedEntry = slotEntries.find(({ item }) => item.id === pickedProduct?.id && item.image === pickedImage);
    const pickedKey = pickedEntry ? cutoutKeyForSlot(pickedEntry).cacheKey : undefined;

    function applyResults(results: ReadonlyMap<string, ProductCutoutResponse>) {
      if (!alive || results.size === 0) return;
      const pickedResult = pickedKey ? results.get(pickedKey) : undefined;
      if (pickedResult) setCutoutState(pickedResult.image_url ? null : "unavailable");
      const resultFor = (slot: OutfitSlot) => results.get(cutoutKeyForSlot(slot).cacheKey);
      if (applySlotCutouts(slots, resultFor) !== slots) {
        setSlots((current) => applySlotCutouts(current, resultFor));
      }
    }

    for (const entry of slotEntries) {
      const meta = cutoutKeyForSlot(entry);
      const cached = cutoutCacheRef.current.get(meta.cacheKey);
      if (cached) {
        cachedResults.set(meta.cacheKey, cached);
        continue;
      }
      if (cutoutInFlightRef.current.has(meta.cacheKey)) continue;
      cutoutInFlightRef.current.add(meta.cacheKey);
      toFetch.push({ entry, ...meta });
    }

    if (cachedResults.size) void Promise.resolve().then(() => applyResults(cachedResults));

    if (!toFetch.length) {
      return () => {
        alive = false;
      };
    }

    void api<ProductCutoutBatchResponse>("/api/outfit/product-cutout/batch", {
      method: "POST",
      json: {
        // Interactive Studio stage ALWAYS uses fast_only CV v4 cutout (<300ms) so UI never stalls 10s on Gemini Vision/Image calls!
        fast_only: true,
        items: toFetch.map((e) => ({
          image_url: e.url,
          candidate_urls: e.candidateUrls,
          slot: e.cat,
          title: e.entry.item.name,
          product_id: e.productId,
        })),
      },
    })
      .then((res) => {
        const results = res.results ?? [];
        const resolved = new Map<string, ProductCutoutResponse>();
        toFetch.forEach((item, idx) => {
          const out = results[idx] ?? { image_url: null };
          cutoutCacheRef.current.set(item.cacheKey, out);
          resolved.set(item.cacheKey, out);
          if (!out.image_url && !item.entry.preserveProductOnCutoutFailure) {
            rejectedProductIdsRef.current.add(item.entry.item.id);
          }
        });
        applyResults(resolved);
      })
      .catch(() => {
        for (const item of toFetch) {
          cutoutCacheRef.current.set(item.cacheKey, { image_url: null });
          if (alive && item.cacheKey === pickedKey) setCutoutState("unavailable");
        }
      })
      .finally(() => {
        for (const item of toFetch) cutoutInFlightRef.current.delete(item.cacheKey);
      });

    return () => {
      alive = false;
    };
  }, [slots, pickedImage, pickedProduct?.id]);

  async function save() {
    if (!info || !slots.length) return;
    setBusy("save");
    try {
      const payload = {
        comboId: `studio:${style.id}`, items: slots.map(slotToComboItem), totalPrice: Math.round(outfitTotal(slots)),
        reason: (title ?? style.title).slice(0, 500), occasion: occasion ?? STYLE_OCCASION[style.id],
        sourceImageUrl: null, flatlayUrl: null, renderUrl: null,
      };
      const out = user ? await api<SavedOutfit>("/api/outfits", { method: "POST", json: payload }) : guestOutfits.save(payload);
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
    setSlots(next.reduce<OutfitSlot[]>(upsertSlot, []));
    setTitle(o.reason);
    setActiveStyling(null);
    setActiveStylingLabel(null);
    setOccasion(o.occasion);
    setLocked(new Set());
    setSavedId(o.id);
    setNote({ kind: "info", text: t("openedSaved", { title: o.reason ?? "Outfit" }) });
  }

  // ---------- Mở outfit đã lưu: /studio?outfit=<id> (từ tab "Đã lưu") ----------
  const openedRef = useRef<string | null>(null);
  useEffect(() => {
    const id = params.get("outfit");
    if (!info || !id || openedRef.current === id) return;
    openedRef.current = id;
    const source = user ? api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" }) : Promise.resolve({ items: guestOutfits.list() });
    source.then((d) => {
        const o = d.items.find((x) => x.id === id);
        if (o) openSaved(o);
      })
      .catch(fail);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ mở 1 lần khi biết là user
  }, [info]);

  // ---------- Background pre-warm next 2 Shuffle decks on mount/filter change so first Shuffle click is 0ms instant! ----------
  useEffect(() => {
    if (pickedProduct || styleKeyword || busy || activeStyling) return;
    const timer = setTimeout(() => {
      const next1 = OUTFIT_STYLES[(styleIndex + 1) % OUTFIT_STYLES.length];
      const next2 = OUTFIT_STYLES[(styleIndex + 2) % OUTFIT_STYLES.length];
      const targets = [
        next1 ? (STYLE_OCCASION[next1.id] ?? "casual") : "work",
        next2 ? (STYLE_OCCASION[next2.id] ?? "date") : "date",
      ];
      for (const occTarget of targets) {
        const key = deckKey(occTarget, audience, budget, null);
        if ((comboDeckRef.current.get(key)?.length ?? 0) === 0 && !prefetchingKeysRef.current.has(key)) {
          void compose({ occasion: occTarget, silentPrefetch: true });
        }
      }
    }, 150);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- background warm when entering studio or switching audience/budget
  }, [audience, budget, lockedSig, styleKeyword, busy, activeStyling]);

  // ---------- Gợi ý cả bộ từ hàng thật (C: /api/outfit/compose, sản phẩm lấy từ kho của B) ----------
  const effectiveAudienceForSlots = useCallback((currentSlots: OutfitSlot[]): StylingAudience | null => {
    if (audience) return audience;
    for (const s of currentSlots) {
      const extra = s.item.productMeta?.extra as { source?: string; gender?: string } | undefined;
      if (extra?.source === "demo") continue;
      if (extra?.gender === "male" || extra?.gender === "female") return extra.gender;
    }
    return null;
  }, [audience]);

  function showSuggestion(option: StudioSuggestion) {
    const resolved = applyCachedCutoutsToSlots(option.slots);
    if (option.stylingTheme) {
      setSlots(resolved);
      setLocked(new Set(option.combo.items.flatMap((item) =>
        item.locked && item.source_item ? [item.slot === "outerwear" ? "top" : item.source_item.id] : [],
      )));
    } else {
      setSlots((current) => resolved.map((slot) =>
        locked.has(slot.slotId) ? current.find((existing) => existing.slotId === slot.slotId) ?? slot : slot,
      ));
    }
    setActiveStyling(option.stylingTheme ?? null);
    setActiveStylingLabel(option.stylingLabel ?? null);
    setSelectedCombo(option.combo.id);
    setTitle(null);
    changed();
    setPulse(true);
    setTimeout(() => setPulse(false), 280);
  }

  async function compose(over: {
    budget?: number | null;
    occasion?: Occasion | null;
    styleQuery?: string;
    silentPrefetch?: boolean;
    stylingAssistant?: boolean;
  } = {}) {
    const b = over.budget !== undefined ? over.budget : budget;
    const selectedOccasion = over.occasion === undefined ? occasion : over.occasion;
    const o = over.stylingAssistant ? selectedOccasion : selectedOccasion ?? STYLE_OCCASION[style.id];
    const key = deckKey(o, audience, b, over.styleQuery);

    if (over.silentPrefetch) {
      if (prefetchingKeysRef.current.has(key)) return;
      prefetchingKeysRef.current.add(key);
    }

    if (!over.stylingAssistant && !over.silentPrefetch && slots.length && slots.every((s) => locked.has(s.slotId)) &&
        (slots.some((s) => s.slotId === "full_body") || ["top", "bottom"].every((id) => slots.some((s) => s.slotId === id))) &&
        slots.some((s) => s.slotId === "shoes")) {
      setNote({ kind: "info", text: t("allLocked") });
      return;
    }

    let reqSeq = composeSeqRef.current;
    let signal: AbortSignal | undefined;
    if (!over.silentPrefetch) {
      composeAbortRef.current?.abort();
      const ctrl = new AbortController();
      composeAbortRef.current = ctrl;
      signal = ctrl.signal;
      reqSeq = ++composeSeqRef.current;
      setBusy("compose");
      setNote(null);
      setSuggestions([]);
      setSelectedCombo(undefined);
    }

    try {
      const present = new Set(slots.map((s) => s.slotId));
      const hasDress = present.has("full_body");
      const missing = buildDemoSlots(styleIndex).filter(
        (s) => !s.removable && !present.has(s.slotId) && !(hasDress && (s.slotId === "top" || s.slotId === "bottom")),
      );
      const planned = [...slots, ...missing];
      const empty = new Set(missing.map((s) => s.slotId));
      const req: CGarment[] = planned.map((s) => {
        const extraCat = (s.item.productMeta?.extra as { category?: CGarment["category"] } | undefined)?.category;
        const keep = !empty.has(s.slotId) && locked.has(s.slotId);
        const cat = (keep && extraCat) ? extraCat : SUBKIND_TO_CATEGORY[subkindOf(s.item)];
        return {
          id: s.slotId, category: cat, locked: keep,
          image_url: !empty.has(s.slotId) && /^https?:/.test(s.item.image) ? s.item.image : null,
          product: empty.has(s.slotId) ? null : slotToComboItem(s).product ?? null,
        };
      });
      const res = await api<ComposeResponse>("/api/outfit/compose", {
        method: "POST",
        signal,
        json: {
          items: req, constraints: { budget: b, occasion: o }, num_combos: 5, seed: seed.current++,
          style_query: over.styleQuery, gender: audience,
          user_preferences: !user ? guestStore.getProfile() : undefined, locale: locale === "en" ? "en" : "vi",
          include_flatlay: false, fast_mode: !over.styleQuery && !over.stylingAssistant,
          styling_assistant: over.stylingAssistant,
        },
      });
      if (!over.silentPrefetch && reqSeq !== composeSeqRef.current) return;
      if (over.stylingAssistant && !res.assistant_style) {
        setNote({ kind: "info", text: t("noScopedOutfit") });
        return;
      }

      const rawOptions = res.assistant_style
        ? scopedStudioSuggestions(res.combos, res.assistant_style, res.assistant_style_label)
        : studioSuggestions(planned, locked, res.combos, res.unavailable_slot_ids, empty);
      if (res.assistant_style) {
        setBudget(res.assistant_budget ?? null);
        // A labelled style (Y2K, "đi Đà Lạt") is not an occasion chip, even if it maps to one internally.
        setOccasion(res.assistant_style_label ? selectedOccasion : OCCASIONS.find((choice) => choice === res.assistant_style) ?? selectedOccasion);
        if (res.assistant_gender === "male" || res.assistant_gender === "female") setAudience(res.assistant_gender);
      }
      // Image cutout quality ranks legacy options only. Scoped results retain the solver's order.
      const cleanOptions = res.assistant_style ? rawOptions : rawOptions.filter((opt) =>
        opt.slots.every((s) => locked.has(s.slotId) || !rejectedProductIdsRef.current.has(s.item.id)),
      );
      const options = cleanOptions.length > 0 ? cleanOptions : rawOptions;

      if (over.silentPrefetch) {
        if (options.length > 0) {
          const existing = comboDeckRef.current.get(key) ?? [];
          const existingIds = new Set(existing.map((x) => x.combo.id));
          const merged = [...existing, ...options.filter((x) => !existingIds.has(x.combo.id))];
          comboDeckRef.current.set(key, merged.slice(0, 8));
          prewarmCutouts(options);
        }
        return;
      }

      const first = options[0];
      if (!first) {
        if (res.reference_status === "unavailable") {
          setNote({ kind: "info", text: t("noStyleReference") });
        } else if (res.reference_status === "used") {
          setNote({ kind: "info", text: t("noStyleProducts"), references: res.references, referencePhoto: res.reference_photo });
        } else {
          const text = res.assistant_style && res.assistant_budget != null
            ? t("noScopedBudget", { budget: formatVnd(res.assistant_budget) })
            : t(res.assistant_style ? "noScopedOutfit" : "noCombo");
          setNote({ kind: "info", text });
        }
        return;
      }

      // Cache remaining combos in deck & prewarm their cutouts so next Shuffle is 0ms instant!
      if (options.length > 1 && !over.stylingAssistant) {
        comboDeckRef.current.set(key, options.slice(1));
        prewarmCutouts(options.slice(1));
      }

      setSuggestions(options);
      showSuggestion(first);
      if (o) pickStyle(OCCASION_STYLE[o]);
      setNote({
        kind: "info",
        references: res.references,
        referencePhoto: res.reference_photo,
        text: [res.style_summary || first.combo.reason, first.stylingTheme || first.combo.within_budget ? "" : t("overBudget"),
          res.relaxed_constraints?.length ? t(over.styleQuery ? "stylePartial" : "relaxed") : ""].filter(Boolean).join(" · "),
      });
    } catch (e) {
      if (over.silentPrefetch) return;
      if (e instanceof DOMException && e.name === "AbortError") return;
      if (reqSeq !== composeSeqRef.current) return;
      fail(e);
    } finally {
      if (over.silentPrefetch) {
        prefetchingKeysRef.current.delete(key);
      } else if (reqSeq === composeSeqRef.current) {
        setBusy(null);
      }
    }
  }

  // ---------- Xoay từng món bằng mũi tên ‹ › qua kho sản phẩm thật (POST /api/search fast_mode, xếp hạng hòa hợp theo outfit hiện tại) ----------
  const rotateSlotReal = useCallback(async (slotId: string, direction: -1 | 1) => {
    const target = slots.find((s) => s.slotId === slotId);
    if (!target || rotatingRef.current.has(slotId)) return;
    const sub = subkindOf(target.item);
    const placement = target.slotId === "top" && sub === "outerwear" ? "top" : sub;
    const activeOcc = occasion ?? STYLE_OCCASION[style.id];
    const pKey = poolKey(activeOcc, sub);
    const otherSlots = slots.filter((s) => s.slotId !== slotId);
    const effGender = effectiveAudienceForSlots(slots);

    const fallbackRotate = () => {
      const demoPool = getItemsBySubkind(FALLBACK_CATALOG, sub).map(catalogToUi);
      const nextItem = rotatePoolItem(demoPool, target.item.id, direction);
      if (!nextItem) return;
      setSlots((prev) => prev.map((s) => (s.slotId === slotId ? toSlot(nextItem, placement) : s)));
      changed();
    };

    const cachedRaw = (realPoolRef.current[pKey] ?? []).filter((it) => !rejectedProductIdsRef.current.has(it.id));
    if (cachedRaw.length > 0) {
      const nextItem = rotatePoolItem(cachedRaw, target.item.id, direction);
      if (nextItem) {
        const nextSlot = applyCachedCutoutsToSlots([toSlot(nextItem, placement)])[0];
        setSlots((prev) => prev.map((s) => (s.slotId === slotId ? nextSlot : s)));
        changed();
        prewarmSlotItems(cachedRaw, sub);
        return;
      }
    }

    rotatingRef.current.add(slotId);
    try {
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
          intent: { category: SUBKIND_TO_CATEGORY[sub], gender: effGender },
          filters: slotMaxPrice ? { price_max: slotMaxPrice } : {},
          limit: 20,
          fast_mode: true,
        },
      });
      const rawUi = filterUsableProducts(res.items ?? [])
        .filter((p) => isStudioGarment(p.title, p.category, sub) && !rejectedProductIdsRef.current.has(p.id))
        .map((p) => productToUi(p, sub));
      const rankedItems = rankPoolForOutfit(rawUi, otherSlots, activeOcc, effGender);
      if (rankedItems.length > 0) {
        realPoolRef.current[pKey] = rankedItems;
        prewarmSlotItems(rankedItems, sub);
        const nextItem = rotatePoolItem(rankedItems, target.item.id, direction);
        if (nextItem) {
          const nextSlot = applyCachedCutoutsToSlots([toSlot(nextItem, placement)])[0];
          setSlots((prev) => prev.map((s) => (s.slotId === slotId ? nextSlot : s)));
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
  }, [slots, occasion, style.id, styleKeyword, budget, effectiveAudienceForSlots, applyCachedCutoutsToSlots, prewarmSlotItems]);

  function onPrompt(text: string): boolean {
    const p = parseStudioPrompt(text);
    const nb = p.clearBudget ? null : (p.budget ?? budget);
    const no = p.occasion ?? occasion;
    const keyword = text
      .replace(/(?:bỏ ngân sách|không giới hạn|no budget)/giu, " ")
      .replace(/(?:dưới|under|below|tối đa|ngân sách|budget|[<≤])?\s*\d+(?:[., ]\d+)*(?:\s*(?:million|triệu|nghìn|ngàn|tr|vnd|k|m|đ|₫))(?:\d{1,2})?/giu, " ")
      .replace(/^[\s,.-]+|[\s,.-]+$/g, "");
    const query = !keyword && styleKeyword ? `${styleKeyword.slice(0, Math.max(0, 199 - text.length))} ${text}`.trim() : text;
    if (keyword) setStyleKeyword(keyword);
    setBudget(nb);
    setOccasion(no);
    void compose({ budget: nb, occasion: no, styleQuery: query, stylingAssistant: true });
    return true;
  }

  // ---------- Hành vi gốc của apps/web (catalog demo) + tìm món thật qua BFF ----------
  const findCatalog = (id: string) => FALLBACK_CATALOG.find((i) => i.id === id);

  const remoteSearch = useCallback(async (query: string, slotOrZone: string): Promise<OutfitItemData[]> => {
    const q = query.trim();
    const sub = (slotOrZone in SUBKIND_TO_CATEGORY ? (slotOrZone as ItemSubkind) : undefined);
    const activeOcc = occasion ?? STYLE_OCCASION[style.id];
    const pKey = sub ? poolKey(activeOcc, sub) : "";
    if (!q && sub && realPoolRef.current[pKey]?.length) {
      return realPoolRef.current[pKey]!.filter((it) => !rejectedProductIdsRef.current.has(it.id)).slice(0, 6);
    }
    const effGender = effectiveAudienceForSlots(slots);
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
          intent: category ? { category, gender: effGender } : (effGender ? { gender: effGender } : null),
          filters: slotMaxPrice ? { price_max: slotMaxPrice } : {},
          limit: 12,
          fast_mode: true,
        },
      });
      const usableRaw = filterUsableProducts(res.items ?? [])
        .filter((p) => isStudioGarment(p.title, p.category, slotOrZone) && !rejectedProductIdsRef.current.has(p.id))
        .map((p) => productToUi(p, slotOrZone === "gap-top" ? undefined : slotOrZone));
      const otherSlots = slots.filter((s) => s.slotId !== slotOrZone);
      const usable = rankPoolForOutfit(usableRaw, otherSlots, activeOcc, effGender);
      if (!q && sub && usable.length > 0) {
        realPoolRef.current[pKey] = usable;
      }
      return usable.slice(0, 6);
    } catch {
      return []; // SearchLine vẫn hiện gợi ý từ catalog demo
    }
  }, [occasion, style.id, styleKeyword, budget, slots, effectiveAudienceForSlots]);

  function placeCartItem(product: SavedItem) {
    if (busy || !productSlot(product) ||
        !isStudioGarment(product.title, product.category) || !isUsableProductImage(product.images[0])) return;
    const next = { ...toSlot(productToUi(product)), removable: true };
    const placed = upsertSlot(slots, next);
    const remaining = new Set(placed.map((slot) => slot.slotId));
    setSlots(placed);
    setLocked((current) => new Set([...current, next.slotId].filter((id) => remaining.has(id))));
    setSuggestions([]);
    setSelectedCombo(undefined);
    if (window.matchMedia("(max-width: 640px)").matches) setCartOpen(false);
    changed();
  }

  const productInfo = {
    renderQuickActions: ({ slot }: ProductInfoPortContext) => slot ? <CartQuickAction slot={slot} /> : null,
  };

  const chatBot = {
    renderTab: () => (
      <Assistant
        slots={slots}
        locked={locked}
        onToggleLock={(id) => setLocked((s) => { const n = new Set(s); if (n.has(id)) n.delete(id); else n.add(id); return n; })}
        occasion={occasion}
        onOccasion={(o) => { setOccasion(o); setStyleKeyword(null); void compose({ occasion: o, stylingAssistant: true }); }}
        audience={audience}
        onAudience={(choice) => {
          setAudience((current) => current === choice ? null : choice);
          setSuggestions([]);
          setSelectedCombo(undefined);
        }}
        budget={budget}
        onClearBudget={() => setBudget(null)}
        busy={busy}
        note={note}
        suggestions={suggestions}
        selectedCombo={selectedCombo}
        onSuggestion={showSuggestion}
        onPrompt={onPrompt}
        onCompose={() => void compose({ styleQuery: styleKeyword ?? undefined, stylingAssistant: true })}
        onSave={() => void save()}
        savedDone={Boolean(savedId)}
      />
    ),
  };

  return (
    <main className="app-shell">
      <div className="studio-layout" id="studio"
        onDragOver={(event) => {
          if (!event.dataTransfer.types.includes("application/x-momo-item")) return;
          event.preventDefault();
          event.dataTransfer.dropEffect = busy ? "none" : "copy";
        }}
        onDrop={(event) => {
          const id = event.dataTransfer.getData("application/x-momo-item");
          if (!id) return;
          event.preventDefault();
          const product = cart.items.find((item) => item.id === id);
          if (product) placeCartItem(product);
        }}>
        <details className="studio-cart" open={cartOpen} onToggle={(event) => setCartOpen(event.currentTarget.open)}>
          <summary className="studio-cart__toggle icon-control surface-pill frost-control pressable" aria-label={tc("cart")} title={tc("cart")}>
            <ShoppingBag size={18} aria-hidden />
            {cart.items.length > 0 && <CountBadge className="studio-cart__count">{cart.items.length}</CountBadge>}
          </summary>
          <div className="studio-cart__items">
            <p>{cart.failed ? tc("failed") : !cart.ready ? tc("loading") : cart.items.length ? tc("placeHint") : tc("empty")}</p>
            {cart.items.map((product) => {
              const slot = productSlot(product);
              const valid = Boolean(slot && isUsableProductImage(product.images[0]) && isStudioGarment(product.title, product.category));
              const usable = valid && !busy;
              return <button key={product.id} type="button" disabled={!usable} draggable={usable}
                onClick={() => placeCartItem(product)}
                onDragStart={(event) => {
                  event.dataTransfer.setData("application/x-momo-item", product.id);
                  event.dataTransfer.effectAllowed = "copy";
                }}>
                {/* eslint-disable-next-line @next/next/no-img-element */}
                {product.images[0] && <img src={product.images[0]} alt="" />}
                <span>{product.title}<small>{slot && valid ? tc(`slots.${slot}`) : tc("cannotPlace")}</small></span>
              </button>;
            })}
          </div>
        </details>
        <OutfitStage
          eyebrow={activeStylingLabel ? activeStylingLabel.toLocaleUpperCase(locale) : activeStyling ? t(`stylingThemes.${activeStyling}.label`) : style.eyebrow}
          title={title ?? (activeStylingLabel ? t("styledOutfit", { style: activeStylingLabel }) : activeStyling ? t(`stylingThemes.${activeStyling}.title`) : style.title)}
          slots={slots}
          shufflePulse={pulse}
          ports={{ productInfo, chatBot }}
          saveOutfit={{ onSave: () => void save(), saving: busy === "save", saved: Boolean(savedId), disabled: !info || busy !== null || !slots.length }}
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
            const sub = findCatalog(item.id)?.subkind ?? subkindOf(item);
            const existing = slots.find((slot) => slot.slotId === slotId);
            const replacement = toSlot(item, slotId === "top" && sub === "outerwear" ? "top" : sub);
            if (!existing || replacement.slotId !== slotId) return;
            setSlots((prev) => upsertSlot(prev, replacement));
            changed();
          }}
          onRotateSlot={(slotId, direction) => {
            void rotateSlotReal(slotId, direction);
          }}
          onRemoveSlot={(slotId) => {
            setSlots((prev) => prev.filter((s) => s.slotId !== slotId));
            setLocked((prev) => new Set([...prev].filter((id) => id !== slotId)));
            changed();
          }}
          onInsertFromGap={(_a, _b, item) => {
            setSlots((prev) => upsertSlot(prev, toSlot(item, findCatalog(item.id)?.subkind ?? subkindOf(item))));
            changed();
          }}
          onScrambleOutfit={(direction) => {
            if (busy) return;
            const next = (styleIndex + direction + OUTFIT_STYLES.length) % OUTFIT_STYLES.length;
            const nextStyle = OUTFIT_STYLES[next] ?? OUTFIT_STYLES[0];
            const nextOccasion = STYLE_OCCASION[nextStyle.id] ?? "casual";
            const afterNextStyle = OUTFIT_STYLES[(next + direction + OUTFIT_STYLES.length) % OUTFIT_STYLES.length];
            const afterNextOcc = afterNextStyle ? (STYLE_OCCASION[afterNextStyle.id] ?? "casual") : null;
            setStyleIndex(next);
            setOccasion(nextOccasion);
            setStyleKeyword(null);
            setTitle(null);
            setActiveStyling(null);
            setActiveStylingLabel(null);
            setPulse(true);
            setTimeout(() => setPulse(false), 280);

            const key = deckKey(nextOccasion, audience, budget, null);
            const deck = (comboDeckRef.current.get(key) ?? []).filter((opt) =>
              opt.slots.every((s) => locked.has(s.slotId) || !rejectedProductIdsRef.current.has(s.item.id)),
            );
            if (deck.length > 0) {
              const [picked, ...rest] = deck;
              comboDeckRef.current.set(key, rest);
              showSuggestion(picked);
              setNote({ kind: "info", text: picked.combo.reason });
              if (rest.length <= 1) {
                void compose({ occasion: nextOccasion, silentPrefetch: true });
              }
              if (afterNextOcc && (comboDeckRef.current.get(deckKey(afterNextOcc, audience, budget, null))?.length ?? 0) === 0) {
                void compose({ occasion: afterNextOcc, silentPrefetch: true });
              }
              return;
            }
            void compose({ occasion: nextOccasion });
            if (afterNextOcc && afterNextOcc !== nextOccasion && (comboDeckRef.current.get(deckKey(afterNextOcc, audience, budget, null))?.length ?? 0) === 0) {
              void compose({ occasion: afterNextOcc, silentPrefetch: true });
            }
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

/** Nút giỏ hàng nhỏ gọn ở góc mỗi món: thêm/bỏ món đang phối khỏi giỏ hàng. */
function CartQuickAction({ slot }: { slot: OutfitSlot }) {
  const tc = useTranslations("cart");
  const cart = useCart();
  const product = slotToCartProduct(slot);
  const name = slot.item.name;
  if (!product) {
    return (
      <span className="garment-cart-btn is-disabled" role="img" aria-label={tc("noLink")} title={tc("noLink")}>
        <ShoppingCart aria-hidden />
      </span>
    );
  }
  const inCart = cart.items.some((item) => item.id === product.id);
  const label = inCart ? tc("inCart", { name }) : tc("addToCart", { name });
  return (
    <button type="button" className={`garment-cart-btn${inCart ? " is-on" : ""}`} aria-pressed={inCart}
      aria-label={label} title={label} disabled={!cart.ready || cart.pending.has(product.id)}
      onClick={(event) => {
        event.stopPropagation();
        void cart.toggle(product);
      }}>
      {inCart ? <Check aria-hidden /> : <ShoppingCart aria-hidden />}
    </button>
  );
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
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLElement>(null);
  // Cửa sổ nổi render qua portal vào gốc Studio: thanh dock có backdrop-filter sẽ "nhốt" position: fixed.
  const [host, setHost] = useState<HTMLElement | null>(null);
  const [place, setPlace] = useState<WindowPlace | null>(null);
  const drag = useRef<{ id: number; dx: number; dy: number } | null>(null);
  useEffect(() => { if (open) close.current?.focus(); }, [open]);

  // Giữ cửa sổ trong viewport khi đổi kích thước màn hình hoặc nội dung cửa sổ cao lên.
  useEffect(() => {
    if (!open) return;
    const keepInside = () => setPlace((current) => {
      if (current?.kind !== "free") return current;
      const next = clampToViewport(panel.current, current.x, current.y);
      return next.x === current.x && next.y === current.y ? current : { kind: "free", ...next };
    });
    window.addEventListener("resize", keepInside);
    const observer = typeof ResizeObserver === "undefined" ? null : new ResizeObserver(keepInside);
    if (panel.current) observer?.observe(panel.current);
    return () => {
      window.removeEventListener("resize", keepInside);
      observer?.disconnect();
    };
  }, [open]);

  function expand() {
    const button = trigger.current;
    setHost(button?.closest<HTMLElement>(".momo-style-studio") ?? document.body);
    // Lần mở đầu: đặt cửa sổ ngay trên nút trợ lý, căn phải (như vị trí cũ). Các lần sau giữ chỗ người dùng đã kéo tới.
    if (!place && button) {
      const rect = button.getBoundingClientRect();
      const width = Math.min(384, window.innerWidth - 16);
      setPlace({
        kind: "anchor",
        right: Math.max(8, Math.min(window.innerWidth - rect.right, window.innerWidth - width - 8)),
        bottom: Math.max(8, window.innerHeight - rect.top + 8),
      });
    }
    setOpen(true);
  }

  function collapse() {
    setOpen(false);
    trigger.current?.focus();
  }

  function moveTo(x: number, y: number) {
    setPlace({ kind: "free", ...clampToViewport(panel.current, x, y) });
  }

  function startDrag(event: ReactPointerEvent<HTMLElement>) {
    if (event.button !== 0 || (event.target as Element).closest("[data-no-drag]") || !panel.current) return;
    const rect = panel.current.getBoundingClientRect();
    drag.current = { id: event.pointerId, dx: event.clientX - rect.left, dy: event.clientY - rect.top };
    event.currentTarget.setPointerCapture(event.pointerId);
    event.preventDefault();
    moveTo(rect.left, rect.top);
  }

  function nudge(event: KeyboardEvent<HTMLElement>) {
    const step = event.shiftKey ? 64 : 16;
    const delta = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[event.key];
    if (!delta || !panel.current) return;
    event.preventDefault();
    const rect = panel.current.getBoundingClientRect();
    moveTo(rect.left + delta[0], rect.top + delta[1]);
  }

  const total = outfitTotal(props.slots);
  const selected = props.suggestions.find((option) => option.combo.id === props.selectedCombo);
  const showBudgetWarning = Boolean(
    selected?.stylingTheme && !selected.combo.within_budget &&
    props.budget != null && total > props.budget &&
    selected.slots.length === props.slots.length &&
    props.slots.every((slot) => selected.slots.some(
      (recommended) => recommended.slotId === slot.slotId && recommended.item.id === slot.item.id,
    )),
  );
  const ordered = [...props.slots].sort((a, b) => a.layer - b.layer);
  const photo = props.note?.referencePhoto;
  const photoLink = photo?.url.startsWith("https://") && photo.image_url.startsWith("https://") ? photo : null;
  const refs = props.note?.references?.filter((ref) => ref.url.startsWith("https://") && ref.url !== photoLink?.url);

  function submit(e: FormEvent) {
    e.preventDefault();
    if (text.trim() && !props.busy && props.onPrompt(text.trim())) setText("");
  }

  return (
    <div className="studio-assistant-anchor">
      <Button ref={trigger} variant="outline" onClick={() => open ? collapse() : expand()}
        aria-expanded={open} aria-controls="studio-assistant-panel" aria-label={t("openAssistant")}>
        <Sparkles aria-hidden />{t("assistant")}
      </Button>
      {open && host && createPortal(
        <section ref={panel} id="studio-assistant-panel" role="dialog"
          className="studio-assistant studio-assistant--floating system-card system-card--elevated animate-surface-rise"
          style={place?.kind === "free" ? { left: place.x, top: place.y } : place ? { right: place.right, bottom: place.bottom } : undefined}
          aria-label={t("assistant")} onKeyDown={(event) => { if (event.key === "Escape") collapse(); }}>
          {/* Thanh tiêu đề là tay nắm kéo thả; mũi tên trên tay nắm cũng di chuyển được cửa sổ. */}
          <header className="studio-assistant__handle" onPointerDown={startDrag}
            onPointerMove={(event) => {
              const current = drag.current;
              if (current && event.pointerId === current.id) moveTo(event.clientX - current.dx, event.clientY - current.dy);
            }}
            onPointerUp={() => { drag.current = null; }}
            onLostPointerCapture={() => { drag.current = null; }}>
            <button type="button" className="studio-assistant__grip" aria-label={t("dragAssistant")} title={t("dragAssistant")} onKeyDown={nudge}>
              <GripHorizontal aria-hidden />
            </button>
            <strong className="eyebrow-label">{t("assistant")}</strong>
            <Button ref={close} variant="ghost" size="icon" onClick={collapse} aria-label={t("collapse")} data-no-drag><X /></Button>
          </header>

          {/* Avatar trợ lý nằm ngay cạnh phần trả lời, không đặt trên thanh tiêu đề. */}
          <div className="studio-assistant__reply">
            <BrandMark className="studio-assistant__avatar" title={t("assistant")} />
            <p className={`studio-assistant__note${props.note?.kind === "error" ? " is-error" : ""}`} aria-live="polite">
              {props.busy === "compose" ? t("composing") : (props.note?.text ?? t("intro"))}
              {props.note?.login && (
                <Link href="/login?next=/studio" className="studio-assistant__login">
                  {t("login")}
                </Link>
              )}
            </p>
          </div>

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
                const price = formatVnd(outfitTotal(option.slots));
                return (
                  <button key={option.combo.id} type="button" aria-pressed={selected} className={selected ? "is-on" : ""}
                    onClick={() => props.onSuggestion(option)} disabled={props.busy !== null}>
                    {t("outfitOption", { number: index + 1 })}{price ? ` · ${price}` : ""}
                  </button>
                );
              })}
            </div>
          ) : props.suggestions.length === 1 ? <p className="studio-assistant__note">{t("onlyOneOutfit")}</p> : null}

          {showBudgetWarning && props.budget != null && (
            <p role="alert" className="studio-assistant__note is-error">
              {t("outfitBudgetWarning", { total: formatVnd(total), budget: formatVnd(props.budget) })}
            </p>
          )}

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
            <button type="button" onClick={props.onSave} disabled={props.busy !== null || props.savedDone || !props.slots.length}>
              {props.savedDone ? t("savedShort") : props.busy === "save" ? "…" : t("save")}
            </button>
          </div>
        </section>,
        host,
      )}
    </div>
  );
}

type WindowPlace = { kind: "anchor"; right: number; bottom: number } | { kind: "free"; x: number; y: number };

/** Giữ cửa sổ nổi trong viewport và dưới thanh điều hướng trên cùng (để luôn nắm lại được thanh tiêu đề). */
function clampToViewport(el: HTMLElement | null, x: number, y: number) {
  const margin = 8;
  const width = el?.offsetWidth ?? 0;
  const height = el?.offsetHeight ?? 0;
  const topbar = document.querySelector(".momo-topbar")?.getBoundingClientRect().bottom ?? 0;
  const minY = Math.max(margin, topbar + margin);
  return {
    x: Math.round(Math.min(Math.max(margin, x), Math.max(margin, window.innerWidth - width - margin))),
    y: Math.round(Math.min(Math.max(minY, y), Math.max(minY, window.innerHeight - height - margin))),
  };
}
