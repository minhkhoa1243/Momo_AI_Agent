/**
 * Lưu trên Supabase Postgres. Dùng client theo phiên người dùng → RLS (user_id = auth.uid()) tự chặn
 * đọc/ghi chéo người. Bảng: supabase/migrations/003_web_accounts.sql.
 * userId vẫn được truyền vào để ghi cột user_id; RLS kiểm tra nó khớp với phiên.
 */
import type { SupabaseClient } from "@supabase/supabase-js";
import { EMPTY_PROFILE, type Conversation, type ConversationPatch, type ImportedConversation, type Profile, type Store, type StoredMessage } from "./types";

type Row = Record<string, unknown>;

const toConv = (r: Row): Conversation => ({
  id: String(r.id),
  title: String(r.title ?? ""),
  pinned: Boolean(r.pinned),
  theme: (r.theme as Conversation["theme"]) ?? null,
  lastIntent: (r.last_intent as Conversation["lastIntent"]) ?? null,
  createdAt: String(r.created_at),
  updatedAt: String(r.updated_at),
});

const toMsg = (r: Row): StoredMessage => ({
  id: String(r.id),
  role: r.role === "assistant" ? "assistant" : "user",
  content: String(r.content ?? ""),
  parts: (r.parts as StoredMessage["parts"]) ?? [],
  createdAt: String(r.created_at),
});

function check<T>(res: { data: T; error: { message: string } | null }): T {
  if (res.error) throw new Error(`supabase: ${res.error.message}`);
  return res.data;
}

export class SupabaseStore implements Store {
  readonly name = "supabase";
  constructor(private readonly db: SupabaseClient) {}

  async listConversations(_userId: string) {
    const rows = check(await this.db.from("conversations").select("*").order("updated_at", { ascending: false }).limit(200));
    return (rows ?? []).map(toConv);
  }

  async getConversation(_userId: string, id: string) {
    const row = check(await this.db.from("conversations").select("*").eq("id", id).maybeSingle());
    return row ? toConv(row) : null;
  }

  async createConversation(userId: string, title: string) {
    const row = check(await this.db.from("conversations").insert({ user_id: userId, title }).select("*").single());
    if (!row) throw new Error("supabase: insert conversations không trả dòng nào");
    return toConv(row);
  }

  async updateConversation(_userId: string, id: string, patch: ConversationPatch) {
    const row: Row = { updated_at: new Date().toISOString() };
    if (patch.title !== undefined) row.title = patch.title;
    if (patch.pinned !== undefined) row.pinned = patch.pinned;
    if (patch.theme !== undefined) row.theme = patch.theme;
    if (patch.lastIntent !== undefined) row.last_intent = patch.lastIntent;
    const out = check(await this.db.from("conversations").update(row).eq("id", id).select("*").maybeSingle());
    return out ? toConv(out) : null;
  }

  async deleteConversation(_userId: string, id: string) {
    const rows = check(await this.db.from("conversations").delete().eq("id", id).select("id"));
    return (rows ?? []).length > 0;
  }

  async listMessages(_userId: string, conversationId: string) {
    const rows = check(
      await this.db.from("messages").select("*").eq("conversation_id", conversationId).order("created_at", { ascending: true }).limit(500),
    );
    return (rows ?? []).map(toMsg);
  }

  async appendMessages(userId: string, conversationId: string, messages: StoredMessage[]) {
    check(
      await this.db.from("messages").insert(
        messages.map((m) => ({ conversation_id: conversationId, user_id: userId, role: m.role, content: m.content, parts: m.parts, created_at: m.createdAt })),
      ),
    );
    await this.updateConversation(userId, conversationId, {});
  }

  async importConversations(userId: string, items: ImportedConversation[]) {
    let n = 0;
    for (const it of items) {
      const conv = check(
        await this.db
          .from("conversations")
          .insert({
            user_id: userId, title: it.conversation.title, pinned: it.conversation.pinned, theme: it.conversation.theme,
            last_intent: it.conversation.lastIntent, created_at: it.conversation.createdAt, updated_at: it.conversation.updatedAt,
          })
          .select("id")
          .single(),
      );
      if (!conv) throw new Error("supabase: import conversations không trả dòng nào");
      if (it.messages.length) await this.appendMessages(userId, String(conv.id), it.messages);
      n++;
    }
    return n;
  }

  async getProfile(_userId: string): Promise<Profile> {
    const row = check(await this.db.from("profiles").select("*").maybeSingle());
    if (!row) return { ...EMPTY_PROFILE };
    return {
      gender: (row.gender as Profile["gender"]) ?? null,
      size: (row.size as Profile["size"]) ?? null,
      height_cm: (row.height_cm as number | null) ?? null,
      weight_kg: (row.weight_kg as number | null) ?? null,
      styles: (row.styles as string[]) ?? [],
      default_budget: (row.default_budget as number | null) ?? null,
      preferred_sources: (row.preferred_sources as string[]) ?? [],
      onboarded: Boolean(row.onboarded),
    };
  }

  async saveProfile(userId: string, profile: Profile) {
    check(await this.db.from("profiles").upsert({ user_id: userId, ...profile, updated_at: new Date().toISOString() }));
    return profile;
  }
}
