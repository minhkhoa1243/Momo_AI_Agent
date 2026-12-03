alter table public.profiles
  add column if not exists top_size text,
  add column if not exists bottom_size text,
  add column if not exists liked_colors text[] not null default '{}',
  add column if not exists avoided_colors text[] not null default '{}';

create table if not exists public.saved_items (
  user_id uuid not null references auth.users(id) on delete cascade default auth.uid(),
  product_id text not null,
  product jsonb not null,
  created_at timestamptz not null default now(),
  primary key (user_id, product_id)
);

alter table public.saved_items enable row level security;
drop policy if exists "saved_items_owner" on public.saved_items;
create policy "saved_items_owner" on public.saved_items for all to authenticated
  using (auth.uid() = user_id)
  with check (auth.uid() = user_id);
grant select, insert, update, delete on public.saved_items to authenticated;
