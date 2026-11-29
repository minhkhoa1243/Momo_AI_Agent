/**
 * GET /api/img-proxy?url=… — proxy ảnh cùng origin cho Style Studio: bộ ghép ảnh 3D (outfitCompositor,
 * splat3d-provider) cần đọc pixel ảnh từ CDN của các sàn, mà canvas bị "taint" nếu ảnh khác origin không có CORS.
 *
 * Bản gốc ở apps/web tải BẤT KỲ URL nào → trên Render đó là lỗ SSRF (gọi được agent, metadata cloud, cổng nội bộ).
 * Bản này: chỉ http(s) công khai (tra DNS, chặn IP nội bộ, kiểm tra lại sau mỗi lần chuyển hướng), riêng origin
 * của agent luôn được phép; chỉ trả image/*, tối đa 8 MB, 8 giây.
 */
import { lookup } from "node:dns/promises";
import { getConfig } from "@/lib/config";
import { apiError } from "@/lib/http";
import { checkProxyUrl, isPublicIp } from "@/lib/style-studio/net-guard";

const MAX_BYTES = 8 * 1024 * 1024;
const MAX_REDIRECTS = 3;

async function resolvesPublic(host: string): Promise<boolean> {
  try {
    const addrs = await lookup(host.replace(/^\[|\]$/g, ""), { all: true, verbatim: true });
    return addrs.length > 0 && addrs.every((a) => isPublicIp(a.address));
  } catch {
    return false;
  }
}

export async function GET(request: Request) {
  const target = new URL(request.url).searchParams.get("url");
  if (!target) return apiError(400, "BAD_URL", "Thiếu tham số url");
  const c = getConfig();
  const trusted = [c.agentUrl, c.outfitUrl].flatMap((u) => {
    try {
      return [new URL(u).origin];
    } catch {
      return [];
    }
  });

  let next = target;
  const deadline = AbortSignal.timeout(8000);
  try {
    for (let hop = 0; hop <= MAX_REDIRECTS; hop++) {
      const check = checkProxyUrl(next, trusted);
      if (!check.ok) return apiError(400, "URL_BLOCKED", check.reason);
      if (!check.trusted && !(await resolvesPublic(check.url.hostname))) return apiError(400, "URL_BLOCKED", "Địa chỉ nội bộ");

      const upstream = await fetch(check.url, {
        redirect: "manual", // tự đi theo chuyển hướng để kiểm tra lại từng đích
        signal: deadline,
        headers: { Accept: "image/avif,image/webp,image/png,image/*;q=0.8", "User-Agent": "MomoStyleStudio/1.0 (+image proxy)" },
      });
      if (upstream.status >= 300 && upstream.status < 400) {
        const loc = upstream.headers.get("location");
        if (!loc) return apiError(502, "UPSTREAM_ERROR", "Chuyển hướng không có đích");
        next = new URL(loc, check.url).toString();
        continue;
      }
      if (!upstream.ok || !upstream.body) return apiError(502, "UPSTREAM_ERROR", `Nguồn ảnh trả ${upstream.status}`);
      const type = upstream.headers.get("content-type") ?? "";
      if (!/^image\/(png|jpe?g|webp|avif|gif)\b/i.test(type)) return apiError(415, "NOT_IMAGE", "Nguồn không phải ảnh");
      if (Number(upstream.headers.get("content-length") ?? 0) > MAX_BYTES) return apiError(413, "TOO_LARGE", "Ảnh quá 8 MB");

      const chunks: Uint8Array[] = [];
      let size = 0;
      const reader = upstream.body.getReader();
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        size += value.byteLength;
        if (size > MAX_BYTES) {
          await reader.cancel();
          return apiError(413, "TOO_LARGE", "Ảnh quá 8 MB");
        }
        chunks.push(value);
      }
      return new Response(new Blob(chunks as BlobPart[], { type }), {
        headers: { "Content-Type": type, "Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff" },
      });
    }
    return apiError(502, "UPSTREAM_ERROR", "Chuyển hướng quá nhiều lần");
  } catch (e) {
    const timeout = e instanceof DOMException && (e.name === "TimeoutError" || e.name === "AbortError");
    return apiError(timeout ? 504 : 502, timeout ? "UPSTREAM_TIMEOUT" : "UPSTREAM_ERROR", timeout ? "Nguồn ảnh quá chậm" : "Không tải được ảnh");
  }
}
