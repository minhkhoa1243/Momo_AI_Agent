"use client";
/** Trang "Xem tất cả" (A7): lưới sản phẩm, bộ lọc (giá, sàn, sao, đã bán), sắp xếp, cuộn vô hạn. */
import { Loader2 } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { ProductCard } from "@/components/chat/product-card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/misc";
import { api } from "@/lib/api-client";
import { useLastChatPath } from "@/lib/chat-route";
import { SEARCH_CTX_KEY } from "@/lib/session-keys";
import { SORTS, SOURCES, type Chip, type Filters, type Intent, type ProductCard as Card, type SearchResponse, type Sort } from "@/lib/contracts/product";


function readCtx(query: string): { intent: Intent | null; chips: Chip[] } {
  try {
    const v = JSON.parse(sessionStorage.getItem(SEARCH_CTX_KEY) ?? "null") as { query?: string; intent?: Intent; chips?: Chip[] } | null;
    if (v?.query === query) return { intent: v.intent ?? null, chips: v.chips ?? [] };
  } catch {
    /* bỏ qua */
  }
  return { intent: null, chips: [] };
}

export function SearchView() {
  const t = useTranslations("search");
  const chatPath = useLastChatPath();
  const ts = useTranslations("sources");
  const ta = useTranslations("app");
  const query = useSearchParams().get("q")?.trim() ?? "";

  const [filters, setFilters] = useState<Filters>({});
  const [draft, setDraft] = useState<Filters>({});
  const [sort, setSort] = useState<Sort>("relevance");
  const [items, setItems] = useState<Card[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [total, setTotal] = useState(0);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const sentinel = useRef<HTMLDivElement>(null);
  const reqSeq = useRef(0);

  const fetchPage = useCallback(
    async (from: string | null) => {
      if (!query) return;
      const seq = ++reqSeq.current;
      if (!from) {
        setItems([]);
        setCursor(null);
        setTotal(0);
      }
      setLoading(true);
      setError(null);
      try {
        const ctx = readCtx(query);
        const res = await api<SearchResponse>("/api/search", { method: "POST", json: { query, intent: ctx.intent, chips: ctx.chips, filters, sort, cursor: from, limit: 24 } });
        if (seq !== reqSeq.current) return; // đã có request mới hơn (đổi bộ lọc) → bỏ kết quả cũ
        setItems((prev) => (from ? [...prev, ...res.items] : res.items));
        setCursor(res.next_cursor ?? null);
        setTotal(res.total);
      } catch (e) {
        if (seq === reqSeq.current) setError(e instanceof Error ? e.message : String(e));
      } finally {
        if (seq === reqSeq.current) setLoading(false);
      }
    },
    [query, filters, sort],
  );

  // Trang đầu: chạy lại khi truy vấn / bộ lọc / sắp xếp đổi
  useEffect(() => {
    const id = setTimeout(() => void fetchPage(null), 0);
    return () => clearTimeout(id);
  }, [fetchPage]);

  // Cuộn vô hạn
  useEffect(() => {
    const el = sentinel.current;
    if (!el || !cursor) return;
    const io = new IntersectionObserver((entries) => {
      if (entries[0]?.isIntersecting && !loading) void fetchPage(cursor);
    }, { rootMargin: "400px" });
    io.observe(el);
    return () => io.disconnect();
  }, [cursor, loading, fetchPage]);

  const num = (v: string) => (v ? Number(v.replace(/\D/g, "")) : undefined);

  const filterPanel = (
    <form
      className="flex flex-col gap-4 text-sm"
      onSubmit={(e) => {
        e.preventDefault();
        setFilters(draft);
      }}
    >
      <fieldset className="flex gap-2">
        <label className="flex-1">
          {t("priceMin")}
          <Input inputMode="numeric" className="mt-1 h-9" value={draft.price_min ?? ""} onChange={(e) => setDraft({ ...draft, price_min: num(e.target.value) })} />
        </label>
        <label className="flex-1">
          {t("priceMax")}
          <Input inputMode="numeric" className="mt-1 h-9" value={draft.price_max ?? ""} onChange={(e) => setDraft({ ...draft, price_max: num(e.target.value) })} />
        </label>
      </fieldset>
      <fieldset>
        <legend className="mb-1">{t("sources")}</legend>
        <div className="flex flex-wrap gap-x-3 gap-y-1">
          {SOURCES.map((s) => (
            <label key={s} className="inline-flex items-center gap-1.5">
              <input
                type="checkbox"
                checked={draft.sources?.includes(s) ?? false}
                onChange={(e) => {
                  const cur = draft.sources ?? [];
                  setDraft({ ...draft, sources: e.target.checked ? [...cur, s] : cur.filter((x) => x !== s) });
                }}
              />
              {ts(s)}
            </label>
          ))}
        </div>
      </fieldset>
      <label>
        {t("minRating")}
        <select className="surface-pill mt-1 h-9 w-full rounded-full px-3" value={draft.min_rating ?? ""} onChange={(e) => setDraft({ ...draft, min_rating: e.target.value ? Number(e.target.value) : undefined })}>
          <option value="">{t("any")}</option>
          {[4, 4.5, 4.8].map((r) => (
            <option key={r} value={r}>
              ≥ {r}★
            </option>
          ))}
        </select>
      </label>
      <label>
        {t("minSold")}
        <select className="surface-pill mt-1 h-9 w-full rounded-full px-3" value={draft.min_sold ?? ""} onChange={(e) => setDraft({ ...draft, min_sold: e.target.value ? Number(e.target.value) : undefined })}>
          <option value="">{t("any")}</option>
          {[100, 1000, 10000].map((n) => (
            <option key={n} value={n}>
              ≥ {n.toLocaleString("vi-VN")}
            </option>
          ))}
        </select>
      </label>
      <Button type="submit" size="sm">
        {t("apply")}
      </Button>
    </form>
  );

  return (
    <div className="flex flex-col">
      <div className="mx-auto flex w-full max-w-7xl flex-1 flex-col gap-4 p-3 sm:p-4 lg:flex-row">
        {/* Điện thoại: bộ lọc gập sẵn để kết quả nằm ngay màn hình đầu. Desktop: luôn hiện ở cột trái. */}
        <details className="surface rounded-3xl p-4 lg:hidden">
          <summary className="cursor-pointer text-sm font-semibold">{t("filters")}</summary>
          <div className="mt-3">{filterPanel}</div>
        </details>
        <aside className="surface hidden rounded-[28px] p-4 lg:sticky lg:top-[calc(var(--topbar-h)+16px)] lg:block lg:w-64 lg:shrink-0 lg:self-start">
          <h2 className="mb-3 text-sm font-semibold">{t("filters")}</h2>
          {filterPanel}
        </aside>
        <section className="min-w-0 flex-1">
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
            <div>
              <h1 className="text-2xl font-bold leading-snug">{t("title")}</h1>
              {query && <p className="text-sm text-muted-foreground">{t("results", { total, query })}</p>}
              {query && (
                <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs">
                  <a
                    href={`https://shopee.vn/search?keyword=${encodeURIComponent(query)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-full bg-orange-500/12 px-2.5 py-1 font-medium text-orange-700 transition hover:bg-orange-500/20 dark:text-orange-300"
                  >
                    Shopee ↗
                  </a>
                  <a
                    href={`https://www.tiktok.com/search?q=${encodeURIComponent(`${query} tiktok shop`)}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="inline-flex items-center gap-1 rounded-full bg-neutral-900/10 px-2.5 py-1 font-medium text-neutral-800 transition hover:bg-neutral-900/20 dark:bg-neutral-100/12 dark:text-neutral-200"
                  >
                    TikTok Shop ↗
                  </a>
                </div>
              )}
            </div>
            <label className="flex items-center gap-2 text-sm">
              {t("sort")}
              <select className="surface-pill h-9 rounded-full px-3" value={sort} onChange={(e) => setSort(e.target.value as Sort)}>
                {SORTS.map((s) => (
                  <option key={s} value={s}>
                    {t(`sorts.${s}`)}
                  </option>
                ))}
              </select>
            </label>
          </div>
          {!query && (
            <p className="py-10 text-center text-sm text-muted-foreground">
              {t("noQuery")}{" "}
              <Link href={chatPath} className="text-primary hover:underline">
                {ta("back")}
              </Link>
            </p>
          )}
          {error && (
            <p className="surface rounded-2xl p-3 text-sm text-destructive" role="alert">
              {error}
            </p>
          )}
          {query && !loading && !error && items.length === 0 && <p className="py-10 text-center text-sm text-muted-foreground">{t("empty")}</p>}
          <div className="product-grid-frame"><div className="product-grid">
            {items.map((p) => (
              <ProductCard key={p.id} p={p} />
            ))}
          </div></div>
          <div ref={sentinel} className="flex h-16 items-center justify-center text-sm text-muted-foreground">
            {loading ? <Loader2 className="size-5 animate-spin" /> : items.length > 0 && !cursor ? t("end") : null}
          </div>
        </section>
      </div>
    </div>
  );
}
