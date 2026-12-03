/**
 * Theme kiểu Messenger theo từng cuộc trò chuyện (A13, P1) — làm bằng design token (biến CSS) như
 * Overview §5: sáng/tối và theme hội thoại chỉ là các bộ giá trị khác nhau của cùng bộ biến.
 *
 * Màu chữ trên bong bóng được TỰ CHỌN đen/trắng theo độ tương phản WCAG. Mọi preset có sẵn đã được test
 * đạt ≥ 4.5:1 ở cả 2 đầu gradient (tests/lib.test.ts). Màu tự chọn: chọn chữ tốt nhất có thể.
 */

export interface ThemeSetting {
  preset: string; // id trong PRESETS, hoặc "custom"
  bubble?: string; // màu tùy chọn (#rrggbb) khi preset = custom
  emoji?: string;
  agentNickname?: string;
}

export interface ThemePreset {
  id: string;
  name: { vi: string; en: string };
  from: string;
  to: string;
  wallpaper: string; // CSS background
  emoji: string;
}

export const PRESETS: ThemePreset[] = [
  // Mặc định = mực xanh rêu của Style Studio; MOMO = rêu → coral đậm (cùng bảng màu Liquid Glass)
  { id: "default", name: { vi: "Mặc định", en: "Default" }, from: "#1f342c", to: "#1f342c", wallpaper: "transparent", emoji: "👍" },
  { id: "momo", name: { vi: "ViseShoper", en: "ViseShoper" }, from: "#1f342c", to: "#b4472f", wallpaper: "linear-gradient(180deg,#f3f6f1,#fbefe9)", emoji: "🌿" },
  { id: "plum", name: { vi: "Mận", en: "Plum" }, from: "#70164d", to: "#b6460e", wallpaper: "linear-gradient(180deg,#fbf4f8,#fdf3ee)", emoji: "🍷" },
  { id: "rose", name: { vi: "Hồng", en: "Rose" }, from: "#f43f5e", to: "#ec4899", wallpaper: "linear-gradient(180deg,#fff1f2,#fdf2f8)", emoji: "💖" },
  { id: "ocean", name: { vi: "Đại dương", en: "Ocean" }, from: "#0369a1", to: "#1d4ed8", wallpaper: "linear-gradient(180deg,#f0f9ff,#eff6ff)", emoji: "🌊" },
  { id: "forest", name: { vi: "Rừng xanh", en: "Forest" }, from: "#15803d", to: "#3f6212", wallpaper: "linear-gradient(180deg,#f0fdf4,#f7fee7)", emoji: "🌿" },
  { id: "sunset", name: { vi: "Hoàng hôn", en: "Sunset" }, from: "#c2410c", to: "#be123c", wallpaper: "linear-gradient(180deg,#fff7ed,#fff1f2)", emoji: "🌅" },
  { id: "lavender", name: { vi: "Oải hương", en: "Lavender" }, from: "#7c3aed", to: "#4f46e5", wallpaper: "linear-gradient(180deg,#f5f3ff,#eef2ff)", emoji: "💜" },
  { id: "mono", name: { vi: "Đen trắng", en: "Mono" }, from: "#171717", to: "#404040", wallpaper: "transparent", emoji: "🖤" },
  { id: "lemon", name: { vi: "Chanh", en: "Lemon" }, from: "#facc15", to: "#a3e635", wallpaper: "linear-gradient(180deg,#fefce8,#f7fee7)", emoji: "🍋" },
  { id: "olive", name: { vi: "Xanh rêu", en: "Olive" }, from: "#696e37", to: "#4d5226", wallpaper: "linear-gradient(180deg,#f7f7ef,#f3f4ea)", emoji: "🫒" },
];

function channel(c: number): number {
  const s = c / 255;
  return s <= 0.03928 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
}

export function parseHex(hex: string): [number, number, number] | null {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return null;
  const n = Number.parseInt(m[1], 16);
  return [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function luminance(hex: string): number {
  const rgb = parseHex(hex);
  if (!rgb) return 0;
  return 0.2126 * channel(rgb[0]) + 0.7152 * channel(rgb[1]) + 0.0722 * channel(rgb[2]);
}

/** Tỉ lệ tương phản WCAG 2.x giữa 2 màu (1 → 21). */
export function contrastRatio(a: string, b: string): number {
  const [l1, l2] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (l1 + 0.05) / (l2 + 0.05);
}

/** Chọn chữ đen hoặc trắng — bên nào tương phản cao hơn. */
export function readableTextOn(bg: string): "#ffffff" | "#111111" {
  return contrastRatio(bg, "#ffffff") >= contrastRatio(bg, "#111111") ? "#ffffff" : "#111111";
}

/** Màu chữ cho bong bóng gradient: chọn bên có độ tương phản thấp nhất (trên cả 2 đầu) cao hơn. */
export function textForGradient(from: string, to: string): "#ffffff" | "#111111" {
  const minWith = (c: string) => Math.min(contrastRatio(from, c), contrastRatio(to, c));
  return minWith("#ffffff") >= minWith("#111111") ? "#ffffff" : "#111111";
}

/** Biến CSS áp lên khung chat. Bong bóng gradient: chọn màu chữ theo màu tối hơn trong 2 đầu → an toàn cho cả dải. */
export function themeVars(setting: ThemeSetting | null | undefined): Record<string, string> {
  const preset = PRESETS.find((p) => p.id === setting?.preset) ?? PRESETS[0];
  // Preset "Mặc định" = bong bóng đá xám editorial của globals.css (--bg-subtle / --text-primary),
  // tự đổi theo sáng/tối → không ghi đè biến nào.
  if (preset.id === "default" && setting?.preset !== "custom") return {};
  const from = setting?.preset === "custom" && setting.bubble && parseHex(setting.bubble) ? setting.bubble : preset.from;
  const to = setting?.preset === "custom" && setting.bubble && parseHex(setting.bubble) ? setting.bubble : preset.to;
  return {
    "--bubble-user-bg": from === to ? from : `linear-gradient(135deg, ${from}, ${to})`,
    "--bubble-user-fg": textForGradient(from, to),
    "--chat-wallpaper": setting?.preset === "custom" ? "transparent" : preset.wallpaper,
  };
}
