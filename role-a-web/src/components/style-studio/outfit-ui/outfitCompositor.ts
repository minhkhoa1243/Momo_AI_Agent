import type { OutfitSlot } from "./types";

// Server 3D phụ (Python, cổng 8766) — CHỈ dùng khi đặt NEXT_PUBLIC_OUTFIT_360_API_URL. Mặc định rỗng: trên cloud,
// gọi 127.0.0.1 từ trình duyệt là gọi vào máy NGƯỜI XEM (chờ timeout + Chrome hỏi quyền mạng nội bộ).
const OUTFIT_360_PROXY_BASE = process.env.NEXT_PUBLIC_OUTFIT_360_API_URL ?? "";
const isLocalDev = () => typeof window !== "undefined" && /^(localhost|127\.0\.0\.1)$/.test(window.location.hostname);

function toAbsoluteUrl(src: string): string {
  if (src.startsWith("http://") || src.startsWith("https://") || src.startsWith("data:")) {
    return src;
  }
  if (typeof window === "undefined") return src;
  return `${window.location.origin}${src.startsWith("/") ? src : `/${src}`}`;
}

export async function loadImageCorsSafe(src: string, localSharpUrl: string | null, signal?: AbortSignal): Promise<HTMLImageElement> {
  const abs = toAbsoluteUrl(src);
  const candidates: string[] = [];

  if (abs.startsWith("data:")) {
    candidates.push(abs);
  } else {
    const isSameOrigin = typeof window !== "undefined" && new URL(abs).origin === window.location.origin;
    if (isSameOrigin) {
      candidates.push(abs);
    }
    // Primary built-in Next.js CORS-safe proxy (zero external server required)
    candidates.push(`/api/img-proxy?url=${encodeURIComponent(abs)}`);
    // Optional secondary proxy on 360° Pipeline Server (:8766) — chỉ khi đã cấu hình
    if (OUTFIT_360_PROXY_BASE) candidates.push(`${OUTFIT_360_PROXY_BASE.replace(/\/$/, "")}/img-proxy?url=${encodeURIComponent(abs)}`);
    // Optional fallback proxy on ml-sharp-web (:5173) — chỉ khi chạy trên máy dev
    if (localSharpUrl && isLocalDev()) candidates.push(`${localSharpUrl.replace(/\/$/, "")}/__momo_img_proxy?url=${encodeURIComponent(abs)}`);
    if (!isSameOrigin) {
      candidates.push(abs);
    }
  }

  for (const url of candidates) {
    signal?.throwIfAborted();
    try {
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const el = new Image();
        el.crossOrigin = "anonymous";
        const abort = () => {
          el.onload = el.onerror = null;
          el.removeAttribute("src");
          reject(signal?.reason);
        };
        el.onload = () => {
          signal?.removeEventListener("abort", abort);
          resolve(el);
        };
        el.onerror = () => {
          signal?.removeEventListener("abort", abort);
          reject(new Error(`Failed to load ${url}`));
        };
        signal?.addEventListener("abort", abort, { once: true });
        el.src = url;
      });
      return img;
    } catch {
      // try next candidate
    }
  }

  signal?.throwIfAborted();
  throw new Error(`Không thể tải ảnh món đồ: ${src}`);
}

function drawContained(
  ctx: CanvasRenderingContext2D,
  img: HTMLImageElement,
  boxX: number,
  boxY: number,
  boxW: number,
  boxH: number,
  flipX = false
) {
  const iw = img.naturalWidth || img.width || 1;
  const ih = img.naturalHeight || img.height || 1;
  const scale = Math.min(boxW / iw, boxH / ih);
  const drawW = iw * scale;
  const drawH = ih * scale;
  const dx = boxX + (boxW - drawW) / 2;
  const dy = boxY + (boxH - drawH) / 2;

  ctx.save();
  if (flipX) {
    ctx.translate(dx + drawW, dy);
    ctx.scale(-1, 1);
    ctx.drawImage(img, 0, 0, drawW, drawH);
  } else {
    ctx.drawImage(img, dx, dy, drawW, drawH);
  }
  ctx.restore();
}

type TileBox = { x: number; y: number; w: number; h: number };

function getSnapBoxForSlot(slot: OutfitSlot): TileBox {
  if (slot.placement === "side-left") {
    return { x: 48, y: 470, w: 235, h: 310 };
  }
  const layer = slot.layer;
  if (layer <= 15) return { x: 355, y: 58, w: 250, h: 155 };
  if (layer <= 25) return { x: 382, y: 218, w: 196, h: 92 };
  if (layer <= 45) return { x: 255, y: 316, w: 450, h: 365 };
  if (layer <= 55) return { x: 295, y: 672, w: 370, h: 375 };
  return { x: 295, y: 1038, w: 370, h: 175 };
}

/**
 * Composites all currently visible outfit slots onto a 100% transparent RGBA
 * portrait PNG so TripoSplat (`has_real_alpha = True`) and the instant `.ply`
 * builder only process actual garments with zero background noise.
 */
export async function composeFullOutfitDataUrl(
  slots: OutfitSlot[],
  localSharpUrl = "http://localhost:5173",
  viewSide: "front" | "back" = "front"
): Promise<string> {
  const W = 960;
  const H = 1280;
  const canvas = document.createElement("canvas");
  canvas.width = W;
  canvas.height = H;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas 2D context unavailable");

  // Pure transparent RGBA background (zero beige gradient artifacts!)
  ctx.clearRect(0, 0, W, H);

  const ordered = [...slots].sort((a, b) => a.layer - b.layer);

  const loaded = await Promise.all(
    ordered.map(async (slot) => {
      try {
        const src = viewSide === "back" && slot.item.backImage ? slot.item.backImage : slot.item.image;
        const img = await loadImageCorsSafe(src, localSharpUrl);
        return { slot, img };
      } catch {
        return null;
      }
    })
  );

  for (const entry of loaded) {
    if (!entry) continue;
    const { slot, img } = entry;
    const box = getSnapBoxForSlot(slot);
    const mirrorBack = viewSide === "back" && !slot.item.backImage;

    if (slot.item.renderAsPair) {
      const gap = 18;
      const singleW = (box.w - gap) / 2;
      drawContained(ctx, img, box.x, box.y, singleW, box.h, mirrorBack);
      drawContained(ctx, img, box.x + singleW + gap, box.y, singleW, box.h, !mirrorBack);
    } else {
      drawContained(ctx, img, box.x, box.y, box.w, box.h, mirrorBack);
    }
  }

  return canvas.toDataURL("image/png");
}
