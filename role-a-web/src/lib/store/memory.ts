/** Lưu trong bộ nhớ tiến trình — CHỈ cho dev/test. Mất khi tắt server; không chia sẻ giữa các instance. */
import { newId } from "@/lib/utils";
import {
  EMPTY_PROFILE, MAX_SAVED_OUTFITS,
  type Conversation, type ConversationPatch, type ImportedConversation, type NewSavedOutfit, type Profile, type SavedOutfit, type Store, type StoredMessage,
} from "./types";

import type { SavedItem } from "@/lib/contracts/cart";

interface UserData {
  cart: Map<string, SavedItem>;
  conversations: Map<string, Conversation>;
  messages: Map<string, StoredMessage[]>;
  profile: Profile;
  outfits: SavedOutfit[]; // mới nhất trước
}

export class MemoryStore implements Store {
  readonly name = "memory";
  private users = new Map<string, UserData>();

  private u(userId: string): UserData {
    let d = this.users.get(userId);
    if (!d) {
      d = { conversations: new Map(), messages: new Map(), profile: { ...EMPTY_PROFILE }, outfits: [], cart: new Map() };
      this.users.set(userId, d);
    }
    return d;
  }

  async listConversations(userId: string) {
    return [...this.u(userId).conversations.values()].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt));
  }

  async getConversation(userId: string, id: string) {
    return this.u(userId).conversations.get(id) ?? null;
  }

  async createConversation(userId: string, title: string) {
    const now = new Date().toISOString();
    const c: Conversation = { id: newId(), title, pinned: false, theme: null, lastIntent: null, createdAt: now, updatedAt: now };
    this.u(userId).conversations.set(c.id, c);
    this.u(userId).messages.set(c.id, []);
    return c;
  }

  async updateConversation(userId: string, id: string, patch: ConversationPatch) {
    const d = this.u(userId);
    const c = d.conversations.get(id);
    if (!c) return null;
    const next = { ...c, ...patch, updatedAt: new Date().toISOString() };
    d.conversations.set(id, next);
    return next;
  }

  async deleteConversation(userId: string, id: string) {
    const d = this.u(userId);
    d.messages.delete(id);
    return d.conversations.delete(id);
  }

  async listMessages(userId: string, conversationId: string) {
    return [...(this.u(userId).messages.get(conversationId) ?? [])];
  }

  async appendMessages(userId: string, conversationId: string, messages: StoredMessage[]) {
    const d = this.u(userId);
    if (!d.conversations.has(conversationId)) throw new Error("conversation not found");
    d.messages.set(conversationId, [...(d.messages.get(conversationId) ?? []), ...messages]);
    await this.updateConversation(userId, conversationId, {});
  }

  async importConversations(userId: string, items: ImportedConversation[]) {
    const d = this.u(userId);
    for (const it of items) {
      const id = newId();
      d.conversations.set(id, { id, ...it.conversation });
      d.messages.set(id, it.messages.map((m) => ({ ...m, id: newId() })));
    }
    return items.length;
  }

  async listSavedItems(userId: string) {
    return [...this.u(userId).cart.values()].reverse();
  }

  async addSavedItem(userId: string, product: SavedItem) {
    this.u(userId).cart.set(product.id, product);
  }

  async removeSavedItem(userId: string, id: string) {
    this.u(userId).cart.delete(id);
  }

  async getProfile(userId: string) {
    return { ...this.u(userId).profile };
  }

  async saveProfile(userId: string, profile: Profile) {
    this.u(userId).profile = { ...profile };
    return { ...profile };
  }

  async listOutfits(userId: string) {
    return [...this.u(userId).outfits];
  }

  async saveOutfit(userId: string, outfit: NewSavedOutfit) {
    const d = this.u(userId);
    const saved: SavedOutfit = { ...outfit, id: newId(), createdAt: new Date().toISOString() };
    d.outfits = [saved, ...d.outfits].slice(0, MAX_SAVED_OUTFITS);
    return saved;
  }

  async deleteOutfit(userId: string, id: string) {
    const d = this.u(userId);
    const before = d.outfits.length;
    d.outfits = d.outfits.filter((o) => o.id !== id);
    return d.outfits.length < before;
  }
}

// Giữ 1 instance qua hot-reload của `next dev`
const g = globalThis as unknown as { __momoMemoryStore?: MemoryStore };
export function getMemoryStore(): MemoryStore {
  g.__momoMemoryStore ??= new MemoryStore();
  return g.__momoMemoryStore;
}
