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
