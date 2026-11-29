import type { Splat3DProviderPort, Splat3DRequest, Splat3DResult } from "@/components/style-studio/outfit-ui";
import { computeSplatCacheKey, getCachedSplat, putCachedSplat } from "./spz-offline-cache";

const SH_C0 = 0.28209479177387814;
// Server 360° (FASHN → TripoSplat → SPZ, apps/web/scripts/outfit_360_pipeline_server.py) — CHỈ dùng khi đặt
// NEXT_PUBLIC_OUTFIT_360_API_URL. Mặc định rỗng → đi thẳng tới bản dựng 3D ngay trong trình duyệt (bước 2–3).
const OUTFIT_360_API = process.env.NEXT_PUBLIC_OUTFIT_360_API_URL ?? "";

function toAbsoluteUrl(src: string): string {
  if (src.startsWith("http://") || src.startsWith("https://") || src.startsWith("data:")) return src;
  if (typeof window === "undefined") return src;
  return `${window.location.origin}${src.startsWith("/") ? src : `/${src}`}`;
}

async function loadImageCorsSafe(src: string): Promise<HTMLImageElement> {
  const abs = toAbsoluteUrl(src);
  const candidates: string[] = [];

  if (abs.startsWith("data:")) {
    candidates.push(abs);
  } else {
    const isSameOrigin = typeof window !== "undefined" && abs.startsWith(window.location.origin);
    if (isSameOrigin) candidates.push(abs);
    candidates.push(`/api/img-proxy?url=${encodeURIComponent(abs)}`); // proxy của chính web (đã chặn SSRF)
    if (OUTFIT_360_API) candidates.push(`${OUTFIT_360_API.replace(/\/$/, "")}/img-proxy?url=${encodeURIComponent(abs)}`);
    if (!isSameOrigin) candidates.push(abs);
  }

  for (const url of candidates) {
    try {
      const img = await new Promise<HTMLImageElement>((resolve, reject) => {
        const el = new Image();
        el.crossOrigin = "anonymous";
        el.onload = () => resolve(el);
        el.onerror = () => reject(new Error(`Failed to load ${url}`));
        el.src = url;
      });
      return img;
    } catch {
      // try next candidate
    }
  }
  throw new Error(`Không thể đọc ảnh để dựng 3D Splat: ${src}`);
}

async function imageSrcToDataUrl(src: string): Promise<string> {
  if (src.startsWith("data:")) return src;
  const img = await loadImageCorsSafe(src);
  const canvas = document.createElement("canvas");
  canvas.width = img.naturalWidth || img.width || 512;
  canvas.height = img.naturalHeight || img.height || 512;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas 2D unavailable");
  ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/png");
}

/**
 * Instant cross-platform fallback (< 0.25s) that builds a valid binary 3DGS `.ply`
 * directly in the browser when the GPU server (FASHN VTON v1.5 + TripoSplat + SPZ)
 * is offline.
 */
async function buildInstantDepthReliefPlyBlob(
  imageSrc: string,
  side: "front" | "back"
): Promise<Blob> {
  const img = await loadImageCorsSafe(imageSrc);

  const maxDim = 420;
  const iw = img.naturalWidth || img.width || 420;
  const ih = img.naturalHeight || img.height || 420;
  const scale = Math.min(maxDim / iw, maxDim / ih, 1);
  const w = Math.max(32, Math.round(iw * scale));
  const h = Math.max(32, Math.round(ih * scale));

  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) throw new Error("Canvas 2D context unavailable");
  ctx.drawImage(img, 0, 0, w, h);

  const { data } = ctx.getImageData(0, 0, w, h);
  const bgR = data[0], bgG = data[1], bgB = data[2], bgA = data[3];
  const hasStudioBg = bgA > 230;

  const isForeground = new Uint8Array(w * h);
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const idx = (y * w + x) * 4;
      if (data[idx + 3] < 28) continue;
      if (hasStudioBg) {
        const diff = Math.abs(data[idx] - bgR) + Math.abs(data[idx + 1] - bgG) + Math.abs(data[idx + 2] - bgB);
        if (diff < 34) continue;
      }
      isForeground[y * w + x] = 1;
    }
  }

  const dist = new Float32Array(w * h);
  const INF = 1e6;
  for (let i = 0; i < w * h; i++) dist[i] = isForeground[i] ? INF : 0;
  for (let y = 1; y < h - 1; y++) {
    for (let x = 1; x < w - 1; x++) {
      const i = y * w + x;
      if (dist[i] === 0) continue;
      dist[i] = Math.min(dist[i], dist[i - 1] + 1, dist[i - w] + 1, dist[i - w - 1] + 1.414, dist[i - w + 1] + 1.414);
    }
  }
  let maxDist = 1;
  for (let y = h - 2; y >= 1; y--) {
    for (let x = w - 2; x >= 1; x--) {
      const i = y * w + x;
      if (dist[i] === 0) continue;
      const d = Math.min(dist[i], dist[i + 1] + 1, dist[i + w] + 1, dist[i + w - 1] + 1.414, dist[i + w + 1] + 1.414);
      dist[i] = d;
      if (d > maxDist) maxDist = d;
    }
  }

  const points: Array<{ x: number; y: number; z: number; r: number; g: number; b: number; alpha: number; scale: number }> = [];
  const normDim = Math.max(w, h);
  const depthSign = side === "back" ? -1 : 1;

  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const pIdx = y * w + x;
      if (!isForeground[pIdx]) continue;
      const idx = pIdx * 4;
      const r = data[idx] / 255;
      const g = data[idx + 1] / 255;
      const b = data[idx + 2] / 255;
      const a = data[idx + 3] / 255;
      const lum = 0.299 * r + 0.587 * g + 0.114 * b;
      const edgeT = Math.min(1, dist[pIdx] / Math.max(6, maxDist * 0.72));
      const zShell = (Math.sqrt(edgeT) * 0.22 + (lum - 0.5) * 0.035) * depthSign;
      const nx = -((x - w / 2) / normDim) * 2.0;
      const ny = ((y - h / 2) / normDim) * 2.0;

      points.push({ x: nx, y: ny, z: zShell, r, g, b, alpha: Math.min(0.99, a), scale: 0.034 });
      if (edgeT > 0.18 && (x + y) % 2 === 0) {
        points.push({ x: nx, y: ny, z: -zShell * 0.72, r: r * 0.86, g: g * 0.86, b: b * 0.86, alpha: Math.min(0.94, a * 0.94), scale: 0.036 });
      }
    }
  }

  const header = [
    "ply",
    "format binary_little_endian 1.0",
    `element vertex ${points.length}`,
    "property float x",
    "property float y",
    "property float z",
    "property float f_dc_0",
    "property float f_dc_1",
    "property float f_dc_2",
    "property float opacity",
    "property float scale_0",
    "end_header\n"
  ].join("\n");

  const headerBytes = new TextEncoder().encode(header);
  const stride = 8 * 4;
  const totalBuf = new ArrayBuffer(headerBytes.byteLength + points.length * stride);
  new Uint8Array(totalBuf, 0, headerBytes.byteLength).set(headerBytes);
  const view = new DataView(totalBuf, headerBytes.byteLength);

  for (let i = 0; i < points.length; i++) {
    const p = points[i];
    const off = i * stride;
    const clampedAlpha = Math.min(0.995, Math.max(0.05, p.alpha));
    view.setFloat32(off + 0, p.x, true);
    view.setFloat32(off + 4, p.y, true);
    view.setFloat32(off + 8, p.z, true);
    view.setFloat32(off + 12, (p.r - 0.5) / SH_C0, true);
    view.setFloat32(off + 16, (p.g - 0.5) / SH_C0, true);
    view.setFloat32(off + 20, (p.b - 0.5) / SH_C0, true);
    view.setFloat32(off + 24, Math.log(clampedAlpha / (1 - clampedAlpha)), true);
    view.setFloat32(off + 28, Math.log(p.scale), true);
  }

  return new Blob([totalBuf], { type: "application/octet-stream" });
}

/**
 * Commercial 360° Outfit Splat Provider for MoMo Style Studio:
 *   1. IndexedDB Offline `.spz` / `.ply` Cache (< 0.1s offline rotation)
 *   2. FASHN VTON v1.5 (Apache 2.0) -> TripoSplat (MIT) -> Niantic SPZ (MIT)
 *      via `apps/web/scripts/outfit_360_pipeline_server.py` (port 8766)
 *   3. Instant cross-platform volumetric `.ply` fallback (< 0.25s) when GPU server is offline
 */
export const momoSplat3DProvider: Splat3DProviderPort = {
  name: "momo-fashn-triposplat-spz",
  supportsDualSide: true,
  async generateSplat(request: Splat3DRequest): Promise<Splat3DResult> {
    const cacheKey = await computeSplatCacheKey([
      request.side,
      request.imageDataOrUrl.slice(0, 128),
      request.avatarImageDataOrUrl?.slice(0, 128) ?? "",
      ...(request.garments?.map((g) => `${g.category}:${g.imageDataOrUrl.slice(0, 64)}`) ?? [])
    ]);

    // 1. Try Commercial 360° Pipeline Server (FASHN VTON v1.5 -> TripoSplat -> Niantic SPZ) — chỉ khi đã cấu hình
    if (OUTFIT_360_API) try {
      const health = await fetch(`${OUTFIT_360_API.replace(/\/$/, "")}/health`, {
        signal: AbortSignal.timeout(2500)
      });
      if (health.ok) {
        const cached = await getCachedSplat(`v4:triposplat:${cacheKey}`);
        if (cached) {
          return {
            plyUrl: URL.createObjectURL(cached.blob),
            format: cached.format,
            side: request.side,
            source: "offline-cache"
          };
        }

        const imageDataUrl = await imageSrcToDataUrl(request.imageDataOrUrl);
        const avatarImageDataUrl = request.avatarImageDataOrUrl
          ? await imageSrcToDataUrl(request.avatarImageDataOrUrl)
          : undefined;
        const garments = request.garments
          ? await Promise.all(
              request.garments.map(async (g) => ({
                category: g.category,
                imageDataOrUrl: await imageSrcToDataUrl(g.imageDataOrUrl)
              }))
            )
          : [];

        const pred = await fetch(`${OUTFIT_360_API.replace(/\/$/, "")}/v1/outfit-360`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            imageDataUrl,
            side: request.side,
            avatarImageDataUrl,
            garments,
            compressSpz: true
          })
        });

        if (pred.ok) {
          const format = (pred.headers.get("X-Splat-Format") === "spz" ? "spz" : "ply") as "spz" | "ply";
          const blob = await pred.blob();
          await putCachedSplat({
            key: `v4:triposplat:${cacheKey}`,
            format,
            side: request.side,
            blob,
            updatedAt: Date.now()
          });
          return {
            plyUrl: URL.createObjectURL(blob),
            format,
            side: request.side,
            source: "triposplat-spz"
          };
        } else {
          console.warn("[momoSplat3DProvider] /v1/outfit-360 error:", pred.status, await pred.text());
        }
      }
    } catch (err) {
      console.warn("[momoSplat3DProvider] 360 server unavailable or errored, using instant fallback:", err);
    }

    // 2. Check IndexedDB offline cache for fallback splat (v5 dense crisp cache)
    const cachedFallback = await getCachedSplat(`v5:instant:${cacheKey}`);
    if (cachedFallback) {
      return {
        plyUrl: URL.createObjectURL(cachedFallback.blob),
        format: cachedFallback.format,
        side: request.side,
        source: "offline-cache"
      };
    }

    // 3. Instant cross-platform volumetric `.ply` fallback (< 0.35s, dense)
    const blob = await buildInstantDepthReliefPlyBlob(request.imageDataOrUrl, request.side);
    await putCachedSplat({
      key: `v5:instant:${cacheKey}`,
      format: "ply",
      side: request.side,
      blob,
      updatedAt: Date.now()
    });
    return {
      plyUrl: URL.createObjectURL(blob),
      format: "ply",
      side: request.side,
      source: "browser-sharp"
    };
  }
};
