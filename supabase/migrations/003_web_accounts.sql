-- 003_web_accounts.sql — bảng của vai trò A (A2): hồ sơ, hội thoại, tin nhắn. Chạy SAU 001 (B) và 002 (C).
-- Idempotent. Người dùng (auth.users) do Supabase Auth quản lý (Google + email/mật khẩu).
-- RLS: mỗi người chỉ đọc/ghi dòng của chính mình. Web gọi bằng client theo phiên (publishable key) → RLS áp dụng.

create extension if not exists pgcrypto;

-- ---------- Hồ sơ (A8) ----------
-- Số đo là dữ liệu cá nhân (Luật 91/2025/QH15, NĐ 356/2025) → chỉ chủ tài khoản truy cập; xóa tài khoản là xóa hồ sơ.
create table if not exists public.profiles (
  user_id           uuid primary key references auth.users (id) on delete cascade,
  gender            text check (gender in ('male', 'female')),
  size              text check (size in ('S', 'M', 'L', 'XL')),
  height_cm         numeric(5, 1) check (height_cm between 120 and 220),
  weight_kg         numeric(5, 1) check (weight_kg between 30 and 200),
  styles            text[] not null default '{}',
  default_budget    integer check (default_budget >= 0),
  preferred_sources text[] not null default '{}',
  onboarded         boolean not null default false,
  created_at        timestamptz not null default now(),
  updated_at        timestamptz not null default now()
);
alter table public.profiles enable row level security;
drop policy if exists "profiles: chỉ chủ sở hữu" on public.profiles;
create policy "profiles: chỉ chủ sở hữu" on public.profiles for all
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- ---------- Hội thoại (A6, A13) ----------
create table if not exists public.conversations (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references auth.users (id) on delete cascade,
  title       text not null default 'Cuộc trò chuyện mới' check (char_length(title) <= 120),
  pinned      boolean not null default false,
  theme       jsonb,                 -- {preset, bubble?, emoji?, agentNickname?} — theme kiểu Messenger
  last_intent jsonb,                 -- ParsedIntent lượt trước → tinh chỉnh nhiều lượt ("rẻ hơn chút")
  created_at  timestamptz not null default now(),
  updated_at  timestamptz not null default now()
);
create index if not exists conversations_user_updated on public.conversations (user_id, updated_at desc);
alter table public.conversations enable row level security;
drop policy if exists "conversations: chỉ chủ sở hữu" on public.conversations;
create policy "conversations: chỉ chủ sở hữu" on public.conversations for all
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- ---------- Tin nhắn ----------
-- parts lưu kết quả tool (thẻ sản phẩm, câu hỏi làm rõ…) → mở lại hội thoại không phải tìm lại (Overview §10).
create table if not exists public.messages (
  id              uuid primary key default gen_random_uuid(),
  conversation_id uuid not null references public.conversations (id) on delete cascade,
  user_id         uuid not null references auth.users (id) on delete cascade,
  role            text not null check (role in ('user', 'assistant')),
  content         text not null default '',
  parts           jsonb not null default '[]',
  created_at      timestamptz not null default now()
);
create index if not exists messages_conversation_created on public.messages (conversation_id, created_at);
alter table public.messages enable row level security;
drop policy if exists "messages: chỉ chủ sở hữu" on public.messages;
create policy "messages: chỉ chủ sở hữu" on public.messages for all
  using (auth.uid() = user_id)
  with check (
    auth.uid() = user_id
    and exists (select 1 from public.conversations c where c.id = conversation_id and c.user_id = auth.uid())
  );
