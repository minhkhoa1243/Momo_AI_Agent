import { MAX_SAVED_OUTFITS, type NewSavedOutfit, type SavedOutfit } from "@/lib/store/types";

const KEY = "momo-outfit-sets-v1";

export const guestOutfits = {
  list(): SavedOutfit[] {
    try {
      const rows: unknown = JSON.parse(localStorage.getItem(KEY) ?? "[]");
      return Array.isArray(rows) ? rows : [];
    } catch {
      return [];
    }
  },
  save(outfit: NewSavedOutfit): SavedOutfit {
    const next = { ...outfit, id: crypto.randomUUID(), createdAt: new Date().toISOString() };
    localStorage.setItem(KEY, JSON.stringify([next, ...this.list()].slice(0, MAX_SAVED_OUTFITS)));
    return next;
  },
  remove(id: string) {
    localStorage.setItem(KEY, JSON.stringify(this.list().filter((outfit) => outfit.id !== id)));
  },
};
