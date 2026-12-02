/**
 * Module outfit GIẢ (OUTFIT_MODE=mock) — cùng hợp đồng với role-c-outfit (C9).
 * Muốn chạy với code thật của C ngay trên máy: chạy role-c-outfit ở cổng 8001 rồi đặt
 * OUTFIT_MODE=http, OUTFIT_URL=http://localhost:8001 (module C cũng chạy không cần key).
 */
import type { Combo, ComboItem, ComposeRequest, GarmentItem, Mannequin, RenderJob } from "@/lib/contracts/outfit";
import type { Category } from "@/lib/contracts/product";
import type { HealthResult, OutfitCall, OutfitClient, OutfitResult } from "../types";
import { getCatalog, productImage } from "./catalog";

const jobs = new Map<string, { job: RenderJob; startedAt: number; colors: string[] }>();
const combos = new Map<string, Combo>();
const AI_LABEL = "Ảnh minh họa do AI tạo — độ vừa thực tế hãy xem bảng size của shop";
const RENDER_MS = 4000;

function mannequinSvg(colors: string[]): string {
  const blocks = colors
    .slice(0, 3)
    .map((c, i) => `<rect x="70" y="${70 + i * 70}" width="60" height="60" rx="8" fill="${c}"/>`)
    .join("");
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 200 300"><rect width="200" height="300" fill="#ece9e4"/><circle cx="100" cy="40" r="22" fill="#c4bfba"/><rect x="65" y="65" width="70" height="210" rx="20" fill="#c4bfba"/>${blocks}<text x="100" y="292" font-size="9" text-anchor="middle" fill="#666">MOCK</text></svg>`;
  return `data:image/svg+xml;utf8,${encodeURIComponent(svg)}`;
}

const HEX: Record<string, string> = { white: "#f2f2ee", denim: "#4b6991", black: "#1f1f22", olive: "#696e37" };

function decompose(): { items: GarmentItem[] } {
  const items: GarmentItem[] = [
    { id: "tops_0", category: "tops", color: "white", style: "casual", confidence: 0.9 },
    { id: "bottoms_1", category: "bottoms", color: "denim", style: "casual", confidence: 0.9 },
    { id: "shoes_2", category: "shoes", color: "black", style: "casual", confidence: 0.8 },
  ].map((i) => ({ ...i, category: i.category as Category, image_url: productImage(i.category as Category, i.color) }));
  return { items };
}

function compose(req: ComposeRequest): { combos: Combo[]; relaxed_constraints: string[]; latency_ms: number } {
  const catalog = getCatalog();
  const gender = req.gender ?? req.items.find((i) => i.product)?.product?.gender ?? null;
  const pick = (cat: Category, n: number) =>
    catalog
      .filter((p) => p._category === cat && (!gender || p._gender === "unisex" || p._gender === gender))
      .filter((p) => !req.constraints.budget || p.price <= req.constraints.budget)
      .slice(0, 6)[n % 6];
  const out: Combo[] = [];
  for (let k = 0; k < (req.num_combos ?? 3); k++) {
    const items: ComboItem[] = req.items.map((it) => {
      if (it.locked) return { slot: it.category, locked: true, source_item: it, product: it.product ?? null };
      const p = pick(it.category, k + (req.seed ?? 0));
      return {
        slot: it.category,
        locked: false,
        product: p
          ? { id: p.id, source: p.source, title: p.title, brand: p.brand, category: it.category, price: p.price, url: p.url, images: p.images }
          : null,
      };
    });
    const total = items.reduce((s, i) => s + (i.product?.price ?? 0), 0);
    const id = `mock${k}${(req.seed ?? 0) % 1000}${items.map((i) => i.product?.id.length ?? 0).join("")}`.replace(/\W/g, "").padEnd(16, "0").slice(0, 16);
    const combo: Combo = {
      id,
      items,
      total_price: total,
      within_budget: true,
      score: { color: 0.9, formality: 0.85, occasion: 0.8, total: 0.86 - k * 0.03 },
      reason: ["Nền trung tính, dễ mặc", "Cùng tông, hợp đi chơi", "Một điểm nhấn màu"][k % 3],
      flatlay_url: null,
    };
    combos.set(id, combo);
    out.push(combo);
  }
  return { combos: out, relaxed_constraints: [], latency_ms: 50 };
}

function startRender(body: { combo_id?: string; combo?: Combo; mannequin_id: string }): OutfitResult {
  const combo = body.combo ?? (body.combo_id ? combos.get(body.combo_id) : undefined);
  if (!combo) return { status: 404, body: { detail: "combo không còn trong store — gửi kèm combo đầy đủ" } };
  const id = crypto.randomUUID().replace(/-/g, "").slice(0, 16);
  const job: RenderJob = {
    render_id: id, status: "queued", step: "queued", mannequin_id: body.mannequin_id, combo_id: combo.id,
    fallback_flatlay_url: null, ai_label: AI_LABEL,
  };
  const colors = combo.items.map((i) => HEX[String(i.source_item?.color ?? i.product?.attributes?.color ?? "")] ?? "#6b7a99");
  jobs.set(id, { job, startedAt: Date.now(), colors });
  return { status: 202, body: job };
}

function renderStatus(id: string): OutfitResult {
  const entry = jobs.get(id);
  if (!entry) return { status: 404, body: { detail: "render_id không tồn tại" } };
  const t = Date.now() - entry.startedAt;
  const { job, colors } = entry;
  const steps = ["preparing", "removing_background", "rendering:mock", "uploading"];
  if (t >= RENDER_MS) {
    return { status: 200, body: { ...job, status: "done", step: "done", provider: "mock", duration_ms: RENDER_MS, image_url: mannequinSvg(colors) } };
  }
  return { status: 200, body: { ...job, status: "running", step: steps[Math.floor((t / RENDER_MS) * steps.length)] } };
}

function mannequin(q: URLSearchParams): Mannequin {
  const gender = q.get("gender") === "male" ? "male" : "female";
  const h = Number(q.get("height_cm") ?? 0);
  const band = !h ? "medium" : h < (gender === "male" ? 165 : 155) ? "short" : h < (gender === "male" ? 175 : 165) ? "medium" : "tall";
  return { id: `${gender}_${band}_regular`, gender, height_band: band, body_shape: "regular", image_url: mannequinSvg([]) };
}

export class MockOutfitClient implements OutfitClient {
  readonly name = "mock";

  async call({ endpoint, body, query }: OutfitCall): Promise<OutfitResult> {
    switch (endpoint.name) {
      case "product_cutout":
        return { status: 200, body: { image_url: null } };
      case "product_cutout_batch": {
        const items = (body as { items?: unknown[] })?.items ?? [];
        return { status: 200, body: { results: items.map(() => ({ image_url: null })) } };
      }
      case "studio_ai":
        return { status: 503, body: { error: { code: "STUDIO_AI_UNAVAILABLE" } } };
      case "studio_ai_status":
        return { status: 404, body: {} };
      case "decompose":
        return { status: 200, body: { source_image_url: (body as { image_url?: string })?.image_url ?? "", ...decompose(), provider: "mock", latency_ms: 30 } };
      case "compose":
        if ((body as ComposeRequest).style_query) {
          return { status: 200, body: { combos: [], relaxed_constraints: [], latency_ms: 0, reference_status: "unavailable" } };
        }
        return { status: 200, body: compose(body as ComposeRequest) };
      case "render":
        return startRender(body as { combo_id?: string; combo?: Combo; mannequin_id: string });
      case "render_status":
        return renderStatus(endpoint.path.split("/").pop() ?? "");
      case "mannequin_match":
        return { status: 200, body: mannequin(query ?? new URLSearchParams()) };
    }
  }

  async health(): Promise<HealthResult> {
    return { ok: true, latencyMs: 0, detail: "mock" };
  }
}
