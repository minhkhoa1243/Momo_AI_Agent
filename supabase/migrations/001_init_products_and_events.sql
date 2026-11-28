-- Migration 001: MOMO AI Agent Core Catalog, Price Groups, and Analytics Events (B3)
-- Compatible with Supabase Postgres 15+ AND standalone pgvector/pgvector containers.

create schema if not exists extensions;
create extension if not exists vector schema extensions;
create extension if not exists pg_trgm schema extensions;
create extension if not exists unaccent schema extensions;

-- 1. Unified Products Table (all connectors normalize into this schema)
create table if not exists public.products (
    id text primary key,
    source text not null check (source in ('shopee', 'lazada', 'tiki', 'tiktok_shop', 'local_brand')),
    external_id text not null,
    title text not null,
    brand text,
    category text not null,
    attributes jsonb not null default '{}'::jsonb,
    price integer not null check (price >= 0),
    original_price integer check (original_price is null or original_price >= 0),
    currency text not null default 'VND',
    rating numeric(3, 2) check (rating is null or (rating >= 0 and rating <= 5)),
    rating_count integer not null default 0,
    sold_count integer not null default 0,
    shop_name text not null,
    shop_badge text, -- e.g. 'Shopee Mall', 'LazMall', 'Tiki Trading', 'Official Local Brand'
    url text not null,
    affiliate_url text,
    images text[] not null default '{}',
    -- Gemini gemini-embedding-001 (MRL output_dimensionality=768); Role C OpenCLIP ViT-B-32 / color_hist (512 dims)
    text_embedding extensions.vector(768),
    image_embedding extensions.vector(512),
    image_embedding_model text,
    fts tsvector generated always as (
        to_tsvector('simple', coalesce(title, '') || ' ' || coalesce(brand, '') || ' ' || coalesce(category, '') || ' ' || coalesce(shop_name, ''))
    ) stored,
    fetched_at timestamptz not null default now(),
    created_at timestamptz not null default now(),
    updated_at timestamptz not null default now(),
    constraint products_source_external_id_unique unique (source, external_id)
);

-- Indexes for fast filtered queries + hybrid vector/keyword retrieval
create index if not exists idx_products_source on public.products (source);
create index if not exists idx_products_category on public.products (category);
create index if not exists idx_products_price on public.products (price);
create index if not exists idx_products_brand_lower on public.products (lower(brand));
create index if not exists idx_products_fts on public.products using gin (fts);
create index if not exists idx_products_attributes on public.products using gin (attributes);
create index if not exists idx_products_title_trgm on public.products using gin (title extensions.gin_trgm_ops);

-- HNSW indexes for fast approximate nearest-neighbor vector search
create index if not exists idx_products_text_embedding_hnsw
    on public.products using hnsw (text_embedding extensions.vector_cosine_ops)
    with (m = 16, ef_construction = 64);

create index if not exists idx_products_image_embedding_hnsw
    on public.products using hnsw (image_embedding extensions.vector_cosine_ops)
    with (m = 16, ef_construction = 64);

-- 2. Cross-Platform Price Comparison Groups (B10)
create table if not exists public.product_groups (
    id text primary key,
    canonical_title text not null,
    brand text,
    match_type text not null default 'exact_product' check (match_type in ('exact_product', 'similar_style')),
    product_ids text[] not null default '{}',
    match_confidence numeric(4, 3) not null check (match_confidence >= 0 and match_confidence <= 1),
    min_price integer,
    updated_at timestamptz not null default now()
);

create index if not exists idx_product_groups_product_ids on public.product_groups using gin (product_ids);

-- 3. Analytics & Unit Economics Events Table (B13, B15)
create table if not exists public.events (
    id bigint generated always as identity primary key,
    user_id uuid, -- nullable for guest mode
    session_id text,
    type text not null check (type in ('search', 'click_out', 'render', 'share', 'extract_url')),
    payload jsonb not null default '{}'::jsonb,
    created_at timestamptz not null default now()
);

create index if not exists idx_events_type_created_at on public.events (type, created_at desc);
create index if not exists idx_events_user_id on public.events (user_id);

-- 4. Hybrid Search RPC (pgvector HNSW + accent-insensitive FTS/trigram RRF + category fallback)
-- Explicitly sets search_path = public, extensions so pgvector <=> and unaccent() always resolve.
drop function if exists public.hybrid_search_products(text, extensions.vector, text, text[], integer, integer, integer, integer);
create or replace function public.hybrid_search_products(
    query_text text,
    query_embedding extensions.vector(768) default null,
    filter_category text default null,
    filter_sources text[] default null,
    price_min integer default null,
    price_max integer default null,
    match_count integer default 50,
    rrf_k integer default 60
)
returns table (
    id text,
    source text,
    external_id text,
    title text,
    brand text,
    category text,
    attributes jsonb,
    price integer,
    original_price integer,
    currency text,
    rating numeric,
    rating_count integer,
    sold_count integer,
    shop_name text,
    shop_badge text,
    url text,
    affiliate_url text,
    images text[],
    image_embedding extensions.vector(512),
    fetched_at timestamptz,
    hybrid_score double precision
)
language sql
stable
set search_path = public, extensions
as $$
with params as (
    select
        nullif(trim(coalesce(query_text, '')), '') as raw_q,
        nullif(trim(extensions.unaccent(lower(coalesce(query_text, '')))), '') as norm_q
),
filtered as (
    select p.*
    from public.products p
    where (filter_category is null or lower(p.category) = lower(filter_category))
      and (filter_sources is null or p.source = any(filter_sources))
      and (price_min is null or p.price >= price_min)
      and (price_max is null or p.price <= price_max)
),
ft as (
    select
        f.id,
        row_number() over (
            order by
                ts_rank_cd(f.fts, plainto_tsquery('simple', coalesce(pr.raw_q, ''))) desc,
                extensions.similarity(extensions.unaccent(lower(f.title)), coalesce(pr.norm_q, '')) desc,
                f.sold_count desc
        ) as rank_ix
    from filtered f
    cross join params pr
    where pr.norm_q is not null
      and (
          f.fts @@ plainto_tsquery('simple', pr.raw_q)
          or extensions.unaccent(lower(f.title || ' ' || coalesce(f.brand, '') || ' ' || f.attributes::text)) like '%' || pr.norm_q || '%'
          or exists (
              select 1
              from unnest(regexp_split_to_array(pr.norm_q, '\s+')) as tok
              where length(tok) >= 2
                and extensions.unaccent(lower(f.title || ' ' || coalesce(f.brand, '') || ' ' || f.attributes::text)) like '%' || tok || '%'
          )
      )
    limit match_count
),
sem as (
    select
        f.id,
        row_number() over (order by f.text_embedding operator(extensions.<=>) query_embedding) as rank_ix
    from filtered f
    where query_embedding is not null
      and f.text_embedding is not null
    order by f.text_embedding operator(extensions.<=>) query_embedding
    limit match_count
),
combined as (
    select
        coalesce(ft.id, sem.id) as id,
        coalesce(1.0 / (rrf_k + ft.rank_ix), 0.0) + coalesce(1.0 / (rrf_k + sem.rank_ix), 0.0) as score
    from ft
    full outer join sem on ft.id = sem.id
),
fallback as (
    select
        f.id,
        (0.0001 / (1 + row_number() over (order by f.sold_count desc, f.rating desc nulls last))) as score
    from filtered f
    where filter_category is not null
      and not exists (select 1 from combined c where c.id = f.id)
    limit match_count
),
merged as (
    select id, score from combined
    union all
    select id, score from fallback
)
select
    p.id, p.source, p.external_id, p.title, p.brand, p.category,
    p.attributes, p.price, p.original_price, p.currency,
    p.rating, p.rating_count, p.sold_count, p.shop_name, p.shop_badge,
    p.url, p.affiliate_url, p.images, p.image_embedding, p.fetched_at,
    m.score as hybrid_score
from merged m
join public.products p on p.id = m.id
order by m.score desc
limit match_count;
$$;
