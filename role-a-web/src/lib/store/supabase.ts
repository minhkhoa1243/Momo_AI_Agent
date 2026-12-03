/**
 * Lưu trên Supabase Postgres. Dùng client theo phiên người dùng → RLS (user_id = auth.uid()) tự chặn
 * đọc/ghi chéo người. Bảng: supabase/migrations/003_web_accounts.sql.
 * userId vẫn được truyền vào để ghi cột user_id; RLS kiểm tra nó khớp với phiên.
 */
import { SavedItemSchema, type SavedItem } from "@/lib/contracts/cart";
import type { SupabaseClient } from "@supabase/supabase-js";
import {
  EMPTY_PROFILE, MAX_SAVED_OUTFITS,
  type Conversation, type ConversationPatch, type ImportedConversation, type NewSavedOutfit, type Profile, type SavedOutfit, type Store, type StoredMessage,
} from "./types";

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

const toOutfit = (r: Row): SavedOutfit => ({
  id: String(r.id),
  comboId: String(r.combo_id ?? ""),
  items: (r.items as SavedOutfit["items"]) ?? [],
  totalPrice: Number(r.total_price ?? 0),
  reason: (r.reason as string | null) ?? null,
  occasion: (r.occasion as SavedOutfit["occasion"]) ?? null,
  sourceImageUrl: (r.source_image_url as string | null) ?? null,
  flatlayUrl: (r.flatlay_url as string | null) ?? null,
  renderUrl: (r.render_url as string | null) ?? null,
  createdAt: String(r.created_at),
});

const OUTFIT_COLUMNS = "id, combo_id, items, total_price, reason, occasion, source_image_url, flatlay_url, render_url, created_at";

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

  async listSavedItems(userId: string) {
    const rows = check(await this.db.from("saved_items").select("product").eq("user_id", userId).order("created_at", { ascending: false }));
    return (rows ?? []).flatMap(({ product }) => {
      const result = SavedItemSchema.safeParse(product);
      return result.success ? [result.data] : [];
    });
  }

  async addSavedItem(userId: string, product: SavedItem) {
    check(await this.db.from("saved_items").upsert({ user_id: userId, product_id: product.id, product }));
  }

  async removeSavedItem(userId: string, id: string) {
    check(await this.db.from("saved_items").delete().eq("user_id", userId).eq("product_id", id));
  }

  async getProfile(_userId: string): Promise<Profile> {
    const row = check(await this.db.from("profiles").select("*").maybeSingle());
    if (!row) return { ...EMPTY_PROFILE };
    return {
      gender: (row.gender as Profile["gender"]) ?? null,
      size: (row.size as Profile["size"]) ?? null,
      height_cm: (row.height_cm as number | null) ?? null,
      weight_kg: (row.weight_kg as number | null) ?? null,
      top_size: (row.top_size as string | null) ?? null,
      bottom_size: (row.bottom_size as string | null) ?? null,
      liked_colors: (row.liked_colors as string[] | null) ?? [],
      avoided_colors: (row.avoided_colors as string[] | null) ?? [],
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

  async listOutfits(_userId: string) {
    const rows = check(await this.db.from("outfits").select(OUTFIT_COLUMNS).order("created_at", { ascending: false }).limit(MAX_SAVED_OUTFITS));
    return (rows ?? []).map(toOutfit);
  }

  async saveOutfit(userId: string, o: NewSavedOutfit) {
    // mannequin_id để trống: cột này khóa ngoại tới bảng mannequins, bảng đó chỉ có dữ liệu khi C đã nạp hình nhân lên cloud
    const row = check(
      await this.db
        .from("outfits")
        .insert({
          user_id: userId, combo_id: o.comboId, items: o.items, total_price: o.totalPrice, reason: o.reason, occasion: o.occasion,
          source_image_url: o.sourceImageUrl, flatlay_url: o.flatlayUrl, render_url: o.renderUrl,
        })
        .select(OUTFIT_COLUMNS)
        .single(),
    );
    if (!row) throw new Error("supabase: insert outfits không trả dòng nào");
    return toOutfit(row);
  }

  async deleteOutfit(_userId: string, id: string) {
    const rows = check(await this.db.from("outfits").delete().eq("id", id).select("id"));
    return (rows ?? []).length > 0;
  }
}
