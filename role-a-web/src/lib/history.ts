/** Lịch sử hội thoại (A6): nhóm Hôm nay / 7 ngày / Cũ hơn, ghim lên đầu, tìm kiếm, đặt tên tự động. */

export interface HistoryItem {
  id: string;
  title: string;
  pinned: boolean;
  updatedAt: string;
}

export interface HistoryGroups<T extends HistoryItem> {
  pinned: T[];
  today: T[];
  week: T[];
  older: T[];
}

export function groupHistory<T extends HistoryItem>(items: T[], now = new Date(), query = ""): HistoryGroups<T> {
  const q = query.trim().toLowerCase();
  const startToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  const weekAgo = startToday - 6 * 86_400_000;
  const out: HistoryGroups<T> = { pinned: [], today: [], week: [], older: [] };
  const sorted = [...items].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  for (const it of sorted) {
    if (q && !it.title.toLowerCase().includes(q)) continue;
    const t = Date.parse(it.updatedAt);
    if (it.pinned) out.pinned.push(it);
    else if (t >= startToday) out.today.push(it);
    else if (t >= weekAgo) out.week.push(it);
    else out.older.push(it);
  }
  return out;
}

/**
 * Tên hội thoại từ câu đầu tiên. Overview muốn LLM đặt tên — khi B có endpoint đặt tên thì thay hàm này;
 * bản này đủ dùng: cắt gọn theo từ, tối đa 48 ký tự.
 */
export function deriveTitle(text: string, max = 48): string {
  const clean = text.replace(/\s+/g, " ").trim();
  if (clean.length <= max) return clean || "Cuộc trò chuyện mới";
  const cut = clean.slice(0, max);
  const lastSpace = cut.lastIndexOf(" ");
  return `${cut.slice(0, lastSpace > 20 ? lastSpace : max)}…`;
}

interface ShownProduct {
  title: string;
  price?: number | null;
}

/**
 * Nội dung tin nhắn gửi kèm lịch sử cho agent. Tin trợ lý có thẻ sản phẩm được gắn thêm danh sách rút gọn
 * (#số · tên · giá), để agent hiểu "cái 1 và cái 3" của một danh sách cũ, không chỉ danh sách vừa hiện.
 */
export function historyContent(
  message: { role: string; content: string; parts?: ReadonlyArray<{ type: string; items?: ReadonlyArray<ShownProduct> }> },
  maxLength = 4000,
): string {
  const items = message.role === "assistant" ? message.parts?.find((p) => p.type === "products" && p.items?.length)?.items : undefined;
  if (!items?.length) return message.content.slice(0, maxLength);
  const list = items
    .slice(0, 8)
    .map((p, i) => `#${i + 1} ${p.title.replace(/\s+/g, " ").trim().slice(0, 60)}${p.price ? ` — ${p.price.toLocaleString("vi-VN")}đ` : ""}`)
    .join("; ");
  const suffix = `\n[Sản phẩm đã hiện: ${list}]`;
  return (message.content.slice(0, Math.max(0, maxLength - suffix.length)) + suffix).trim();
}
