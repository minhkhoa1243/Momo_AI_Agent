/**
 * Hộp chat của Studio: hiểu câu ngắn kiểu "đi làm, dưới 1 triệu" → ngân sách + dịp mặc, rồi shuffle lại.
 * Chạy ở trình duyệt, không gọi AI: đủ cho các câu ra lệnh ngắn. Câu tìm sản phẩm dài → nên dùng chat chính.
 */
import { fold, parsePrice } from "@/lib/agent/mock/intent";
import type { Occasion } from "@/lib/contracts/outfit";

const OCCASION_RULES: [Occasion, RegExp][] = [
  ["work", /\b(di lam|cong so|van phong|hop|phong van|work|office)\b/],
  ["date", /\b(hen ho|date|lang man)\b/],
  // "cưới" và "cuối" (tuần) cùng bỏ dấu thành "cuoi" → chỉ nhận "đám cưới"/"tiệc cưới", không nhận "cuoi" đứng riêng
  ["party", /\b(du tiec|tiec|dam cuoi|an cuoi|party|su kien)\b/],
  ["sport", /\b(the thao|tap gym|gym|chay bo|sport|da bong)\b/],
  ["casual", /\b(di choi|dao pho|cafe|ca phe|du lich|casual|hang ngay)\b/],
];

export interface StudioPrompt {
  budget?: number; // đ — trần cho phần phải mua thêm
  clearBudget?: boolean; // "bỏ ngân sách", "không giới hạn"
  occasion?: Occasion;
  /** Câu không có gì hiểu được → UI nhắc mẫu câu thay vì shuffle vô ích. */
  understood: boolean;
}

export function parseStudioPrompt(text: string): StudioPrompt {
  const t = fold(text);
  const out: StudioPrompt = { understood: false };
  if (/\b(bo ngan sach|khong gioi han|bao nhieu cung duoc|no budget)\b/.test(t)) {
    out.clearBudget = true;
  } else {
    const price = parsePrice(t);
    // "1 triệu" không có "dưới" vẫn là ngân sách; "từ 500k" (chỉ có min) thì bỏ qua — Studio chỉ có trần
    const bare = /(\d+(?:[.,]\d+)?)\s*(k|nghin|ngan|tr|trieu|m)\b/.exec(t);
    const budget = price.max ?? (price.min === undefined && bare ? parsePrice(`duoi ${bare[0]}`).max : undefined);
    if (budget && budget >= 50_000) out.budget = budget;
  }
  out.occasion = OCCASION_RULES.find(([, re]) => re.test(t))?.[0];
  out.understood = Boolean(out.budget || out.clearBudget || out.occasion || /\b(shuffle|doi|khac|tron|phoi lai|bo khac)\b/.test(t));
  return out;
}
