"use client";
import { createContext, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { useViewer } from "@/hooks/use-viewer";
import { api } from "@/lib/api-client";
import { MAX_GUEST_CART_ITEMS, SavedItemSchema, toSavedItem, type SavedItem } from "@/lib/contracts/cart";
import type { ProductCard } from "@/lib/contracts/product";

const KEY = "momo-cart-v1";
const EMPTY: SavedItem[] = [];
const Cart = createContext<{
  items: SavedItem[];
  ready: boolean;
  pending: ReadonlySet<string>;
  failed: boolean;
  toggle: (product: ProductCard | SavedItem) => Promise<void>;
}>({ items: EMPTY, ready: false, pending: new Set(), failed: false, toggle: async () => {} });

function readGuestCart() {
  try {
    const rows: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
    return Array.isArray(rows) ? rows.flatMap((row) => {
      const parsed = SavedItemSchema.safeParse(row);
      return parsed.success ? [parsed.data] : [];
    }) : EMPTY;
  } catch {
    return EMPTY;
  }
}

export function CartProvider({ children }: { children: ReactNode }) {
  const { info } = useViewer();
  const scope = info?.viewer.kind === "user" ? `user:${info.viewer.email ?? info.viewer.name ?? ""}` : info ? "guest" : null;
  const [loaded, setLoaded] = useState<{ scope: string; items: SavedItem[] }>();
  const items = loaded && loaded.scope === scope ? loaded.items : null;
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set());
  const [failed, setFailed] = useState(false);
  const inflight = useRef(new Set<string>());
  const guest = scope === "guest";

  useEffect(() => {
    if (!scope) return;
    let active = true;
    if (guest) {
      const refresh = () => setLoaded({ scope, items: readGuestCart() });
      queueMicrotask(() => { if (active) refresh(); });
      window.addEventListener("storage", refresh);
      return () => { active = false; window.removeEventListener("storage", refresh); };
    }
    api<{ items: SavedItem[] }>("/api/saved-items", { cache: "no-store" })
      .then((result) => { if (active) setLoaded({ scope, items: result.items }); })
      .catch(() => { if (active) setFailed(true); });
    return () => { active = false; };
  }, [scope, guest]);

  async function toggle(product: ProductCard | SavedItem) {
    if (!scope || !items || inflight.current.has(product.id)) return;
    inflight.current.add(product.id);
    setPending(new Set(inflight.current));
    setFailed(false);
    try {
      const row = toSavedItem(product);
      const current = guest ? readGuestCart() : items;
      const remove = current.some((item) => item.id === row.id);
      const apply = (list: SavedItem[]) => remove ? list.filter((item) => item.id !== row.id) : [row, ...list];
      if (guest) {
        const next = apply(current);
        if (next.length > MAX_GUEST_CART_ITEMS) throw new Error("Cart is full");
        localStorage.setItem(KEY, JSON.stringify(next));
        setLoaded({ scope, items: next });
      } else {
        if (remove) await api("/api/saved-items", { method: "DELETE", json: { id: row.id } });
        else await api("/api/saved-items", { method: "PUT", json: row });
        setLoaded((current) => current?.scope === scope ? { scope, items: apply(current.items) } : current);
      }
    } catch {
      setFailed(true);
    } finally {
      inflight.current.delete(product.id);
      setPending(new Set(inflight.current));
    }
  }

  return <Cart.Provider value={{ items: items ?? EMPTY, ready: items !== null, pending, failed, toggle }}>{children}</Cart.Provider>;
}

export function useCart() {
  return useContext(Cart);
}
