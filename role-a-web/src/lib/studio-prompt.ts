import { fold } from "@/lib/agent/mock/intent";
import type { Occasion } from "@/lib/contracts/outfit";

const OCCASION_RULES: [Occasion, RegExp][] = [
  ["work", /\b(di lam|cong so|van phong|hop|phong van|work|office)\b/],
  ["date", /\b(hen ho|date|lang man)\b/],
  ["party", /\b(du tiec|tiec|dam cuoi|an cuoi|party|su kien)\b/],
  ["sport", /\b(the thao|tap gym|gym|chay bo|sports?|athleisure|da bong)\b/],
  ["casual", /\b(di choi|dao pho|cafe|ca phe|du lich|casual|hang ngay)\b/],
];
const CLEAR = /\b(bo ngan sach|khong gioi han|bao nhieu cung duoc|no budget)\b/;
const UNIT = "million|trieu|nghin|ngan|vnd|dong|tr|k|m|d";
const AMOUNT = String.raw`((?:\d{1,3}(?:[., ]\d{3})+|\d+(?:[.,]\d+)?))`;
const suffix = String.raw`(?:\s*(${UNIT}))?(?![\w.,])`;
const cap = new RegExp(String.raw`(?:\b(?:duoi|under|below|toi da|ngan sach|budget|max)\b|<=?|≤)\s*${AMOUNT}${suffix}`);
const range = new RegExp(String.raw`(?<![\w.,])${AMOUNT}${suffix}\s*(?:den|toi|to|[-–])\s*${AMOUNT}${suffix}`);
const bare = new RegExp(String.raw`(?<![\w.,])${AMOUNT}\s*(${UNIT})(?!\w)`);

function vnd(amount: string, unit?: string): number | undefined {
  const multiplier = /^(million|trieu|tr|m)$/.test(unit ?? "") ? 1_000_000
    : /^(k|nghin|ngan)$/.test(unit ?? "") ? 1_000 : 1;
  const grouped = multiplier === 1 && /^\d{1,3}(?:[., ]\d{3})+$/.test(amount);
  const result = Number(grouped ? amount.replace(/[., ]/g, "") : amount.replace(",", ".")) * multiplier;
  return Number.isSafeInteger(result) && result > 0 && (unit || result >= 1_000) ? result : undefined;
}

export interface StudioPrompt {
  budget?: number;
  clearBudget?: boolean;
  occasion?: Occasion;
  understood: boolean;
}

export function parseStudioPrompt(text: string): StudioPrompt {
  const t = fold(text.replace(/₫/g, "d")).replace(/\b(\d+)\s*(trieu|tr|m)\s*(\d{1,2})\b/g, "$1.$3$2");
  const clearBudget = CLEAR.test(t);
  let budget: number | undefined;
  if (!clearBudget) {
    const capMatch = cap.exec(t);
    const rangeMatch = range.exec(t);
    const bareMatch = /(?:\b(?:tren|over|tu|from|at least)\b|>)/.test(t) ? null : bare.exec(t);
    if (rangeMatch) budget = vnd(rangeMatch[3], rangeMatch[4] ?? rangeMatch[2]);
    else if (capMatch) budget = vnd(capMatch[1], capMatch[2]);
    else if (bareMatch) budget = vnd(bareMatch[1], bareMatch[2]);
  }
  const occasion = OCCASION_RULES.find(([, re]) => re.test(t))?.[0];
  return { budget, clearBudget, occasion, understood: Boolean(budget || clearBudget || occasion || /\b(shuffle|doi|khac|tron|phoi lai|bo khac)\b/.test(t)) };
}
