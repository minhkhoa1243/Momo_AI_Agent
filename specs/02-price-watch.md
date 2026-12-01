# Spec 02 — Theo dõi giá món đã lưu (price watch)

> Đọc [README.md](README.md) trước (luật bất biến + lệnh kiểm tra).
> Thứ tự làm: **P1 → P2 → P3 → P4 → P5 → P6**. Phase 2 và 3 ở cuối file **không làm** trong đợt này.

## 0. Bối cảnh: cái gì được theo dõi?

Trong dự án có hai thứ dễ nhầm:

| Thứ | Ở đâu | Có giá để theo dõi? |
|---|---|---|
| `wardrobe_items` | `supabase/migrations/002_outfit.sql` | **Không.** Đây là ảnh đồ người dùng tự upload (đồ đã có), không có `product_id`, không có giá. |
| Outfit đã lưu (`outfits.items`) | `002_outfit.sql` + `004_saved_outfits.sql`, ghi bởi `role-a-web/src/lib/store/supabase.ts → saveOutfit` | **Có.** `items` là `ComboItem[]`. Mỗi item có `product` (snapshot đầy đủ: `id`, `source`, `price`, `url`, `images`…), cờ `locked`, `owned`. |

**Đối tượng theo dõi = mỗi `ComboItem` trong outfit đã lưu có `product != null` và `owned == false`.**
Giá lúc lưu (`saved_price`) lấy từ `item.product.price` trong snapshot.

### Hiện còn thiếu

1. **Lịch sử giá.** `upsert_products` ghi đè giá cũ. `original_price` chỉ là giá gạch shop tự khai, **không** phải bằng chứng giảm giá.
2. **Job cập nhật giá cho đúng món được theo dõi.** `sync_catalog.py` chỉ tìm theo 8 từ khoá cố định (`TIKI_SYNC_KEYWORDS`), chạy 6 tiếng một lần.
3. **Kênh thông báo.** Chưa có bảng, API hay UI nào.

### Luồng mục tiêu

```
[Web] Lưu outfit ──► BFF saveOutfit ──► upsert price_watches (1 dòng / món chưa sở hữu, snapshot saved_price)
[Web] Xoá outfit ──► tắt watch của món không còn nằm trong outfit nào khác của user

[GitHub Actions cron 6h] python -m app.jobs.check_price_watches
   1. Lấy các sản phẩm DISTINCT đang được theo dõi (active)
   2. Lấy giá LIVE theo đúng sản phẩm (theo nguồn) ──► không xác minh được → bỏ qua, ghi log
   3. Ghi price_history (chỉ khi giá/tồn kho đổi, hoặc chưa có điểm nào)
   4. evaluate_watch() (hàm thuần) cho từng watch ──► Alert | None
   5. Alert → insert notifications + cập nhật last_notified_price/at

[Web] Chuông ở topbar: GET /api/notifications (chưa đọc) ──► click → đánh dấu đã đọc, mở sản phẩm
[Web] Tab "Đã lưu": món đang giảm hiện nhãn "↓15% từ khi bạn lưu"
```

---

## P1. Migration `supabase/migrations/005_price_watch.sql`

**Đọc trước:** `001_init_products_and_events.sql` (bảng `products`), `002_outfit.sql` (style RLS), `003_web_accounts.sql`, `004_saved_outfits.sql` (style comment, idempotent).

**Làm:** tạo file mới, idempotent, comment tiếng Việt như các file khác. Bản nháp:

```sql
-- 005_price_watch.sql — Theo dõi giá món trong outfit đã lưu. Chạy SAU 001–004. Idempotent.

create table if not exists public.price_watches (
  id                  uuid primary key default gen_random_uuid(),
  user_id             uuid not null references auth.users (id) on delete cascade,
  product_id          text not null,            -- KHÔNG FK tới products (xem "Không được")
  source              text not null,
  external_id         text,
  url                 text not null,
  title               text not null,
  image_url           text,
  saved_price         integer not null check (saved_price > 0),
  target_price        integer check (target_price is null or target_price > 0),
  last_seen_price     integer,
  last_seen_in_stock  boolean,
  last_checked_at     timestamptz,
  last_notified_price integer,
  last_notified_at    timestamptz,
  active              boolean not null default true,
  created_at          timestamptz not null default now(),
  constraint price_watches_user_product_unique unique (user_id, product_id)
);
create index if not exists price_watches_active_product on public.price_watches (product_id) where active;
alter table public.price_watches enable row level security;
drop policy if exists "price_watches: chỉ chủ sở hữu" on public.price_watches;
create policy "price_watches: chỉ chủ sở hữu" on public.price_watches for all
  using (auth.uid() = user_id) with check (auth.uid() = user_id);

create table if not exists public.price_history (
  id          bigserial primary key,
  product_id  text not null,
  price       integer not null check (price > 0),
  in_stock    boolean,
  observed_at timestamptz not null default now()
);
create index if not exists price_history_product_time on public.price_history (product_id, observed_at desc);
alter table public.price_history enable row level security;
-- Không tạo policy → chỉ service role (job) đọc/ghi. Web đọc qua BFF bằng service role nếu cần.

create table if not exists public.notifications (
  id          uuid primary key default gen_random_uuid(),
  user_id     uuid not null references auth.users (id) on delete cascade,
  kind        text not null check (kind in ('price_drop', 'target_hit', 'back_in_stock')),
  product_id  text not null,
  payload     jsonb not null,
  read_at     timestamptz,
  created_at  timestamptz not null default now()
);
create index if not exists notifications_user_unread on public.notifications (user_id, created_at desc) where read_at is null;
alter table public.notifications enable row level security;
drop policy if exists "notifications: chủ sở hữu đọc" on public.notifications;
create policy "notifications: chủ sở hữu đọc" on public.notifications for select using (auth.uid() = user_id);
drop policy if exists "notifications: chủ sở hữu đánh dấu đã đọc" on public.notifications;
create policy "notifications: chủ sở hữu đánh dấu đã đọc" on public.notifications for update
  using (auth.uid() = user_id) with check (auth.uid() = user_id);
-- INSERT chỉ service role (job). Không có policy insert cho người dùng.
```

**Không được:**
- Sửa file migration cũ.
- Đặt FK `product_id → products(id)`. Sản phẩm từ connector live **không chắc** đã được ghi vào bảng `products`
  (orchestrator chỉ upsert nền tối đa 10 món, và chỉ khi repo là Supabase), nên FK sẽ làm insert watch thất bại. Snapshot `source/url/title/image_url` vào watch là để job tự lấy giá lại được.
- Cho người dùng quyền INSERT vào `notifications` hoặc đọc/ghi `price_history`.

**Xong khi:** chạy file 2 lần liên tiếp trên một Postgres/Supabase trống (sau 001–004) đều không lỗi. Nếu môi trường không có Postgres, ghi rõ "chưa chạy thử migration" trong báo cáo, không được tự nhận là đã kiểm.

---

## P2. Hàm quyết định `evaluate_watch` (thuần, test kỹ nhất)

**Đọc trước:** `services/agent/app/config.py`, `services/agent/.env.example`.

**Làm:** tạo `services/agent/app/pricewatch/rules.py` (kèm `__init__.py`):

```python
@dataclass(frozen=True)
class WatchState:      # một dòng price_watches
    saved_price: int
    target_price: int | None
    last_seen_in_stock: bool | None
    last_notified_price: int | None
    last_notified_at: datetime | None

@dataclass(frozen=True)
class Observation:     # giá live vừa lấy được
    price: int | None          # None = không xác minh được
    in_stock: bool | None
    observed_at: datetime

@dataclass(frozen=True)
class Alert:
    kind: Literal["price_drop", "target_hit", "back_in_stock"]
    price: int
    saved_price: int
    drop_pct: int              # làm tròn xuống, 0..100
    is_30d_low: bool

def evaluate_watch(w: WatchState, obs: Observation, history_30d: list[int], *, drop_threshold: float, cooldown: timedelta) -> Alert | None
```

Quy tắc, theo đúng thứ tự:

1. `obs.price is None` → `None` (không bao giờ báo dựa trên giá đoán).
2. Cooldown: `last_notified_at` cách `obs.observed_at` < `cooldown` → `None`.
3. `back_in_stock`: `w.last_seen_in_stock is False` và `obs.in_stock is True` → Alert `back_in_stock`.
4. Chống báo lặp: `last_notified_price is not None` và `obs.price >= last_notified_price` → `None`.
5. `target_hit`: `target_price` có và `obs.price <= target_price` → Alert `target_hit`.
6. `price_drop`: `obs.price <= saved_price * (1 - drop_threshold)` → ứng viên.
7. Chống **sale ảo**: nếu `history_30d` có ≥ 2 điểm thì chỉ báo khi `obs.price <= min(history_30d)`, và đặt `is_30d_low=True`.
   Nếu < 2 điểm thì vẫn báo, nhưng `is_30d_low=False`, và thông báo chỉ được nói "so với giá lúc bạn lưu".
8. Ngoài các trường hợp trên → `None`.

Cấu hình (`config.py` + `.env.example`): `PRICE_WATCH_DROP_THRESHOLD=0.10`, `PRICE_WATCH_COOLDOWN_HOURS=24`, `PRICE_WATCH_MAX_PRODUCTS_PER_RUN=300`, `PRICE_WATCH_CONCURRENCY=4`.

**Không được:** đọc DB, gọi mạng, hay lấy `datetime.now()` trong `rules.py`. Mọi thứ phải truyền vào để test được.

**Xong khi:** `tests/test_price_watch_rules.py` phủ đủ: giá None; đúng ngưỡng 10% (biên `==`); 9% không báo; target hit; back in stock; cooldown chặn; giá bằng `last_notified_price` không báo lại; giá thấp hơn nữa thì báo lại; sale ảo (giá giảm so với lúc lưu nhưng cao hơn min 30 ngày) không báo; history < 2 điểm vẫn báo với `is_30d_low=False`.

---

## P3. Lấy giá live theo từng sản phẩm

**Đọc trước:** `app/connectors/base.py`, `tiki.py`, `shopify_haravan.py`, `woocommerce.py`, `yody.py`, `agentic_extractor.py` (`validate_public_http_url`, `extract_url`), `app/schemas/product.py`.

**Làm:** tạo `app/pricewatch/fetch.py`:

```python
async def fetch_current(source: str, external_id: str | None, url: str, *, extractor: AgenticWebExtractor, http: httpx.AsyncClient) -> Observation
```

| `source` | Cách lấy |
|---|---|
| `tiki` | API sản phẩm theo id của Tiki. **Kiểm tra endpoint thật trước khi dùng.** `TikiPublicConnector` hiện chỉ có `search`/`fetch_by_keyword`. Không xác nhận được endpoint theo id thì dùng `extractor.extract_url(url)`. |
| `local_brand` (Shopify/Haravan, WooCommerce, Yody) | Tái dùng connector tương ứng nếu có hàm lấy theo URL hoặc handle. Không có thì dùng `extractor.extract_url(url)`. |
| `shopee`, `lazada`, `tiktok_shop` | Thử `extractor.extract_url(url)` một lần. Bị chặn (CAPTCHA/anti-bot/403) → `Observation(price=None, …)`. |

Lỗi, timeout (10s) hay giá không parse được đều trả `price=None`, **không ném exception ra ngoài**.

**Không được:**
- Vượt CAPTCHA, đổi User-Agent để giả trình duyệt né chặn, hay bỏ qua `validate_public_http_url`.
- Dùng giá từ cache search (`ParallelSearchEngine`) làm giá hiện tại.
- Gọi Serper/LLM để "ước lượng" giá.

**Xong khi:** test với `httpx.MockTransport`, gồm Tiki thành công, trang 403, timeout, HTML không có giá. Mỗi case trả `Observation` đúng.

---

## P4. Job `app/jobs/check_price_watches.py` + workflow cron

**Đọc trước:** `app/jobs/sync_catalog.py` (cách dựng provider, logging, argparse), `.github/workflows/sync-supabase-catalog.yml` (secrets, `uv sync --extra cloud`), `app/providers/database.py` (Supabase client).

**Làm:**

1. Job chạy bằng `python -m app.jobs.check_price_watches [--dry-run] [--limit N]`, dùng Supabase **service role** (cùng biến môi trường các job cloud đang dùng).
2. Các bước:
   1. Đọc `price_watches where active`, gom theo `product_id`, lấy tối đa `PRICE_WATCH_MAX_PRODUCTS_PER_RUN` (ưu tiên `last_checked_at` cũ nhất / null).
   2. `fetch_current` song song, giới hạn bằng `asyncio.Semaphore(PRICE_WATCH_CONCURRENCY)`, nghỉ ≥ 1s giữa 2 request **cùng domain**.
   3. Có giá: insert `price_history` nếu khác điểm gần nhất (giá hoặc `in_stock`) hoặc chưa có điểm nào. Cập nhật `products.price`/`fetched_at` nếu sản phẩm có trong bảng `products`.
   4. Lấy `history_30d` (giá trong 30 ngày, **không tính** điểm vừa ghi), gọi `evaluate_watch` cho **từng watch** của sản phẩm đó.
   5. Có `Alert`: insert `notifications` (payload ở dưới), cập nhật `last_notified_price/at`. Luôn cập nhật `last_seen_price`, `last_seen_in_stock`, `last_checked_at`.
   6. `--dry-run`: chỉ log, không ghi gì.
   7. Cuối job log tổng kết: số sản phẩm đã kiểm, số lấy được giá, số không xác minh được (theo source), số thông báo đã tạo.
3. Payload thông báo. **Chỉ chứa số liệu đã xác minh**, câu chữ do code dựng từ template, không dùng LLM:
   ```json
   {"title": "<snapshot title>", "image_url": "...", "url": "<url hoặc affiliate_url>", "source": "tiki",
    "price": 425000, "saved_price": 500000, "drop_pct": 15, "is_30d_low": true,
    "message_vi": "Áo khoác bomber… giảm 15% so với lúc bạn lưu (500.000đ → 425.000đ). Giá thấp nhất 30 ngày."}
   ```
   `is_30d_low=false` thì **bỏ** câu "Giá thấp nhất 30 ngày".
4. Tạo `.github/workflows/price-watch.yml`, chép cấu trúc từ `sync-supabase-catalog.yml`: `cron: "30 */6 * * *"`, `workflow_dispatch` có input `dry_run`,
   `concurrency: { group: price-watch, cancel-in-progress: false }` để 2 lần chạy không chồng nhau.

**Không được:**
- Chạy job trong process web/agent trên Render (gói free ngủ sau 15 phút, không chạy định kỳ được).
- Ghi notification khi `--dry-run`.
- Tạo nhiều thông báo cho cùng (user, product) trong một lần chạy.

**Xong khi:** test job với repo/HTTP giả: 2 user cùng theo dõi 1 sản phẩm → 1 lần fetch, 2 notification; chạy lại ngay → 0 notification (cooldown); `--dry-run` → 0 ghi. Nếu có Supabase dev thì chạy `workflow_dispatch` với `dry_run=true` và dán log tổng kết vào báo cáo.

---

## P5. BFF: tạo/tắt watch khi lưu/xoá outfit

**Đọc trước:** `role-a-web/AGENTS.md` (**bắt buộc**: Next.js trong repo này có breaking changes), `role-a-web/src/lib/store/types.ts`, `memory.ts`, `supabase.ts`,
`role-a-web/src/app/api/outfits/route.ts`, `role-a-web/src/app/api/outfits/[id]/route.ts`, `role-a-web/src/lib/contracts/outfit.ts`.

**Làm:**

1. `Store` interface thêm:
   ```ts
   syncPriceWatches(userId: string): Promise<void>;                 // dựng lại watch từ toàn bộ outfit của user
   listNotifications(userId: string, opts?: { unreadOnly?: boolean; limit?: number }): Promise<AppNotification[]>;
   markNotificationsRead(userId: string, ids: string[]): Promise<number>;
   ```
   Cài đặt cho **cả** `memory.ts` và `supabase.ts`.
2. `syncPriceWatches`: duyệt các outfit của user, lấy item có `product` và `owned !== true`, rồi:
   - upsert watch theo `(user_id, product_id)`; **giữ nguyên `saved_price` nếu watch đã tồn tại** (không ghi đè giá lúc lưu đầu tiên);
   - đặt `active=false` cho watch có `product_id` không còn trong outfit nào;
   - đặt `active=true` lại nếu món được lưu lại.
3. Gọi `syncPriceWatches` sau `saveOutfit` và `deleteOutfit` thành công. Lỗi ở bước này **không** làm hỏng việc lưu/xoá outfit: log rồi bỏ qua.

**Không được:**
- Tạo watch cho khách (guest). Lưu outfit vốn đã yêu cầu đăng nhập, phải giữ nguyên điều kiện đó.
- Tin `saved_price` do client gửi riêng. Chỉ lấy từ `items[].product.price` đã lưu trong DB.

**Xong khi:** vitest cho memory store: lưu outfit 3 món (1 món `owned`) → 2 watch; lưu outfit thứ 2 trùng 1 món → vẫn 2 watch, `saved_price` của món trùng không đổi; xoá outfit 1 → watch của món chỉ có ở outfit 1 chuyển `active=false`. `npm run test && npm run typecheck && npm run lint` pass.

---

## P6. UI: chuông thông báo + nhãn giảm giá ở tab "Đã lưu"

**Đọc trước:** `role-a-web/AGENTS.md`, `src/components/shell/glass-topbar.tsx` (đã có `SAVED_CHANGED_EVENT`), `src/components/saved/saved-view.tsx`, `src/lib/api-client.ts`, file i18n của namespace `saved` (dùng `next-intl`).

**Làm:**

1. Route `GET /api/notifications?unread=1` và `POST /api/notifications/read` (body `{ ids: string[] }`), chỉ cho user đã đăng nhập.
2. Chuông ở `glass-topbar.tsx`: badge số chưa đọc, gọi lại khi mount, khi tab focus, và mỗi 5 phút (không dùng Realtime ở MVP). Bấm mở popover danh sách; bấm một mục thì đánh dấu đã đọc và mở `url` ở tab mới.
3. `saved-view.tsx`: món có watch với `last_seen_price < saved_price` hiện nhãn `↓{drop_pct}% từ khi bạn lưu` và giá mới. Dữ liệu lấy từ BFF, không tính ở client từ dữ liệu cũ.
4. Chuỗi hiển thị thêm vào file i18n (vi + en), không hard-code.

**Không được:** hiển thị giá hay % không có trong DB; dùng `dangerouslySetInnerHTML` cho `message_vi`.

**Xong khi:** typecheck/lint/test web pass. Có thể chạy app local (`run-local.sh`) với memory store và notification giả thì chụp màn hình chuông và nhãn để đính kèm báo cáo.

---

## Câu hỏi còn mở (dùng mặc định, đánh dấu `TODO(confirm)`)

| Câu hỏi | Mặc định |
|---|---|
| Ngưỡng báo giảm giá | **10%** so với giá lúc lưu (`PRICE_WATCH_DROP_THRESHOLD`) |
| Tần suất kiểm giá | 6 tiếng/lần |
| Cho người dùng đặt `target_price`? | Cột có sẵn, **chưa có UI** ở MVP |
| Báo khi cùng món rẻ hơn ở sàn khác (`product_groups`)? | Chưa, để Phase 2 |

## Phase 2 & 3 (KHÔNG làm trong đợt này)

- **Phase 2:** email tổng hợp hằng ngày (Supabase Auth đã có email; cần thêm opt-out trong `profiles`); báo "rẻ hơn ở sàn khác" dựa trên `product_groups`; Web Push.
- **Phase 3:** gợi ý từ wardrobe. Dùng `wardrobe_items.image_embedding` (vector 512) so với `products.image_embedding` để gửi digest hằng tuần "Món hợp với đồ bạn đang có đang giảm giá", tái dùng logic phối đồ của Studio (`app/outfit/`).
