# Spec 01 — Agent search đúng phạm vi (search scope)

> Đọc [README.md](README.md) trước (luật bất biến + lệnh kiểm tra).
> Thứ tự làm: **S1 → S2 → S3 → S4 → S5**. Mỗi task xong (test pass) mới sang task sau.

## 0. Bối cảnh

**"Scope"** của một lần search = các ràng buộc trong `ParsedIntent` (`services/agent/app/schemas/intent.py`):
lĩnh vực (có phải thời trang không), category, subtype, giới tính, nhóm tuổi, giá, nguồn, brand, màu, size, dịp.

Lớp **thực thi** scope đã ổn: `compute_relevance()` trong `app/pipeline/ranking.py` chặn cứng category, gender, brand,
màu bị loại, subtype; `RankingEngine.rank()` chặn cứng giá và nguồn. Relaxation trong orchestrator chỉ bỏ màu, không bao giờ nới giá.

Lỗi nằm ở **lớp trích xuất** (`app/pipeline/intent_parser.py`): parser không trích được scope, hoặc làm mất scope ở lượt sau,
nên lớp chặn không có gì để chặn.

### Luồng hiện tại

```
message ─► IntentParser.parse()
             ├─ LLM generate_structured → llm_intent (có thể None)
             ├─ parse_deterministic     → rule_intent
             └─ merge (rule thắng ở category, giá, nguồn)
        ─► orchestrator: needs_clarification? ─► event "clarify" → done
        ─► ParallelSearchEngine.search (connectors + cache)
        ─► RankingEngine.rank (cổng cứng + điểm)
        ─► relax màu nếu 0 kết quả
        ─► group_and_compare_prices → ProductRAG.summarize → telemetry
```

### Luồng mục tiêu

```
message ─► IntentParser.parse()
             └─ (mới) in_scope=False? ─► event "out_of_scope" → done   (KHÔNG gọi connector)
        ─► needs_clarification? ─► "clarify" → done
        ─► search ─► rank (thêm: age_group gate, occasion điểm mềm, size điểm mềm)
        ─► …như cũ
Multi-turn: previous_intent ─► tách SESSION scope (giữ) và ITEM scope (reset khi đổi món)
```

### Hiện trạng đã đo (2026-12-01, chế độ local, catalog demo, parser luật)

| # | Query | Hiện tại | Mong muốn |
|---|---|---|---|
| B1 | `tai nghe bluetooth dưới 500k` | Search đầy đủ, 0 kết quả, không giải thích | `out_of_scope`, không gọi connector |
| B2 | `iphone 15 dưới 20 triệu` | Như B1 | Như B1 |
| B3 | `hôm nay thời tiết thế nào` | Hỏi "nam hay nữ, ngân sách?" | `out_of_scope` (reason `general_question`) |
| B4 | `giày cho con gái` | `gender=None` → ra **Giày Loafer Nam** | `gender=female` |
| B5 | `đồ cho bé trai 5 tuổi dưới 300k` | Không nhận ra trẻ em | `gender=male`, `age_group=kids` |
| B6 | `áo dài cưới` | `tops` → ra **Áo Sơ Mi Nam** | Chỉ ra áo dài |
| B7 | `váy công sở nữ` | Keywords mất chữ "váy"; ra **Váy Midi Đi Tiệc** xếp như đồ công sở | Keywords giữ "váy"; đồ công sở xếp trên đồ đi tiệc |
| B8 | `có size XL không` (sau lượt bomber) | Mất toàn bộ scope, hỏi lại | Refinement, giữ scope, `size=XL` |
| B9 | `còn cái nào rẻ hơn không ạ` (7 từ, sau lượt bomber) | Mất toàn bộ scope (vì > 6 từ) | Refinement, giữ scope, thêm chip `cheapest` |
| B10 | `thế còn quần thì sao` (sau "áo khoác bomber nam dưới 800k") | `bottoms` nhưng mất `male` và `800k` | `bottoms`, giữ `male`, `price_max=800000` |

Lượt trước dùng cho B8–B10: `parse_deterministic("áo khoác bomber nam dưới 800k")`.

---

## S1. Chặn query ngoài lĩnh vực thời trang

**Đọc trước:** `app/schemas/intent.py`, `app/pipeline/intent_parser.py` (toàn bộ), `app/connectors/normalizers.py` (`NON_FASHION_TITLE`, `classify_fashion_title`),
`app/pipeline/orchestrator.py`, `app/schemas/product.py` (`SearchResponse`), `contracts/openapi.yaml` (phần event SSE),
`role-a-web/src/hooks/use-agent-chat.ts`, `role-a-web/src/lib/agent/http.ts`, `role-a-web/src/lib/agent/types.ts`, `role-a-web/src/lib/agent/mock/`.

**Làm:**

1. `ParsedIntent`: thêm
   ```python
   in_scope: bool = True
   out_of_scope_reason: str | None = None   # "non_fashion_product" | "general_question"
   ```
2. `intent_parser.py`: thêm hằng `NON_FASHION_QUERY` (regex trên chuỗi đã `normalize_vi`), **tái dùng và mở rộng** từ `NON_FASHION_TITLE`:
   điện thoại/phụ kiện điện thoại (`dien thoai`, `iphone`, `samsung galaxy`, `op lung`, `sac du phong`, `cap sac`), âm thanh (`tai nghe`, `loa bluetooth`),
   máy tính (`laptop`, `may tinh`, `ban phim`, `chuot may tinh`), gia dụng (`noi com`, `noi chien`, `may giat`, `tu lanh`, `quat dien`),
   mỹ phẩm (`sua rua mat`, `kem chong nang`, `son moi`, `nuoc hoa`, `my pham`), thực phẩm (`sua tuoi`, `banh keo`, `do an`, `thuc pham`).
   Thêm `GENERAL_QUESTION` cho câu không phải mua sắm: `thoi tiet`, `tin tuc`, `bong da`, `ty gia`, `may gio`, `la ai`.
   **Chỉ dùng cụm từ**, không dùng từ đơn (xem "Không được").
3. Trong `parse_deterministic`, sau khi đã tính `matched_categories`, `brand`, `required subtype`:
   - `in_scope = False` **chỉ khi đồng thời**: không phải refinement, `matched_categories` rỗng, `brand is None`, và
     (`NON_FASHION_QUERY` khớp → reason `non_fashion_product`) hoặc (`GENERAL_QUESTION` khớp → reason `general_question`).
   - Khi `in_scope=False`: `needs_clarification=False`, `clarify=None`.
4. Trong `IntentParser.parse()` (bước merge):
   - Nếu `rule_intent.in_scope is False` → `intent = rule_intent` (luật thắng).
   - Nếu LLM trả `in_scope=False` nhưng `rule_intent.category` hoặc `rule_intent.brand` có giá trị → ép `intent.in_scope = True`, `out_of_scope_reason = None`.
   - Thêm rule 7 vào `INTENT_SYSTEM_PROMPT`: *"Set in_scope=false only when the user asks for a non-fashion product or a non-shopping question. Fashion includes clothing, shoes, bags, and fashion accessories."*
5. `orchestrator.stream_chat`: ngay sau khi emit event `intent`, **trước** nhánh clarify:
   ```python
   if not intent.in_scope:
       yield format_sse("out_of_scope", {"reason": ..., "message": <câu vi/en theo req.locale>, "suggestions": [3 query thời trang mẫu]})
       yield format_sse("done", {..., "total_found": 0, "needs_clarification": False, "out_of_scope": True})
       return
   ```
   Câu mẫu (vi): *"MOMO hiện chỉ hỗ trợ tìm đồ thời trang (quần áo, giày, túi, phụ kiện). Bạn thử: …"*. Vẫn gọi `self._obs.log_search` với `result_count=0` để đo tần suất.
6. `orchestrator.run_search`: nếu `not intent.in_scope` → trả `SearchResponse(items=[], total=0, …, out_of_scope=True)` mà **không gọi** `_execute_search_with_relaxation`.
   Thêm field `out_of_scope: bool = False` vào `SearchResponse`.
7. Web: thêm event `out_of_scope` vào `contracts/openapi.yaml`; xử lý trong client SSE + `use-agent-chat.ts` (hiển thị như tin trợ lý, kèm chip gợi ý giống `clarify`); mock client hỗ trợ event này. Client gặp event lạ không được crash.

**Không được:**
- Dùng từ đơn nhập nhằng làm dấu hiệu ngoài phạm vi: `son` (sơn/son), `kem` (màu kem!), `sua` (sửa/sữa), `noi` (nói/nồi), `loa`, `may` (may mặc!), `dong ho` (đồng hồ: chưa quyết, xem Câu hỏi còn mở).
- Đánh `in_scope=False` khi đã khớp category/brand: `túi chống sốc laptop` (bags), `áo thun in hình iphone` (tops) phải **trong phạm vi**.
- Đánh `in_scope=False` cho lượt refinement (`previous_intent` có và `is_refinement=True`).
- Gọi bất kỳ connector nào (Tiki/Serper/catalog) khi `in_scope=False`.

**Xong khi:** test mới trong `tests/test_search_scope.py` (tạo file) pass:
- B1, B2 → `in_scope is False`, reason `non_fashion_product`; B3 → reason `general_question`.
- `túi chống sốc laptop`, `áo thun in hình iphone`, `kem` (`áo len màu kem`) → `in_scope is True`.
- Test orchestrator: stream B1 có event `out_of_scope` + `done`, **không** có event `products`; dùng một connector giả đếm số lần gọi và assert = 0.
- `npm run test` + `typecheck` của web pass.

---

## S2. Nhận diện người được mua cho: giới tính + nhóm tuổi

**Đọc trước:** `parse_deterministic` (đoạn Gender), `app/connectors/normalizers.py` (`infer_gender`), `ranking.compute_relevance`, `app/connectors/tiki.py` (`build_tiki_live_query`).

**Làm:**

1. `ParsedIntent`: thêm `age_group: str | None = Field(default=None, description="adult or kids")`.
2. `intent_parser.py`: thêm bảng người nhận, **so khớp trên chuỗi có dấu** `message.lower()` (không dùng `normalize_vi`) vì từ xưng hô bỏ dấu rất dễ va chạm:
   ```python
   AUDIENCE_FEMALE = ("mẹ", "vợ", "bạn gái", "người yêu nữ", "con gái", "chị gái", "em gái", "bà ngoại", "bà nội")
   AUDIENCE_MALE   = ("bố", "chồng", "bạn trai", "con trai", "anh trai", "em trai", "ông ngoại", "ông nội")
   KIDS_MARKERS    = ("bé", "trẻ em", "trẻ con", "con nít", "em bé", "kids", "kid", "baby", "toddler")
   ```
   Thứ tự ưu tiên gender: **từ giới tính tường minh** (nam/nữ/men/women/unisex — giữ code cũ) > **người nhận** > `previous_intent` > `profile.gender`.
   `bé trai` → male + kids; `bé gái` → female + kids. Regex `(\d{1,2})\s*tuổi` với giá trị < 14 → kids; ≥ 14 → adult.
3. `compute_relevance`: nếu `intent.age_group == "kids"` thì sản phẩm phải có dấu hiệu trẻ em trong title/attributes
   (`tre em`, `be trai`, `be gai`, `cho be`, `kid`, `kids`, `baby`, `boy`, `girl` trên `_pad_tokens`) hoặc `attributes.age_group == "kids"`; không có → `return 0.0`.
   Nếu `age_group` khác `kids` thì **không** gate.
4. `build_tiki_live_query`: thêm `"trẻ em"` khi `age_group == "kids"`.
5. Thêm `age_group` vào `ParallelSearchEngine._cache_key`.

**Không được:**
- Dùng `ba`/`bà` không dấu (`ba` = bố ở miền Nam, `bà` = bà). Chỉ dùng `bà ngoại`/`bà nội`, và **không** dùng `ba` đơn.
- Dùng `me` không dấu (trùng tiếng Anh "find **me** a jacket").
- Gán `kids` cho `con gái`/`con trai` đứng một mình (`đồ con gái` thường nghĩa là đồ nữ nói chung). Chỉ kids khi có `KIDS_MARKERS` hoặc tuổi < 14.
- Để `kids` gate ảnh hưởng tới query không nhắc trẻ em.

**Xong khi:** test pass:
- `giày cho con gái` → `female`, `age_group None`; `áo khoác cho mẹ` → `female`; `quà cho bố áo polo` → `male`.
- `đồ cho bé trai 5 tuổi dưới 300k` → `male`, `kids`, `price_max=300000`.
- `find me a jacket` → `gender None`.
- Ranking: với intent kids, sản phẩm "Áo khoác bomber nam" bị loại; "Áo khoác trẻ em bé trai" được giữ.
- Toàn bộ test cũ pass.

---

## S3. Subtype, keyword, size, dịp (occasion)

**Đọc trước:** `CATEGORY_PATTERNS`, stopwords trong `parse_deterministic`, `ranking.SUBTYPE_TOKENS`, `_SUBTYPE_EQUIV`, `normalizers.classify_fashion_title`, `normalizers.infer_category`.

**Làm:**

1. **Áo dài:** thêm `"ao dai"` vào `ranking.SUBTYPE_TOKENS` (và `_SUBTYPE_EQUIV["ao dai"] = ("ao dai",)`) để gate subtype bắt buộc title chứa "áo dài".
   Category của áo dài phải **trùng với kết quả của `classify_fashion_title`** (hiện là `tops`), vì `RankingEngine.rank` loại sản phẩm khi `classify_fashion_title(title) != product.category`.
   Nếu muốn đổi category của áo dài thì phải đổi ở cả parser **và** `normalizers.infer_category`, kèm test cho cả hai.
2. **Chữ "váy" bị xoá:** stopwords đang có `"vay"` (để bỏ "vậy"), làm mất "váy". Sửa: bỏ `"vay"` khỏi set stopwords; khi lọc token, bỏ token nếu `t.lower() == "vậy"`,
   hoặc nếu `normalize_vi(t) == "vay"` **và** `category != "dresses"`. Áp dụng cùng cách cho `"dam"`: giữ khi `category == "dresses"`.
3. **Size:** điền field `size` (đã có sẵn nhưng chưa ai điền). Regex trên chuỗi đã normalize:
   `\b(?:size|sz|co)\s*(xxs|xs|s|m|l|xl|xxl|xxxl|2xl|3xl|4xl|[3-4]\d)\b` và token đứng riêng `\b(xl|xxl|xxxl|2xl|3xl)\b`.
   Chuẩn hoá về chữ hoa (`XL`, `2XL`, `42`). Ranking: **không gate** theo size. Chỉ cộng `+0.04` nếu `attributes.sizes` có chứa size đó.
   `ProductRAG` / câu tóm tắt **không được** khẳng định "còn size X" nếu dữ liệu không có. Nếu cần, nói "chưa xác minh được size còn hàng".
4. **Occasion vào ranking (điểm mềm):** thêm `OCCASION_HINTS` trong `ranking.py`:
   `office: (cong so, di lam, office, work)`, `party: (di tiec, du tiec, da hoi, party, cocktail)`, `beach: (di bien, beach, maxi)`,
   `school: (di hoc, school)`, `casual: (dao pho, di choi, casual, streetwear)`.
   Trong `compute_relevance`: title khớp occasion của intent → `+0.08`; title khớp **occasion khác** và không khớp occasion của intent → `−0.10`. Không gate.

**Không được:**
- Dùng `"co"` không có prefix làm dấu hiệu size (trùng "có"). Regex size phải có `size|sz|co` **đi liền trước**, hoặc là token XL/XXL… đứng riêng.
- Nhận `m` trong `1m5` (tiền) là size M. Phải chạy regex size **sau** khi đã loại các token tiền tệ, hoặc yêu cầu prefix.
- Hạ ngưỡng `RELEVANCE_THRESHOLD`.

**Xong khi:** test pass:
- `váy công sở nữ` → `keywords_vi` chứa "váy" (hoặc cụm có "váy"); `vậy thì lấy áo thun` → không chứa "vậy".
- Ranking với 2 sản phẩm giả `Váy công sở nữ dáng A` và `Váy đi tiệc nữ`, intent occasion `office` → sản phẩm công sở đứng đầu.
- `áo dài cưới` → sản phẩm "Áo Sơ Mi Công Sở Nam" bị loại; "Áo dài cách tân nữ" được giữ.
- `có size XL không` (có previous) → `size == "XL"`; `áo thun dưới 1m5` → `size is None`.

---

## S4. Giữ scope qua nhiều lượt chat

**Đọc trước:** `parse_deterministic` (đoạn `is_refinement`, `base`, `REFINEMENT_HINTS`), `IntentParser.parse` (merge), test `test_party_dress_and_clarification_reply_keep_search_scope`, `test_dress_search_keeps_scope_after_replying_to_a_legacy_chip`.

**Làm:** tách scope thành 2 tầng, khai báo hằng trong `intent_parser.py`:

```python
SESSION_SCOPE_FIELDS = ("gender", "age_group", "price_min", "price_max", "include_sources", "exclude_sources", "occasion")
ITEM_SCOPE_FIELDS    = ("category", "keywords_vi", "keywords_en", "brand", "color", "exclude_colors", "material", "size", "style", "fit")
PIVOT_CUES = ("con ", "the con", "them ", "phoi voi", "di kem", "what about", "how about", "and ")  # trên chuỗi đã normalize, có pad 2 đầu
```

Quy tắc (áp dụng khi có `previous_intent` và `previous_intent.get("in_scope", True)`):

| Trường hợp | Điều kiện | Kết quả |
|---|---|---|
| **R1 Refinement** | Không khớp category mới, và (≤ 12 từ **hoặc** có `REFINEMENT_HINTS`) | `base = previous_intent` (cả 2 tầng), `is_refinement=True`. Field nào message nói rõ thì ghi đè. |
| **R2 Đổi món** | Khớp category mới **khác** category cũ, ≤ 8 từ, và có `PIVOT_CUES` | Chỉ copy `SESSION_SCOPE_FIELDS` từ previous, ITEM scope tính mới. `is_refinement=False`. Ghi vào `assumptions`, ví dụ "Giữ ngân sách ≤ 800k và đồ nam từ yêu cầu trước". |
| **R3 Search mới** | Còn lại | Không kế thừa gì (như cũ). |

Thêm vào `REFINEMENT_HINTS`: `"size "`, `"con cai"`, `"con mau"`, `"khong a"`, `"loai khac"`, `"mau khac"`.
`rẻ hơn`: giữ logic cũ (giảm `price_max` 15% nếu có), và luôn thêm chip `cheapest`.

Trong `IntentParser.parse()`: nếu `rule_intent.is_refinement` → `intent = rule_intent` (luật thắng toàn bộ, vì LLM không thấy đủ context để giữ scope ổn định).
Với R2: sau khi merge với LLM, **ghi đè lại** các field SESSION scope bằng giá trị của `rule_intent`, trừ khi message nói rõ giá trị mới.

**Không được:**
- Kế thừa scope từ `previous_intent` có `in_scope=False`.
- Kế thừa `color`, `brand`, `size` khi đổi món (R2). Áo khoác đen không có nghĩa là quần cũng đen.
- Kế thừa giới tính/giá cũ khi message nói rõ giá trị mới (`áo thun nữ` sau lượt đồ nam → `female`).
- Làm hỏng nhánh trả lời câu hỏi làm rõ (`answering_clarification`). Hai test scope cũ phải pass nguyên vẹn.

**Xong khi:** test pass cho B8, B9, B10, và:
- `màu trắng thì sao` sau bomber → `outerwear`, `male`, `800000`, `color=white`.
- `áo thun nữ` sau bomber nam → `tops`, `female` (không giữ male).
- `tìm cho mình một đôi giày chạy bộ thật nhẹ để tập marathon` (12+ từ, category mới, không có pivot cue) sau bomber → R3, không giữ `male`/`800000`.
- Hai test scope cũ vẫn pass.

---

## S5. Bộ test hồi quy cho scope

**Làm:** gom tất cả case B1–B10 và các case trong mục "Xong khi" của S1–S4 vào `tests/test_search_scope.py`, dạng bảng `pytest.mark.parametrize`:

```python
CASES = [
    # (message, previous_message_or_None, expected_subset_of_intent_fields)
    ("tai nghe bluetooth dưới 500k", None, {"in_scope": False, "out_of_scope_reason": "non_fashion_product"}),
    ("giày cho con gái", None, {"category": "shoes", "gender": "female"}),
    ("thế còn quần thì sao", "áo khoác bomber nam dưới 800k", {"category": "bottoms", "gender": "male", "price_max": 800000}),
    # …
]
```

Dùng `IntentParser(llm=LocalHeuristicProvider())` để test chạy không cần key.
Thêm 1 test end-to-end qua `build_container(Settings(app_env="local", local_sqlite_path=tmp, gemini_api_key="", supabase_url="", upstash_redis_rest_url="", serper_api_key=""))`
và `orchestrator.run_search`, nạp `get_demo_products()` + sản phẩm giả.

> Lưu ý: `create_app()` có dựng outfit container và có thể đòi package `supabase` nếu `.env` local đặt storage là Supabase.
> Test pipeline search nên dùng `build_container` trực tiếp, như trên, thay vì `create_app`.

**Xong khi:** `uv run pytest -q` pass toàn bộ, `ruff` sạch.

---

## Câu hỏi còn mở (dùng mặc định, đánh dấu `TODO(confirm)`)

| Câu hỏi | Mặc định |
|---|---|
| Đồng hồ, trang sức, mỹ phẩm có tính là thời trang không? | Đồng hồ/trang sức: **chưa chặn và chưa thêm category** (để nguyên hành vi cũ). Mỹ phẩm: ngoài phạm vi. |
| Đồ trẻ em có hỗ trợ không, hay báo ngoài phạm vi? | Hỗ trợ (gate `kids` ở S2). |
| Câu chào hỏi (`hi`, `xin chào`) | Giữ hành vi cũ (clarify), không đánh `out_of_scope`. |
