/**
 * Chặn SSRF cho /api/img-proxy: proxy chỉ được tải ảnh từ Internet công khai, không được dùng để gọi vào
 * mạng nội bộ của Render (agent, metadata cloud 169.254.169.254, localhost của container…).
 * Thuần (không I/O) → test được; phần tra DNS nằm ở route.
 */
import { isIP } from "node:net";

function v4(ip: string): number[] {
  return ip.split(".").map(Number);
}

/** true nếu địa chỉ IP là công khai (được phép tải). */
export function isPublicIp(ip: string): boolean {
  const kind = isIP(ip);
  if (kind === 4) {
    const [a, b] = v4(ip);
    if (a === 0 || a === 10 || a === 127) return false; // "this network", private, loopback
    if (a === 100 && b >= 64 && b <= 127) return false; // CGNAT
    if (a === 169 && b === 254) return false; // link-local + metadata cloud
    if (a === 172 && b >= 16 && b <= 31) return false;
    if (a === 192 && b === 168) return false;
    if (a === 192 && b === 0) return false; // 192.0.0.0/24, 192.0.2.0/24
    if (a === 198 && (b === 18 || b === 19)) return false; // benchmark
    if (a >= 224) return false; // multicast + reserved + broadcast
    return true;
  }
  if (kind === 6) {
    const x = ip.toLowerCase();
    if (x === "::" || x === "::1") return false;
    const mapped = /^::ffff:(\d+\.\d+\.\d+\.\d+)$/.exec(x);
    if (mapped) return isPublicIp(mapped[1]);
    if (/^f[cd]/.test(x)) return false; // unique local fc00::/7
    if (/^fe[89ab]/.test(x)) return false; // link-local fe80::/10
    if (/^ff/.test(x)) return false; // multicast
    if (x.startsWith("64:ff9b:") || x.startsWith("2001:db8:")) return false;
    return true;
  }
  return false;
}

/**
 * Kiểm tra URL trước khi tải. `trustedOrigins`: origin luôn được phép (vd AGENT_URL — ảnh flat-lay/sản phẩm
 * của agent, kể cả khi chạy local ở http://localhost:8000).
 * Trả lý do từ chối, hoặc null nếu cần tra DNS tiếp (host là tên miền) / được phép ngay.
 */
export function checkProxyUrl(raw: string, trustedOrigins: string[]): { ok: false; reason: string } | { ok: true; url: URL; trusted: boolean } {
  let url: URL;
  try {
    url = new URL(raw);
  } catch {
    return { ok: false, reason: "URL không hợp lệ" };
  }
  if (url.protocol !== "https:" && url.protocol !== "http:") return { ok: false, reason: "Chỉ nhận http(s)" };
  if (url.username || url.password) return { ok: false, reason: "Không nhận URL có thông tin đăng nhập" };
  if (trustedOrigins.includes(url.origin)) return { ok: true, url, trusted: true };
  if (url.port && url.port !== "80" && url.port !== "443") return { ok: false, reason: "Chỉ nhận cổng 80/443" };
  const host = url.hostname.replace(/^\[|\]$/g, "");
  if (isIP(host) && !isPublicIp(host)) return { ok: false, reason: "Địa chỉ nội bộ" };
  if (/^(localhost|.*\.localhost|.*\.local|.*\.internal)$/i.test(host)) return { ok: false, reason: "Địa chỉ nội bộ" };
  return { ok: true, url, trusted: false };
}
