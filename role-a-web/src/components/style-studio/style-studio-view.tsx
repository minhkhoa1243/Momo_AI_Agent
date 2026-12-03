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
import { ShoppingBag, Sparkles, X } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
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
  buildDemoSlots, catalogToUi, comboItemToSlot, filterUsableProducts, formatVnd, isCurrentCutoutUrl,
  isStudioGarment, isUsableProductImage, outfitTotal, productToUi, rankPoolForOutfit, rotatePoolItem, slotToCategory, slotToComboItem,
  scopedStudioSuggestions, studioSuggestions, subkindOf, toSlot, upsertSlot, SUBKIND_ROTATE_QUERY, SUBKIND_TO_CATEGORY, type StudioSuggestion,
} from "@/lib/style-studio/layers";
import { momoSplat3DProvider } from "@/lib/style-studio/splat3d-provider";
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
  const pickedSlotId = pickedProduct ? toSlot(productToUi(pickedProduct)).slotId : null;
  const [slots, setSlots] = useState<OutfitSlot[]>(() => {
    const base = params.has("cart") ? [] : buildDemoSlots(initialStyleIndex(params));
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
  const [activeStyling, setActiveStyling] = useState<StylingTheme | null>(null);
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

  const cutoutKeyForSlot = (entry: OutfitSlot): {
    url: string;
    cat: string;
    candidateUrls: string[];
    productId: string | null;
    cacheKey: string;
  } => {
    const url = entry.item.image;
    const sub = subkindOf(entry.item);
    const cat = SUBKIND_TO_CATEGORY[sub];
    const extra = entry.item.productMeta?.extra as { source?: string; candidateUrls?: string[] } | undefined;
    const candidateUrls = Array.isArray(extra?.candidateUrls) ? extra.candidateUrls : [];
    const productId = extra?.source && extra.source !== "demo" ? entry.item.id : null;
    const cacheKey = `${cat}|${url}|${candidateUrls.slice(0, 3).join(",")}`;
    return { url, cat, candidateUrls, productId, cacheKey };
  };

  const applyCachedCutoutsToSlots = useCallback((inputSlots: OutfitSlot[]): OutfitSlot[] =>
    inputSlots.map((slot) => {
      if (!isUsableProductImage(slot.item.image) || !/^https?:\/\//i.test(slot.item.image) || isCurrentCutoutUrl(slot.item.image)) {
        return slot;
      }
      const { cacheKey } = cutoutKeyForSlot(slot);
      const cached = cutoutCacheRef.current.get(cacheKey);
      if (cached?.image_url) {
        return {
          ...slot,
          item: {
            ...slot.item,
            image: cached.image_url,
            renderAsPair: typeof cached.render_as_pair === "boolean" ? cached.render_as_pair : slot.item.renderAsPair,
          },
        };
      }
      return slot;
    }), []);

  const findCleanReplacement = useCallback((slotId: string, sub: ItemSubkind, excludeId: string): OutfitSlot | null => {
    // 1. Try clean items from prefetched combo decks
    for (const deck of comboDeckRef.current.values()) {
      for (const opt of deck) {
        const cand = opt.slots.find((s) => s.slotId === slotId);
        if (!cand || cand.item.id === excludeId || rejectedProductIdsRef.current.has(cand.item.id)) continue;
        const { cacheKey } = cutoutKeyForSlot(cand);
        const cached = cutoutCacheRef.current.get(cacheKey);
        if (cached && !cached.image_url) continue;
        return cached?.image_url
          ? {
              ...cand,
              item: {
                ...cand.item,
                image: cached.image_url,
                renderAsPair: typeof cached.render_as_pair === "boolean" ? cached.render_as_pair : cand.item.renderAsPair,
              },
            }
          : cand;
      }
    }
    // 2. Try cached real pool items for this subkind across cached pools
    for (const [k, pool] of Object.entries(realPoolRef.current)) {
      if (!k.endsWith(`|${sub}`)) continue;
      for (const item of pool) {
        if (item.id === excludeId || rejectedProductIdsRef.current.has(item.id)) continue;
        return toSlot(item, sub);
      }
    }
    // 3. Final safety net: clean transparent catalog cutout (never leave an ugly un-cut lifestyle room photo!)
    const demoPool = getItemsBySubkind(FALLBACK_CATALOG, sub).map(catalogToUi);
    return demoPool[0] ? toSlot(demoPool[0], sub) : null;
  }, []);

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

  // Tách nền theo lô. Giữ nguyên sản phẩm đã được bộ lọc Styling Assistant xác nhận.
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
    const immediateHits = new Map<string, ProductCutoutResponse>();
    const immediateRejected: OutfitSlot[] = [];

    for (const entry of slotEntries) {
      const meta = cutoutKeyForSlot(entry);
      if (cutoutCacheRef.current.has(meta.cacheKey)) {
        const cached = cutoutCacheRef.current.get(meta.cacheKey)!;
        if (cached.image_url) {
          immediateHits.set(meta.url, cached);
        } else if (!entry.preserveProductOnCutoutFailure) {
          immediateRejected.push(entry);
        }
        continue;
      }
      if (cutoutInFlightRef.current.has(meta.cacheKey)) continue;
      cutoutInFlightRef.current.add(meta.cacheKey);
      toFetch.push({ entry, ...meta });
    }

    if (immediateHits.size > 0 || immediateRejected.length > 0) {
      Promise.resolve().then(() => {
        if (!alive) return;
        setSlots((cur) =>
          cur.map((s) => {
            const hit = immediateHits.get(s.item.image);
            if (hit?.image_url) {
              return {
                ...s,
                item: {
                  ...s.item,
                  image: hit.image_url,
                  renderAsPair: typeof hit.render_as_pair === "boolean" ? hit.render_as_pair : s.item.renderAsPair,
                },
              };
            }
            const rej = immediateRejected.find((r) => r.slotId === s.slotId && r.item.id === s.item.id);
            if (rej && !s.preserveProductOnCutoutFailure && s.item.id !== pickedProduct?.id) {
              const replacement = findCleanReplacement(s.slotId, subkindOf(s.item), s.item.id);
              if (replacement) return replacement;
            }
            return s;
          }),
        );
      });
    }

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
        const resolvedByUrl = new Map<string, ProductCutoutResponse>();
        const newlyRejected = new Map<string, OutfitSlot>();

        toFetch.forEach((item, idx) => {
          const out = results[idx] ?? { image_url: null };
          cutoutCacheRef.current.set(item.cacheKey, out);
          if (out.image_url) {
            resolvedByUrl.set(item.url, out);
          } else if (!item.entry.preserveProductOnCutoutFailure) {
            rejectedProductIdsRef.current.add(item.entry.item.id);
            newlyRejected.set(item.entry.slotId, item.entry);
          }
          if (alive && item.url === pickedImage) {
            setCutoutState(out.image_url ? null : "unavailable");
          }
        });

        if (!alive || (resolvedByUrl.size === 0 && newlyRejected.size === 0)) return;
        setSlots((cur) =>
          cur.map((s) => {
            const hit = resolvedByUrl.get(s.item.image);
            if (hit?.image_url) {
              return {
                ...s,
                item: {
                  ...s.item,
                  image: hit.image_url,
                  renderAsPair: typeof hit.render_as_pair === "boolean" ? hit.render_as_pair : s.item.renderAsPair,
                },
              };
            }
            const rej = newlyRejected.get(s.slotId);
            if (rej && !s.preserveProductOnCutoutFailure && rej.item.id === s.item.id && s.item.id !== pickedProduct?.id) {
              const replacement = findCleanReplacement(s.slotId, subkindOf(s.item), s.item.id);
              if (replacement) return replacement;
            }
            return s;
          }),
        );
      })
      .catch(() => {
        for (const item of toFetch) {
          cutoutCacheRef.current.set(item.cacheKey, { image_url: null });
          if (alive && item.url === pickedImage) setCutoutState("unavailable");
        }
      })
      .finally(() => {
        for (const item of toFetch) cutoutInFlightRef.current.delete(item.cacheKey);
      });

    return () => {
      alive = false;
    };
  }, [slots, pickedImage, pickedProduct?.id, findCleanReplacement]);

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

  // ---------- Tự phối ngay các món thật quanh món vừa gửi từ Chat (/studio?seed=1) ----------
  const autoSeedComposedRef = useRef(false);
  useEffect(() => {
    if (!pickedProduct || autoSeedComposedRef.current) return;
    autoSeedComposedRef.current = true;
    void compose({});
    // eslint-disable-next-line react-hooks/exhaustive-deps -- chỉ tự phối 1 lần khi mới mở từ nút "Phối đồ với món này"
  }, [pickedProduct]);

  // ---------- Background pre-warm next 2 Shuffle decks on mount/filter change so first Shuffle click is 0ms instant! ----------
  useEffect(() => {
    if (pickedProduct || styleKeyword) return;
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
  }, [audience, budget, lockedSig]);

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
      setLocked(new Set(option.combo.items.filter((item) => item.locked && item.source_item).map((item) => item.source_item!.id)));
    } else {
      setSlots((current) => resolved.map((slot) =>
        locked.has(slot.slotId) ? current.find((existing) => existing.slotId === slot.slotId) ?? slot : slot,
      ));
    }
    setActiveStyling(option.stylingTheme ?? null);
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
    const o = over.occasion ?? occasion ?? STYLE_OCCASION[style.id];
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
        ? scopedStudioSuggestions(res.combos, res.assistant_style)
        : studioSuggestions(planned, locked, res.combos, res.unavailable_slot_ids, empty);
      if (res.assistant_style) {
        setBudget(res.assistant_budget ?? null);
        setOccasion(OCCASIONS.find((choice) => choice === res.assistant_style) ?? null);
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
          setNote({ kind: "info", text: t(res.assistant_style ? "noScopedOutfit" : "noCombo") });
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
    const activeOcc = occasion ?? STYLE_OCCASION[style.id];
    const pKey = poolKey(activeOcc, sub);
    const otherSlots = slots.filter((s) => s.slotId !== slotId);
    const effGender = effectiveAudienceForSlots(slots);

    const fallbackRotate = () => {
      const demoPool = getItemsBySubkind(FALLBACK_CATALOG, sub).map(catalogToUi);
      const nextItem = rotatePoolItem(demoPool, target.item.id, direction);
      if (!nextItem) return;
      setSlots((prev) => prev.map((s) => (s.slotId === slotId ? toSlot(nextItem, sub) : s)));
      changed();
    };

    const cachedRaw = (realPoolRef.current[pKey] ?? []).filter((it) => !rejectedProductIdsRef.current.has(it.id));
    if (cachedRaw.length > 0) {
      const nextItem = rotatePoolItem(cachedRaw, target.item.id, direction);
      if (nextItem) {
        const nextSlot = applyCachedCutoutsToSlots([toSlot(nextItem, sub)])[0];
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
          const nextSlot = applyCachedCutoutsToSlots([toSlot(nextItem, sub)])[0];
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
    renderHoverBadge: ({ item }: ProductInfoPortContext) => <BuyBadge item={item} />,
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
          <summary className="surface-pill frost-control pressable"><ShoppingBag size={17} aria-hidden /> {tc("cart")} <CountBadge>{cart.items.length}</CountBadge></summary>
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
          eyebrow={activeStyling ? t(`stylingThemes.${activeStyling}.label`) : style.eyebrow}
          title={title ?? (activeStyling ? t(`stylingThemes.${activeStyling}.title`) : style.title)}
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
            const sub = findCatalog(item.id)?.subkind ?? subkindOf(item);
            const existing = slots.find((slot) => slot.slotId === slotId);
            if (!existing || toSlot(item, sub).slotId !== slotId) return;
            setSlots((prev) => upsertSlot(prev, toSlot(item, sub)));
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
  const [open, setOpen] = useState(false);
  const [text, setText] = useState("");
  const trigger = useRef<HTMLButtonElement>(null);
  const close = useRef<HTMLButtonElement>(null);
  useEffect(() => { if (open) close.current?.focus(); }, [open]);

  function collapse() {
    setOpen(false);
    trigger.current?.focus();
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
      <Button ref={trigger} variant="outline" onClick={() => open ? collapse() : setOpen(true)}
        aria-expanded={open} aria-controls="studio-assistant-panel" aria-label={t("openAssistant")}>
        <Sparkles aria-hidden />{t("assistant")}
      </Button>
      {open && (
        <section id="studio-assistant-panel" className="studio-assistant system-card system-card--elevated animate-surface-rise"
          aria-label={t("assistant")} onKeyDown={(event) => { if (event.key === "Escape") collapse(); }}>
          <header>
            <strong className="eyebrow-label">{t("assistant")}</strong>
            <Button ref={close} variant="ghost" size="icon" onClick={collapse} aria-label={t("collapse")}><X /></Button>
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
        </section>
      )}
    </div>
  );
}
