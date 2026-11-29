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
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type FormEvent } from "react";
import { OutfitStage, type OutfitItemData, type OutfitSlot, type ProductInfoPortContext } from "@/components/style-studio/outfit-ui";
import { useViewer } from "@/hooks/use-viewer";
import { ApiCallError, api } from "@/lib/api-client";
import type { ComposeResponse, GarmentItem as CGarment, Occasion } from "@/lib/contracts/outfit";
import type { ProductCard, SearchResponse } from "@/lib/contracts/product";
import { STUDIO_SEED_KEY } from "@/lib/session-keys";
import type { SavedOutfit } from "@/lib/store/types";
import { FALLBACK_CATALOG, OUTFIT_STYLES, getItemsBySubkind, getRecommendations, type ItemSubkind } from "@/lib/style-studio/outfit-catalog";
import {
  buildDemoSlots, candidateToUi, catalogToUi, comboItemToSlot, formatVnd, outfitTotal, productToUi, rotatePoolItem, slotToCategory, slotToComboItem,
  subkindOf, toSlot, upsertSlot, SUBKIND_ROTATE_QUERY, SUBKIND_TO_CATEGORY,
} from "@/lib/style-studio/layers";
import { momoSplat3DProvider } from "@/lib/style-studio/splat3d-provider";
import { parseStudioPrompt } from "@/lib/studio-prompt";
import "./style-studio.css";
import "./style-studio-ports.css";

const FONTS = "https://fonts.googleapis.com/css2?family=DM+Mono:wght@400;500&family=Manrope:wght@400;500;600;700;800&family=Playfair+Display:ital,wght@0,500;0,600;1,500&display=swap";
const OCCASIONS: Occasion[] = ["casual", "work", "date", "party", "sport"];
/** Dịp mặc → style (theme, chữ, màu nền) có sẵn trong outfit-catalog. */
const OCCASION_STYLE: Record<Occasion, string> = { casual: "weekend", work: "minimal-office", date: "smart-casual", party: "monochrome", sport: "street-denim" };
/** Style rìa ngoài → dịp mặc gửi cho /api/outfit/compose khi bấm Shuffle rìa. */
const STYLE_OCCASION: Record<string, Occasion> = { weekend: "casual", "minimal-office": "work", "smart-casual": "date", monochrome: "party", "street-denim": "sport" };

const noop = () => () => {};

export function StyleStudioView() {
  // Đọc sessionStorage (món từ chat) → chỉ render sau khi mount để HTML server/client không lệch
  const mounted = useSyncExternalStore(noop, () => true, () => false);
  return (
    <div className="momo-style-studio">
      <link rel="stylesheet" href={FONTS} precedence="default" />
      {mounted ? <Studio /> : null}
    </div>
  );
}

function seededSlots(): OutfitSlot[] {
  const base = buildDemoSlots(0);
  if (!new URLSearchParams(window.location.search).has("seed")) return base;
  try {
    const p = JSON.parse(sessionStorage.getItem(STUDIO_SEED_KEY) ?? "null") as ProductCard | null;
    return p?.title ? upsertSlot(base, toSlot(productToUi(p))) : base;
  } catch {
    return base;
  }
}

type Note = { kind: "info" | "error"; text: string; login?: boolean } | null;

function Studio() {
  const t = useTranslations("styleStudio");
  const { info } = useViewer();
  const user = info?.viewer.kind === "user" ? info.viewer : null;

  const [styleIndex, setStyleIndex] = useState(0);
  const [slots, setSlots] = useState<OutfitSlot[]>(seededSlots);
  const [title, setTitle] = useState<string | null>(null); // tiêu đề riêng của outfit đã lưu (mặc định: tên style)
  const [pulse, setPulse] = useState(false);
  const [budget, setBudget] = useState<number | null>(null);
  const [occasion, setOccasion] = useState<Occasion | null>(null);
  const [locked, setLocked] = useState<Set<string>>(() => new Set());
  const [busy, setBusy] = useState<null | "compose" | "save">(null);
  const [note, setNote] = useState<Note>(null);
  const [saved, setSaved] = useState<SavedOutfit[] | null>(null);
  const [savedOpen, setSavedOpen] = useState(false);
  const [savedId, setSavedId] = useState<string | null>(null);
  const seed = useRef(1);
  const realPoolRef = useRef<Partial<Record<ItemSubkind, OutfitItemData[]>>>({});
  const rotatingRef = useRef<Set<string>>(new Set());

  const style = OUTFIT_STYLES[styleIndex] ?? OUTFIT_STYLES[0];
  const pickStyle = (id: string) => setStyleIndex(Math.max(0, OUTFIT_STYLES.findIndex((s) => s.id === id)));
  const changed = () => setSavedId(null);

  const fail = (e: unknown) =>
    setNote({ kind: "error", text: e instanceof Error ? e.message : String(e), login: e instanceof ApiCallError && (e.status === 401 || e.status === 429) && !user });

  // ---------- Đã lưu (Supabase) ----------
  const loadSaved = useCallback(async () => {
    try {
      setSaved((await api<{ items: SavedOutfit[] }>("/api/outfits", { cache: "no-store" })).items);
    } catch {
      setSaved([]);
    }
  }, []);
  useEffect(() => {
    if (user) void loadSaved(); // eslint-disable-line react-hooks/set-state-in-effect -- tải dữ liệu từ server khi biết là user
  }, [user, loadSaved]);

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
      setSaved((l) => [out, ...(l ?? [])]);
      setSavedId(out.id);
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
    setSavedOpen(false);
    setNote(null);
  }

  async function deleteSaved(o: SavedOutfit) {
    if (!window.confirm(t("deleteConfirm"))) return;
    try {
      await api(`/api/outfits/${o.id}`, { method: "DELETE" });
      setSaved((l) => (l ?? []).filter((x) => x.id !== o.id));
      if (savedId === o.id) setSavedId(null);
    } catch (e) {
      fail(e);
    }
  }

  // ---------- Gợi ý cả bộ từ hàng thật (C: /api/outfit/compose, sản phẩm lấy từ kho của B) ----------
  async function compose(over: { budget?: number | null; occasion?: Occasion | null; fallbackDemoIndex?: number } = {}) {
    const b = over.budget !== undefined ? over.budget : budget;
    const o = over.occasion !== undefined ? over.occasion : occasion;
    if (slots.every((s) => locked.has(s.slotId))) {
      setNote({ kind: "info", text: t("allLocked") });
      return;
    }
    setBusy("compose");
    setNote(null);
    try {
      const req: CGarment[] = slots.map((s) => {
        const cat = SUBKIND_TO_CATEGORY[subkindOf(s.item)];
        const keep = locked.has(s.slotId);
        const price = s.item.productMeta?.priceAmount ?? 0;
        return {
          id: s.slotId, category: cat, locked: keep, image_url: /^https?:/.test(s.item.image) ? s.item.image : null,
          product: keep ? { id: s.item.id, source: String(s.item.productMeta?.extra?.source ?? "demo"), title: s.item.name, brand: s.item.brand, category: cat, price, url: s.item.productMeta?.buyUrl ?? null, images: [s.item.image] } : null,
        };
      });
      const res = await api<ComposeResponse>("/api/outfit/compose", {
        method: "POST",
        json: { items: req, constraints: { budget: b, occasion: o }, num_combos: 3, seed: seed.current++ },
      });
      const combo = res.combos[0];
      if (!combo) {
        if (over.fallbackDemoIndex !== undefined) {
          setSlots(buildDemoSlots(over.fallbackDemoIndex));
          setTitle(null);
          changed();
        } else {
          setNote({ kind: "info", text: t("noCombo") });
        }
        return;
      }
      // C có thể đổi thứ tự → ghép lại theo danh mục, mỗi món của C lấp 1 slot cùng danh mục
      const queue = new Map<string, OutfitSlot[]>();
      for (const s of slots) {
        const cat = SUBKIND_TO_CATEGORY[subkindOf(s.item)];
        queue.set(cat, [...(queue.get(cat) ?? []), s]);
      }
      let next = slots;
      for (const ci of combo.items) {
        const target = queue.get(ci.slot)?.shift();
        if (!target || locked.has(target.slotId) || !ci.product) continue;
        const ui = candidateToUi(ci.product, subkindOf(target.item));
        next = next.map((s) => (s.slotId === target.slotId ? toSlot(ui, subkindOf(target.item)) : s));
      }
      setSlots(next);
      setTitle(null); // tiêu đề lớn giữ tên style (typography editorial của theme); lý do của C hiện ở trợ lý
      if (o && over.fallbackDemoIndex === undefined) pickStyle(OCCASION_STYLE[o]);
      changed();
      setPulse(true);
      setTimeout(() => setPulse(false), 280);
      const total = formatVnd(combo.total_price);
      setNote({ kind: "info", text: `${combo.reason ? `${combo.reason}. ` : ""}${total ? t("total", { total }) : ""}${combo.within_budget ? "" : ` · ${t("overBudget")}`}${res.relaxed_constraints?.length ? ` · ${t("relaxed")}` : ""}` });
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
      const res = await api<SearchResponse>("/api/search", {
        method: "POST",
        json: { query: SUBKIND_ROTATE_QUERY[sub], intent: { category: SUBKIND_TO_CATEGORY[sub] }, limit: 12 },
      });
      const realItems = (res.items ?? []).map((p) => productToUi(p, sub));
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
  }, [slots]);

  function onPrompt(text: string): boolean {
    const p = parseStudioPrompt(text);
    if (!p.understood) {
      setNote({ kind: "info", text: t("promptHelp") });
      return false;
    }
    const nb = p.clearBudget ? null : (p.budget ?? budget);
    const no = p.occasion ?? occasion;
    setBudget(nb);
    setOccasion(no);
    void compose({ budget: nb, occasion: no });
    return true;
  }

  // ---------- Hành vi gốc của apps/web (catalog demo) + tìm món thật qua BFF ----------
  const findCatalog = (id: string) => FALLBACK_CATALOG.find((i) => i.id === id);

  const remoteSearch = useCallback(async (query: string, slotOrZone: string): Promise<OutfitItemData[]> => {
    const q = query.trim();
    if (!q) return [];
    try {
      const category = slotToCategory(slotOrZone);
      const res = await api<SearchResponse>("/api/search", { method: "POST", json: { query: q, intent: category ? { category } : null, limit: 6 } });
      return (res.items ?? []).map((p) => productToUi(p, slotOrZone === "gap-top" ? undefined : slotOrZone));
    } catch {
      return []; // SearchLine vẫn hiện gợi ý từ catalog demo
    }
  }, []);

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
        onOccasion={(o) => { const next = occasion === o ? null : o; setOccasion(next); if (next) pickStyle(OCCASION_STYLE[next]); }}
        budget={budget}
        onClearBudget={() => setBudget(null)}
        busy={busy}
        note={note}
        onPrompt={onPrompt}
        onCompose={() => void compose()}
        onSave={() => void save()}
        savedDone={Boolean(savedId)}
      />
    ),
  };

  return (
    <main className="app-shell">
      <header className="topbar">
        <Link className="brand" href="/" aria-label={t("backToChat")}>
          momo<span>style</span>
        </Link>
        <nav>
          <Link href="/">{t("navChat")}</Link>
          <a className="nav-active" href="#studio">Style studio</a>
          <button type="button" className="topbar-link" onClick={() => setSavedOpen((v) => !v)} aria-expanded={savedOpen}>
            {t("navSaved")}
            {user && saved?.length ? ` (${saved.length})` : ""}
          </button>
        </nav>
        {user ? (
          <Link className="profile" href="/profile" aria-label={t("account")} title={user.email ?? ""}>
            <span>{(user.name ?? user.email ?? "?").slice(0, 2).toUpperCase()}</span>
          </Link>
        ) : (
          <Link className="profile profile--login" href="/login?next=/studio">
            <span>{t("login")}</span>
          </Link>
        )}
      </header>

      {savedOpen && <SavedPanel user={Boolean(user)} saved={saved} activeId={savedId} onOpen={openSaved} onDelete={(o) => void deleteSaved(o)} onClose={() => setSavedOpen(false)} />}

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
  budget: number | null;
  onClearBudget: () => void;
  busy: null | "compose" | "save";
  note: Note;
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

function SavedPanel({ user, saved, activeId, onOpen, onDelete, onClose }: {
  user: boolean;
  saved: SavedOutfit[] | null;
  activeId: string | null;
  onOpen: (o: SavedOutfit) => void;
  onDelete: (o: SavedOutfit) => void;
  onClose: () => void;
}) {
  const t = useTranslations("styleStudio");
  return (
    <aside className="studio-saved" aria-label={t("navSaved")}>
      <header>
        <strong>{t("navSaved")}</strong>
        <button type="button" onClick={onClose} aria-label={t("collapse")}>×</button>
      </header>
      {!user ? (
        <p>
          <Link href="/login?next=/studio">{t("login")}</Link> {t("savedLogin")}
        </p>
      ) : saved === null ? (
        <p>…</p>
      ) : saved.length === 0 ? (
        <p>{t("savedEmpty")}</p>
      ) : (
        <ul>
          {saved.map((o) => {
            const img = o.items.find((i) => i.product?.images?.[0])?.product?.images[0];
            return (
              <li key={o.id} className={o.id === activeId ? "is-active" : ""}>
                <button type="button" onClick={() => onOpen(o)}>
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  {img ? <img src={img} alt="" /> : <span className="studio-saved__ph" />}
                  <span>
                    <b>{o.reason ?? "Outfit"}</b>
                    <small>{formatVnd(o.totalPrice) || "—"} · {new Date(o.createdAt).toLocaleDateString("vi-VN")}</small>
                  </span>
                </button>
                <button type="button" className="studio-saved__del" onClick={() => onDelete(o)} aria-label={t("deleteSaved")}>×</button>
              </li>
            );
          })}
        </ul>
      )}
    </aside>
  );
}
