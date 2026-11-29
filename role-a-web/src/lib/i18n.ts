"use client";
/**
 * Ngôn ngữ giao diện (A10). Tiếng Việt mặc định, có tiếng Anh. Lưu ở localStorage.
 *
 * Vì sao chọn ngôn ngữ ở client (không dùng [locale] trong URL hay cookie ở server)?
 * Với Cache Components, đọc cookie ở root layout làm cả trang mất static shell (và lỗi build nếu ngoài
 * <Suspense>). Toàn bộ UI là client component nên chọn ở client là đơn giản nhất: shell tiếng Việt
 * prerender sẵn, người chọn tiếng Anh thấy đổi ngay khi hydrate.
 */
import { useSyncExternalStore } from "react";
import en from "@/messages/en.json";
import vi from "@/messages/vi.json";

export type Locale = "vi" | "en";
export const MESSAGES: Record<Locale, typeof vi> = { vi, en };
const KEY = "momo_locale";
const EVENT = "momo-locale";

function read(): Locale {
  const v = localStorage.getItem(KEY);
  if (v === "vi" || v === "en") return v;
  return navigator.language?.toLowerCase().startsWith("vi") ? "vi" : navigator.language ? "en" : "vi";
}

function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useLocaleSetting(): Locale {
  return useSyncExternalStore(subscribe, read, () => "vi");
}

export function setLocale(l: Locale) {
  localStorage.setItem(KEY, l);
  document.documentElement.lang = l;
  window.dispatchEvent(new Event(EVENT));
}
