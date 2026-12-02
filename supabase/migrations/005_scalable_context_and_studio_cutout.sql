-- Migration 005: Scalable Context Facets, Incremental Content Hash, and Pre-Baked Studio Cutouts
-- Designed for 50k–500k+ products on Supabase Postgres 15+ / pgvector.

create schema if not exists extensions;
create extension if not exists vector schema extensions;
create extension if not exists pg_trgm schema extensions;
create extension if not exists unaccent schema extensions;

-- 1. Incremental sync & lifecycle columns on products
alter table public.products
    add column if not exists content_hash text,
    add column if not exists is_active boolean not null default true;

-- 2. High-selectivity indexes for context-aware filtering & Studio Shuffle at scale
-- jsonb_path_ops accelerates @> containment checks on occasions, climate, style, subcategory, studio_ready
create index if not exists idx_products_attributes_path
    on public.products using gin (attributes jsonb_path_ops);

create index if not exists idx_products_active_cat_gender_price
    on public.products (lower(category), coalesce(attributes->>'gender', 'unisex'), price)
    where is_active = true;

create index if not exists idx_products_studio_ready
    on public.products (lower(category), price)
    where is_active = true and coalesce((attributes->>'is_multipack')::boolean, false) = false;

create index if not exists idx_products_content_hash
    on public.products (content_hash)
    where content_hash is not null;

-- 3. Context-Aware Hybrid Search RPC (backward-compatible default params + fast indexed facets)
drop function if exists public.hybrid_search_products(text, extensions.vector, text, text[], integer, integer, integer, integer);
drop function if exists public.hybrid_search_products(
    text, extensions.vector, text, text[], integer, integer, integer, integer,
    text, text[], text, text, text[], boolean
);

create or replace function public.hybrid_search_products(
    query_text text,
    query_embedding extensions.vector(768) default null,
    filter_category text default null,
    filter_sources text[] default null,
    price_min integer default null,
    price_max integer default null,
    match_count integer default 50,
    rrf_k integer default 60,
    filter_gender text default null,
    filter_occasions text[] default null,
    filter_climate text default null,
    filter_style text default null,
    exclude_subcategories text[] default null,
    require_studio_ready boolean default false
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
    where p.is_active = true
      and (filter_category is null or lower(p.category) = lower(filter_category))
      and (filter_sources is null or p.source = any(filter_sources))
      and (price_min is null or p.price >= price_min)
      and (price_max is null or p.price <= price_max)
      and (
          filter_gender is null
          or lower(filter_gender) = 'unisex'
          or coalesce(lower(p.attributes->>'gender'), 'unisex') in (lower(filter_gender), 'unisex')
      )
      and (
          filter_climate is null
          or not (p.attributes ? 'climate')
          or p.attributes->'climate' @> to_jsonb(array[lower(filter_climate)])
          or p.attributes->'climate' @> '["all_season"]'::jsonb
      )
      and (
          filter_occasions is null
          or cardinality(filter_occasions) = 0
          or not (p.attributes ? 'occasions')
          or exists (
              select 1
              from unnest(filter_occasions) as occ
              where p.attributes->'occasions' @> to_jsonb(array[lower(occ)])
          )
      )
      and (
          exclude_subcategories is null
          or cardinality(exclude_subcategories) = 0
          or coalesce(lower(p.attributes->>'subcategory'), '') <> all(exclude_subcategories)
      )
      and (
          not require_studio_ready
          or (
              coalesce((p.attributes->>'is_multipack')::boolean, false) = false
              and coalesce(p.attributes->>'studio_ready', 'true') <> 'false'
          )
      )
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
          or f.title ilike '%' || pr.raw_q || '%'
          or extensions.similarity(extensions.unaccent(lower(f.title)), pr.norm_q) >= 0.18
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
    m.score
        + case
            when filter_style is not null and lower(coalesce(p.attributes->>'style', '')) = lower(filter_style)
            then 0.004
            else 0.0
          end
        + case
            when require_studio_ready and coalesce(p.attributes->>'cutout_url', '') <> ''
            then 0.003
            else 0.0
          end as hybrid_score
from merged m
join public.products p on p.id = m.id
order by hybrid_score desc
limit match_count;
$$;
