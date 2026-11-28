-- 002_outfit.sql — phần dữ liệu của vai trò C.
-- Chạy SAU 001_init_products_and_events.sql của B (cần bảng products đã tồn tại).
-- Idempotent: chạy lại nhiều lần không lỗi.

create schema if not exists extensions;
create extension if not exists vector schema extensions;

-- ---------- C5: embedding ảnh sản phẩm ----------
-- 512 chiều = IMAGE_EMBEDDER color_hist hoặc clip (open_clip ViT-B-32). Đổi model khác số chiều → sửa ở đây.
-- Dùng tên index trùng với 001_init_products_and_events.sql để tránh tạo 2 HNSW index trùng lặp.
alter table public.products add column if not exists image_embedding extensions.vector(512);
alter table public.products add column if not exists image_embedding_model text;  -- 'color_hist' | 'clip' — không trộn 2 loại
create index if not exists idx_products_image_embedding_hnsw
  on public.products using hnsw (image_embedding extensions.vector_cosine_ops)
  with (m = 16, ef_construction = 64);

-- ---------- C2: thư viện hình nhân ----------
create table if not exists mannequins (
  id           text primary key,                -- vd male_medium_regular
  gender       text not null check (gender in ('male', 'female')),
  height_band  text not null check (height_band in ('short', 'medium', 'tall')),
  body_shape   text not null check (body_shape in ('slim', 'regular', 'broad', 'plus')),
  image_url    text not null,
  created_at   timestamptz not null default now()
);
alter table mannequins enable row level security;
drop policy if exists "mannequins: ai cũng đọc được" on mannequins;
create policy "mannequins: ai cũng đọc được" on mannequins for select using (true);

-- ---------- Outfit đã lưu ("Lưu outfit", "Chia sẻ") ----------
create table if not exists outfits (
  id               uuid primary key default gen_random_uuid(),
  user_id          uuid references auth.users (id) on delete cascade,
  source_image_url text,
  combo_id         text not null,
  items            jsonb not null,            -- ComboItem[]: product_id hoặc wardrobe_id, locked, owned
  mannequin_id     text references mannequins (id),
  flatlay_url      text,
  render_url       text,
  total_price      integer,
  created_at       timestamptz not null default now()
);
create index if not exists outfits_user_created on outfits (user_id, created_at desc);
alter table outfits enable row level security;
drop policy if exists "outfits: chỉ chủ sở hữu" on outfits;
create policy "outfits: chỉ chủ sở hữu" on outfits for all
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- ---------- P1: tủ đồ cá nhân ----------
create table if not exists wardrobe_items (
  id              uuid primary key default gen_random_uuid(),
  user_id         uuid not null references auth.users (id) on delete cascade,
  image_url       text not null,
  category        text not null,
  attributes      jsonb not null default '{}',
  image_embedding extensions.vector(512),
  created_at      timestamptz not null default now()
);
alter table wardrobe_items enable row level security;
drop policy if exists "wardrobe: chỉ chủ sở hữu" on wardrobe_items;
create policy "wardrobe: chỉ chủ sở hữu" on wardrobe_items for all
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

-- ---------- Storage ----------
-- outfit-public: mannequins/, products/, crops/, flatlays/, renders/ — đọc công khai, chỉ service role ghi.
insert into storage.buckets (id, name, public) values ('outfit-public', 'outfit-public', true)
  on conflict (id) do nothing;
-- user-uploads: ảnh outfit mẫu người dùng tải lên — PRIVATE. BFF (A) cấp signed upload URL bằng service role,
-- agent đọc bằng service role. Ảnh có người là dữ liệu cá nhân (NĐ 356/2025) → job dọn sau 24 giờ.
insert into storage.buckets (id, name, public) values ('user-uploads', 'user-uploads', false)
  on conflict (id) do nothing;
