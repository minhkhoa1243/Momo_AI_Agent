"use client";
/**
 * Lịch sử + hồ sơ của KHÁCH lưu trên trình duyệt (Overview §5: "Khách: lưu tạm trên trình duyệt,
 * gộp vào tài khoản khi đăng nhập"). Đọc bằng useSyncExternalStore để mọi component cùng cập nhật.
 */
import { useSyncExternalStore } from "react";
import type { Intent } from "@/lib/contracts/product";
import type { Profile, StoredMessage } from "@/lib/store/types";
import type { ThemeSetting } from "@/lib/theme";

export interface GuestConversation {
  id: string;
  title: string;
  pinned: boolean;
  theme: ThemeSetting | null;
  lastIntent: Intent | null;
  createdAt: string;
  updatedAt: string;
  messages: StoredMessage[];
}

const KEY = "momo_guest_history_v1";
const PROFILE_KEY = "momo_guest_profile_v1";
const EVENT = "momo-guest-store";
const MAX_CONVERSATIONS = 50;
const EMPTY: GuestConversation[] = [];

let cacheRaw: string | null = null;
let cacheVal: GuestConversation[] = EMPTY;

function readAll(): GuestConversation[] {
  const raw = localStorage.getItem(KEY);
  if (raw === cacheRaw) return cacheVal;
  cacheRaw = raw;
  try {
    const v = raw ? (JSON.parse(raw) as GuestConversation[]) : EMPTY;
    cacheVal = Array.isArray(v) ? v : EMPTY;
  } catch {
    cacheVal = EMPTY;
  }
  return cacheVal;
}

function writeAll(list: GuestConversation[]) {
  const sorted = [...list].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)).slice(0, MAX_CONVERSATIONS);
  try {
    localStorage.setItem(KEY, JSON.stringify(sorted));
  } catch {
    // Đầy bộ nhớ (ảnh data URL lớn…) → bỏ bớt hội thoại cũ nhất rồi thử lại
    localStorage.setItem(KEY, JSON.stringify(sorted.slice(0, Math.max(1, sorted.length / 2))));
  }
  window.dispatchEvent(new Event(EVENT));
}

function subscribe(cb: () => void) {
  window.addEventListener(EVENT, cb);
  window.addEventListener("storage", cb);
  return () => {
    window.removeEventListener(EVENT, cb);
    window.removeEventListener("storage", cb);
  };
}

export function useGuestConversations(): GuestConversation[] {
  return useSyncExternalStore(subscribe, readAll, () => EMPTY);
}

export const guestStore = {
  all: readAll,
  get: (id: string) => readAll().find((c) => c.id === id) ?? null,
  upsert(c: GuestConversation) {
    writeAll([c, ...readAll().filter((x) => x.id !== c.id)]);
  },
  patch(id: string, patch: Partial<GuestConversation>) {
    const c = readAll().find((x) => x.id === id);
    if (c) writeAll([{ ...c, ...patch, updatedAt: patch.updatedAt ?? c.updatedAt }, ...readAll().filter((x) => x.id !== id)]);
  },
  remove(id: string) {
    writeAll(readAll().filter((x) => x.id !== id));
  },
  clear() {
    localStorage.removeItem(KEY);
    window.dispatchEvent(new Event(EVENT));
  },
  getProfile(): Partial<Profile> {
    try {
      return JSON.parse(localStorage.getItem(PROFILE_KEY) ?? "{}") as Partial<Profile>;
    } catch {
      return {};
    }
  },
  saveProfile(p: Partial<Profile>) {
    localStorage.setItem(PROFILE_KEY, JSON.stringify(p));
    window.dispatchEvent(new Event(EVENT));
  },
};
