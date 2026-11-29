import type { OutfitItemData } from "../components/outfit-ui";
import type { ItemSubkind, SlotKind } from "./outfit-catalog";

const AGENT_API_BASE =
  (typeof process !== "undefined" && process.env?.NEXT_PUBLIC_AGENT_API_URL) || "http://localhost:8000";

export type AgentProductCard = {
  id: string;
  source: string;
  title: string;
  brand?: string | null;
  category: string;
  price: number;
  original_price?: number | null;
  currency?: string;
  shop_name?: string;
  url: string;
  affiliate_url?: string | null;
  images?: string[];
  attributes?: Record<string, unknown>;
  why_recommended?: string;
};

export type AgentSearchResult = {
  items: OutfitItemData[];
  total: number;
  latencyMs: number;
  failedSources: string[];
  mode: "agent-rag" | "offline-fallback";
};

function formatVnd(price: number): string {
  if (!Number.isFinite(price) || price <= 0) return "";
  return `${price.toLocaleString("vi-VN")} ₫`;
}

export function mapSlotToAgentCategory(slotIdOrZone: string): string | undefined {
  switch (slotIdOrZone) {
    case "top":
      return "tops";
    case "bottom":
      return "bottoms";
    case "shoes":
      return "shoes";
    case "bag":
      return "bags";
    case "hat":
    case "eyewear":
    case "necklace":
    case "gap-top":
      return "accessories";
    default:
      return undefined;
  }
}

export function inferSubkindFromProduct(card: AgentProductCard, fallbackSlot?: string): ItemSubkind {
  const title = card.title.toLowerCase();
  const cat = (card.category || "").toLowerCase();

  if (/(nón|mũ|cap|beanie|bucket|hat)/.test(title)) return "hat";
  if (/(kính|sunglass|eyewear|gọng)/.test(title)) return "eyewear";
  if (/(dây chuyền|vòng cổ|necklace|pendant)/.test(title)) return "necklace";
  if (cat === "bags" || /(túi|balo|backpack|tote|crossbody|bag)/.test(title)) return "bag";
  if (cat === "shoes" || /(giày|sneaker|boot|loafer|sandal|dép|shoe)/.test(title)) return "shoes";
  if (cat === "bottoms" || /(quần|jeans|denim|trouser|short|pant|kaki|chino)/.test(title)) return "bottom";
  if (cat === "tops" || cat === "outerwear" || /(áo|jacket|hoodie|sweater|polo|shirt|tee|blazer|coat)/.test(title)) {
    return "top";
  }

  if (fallbackSlot === "hat" || fallbackSlot === "eyewear" || fallbackSlot === "necklace" || fallbackSlot === "bag" || fallbackSlot === "bottom" || fallbackSlot === "shoes") {
    return fallbackSlot;
  }
  return "top";
}

export function mapAgentCardToUiItem(card: AgentProductCard, fallbackSlot?: string): OutfitItemData {
  const subkind = inferSubkindFromProduct(card, fallbackSlot);
  const img = card.images?.[0] || "/blender-icons/acc-sunglasses-3d.png";

  return {
    id: card.id,
    name: card.title,
    brand: card.brand || card.shop_name || card.source.toUpperCase(),
    image: img,
    renderAsPair: subkind === "shoes",
    iconHint:
      subkind === "hat" || subkind === "eyewear" || subkind === "necklace" || subkind === "bag"
        ? subkind
        : "garment",
    productMeta: {
      price: formatVnd(card.price),
      priceAmount: card.price,
      currency: card.currency || "VND",
      sku: card.id,
      buyUrl: card.affiliate_url || card.url,
      description: card.why_recommended,
      extra: {
        source: card.source,
        category: card.category,
        subkind,
        attributes: card.attributes
      }
    }
  };
}

export async function checkAgentHealth(): Promise<{
  online: boolean;
  dbBackend?: string;
  llmMode?: string;
}> {
  try {
    const res = await fetch(`${AGENT_API_BASE.replace(/\/$/, "")}/health`, {
      signal: AbortSignal.timeout(1500)
    });
    if (!res.ok) return { online: false };
    const data = (await res.json()) as { database?: string; llm_mode?: string };
    return {
      online: true,
      dbBackend: data.database,
      llmMode: data.llm_mode
    };
  } catch {
    return { online: false };
  }
}

/**
 * Searches the unified MoMo AI Agent (`POST /v1/search`):
 * - Uses Hybrid RAG (FTS + Vector Embeddings) for items already indexed in Supabase/SQLite DB.
 * - Runs live parallel connectors & AI extractor for unseen brands/items (`abcxyz`).
 */
export async function searchViaAgent(
  query: string,
  slotOrZone: string,
  pageSize = 6
): Promise<AgentSearchResult> {
  const trimmed = query.trim();
  if (!trimmed) {
    return { items: [], total: 0, latencyMs: 0, failedSources: [], mode: "offline-fallback" };
  }

  // If user pasted a direct product URL from any brand, call the Agentic Web Extractor first
  if (/^https?:\/\//i.test(trimmed)) {
    try {
      const res = await fetch(`${AGENT_API_BASE.replace(/\/$/, "")}/v1/extract/url`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: trimmed }),
        signal: AbortSignal.timeout(15_000)
      });
      if (res.ok) {
        const data = (await res.json()) as { product?: AgentProductCard };
        if (data.product) {
          return {
            items: [mapAgentCardToUiItem(data.product, slotOrZone)],
            total: 1,
            latencyMs: 0,
            failedSources: [],
            mode: "agent-rag"
          };
        }
      }
    } catch {
      // fall through to standard search
    }
  }

  try {
    const category = mapSlotToAgentCategory(slotOrZone);
    const res = await fetch(`${AGENT_API_BASE.replace(/\/$/, "")}/v1/search`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        query: trimmed,
        category,
        page: 1,
        page_size: pageSize,
        locale: "vi"
      }),
      signal: AbortSignal.timeout(8_000)
    });

    if (!res.ok) {
      return { items: [], total: 0, latencyMs: 0, failedSources: ["agent_api"], mode: "offline-fallback" };
    }

    const data = (await res.json()) as {
      items?: AgentProductCard[];
      total?: number;
      latency_ms?: number;
      failed_sources?: string[];
    };

    return {
      items: (data.items ?? []).map((card) => mapAgentCardToUiItem(card, slotOrZone)),
      total: data.total ?? 0,
      latencyMs: data.latency_ms ?? 0,
      failedSources: data.failed_sources ?? [],
      mode: "agent-rag"
    };
  } catch {
    return { items: [], total: 0, latencyMs: 0, failedSources: ["agent_offline"], mode: "offline-fallback" };
  }
}

export function inferSlotKind(item: OutfitItemData, fallbackKind: SlotKind = "top"): ItemSubkind {
  const extraSub = item.productMeta?.extra?.subkind;
  if (
    extraSub === "hat" ||
    extraSub === "eyewear" ||
    extraSub === "necklace" ||
    extraSub === "bag" ||
    extraSub === "top" ||
    extraSub === "bottom" ||
    extraSub === "shoes"
  ) {
    return extraSub;
  }
  const text = `${item.name} ${item.brand}`.toLowerCase();
  if (/(nón|mũ|cap|hat)/.test(text)) return "hat";
  if (/(kính|sunglass|eyewear)/.test(text)) return "eyewear";
  if (/(dây chuyền|vòng cổ|necklace)/.test(text)) return "necklace";
  if (/(túi|balo|backpack|tote|bag)/.test(text)) return "bag";
  if (/(giày|sneaker|boot|loafer|shoe)/.test(text)) return "shoes";
  if (/(quần|jeans|denim|trouser|short|pant)/.test(text)) return "bottom";
  return fallbackKind === "head" ? "hat" : fallbackKind;
}
