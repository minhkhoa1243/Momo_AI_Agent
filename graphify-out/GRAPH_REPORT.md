# Graph Report - MOMO AI AGENT  (2026-11-28)

## Corpus Check
- 253 files · ~135,606 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 14 file(s) not represented in the graph (top: (none) 7, .example 3, .lock 2)

## Summary
- 2555 nodes · 6734 edges · 110 communities (90 shown, 20 thin omitted)
- Extraction: 91% EXTRACTED · 9% INFERRED · 0% AMBIGUOUS · INFERRED: 588 edges (avg confidence: 0.9)
- Token cost: 488,830 input · 0 output

## Community Hubs (Navigation)
- Chat B: hỏi lại, nới tiêu chí, SSE
- Connector & thư viện scraping
- So sánh giá & lưu trữ SQLite/pgvector
- Chiến lược dữ liệu non-affiliate
- Import Python mơ hồ (nhóm 1)
- Cấu hình provider Outfit (C)
- Xếp hạng Bayesian & cổng liên quan
- Pipeline tách món C4 (bản C)
- Cầu nối ProductSearch B↔C
- Phụ thuộc frontend (UI, Supabase)
- Pipeline phối đồ C6
- Phân tích vai trò A (tài liệu 06)
- Cấu hình & DI Outfit (agent)
- Workflow outfit-jobs (C)
- Import Python mơ hồ (nhóm 2)
- Hợp đồng API Outfit C9 & hình nhân
- Ảnh flat-lay & tài sản giả
- Cron đồng bộ catalog
- Agent giả: client
- API Outfit & render 202+polling
- Kiểm thử hợp đồng & UiEvent
- Trang tìm kiếm & chip
- Agent giả: catalog
- Trích xuất URL & rủi ro SSRF
- API hội thoại (Zod)
- Settings & JobStore Outfit
- Header, đăng nhập & theme
- Import Python mơ hồ (nhóm 3)
- Lịch sử khách & store bộ nhớ
- Luật màu & chấm điểm outfit (C)
- Tải ảnh HTTP & màu (agent)
- Trang chat chính (ChatApp)
- Agentic Web Extractor
- Hợp đồng A↔B↔C & HttpAgentClient
- docker-compose
- Pipeline chat BFF
- Lịch sử, đăng nhập & danh sách tin
- Protocol ảnh/job của C
- CI agent & migration
- Pipeline render C8 (bản C)
- Workflow smoke sau deploy
- Workflow Web CI
- Tài sản ảnh giả (agent)
- Test luồng API (C)
- Interface Python B↔C
- Chuỗi render dự phòng (Nano Banana/FASHN)
- Cấu hình & công tắc env (A)
- Công cụ debug & sổ tay sự cố
- Kiến trúc vai trò C (tài liệu 04)
- Flat-lay C7 (agent)
- Thư viện chuẩn Python
- Tách món C4 (agent)
- Studio outfit (UI)
- tsconfig
- Lưu trữ ảnh Outfit
- Màu sắc & luật (agent)
- Ports & adapters ở BFF
- Biến môi trường Outfit
- Collector & MemoryStore
- Test render dự phòng (C)
- Test render dự phòng (agent)
- Trace & bảng debug (C)
- Chính sách quota
- Đặc tả sản phẩm (Overview)
- App FastAPI của C
- Kịch bản outfit & schema
- Bàn giao cloud B↔C (tài liệu 05)
- Công cụ md2docx
- Interface Store & ngữ cảnh
- Dọn ảnh upload
- Kiến trúc 4 lớp & BFF
- Quy tắc tích hợp (ARCHITECTURE)
- Theme & tương phản WCAG
- Fixture test (C)
- Fixture test (agent)
- Input workflow_dispatch
- Job dọn upload
- Cấu hình Next & layout
- Test hình nhân & luật (C)
- Test phối đồ (C)
- Việc của vai trò B
- Script npm
- API giá & event
- Test health & demo
- Bóc JSON-LD (0 token)
- Tài liệu tổng quan B (PDF)
- Job chạy outfit
- Test phối đồ (agent)
- Job embedding ảnh
- Endpoint chat & search
- Chuẩn hóa thuộc tính B↔C
- Nguyên tắc tìm kiếm
- Việc của vai trò A
- Health & unit economics
- package momo-ai-agent
- package momo-outfit

## God Nodes (most connected - your core abstractions)
1. `Product` - 95 edges
2. `ParsedIntent` - 70 edges
3. `ProductSource` - 56 edges
4. `BaseConnector` - 37 edges
5. `06 — Role A Analysis & Architecture (web, accounts, UI)` - 37 edges
6. `build_container()` - 35 edges
7. `RankingEngine` - 34 edges
8. `ChatApp()` - 32 edges
9. `OutfitSettings` - 32 edges
10. `OutfitSettings` - 31 edges

## Surprising Connections (you probably didn't know these)
- `Fake Implementations (FakeProductSearch, FakeImageEmbedder)` --semantically_similar_to--> `FixtureProductSearch`  [INFERRED] [semantically similar]
  ARCHITECTURE.md → services/agent/app/outfit/adapters/product_search.py
- `MockAgentClient` --semantically_similar_to--> `AGENT_MOCK Mock Mode + agent-mock Service`  [INFERRED] [semantically similar]
  role-a-web/src/lib/agent/mock/client.ts → ARCHITECTURE.md
- `Outfit Scoring Rules (color/formality/occasion)` --semantically_similar_to--> `compute_color_harmony()`  [INFERRED] [semantically similar]
  docs-word/04 - Kiến trúc & Framework vai trò C.md → services/agent/app/pipeline/outfit_tools.py
- `Local zero-key mode (SQLite, in-memory TTL cache, local storage, demo seed)` --semantically_similar_to--> `Local 0-key Vietnamese/English intent parsing`  [INFERRED] [semantically similar]
  services/agent/README.md → document/01 - Pipeline & Ranking Deep Dive.pdf
- `Per-platform data source strategy (demo phase vs affiliate approved)` --semantically_similar_to--> `Non-Affiliate-First data strategy`  [INFERRED] [semantically similar]
  document/02 - Hybrid Ingestion & Agentic Web Extractor.pdf → docs-word/05 - Cloud Handoff & Non-Affiliate Connectors.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **B Search Pipeline Stages (Intent -> ParallelSearch -> Ranking -> PriceCompare, orchestrated)** — services_agent_app_pipeline_intent_parser_intentparser, services_agent_app_pipeline_parallel_search_parallelsearchengine, services_agent_app_pipeline_ranking_rankingengine, services_agent_app_pipeline_price_compare, services_agent_app_pipeline_orchestrator_agentorchestrator [EXTRACTED 1.00]
- **B<->C Python Interface Protocols in interfaces.py** — architecture_productsearch_protocol, architecture_imageembedder_protocol, architecture_outfitrules_protocol, architecture_llmprovider_protocol, architecture_imageprovider_protocol [EXTRACTED 1.00]
- **Outfit Mixing Flow (decompose -> shuffle combos -> flat-lay -> mannequin render)** — graphify_out_converted_phân_công_ccf1efb6_c4_decompose, graphify_out_converted_phân_công_ccf1efb6_c6_outfit_rules, graphify_out_converted_phân_công_ccf1efb6_c7_flatlay, graphify_out_converted_phân_công_ccf1efb6_c3_mannequin_match, graphify_out_converted_phân_công_ccf1efb6_c8_render_outfit [INFERRED 0.85]
- **Ranking stage: relevance gate → Bayesian/chip score → auto-relaxation** — document_01___pipeline___ranking_deep_dive_relevance_gate, document_01___pipeline___ranking_deep_dive_ranking_score_formula, document_01___pipeline___ranking_deep_dive_bayesian_rating_score, document_01___pipeline___ranking_deep_dive_auto_constraint_relaxation, services_agent_app_pipeline_ranking_rankingengine [EXTRACTED 1.00]
- **Non-affiliate public connectors feeding the indexed catalog** — services_agent_app_connectors_shopify_haravan_shopifyharavanconnector, services_agent_app_connectors_woocommerce_woocommercestoreconnector, services_agent_app_connectors_yody_yodypublicconnector, services_agent_app_connectors_tiki_tikipublicconnector, services_agent_app_connectors_agentic_extractor_agenticwebextractor, services_agent_app_connectors_catalog_indexedcatalogconnector, services_agent_app_connectors_normalizers [EXTRACTED 1.00]
- **B↔C integration seams (product search adapter, image cosine, compose rules, observability)** — services_agent_app_outfit_adapters_product_search_bpipelineproductsearch, services_agent_app_outfit_providers_embedding_cosine, services_agent_app_pipeline_price_compare, services_agent_app_outfit_rules_score_combo, services_agent_app_pipeline_outfit_tools_outfittoolsservice, services_agent_app_outfit_render_service_renderservice, services_agent_app_providers_observability_observabilityservice_log_event [EXTRACTED 1.00]
- **Outfit Ports (interfaces resolved by deps.py)** — role_c_outfit_app_outfit_ports_visionprovider, role_c_outfit_app_outfit_ports_productsearch, role_c_outfit_app_outfit_ports_renderprovider, role_c_outfit_app_outfit_ports_storage, role_c_outfit_app_outfit_ports_jobstore, role_c_outfit_app_outfit_ports_backgroundremover, role_c_outfit_app_outfit_ports_imageembedder, role_c_outfit_app_outfit_deps [EXTRACTED 1.00]
- **Render Fallback Flow (nano_banana -> fashn -> local -> flat-lay)** — role_c_outfit_app_outfit_providers_render_nanobananarender, role_c_outfit_app_outfit_providers_render_fashnrender, role_c_outfit_app_outfit_providers_render_localcompositerender, role_c_outfit_app_outfit_flatlay_flatlayservice, role_c_outfit_app_outfit_render_service_renderservice [EXTRACTED 1.00]
- **Outfit User Flow: decompose -> compose -> mannequin -> render** — docs_word_04___kiến_trúc___framework_vai_trò_c_decompose_pipeline, docs_word_04___kiến_trúc___framework_vai_trò_c_compose_pipeline, docs_word_04___kiến_trúc___framework_vai_trò_c_mannequin_selection, docs_word_04___kiến_trúc___framework_vai_trò_c_render_pipeline, docs_word_04___kiến_trúc___framework_vai_trò_c_flatlay [INFERRED 0.85]
- **BFF Chat Pipeline Flow (route → viewer → quota → context → normalize → collect)** — docs_word_06___phân_tích___kiến_trúc_vai_trò_a_chat_pipeline, role_a_web_src_app_api_chat_route, role_a_web_src_lib_auth_viewer_getviewer, role_a_web_src_lib_quota_checkquota, role_a_web_src_lib_chat_pipeline_loadcontext, role_a_web_src_lib_contracts_events_normalizeagentevent, role_a_web_src_lib_chat_pipeline_collector, role_a_web_src_lib_chat_pipeline_chatstream [EXTRACTED 1.00]
- **BFF Ports & Adapters (interfaces + mock/real adapters chosen by config)** — docs_word_06___phân_tích___kiến_trúc_vai_trò_a_ports_and_adapters, role_a_web_src_lib_config_readconfig, role_a_web_src_lib_agent_types_agentclient, role_a_web_src_lib_agent_types_outfitclient, role_a_web_src_lib_store_types_store, role_a_web_src_lib_quota_quotastore, role_a_web_src_lib_agent_http_httpagentclient, role_a_web_src_lib_agent_mock_client_mockagentclient, role_a_web_src_lib_agent_http_httpoutfitclient, role_a_web_src_lib_agent_mock_outfit_mockoutfitclient, role_a_web_src_lib_store_supabase_supabasestore, role_a_web_src_lib_store_memory_memorystore, role_a_web_src_lib_quota_upstashquota, role_a_web_src_lib_quota_memoryquota [EXTRACTED 1.00]
- **Staged Cloud Rollout (Stage 0 → 5)** — docs_word_07___chạy_service___kiểm_nghiệm_sớm_stage_0_local, docs_word_07___chạy_service___kiểm_nghiệm_sớm_stage_1_public_url, docs_word_07___chạy_service___kiểm_nghiệm_sớm_stage_2_supabase_accounts, docs_word_07___chạy_service___kiểm_nghiệm_sớm_stage_3_upstash_quota_jobs, docs_word_07___chạy_service___kiểm_nghiệm_sớm_stage_4_real_ai, docs_word_07___chạy_service___kiểm_nghiệm_sớm_stage_5_data_monitoring [EXTRACTED 1.00]

## Communities (110 total, 20 thin omitted)

### Community 0 - "Chat B: hỏi lại, nới tiêu chí, SSE"
Cohesion: 0.04
Nodes (38): text-embedding-004 deprecation concern, gemini-embedding-001 with output_dimensionality=768 (MRL), FastAPI StreamingResponse (SSE) for /v1/chat/stream, Upstash Redis serverless REST cache (TTL 300s), Auto constraint relaxation (drop color, then +20% price_max → relaxed_constraints[]), Clarification gate (1 question + quick_replies), Multi-turn refinement via previous_intent, IndexedCatalogConnector (+30 more)

### Community 1 - "Connector & thư viện scraping"
Cohesion: 0.06
Nodes (27): Affiliate request signing (Shopee GraphQL SHA256, Lazada HMAC-SHA256), AccesstradeTikTokConnector, LazadaAffiliateConnector, ShopeeAffiliateConnector, _parse_vnd(), BaseConnector, infer_category(), infer_color() (+19 more)

### Community 2 - "So sánh giá & lưu trữ SQLite/pgvector"
Cohesion: 0.04
Nodes (23): Image-embedding cosine in price comparison (B10 + C5), Supabase pgvector HNSW + full-text hybrid search (RRF), Multi-platform price comparison (brand + Jaccard ≥ 0.55 → exact_product, else similar_style), _format_vnd(), group_and_compare_prices(), _jaccard(), _title_tokens(), LocalSQLiteCatalogRepo (+15 more)

### Community 3 - "Chiến lược dữ liệu non-affiliate"
Cohesion: 0.05
Nodes (19): Haravan /collections/all/products.json vs Sapo /products.json, Per-platform data source strategy (demo phase vs affiliate approved), Independent Connectors Normalized to Common Product Schema, Non-affiliate Connectors (IndexedCatalog, Tiki, Haravan/Sapo/Shopify, WooCommerce, Yody, Serper, AgenticWebExtractor), ApifyManagedConnector, SerperShoppingConnector, LocalBrandConfig, parse_shopify_or_haravan_price() (+11 more)

### Community 4 - "Import Python mơ hồ (nhóm 1)"
Cohesion: 0.06
Nodes (20): AGENT_API_KEY Bearer auth on /v1/*, Langfuse observability + per-turn AI cost (unit economics, VND), Unified Repo Structure (web A + B + C in one FastAPI service), get_settings(), Settings, CheckResult, format_report(), _main() (+12 more)

### Community 5 - "Cấu hình provider Outfit (C)"
Cohesion: 0.07
Nodes (22): Outfit .env Provider Configuration, Role C Library References, Providers Not Yet Verified Live, get_settings(), OutfitSettings, build_container(), get_embedder(), build_bg_remover() (+14 more)

### Community 6 - "Xếp hạng Bayesian & cổng liên quan"
Cohesion: 0.09
Nodes (27): Per-category Bayesian prior m, httpx async fan-out (asyncio.gather + wait_for timeout=5.0), Role B task map (G1, G3, B2–B15 → files), Bayesian rating score S_rating (C=20, m=4.5), Ranking formula score = R·(w_p·S_price + w_r·S_rating + w_s·S_sold), Relevance gate (R ∈ [0,1], keep R ≥ 0.35), Agent Function-calling Tools (search_products, get_product, compare_prices, get_user_profile, decompose_outfit, find_alternatives, compose_outfits, render_outfit), B11 - find_alternatives + compose_outfits Tools (with C) (+19 more)

### Community 7 - "Pipeline tách món C4 (bản C)"
Cohesion: 0.08
Nodes (18): Outfit Module Architecture Diagram, Pipeline 1: Decompose (C4), JobStore Keys & TTLs, Outfit Storage Paths, DecomposeService, crop(), normalize(), BackgroundRemover (+10 more)

### Community 8 - "Cầu nối ProductSearch B↔C"
Cohesion: 0.10
Nodes (14): ProductSearch Protocol, BPipelineProductSearch, FixtureProductSearch, combo_id(), ComposeService, sample_candidates(), ProductSearch, CandidateProduct (+6 more)

### Community 9 - "Phụ thuộc frontend (UI, Supabase)"
Cohesion: 0.06
Nodes (43): class-variance-authority, clsx, eslint, eslint-config-next, react-dom, @supabase/ssr, @supabase/supabase-js, tailwind-merge (+35 more)

### Community 10 - "Pipeline phối đồ C6"
Cohesion: 0.11
Nodes (16): Pipeline 2: Compose / Shuffle (C6, B11), Greedy Diverse Combo Selection, Outfit Extension Points, BPipelineProductSearch, FixtureProductSearch, combo_id(), ComposeService, sample_candidates() (+8 more)

### Community 11 - "Phân tích vai trò A (tài liệu 06)"
Cohesion: 0.07
Nodes (36): A1–A13 Task → File Map, Role A Backlog (Vercel deploy, Supabase, Upstash/UptimeRobot, Playwright 390px CI, P1 features), Bugs Found & Fixed During Review, click_out Event (unit economics B13), 06 — Role A Analysis & Architecture (web, accounts, UI), Open Contract Items for B (gender clarify, min_rating/min_sold, why_recommended, vi-only price summary, LLM titles), Outfit Studio Flow (upload → decompose → compose → mannequin → render → poll), Reference Libraries (Next.js 16, Supabase SSR, next-intl, Upstash Ratelimit, Zod 4, shadcn/ui, Tailwind 4, WCAG) (+28 more)

### Community 12 - "Cấu hình & DI Outfit (agent)"
Cohesion: 0.08
Nodes (19): get_settings(), DecomposeService, build_container(), _default_container(), get_container(), get_embedder(), _make_b_event_emitter(), _emit() (+11 more)

### Community 13 - "Workflow outfit-jobs (C)"
Cohesion: 0.05
Nodes (41): default, description, type, run, BG_REMOVER, FASHN_API_KEY, GEMINI_API_KEY, GEMINI_IMAGE_MODEL (+33 more)

### Community 14 - "Import Python mơ hồ (nhóm 2)"
Cohesion: 0.09
Nodes (15): Role C Jobs & Acceptance Criteria, Framework Review Results (28/11), Role C Tasks C1-C12, main(), boot(), pct(), table(), main() (+7 more)

### Community 15 - "Hợp đồng API Outfit C9 & hình nhân"
Cohesion: 0.12
Nodes (23): Outfit API Contract (C9), 24 Mannequins & BMI-Based Selection, ensure_local_assets(), mannequin_prompt(), get_container(), OutfitContainer, all_specs(), body_shape() (+15 more)

### Community 16 - "Ảnh flat-lay & tài sản giả"
Cohesion: 0.09
Nodes (14): Flat-lay Composite (C7), Garment Crops for Locked Items, draw_mannequin(), draw_product(), _garment_polygon(), FlatlayService, fmt_vnd(), item_label() (+6 more)

### Community 17 - "Cron đồng bộ catalog"
Cohesion: 0.05
Nodes (39): Cloud Catalog Sync cron (every 6h, 0 */6 * * *), run, APIFY_API_TOKEN, APP_ENV, ENABLE_AFFILIATE_CONNECTORS, ENABLE_LIVE_TIKI, GEMINI_API_KEY, GEMINI_EMBEDDING_MODEL (+31 more)

### Community 18 - "Agent giả: client"
Cohesion: 0.09
Nodes (32): MockProduct, publicCard(), CAT_EN, CAT_VI, MockAgentClient, sleep(), CATEGORY_RULES, CHIP_RULES (+24 more)

### Community 19 - "API Outfit & render 202+polling"
Cohesion: 0.11
Nodes (17): Outfit API (/v1/outfit/decompose, compose, render, /v1/mannequins/match), _content_type(), NotFound, render_cache_key(), RenderService, compose(), decompose(), dev_upload() (+9 more)

### Community 20 - "Kiểm thử hợp đồng & UiEvent"
Cohesion: 0.09
Nodes (21): Extension Points (where to change for new events, pages, providers, languages, themes), Risk: Contract with B Changes, UiEvent Types (meta, status, intent, clarify, products, text, done, error), Feature Development Without Breaking Production (branch → CI + e2e smoke → Vercel preview → merge), vitest, vitest@^5.1.2, DebugEvent, normalizeAgentEvent() (+13 more)

### Community 21 - "Trang tìm kiếm & chip"
Cohesion: 0.11
Nodes (29): Search & Chip Re-rank Flow (A5, A7), lucide-react, next-intl, Body, SearchPage(), Composer(), Props, comparePieces() (+21 more)

### Community 22 - "Agent giả: catalog"
Cohesion: 0.08
Nodes (34): ALL_SOURCES, BADGE, Base, BASES, buildCatalog(), COLOR_HEX, getCatalog(), productImage() (+26 more)

### Community 23 - "Trích xuất URL & rủi ro SSRF"
Cohesion: 0.09
Nodes (18): _is_public_ip(), UnsafeURLError, validate_public_http_url(), _default_eval_dir(), compute_relevance(), _pad_tokens(), _local_outfit_settings(), _local_settings() (+10 more)

### Community 24 - "API hội thoại (Zod)"
Cohesion: 0.14
Nodes (29): zod, DELETE(), GET(), Patch, PATCH(), userOr401(), Body, Message (+21 more)

### Community 25 - "Settings & JobStore Outfit"
Cohesion: 0.09
Nodes (10): OutfitSettings, build_job_store(), MemoryJobStore, UpstashJobStore, to_jpeg_bytes(), build_render_chain(), FashnRender, figure_bbox() (+2 more)

### Community 26 - "Header, đăng nhập & theme"
Cohesion: 0.13
Nodes (22): next-themes, LoginPage(), AppHeader(), logout(), noopSubscribe(), LoginView(), GuestHistoryMerge(), Providers() (+14 more)

### Community 27 - "Import Python mơ hồ (nhóm 3)"
Cohesion: 0.11
Nodes (10): main(), boot(), pct(), table(), main(), ai_image(), main(), upsert_table() (+2 more)

### Community 28 - "Lịch sử khách & store bộ nhớ"
Cohesion: 0.13
Nodes (19): EMPTY, GuestConversation, readAll(), subscribe(), useGuestConversations(), g, UserData, check() (+11 more)

### Community 29 - "Luật màu & chấm điểm outfit (C)"
Cohesion: 0.11
Nodes (17): Outfit Scoring Rules (color/formality/occasion), hex_of(), hue_deg(), is_neutral(), nearest_color(), rgb_of(), pixels(), _corner_bg() (+9 more)

### Community 30 - "Tải ảnh HTTP & màu (agent)"
Cohesion: 0.09
Nodes (9): nearest_color(), HttpImageLoader, ImageLoadError, pixels(), _corner_bg(), dominant_color(), GeminiVision, _LLMItem (+1 more)

### Community 31 - "Trang chat chính (ChatApp)"
Cohesion: 0.10
Nodes (24): ConversationPage(), Home(), ChatApp(), mutate(), newChat(), onTheme(), remove(), DebugPanel() (+16 more)

### Community 32 - "Agentic Web Extractor"
Cohesion: 0.10
Nodes (9): Jina Reader fallback (r.jina.ai), Gemini Structured Output (google-genai, JSON per Pydantic schema), AgenticWebExtractor 5-step pipeline (fetch/render → baseline → clean markdown → Gemini → normalize/upsert), extract_product_from_url(), AgenticWebExtractor, _LLMExtractedSchema, ExtractedProduct, SizeChartRow (+1 more)

### Community 33 - "Hợp đồng A↔B↔C & HttpAgentClient"
Cohesion: 0.13
Nodes (20): A ↔ B ↔ C Contract (contracts/openapi.yaml), errorEvent(), headers(), HttpAgentClient, ping(), toAgentProfile(), AgentEvent, ChatRequest (+12 more)

### Community 34 - "docker-compose"
Cohesion: 0.07
Nodes (28): build, condition, environment, ports, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, NEXT_PUBLIC_SUPABASE_URL, args, context (+20 more)

### Community 35 - "Pipeline chat BFF"
Cohesion: 0.17
Nodes (19): Chat Pipeline (validate → auth → quota → load_context → agent_stream → collect → persist), Risk: BFF Used for SSRF, Body, maxDuration, POST(), Body, POST(), handle() (+11 more)

### Community 36 - "Lịch sử, đăng nhập & danh sách tin"
Cohesion: 0.20
Nodes (20): History, Guest & Login Flows (A2, A6), react, ProfilePage(), AssistantMessage(), compareFor(), MessageList(), searchHref(), ThemePicker() (+12 more)

### Community 37 - "Protocol ảnh/job của C"
Cohesion: 0.08
Nodes (8): BackgroundRemover, ImageEmbedder, ImageLoader, JobStore, RenderGarment, RenderProvider, Storage, VisionProvider

### Community 38 - "CI agent & migration"
Cohesion: 0.08
Nodes (27): run, PGPASSWORD, POSTGRES_PASSWORD, jobs, test-agent, test-postgres-migrations, name, on (+19 more)

### Community 39 - "Pipeline render C8 (bản C)"
Cohesion: 0.18
Nodes (12): AI Illustration Label, Render Cache Key, Render Cost Event (emit_event), Pipeline 3: Render on Mannequin (C8, C10), UI Render Polling Requirements, _content_type(), NotFound, render_cache_key() (+4 more)

### Community 40 - "Workflow smoke sau deploy"
Cohesion: 0.08
Nodes (24): description, required, BASE_URL, SMOKE_USER, base_url, user_flow, jobs, smoke (+16 more)

### Community 41 - "Workflow Web CI"
Cohesion: 0.09
Nodes (24): defaults, runs-on, steps, run, needs, runs-on, steps, jobs (+16 more)

### Community 42 - "Tài sản ảnh giả (agent)"
Cohesion: 0.14
Nodes (12): draw_mannequin(), draw_product(), ensure_local_assets(), _garment_polygon(), all_specs(), body_shape(), build_catalog(), height_band() (+4 more)

### Community 43 - "Test luồng API (C)"
Cohesion: 0.11
Nodes (7): outfit_png(), test_full_flow(), from_fixtures(), from_supabase(), main(), outfit_png(), test_full_flow()

### Community 44 - "Interface Python B↔C"
Cohesion: 0.11
Nodes (20): Fake Implementations (FakeProductSearch, FakeImageEmbedder), ImageEmbedder Protocol, ImageProvider Protocol, LLMProvider Protocol, OutfitRules Protocol, B<->C Python Interfaces (interfaces.py), Agent Search Pipeline (8 steps, 1 branch), User Body Info (size / height+weight / measurements) (+12 more)

### Community 45 - "Chuỗi render dự phòng (Nano Banana/FASHN)"
Cohesion: 0.14
Nodes (8): FASHN Try-On API, Nano Banana (Gemini image model), Render Provider Fallback Chain, to_jpeg_bytes(), FashnRender, figure_bbox(), LocalCompositeRender, NanoBananaRender

### Community 46 - "Cấu hình & công tắc env (A)"
Cohesion: 0.16
Nodes (14): server-only, server-only@^0.0.1, Role A Environment Variables (.env.example), GET(), GET(), GET(), GET(), createSupabaseServer() (+6 more)

### Community 47 - "Công cụ debug & sổ tay sự cố"
Cohesion: 0.13
Nodes (17): Four Debug Tools (?debug=1, BFF step log, /api/health + /api/config, smoke.mjs), Symptom → Cause → Fix Table, X-Request-Id (rid) Correlation across BFF, B logs and Langfuse, Cloud Incident Playbook (/api/health → rid → B logs → flip switch to mock), Product Verification Criteria (Overview §14.2: relevance ≥8/10, first card ≤3s, full ≤8s, render ≤40s, 0 dead links), Mock Mode UI Tips (#loi error, #cham 6s delay, ?debug=1), role-a-web Source Structure, BASE (+9 more)

### Community 48 - "Kiến trúc vai trò C (tài liệu 04)"
Cohesion: 0.14
Nodes (11): Role C Backlog, role-c-outfit Directory Layout, Role C Architecture & Framework, Image Embedding (C5) for B, Merge Steps into Role B Repo, 002_outfit.sql Migration, cosine(), LocalStorage (+3 more)

### Community 49 - "Flat-lay C7 (agent)"
Cohesion: 0.15
Nodes (8): Flat-lay Combo Preview, C7 - Flat-lay Preview Collage, FlatlayService, fmt_vnd(), item_label(), get_font(), strip_accents(), text_for()

### Community 50 - "Thư viện chuẩn Python"
Cohesion: 0.14
Nodes (3): main(), _default_out_dir(), main()

### Community 51 - "Tách món C4 (agent)"
Cohesion: 0.17
Nodes (6): crop(), normalize(), to_png_bytes(), DecomposeResponse, TraceStep, Tracer

### Community 52 - "Studio outfit (UI)"
Cohesion: 0.19
Nodes (17): StudioPage(), BuyList(), ComboImage(), COMPANIONS, genderHint(), loadProfile(), noop(), OCCASIONS (+9 more)

### Community 53 - "tsconfig"
Cohesion: 0.11
Nodes (18): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+10 more)

### Community 54 - "Lưu trữ ảnh Outfit"
Cohesion: 0.13
Nodes (3): build_storage(), LocalStorage, SupabaseStorage

### Community 55 - "Màu sắc & luật (agent)"
Cohesion: 0.21
Nodes (10): hex_of(), hue_deg(), is_neutral(), rgb_of(), color_score(), formality_level(), formality_score(), occasion_score() (+2 more)

### Community 56 - "Ports & adapters ở BFF"
Cohesion: 0.17
Nodes (6): HttpOutfitClient, getOutfit(), MockOutfitClient, AgentClient, HealthResult, OutfitClient

### Community 57 - "Biến môi trường Outfit"
Cohesion: 0.12
Nodes (17): env, BG_REMOVER, FASHN_API_KEY, GEMINI_API_KEY, GEMINI_IMAGE_MODEL, GEMINI_MODEL, GEMINI_VISION_MODEL, IMAGE_EMBEDDER (+9 more)

### Community 58 - "Collector & MemoryStore"
Cohesion: 0.21
Nodes (3): Collector, MemoryStore, newId()

### Community 59 - "Test render dự phòng (C)"
Cohesion: 0.17
Nodes (7): Outfit Test Suite (15 tests), Boom, _combo(), Slow, test_all_fail_gives_flatlay(), test_falls_through_to_next_provider(), test_global_timeout()

### Community 60 - "Test render dự phòng (agent)"
Cohesion: 0.19
Nodes (6): Boom, _combo(), Slow, test_all_fail_gives_flatlay(), test_falls_through_to_next_provider(), test_global_timeout()

### Community 61 - "Trace & bảng debug (C)"
Cohesion: 0.26
Nodes (5): Symptom-Cause-Fix Debug Table, Pipeline Trace Debugging, TraceStep, Tracer, Outfit Quick Debug

### Community 62 - "Chính sách quota"
Cohesion: 0.18
Nodes (10): Guest/User Quota Policy (guest 10/day by cookie & IP×3, user 60/h), Risk: Wrong Guest Quota on Multi-instance Vercel, Stage 3 — Shared Quota & Jobs (Upstash, JOB_STORE=upstash), g, getQuotaStore(), MemoryQuota, QuotaKind, QuotaResult (+2 more)

### Community 63 - "Đặc tả sản phẩm (Overview)"
Cohesion: 0.16
Nodes (11): Acceptance Criteria (>=8/10 relevance, <=3s first card, <=40s render), Affiliate API Data Sourcing, Affiliate Commission Revenue Model, Data Model (users, profiles, conversations, messages, products, product_groups, wardrobe_items, mannequins, outfits, events), 3-minute Demo Script, Indexed Fashion Catalog (3,000-5,000 items), MOMO AI Agent Product Spec (Hackathon MVP), Personal Data Protection (Law 91/2025/QH15, Decree 356/2025) (+3 more)

### Community 64 - "App FastAPI của C"
Cohesion: 0.18
Nodes (3): health(), lifespan(), Run Outfit Server on Port 8001

### Community 66 - "Bàn giao cloud B↔C (tài liệu 05)"
Cohesion: 0.15
Nodes (11): 05 — Cloud Handoff (B ↔ C) & Non-Affiliate Connectors, Cloud handoff B→C (Supabase, Upstash, Railway, GitHub Secrets, bootstrap), Supabase migrations 001_init_products_and_events + 002_outfit, jobs, name, on, schedule, workflow_run (+3 more)

### Community 67 - "Công cụ md2docx"
Cohesion: 0.19
Nodes (4): add_inline(), convert(), shade(), split_row()

### Community 68 - "Interface Store & ngữ cảnh"
Cohesion: 0.15
Nodes (3): ViewerContext, ChatContext, Store

### Community 69 - "Dọn ảnh upload"
Cohesion: 0.21
Nodes (4): cleanup_expired_uploads(), collect_expired_paths(), main(), test_cleanup_uploads_recursive_folders_and_pagination()

### Community 70 - "Kiến trúc 4 lớp & BFF"
Cohesion: 0.17
Nodes (10): AGENT_MOCK Mock Mode + agent-mock Service, BFF->Agent Headers (Bearer AGENT_API_KEY, X-User-Id, X-Request-Id), Environments (local / preview / production, momo-dev & momo-prod), 4-layer Architecture (UI / BFF / Agent / Data), Guest Mode Quota (~10 searches, 1 outfit/day), Supabase (Postgres + pgvector, Auth, Storage), Upstash Redis (cache, rate limit), A3 - Guest Mode + Upstash Redis Quota (+2 more)

### Community 71 - "Quy tắc tích hợp (ARCHITECTURE)"
Cohesion: 0.27
Nodes (9): MOMO AI Agent Architecture, Tools and Shared Setup, CI Workflows (ci, contracts, migrate, smoke, jobs-cron, eval), GitHub Actions Cron Jobs (sync_catalog, embed_images, seed_demo, prerender_demo), CODEOWNERS Ownership Map, Integration Schedule, contracts/openapi.yaml API Contract, SSE Chat Stream Events (status, clarify, text, products, price_compare, suggestions, error, done), SSE -> AI SDK Stream Adapter (stream.ts) (+1 more)

### Community 72 - "Theme & tương phản WCAG"
Cohesion: 0.35
Nodes (10): WCAG ≥ 4.5:1 Contrast for Messenger-style Themes (A13), channel(), contrastRatio(), luminance(), parseHex(), PRESETS, readableTextOn(), textForGradient() (+2 more)

### Community 73 - "Fixture test (C)"
Cohesion: 0.22
Nodes (3): client(), container(), settings()

### Community 74 - "Fixture test (agent)"
Cohesion: 0.24
Nodes (3): client(), container(), settings()

### Community 75 - "Input workflow_dispatch"
Cohesion: 0.20
Nodes (10): default, description, type, args, job, default, options, type (+2 more)

### Community 76 - "Job dọn upload"
Cohesion: 0.22
Nodes (10): if, runs-on, steps, timeout-minutes, cleanup-uploads, steps, name, run (+2 more)

### Community 77 - "Cấu hình Next & layout"
Cohesion: 0.20
Nodes (7): next, nextConfig, next@16.4.6, font, metadata, RootLayout(), viewport

### Community 79 - "Test phối đồ (C)"
Cohesion: 0.33
Nodes (6): Budget Applies Only to Add-on Purchases, demo_request(), test_compose_is_deterministic_per_seed(), test_compose_keeps_locked_item_and_budget(), test_impossible_budget_is_relaxed_not_empty(), test_trace_lists_every_step()

### Community 81 - "Việc của vai trò B"
Cohesion: 0.31
Nodes (9): Parallel Source Calls with 5s Timeout (sources_missing), Cross-platform Price Comparison, B10 - Cross-platform Price Compare Grouping (with C), B4 - Cloud Cron Catalog Sync Job (3-5k products), B6 - Intent Parsing to JSON + Clarifying Question, B7 - Parallel Search, 5s Timeout per Source, Redis Cache, B8 - Relevance Filter, Rerank, Chip Ranking, C5 - Background Removal + Image Embedding Cloud Job (+1 more)

### Community 82 - "Script npm"
Cohesion: 0.22
Nodes (9): scripts, build, check, dev, lint, start, test, test:watch (+1 more)

### Community 83 - "API giá & event"
Cohesion: 0.25
Nodes (3): compare_prices(), create_event(), get_product()

### Community 84 - "Test health & demo"
Cohesion: 0.36
Nodes (4): _make_client(), test_demo_search_and_price_comparison(), test_health_and_autoseed(), test_sse_chat_stream_and_clarify_branch()

### Community 85 - "Bóc JSON-LD (0 token)"
Cohesion: 0.29
Nodes (4): 0% fabricated numbers guardrail (ProductCard from DB, LLM 1–2 sentences), Deterministic 0-token baseline (Schema.org JSON-LD, OpenGraph, HTML size table), _extract_json_ld_product(), _extract_size_chart_heuristic()

### Community 86 - "Tài liệu tổng quan B (PDF)"
Cohesion: 0.39
Nodes (7): 03 — Phân tích vai trò B (Role B analysis), SSE event contract (status, intent, clarify, products, token, done, error), 00 — MOMO AI Agent Overview & Docs Hub (Role B), 01 — Pipeline 8 bước, Ranking & Price Compare deep dive, 8-step chat pipeline (POST /v1/chat/stream), Prompt-injection guardrail (web content treated as passive data), 02 — Hybrid Ingestion & Agentic Web Extractor (B4, B5, B12)

### Community 87 - "Job chạy outfit"
Cohesion: 0.25
Nodes (8): defaults, run, run-outfit-job, defaults, if, runs-on, timeout-minutes, working-directory

### Community 88 - "Test phối đồ (agent)"
Cohesion: 0.48
Nodes (5): demo_request(), test_compose_is_deterministic_per_seed(), test_compose_keeps_locked_item_and_budget(), test_impossible_budget_is_relaxed_not_empty(), test_trace_lists_every_step()

### Community 89 - "Job embedding ảnh"
Cohesion: 0.38
Nodes (3): from_fixtures(), from_supabase(), main()

### Community 91 - "Chuẩn hóa thuộc tính B↔C"
Cohesion: 0.33
Nodes (5): B↔C integration contract, 7 canonical categories (tops, bottoms, outerwear, dresses, shoes, bags, accessories), Attribute normalization (16 color keys, 5 style levels), Local 0-key Vietnamese/English intent parsing, cosine()

### Community 92 - "Nguyên tắc tìm kiếm"
Cohesion: 0.53
Nodes (3): Criteria Chips (Cheapest/Premium/Top-rated/Best-selling), LLM Intent Extraction to Structured JSON, Multi-marketplace Product Search Agent

### Community 93 - "Việc của vai trò A"
Cohesion: 0.40
Nodes (6): A4 - Chat Stream via BFF, A9 - Outfit Studio UI, B9 - Stream Endpoint for BFF, G1 - Node<->Python API Contract (OpenAPI) + Mock Data, Role A - Node.js Web, Accounts, UI, Task Assignment (Phân công)

## Ambiguous Edges - Review These
- `get_container()` → `.compose_outfits()`  [AMBIGUOUS]
  docs-word/04 - Kiến trúc & Framework vai trò C.md · relation: references
- `AgentOrchestrator` → `A ↔ B ↔ C Contract (contracts/openapi.yaml)`  [AMBIGUOUS]
  docs-word/06 - Phân tích & Kiến trúc vai trò A.md · relation: references

## Knowledge Gaps
- **24 isolated node(s):** `momo-outfit`, `momo-ai-agent`, `User Body Info (size / height+weight / measurements)`, `Personal Data Protection (Law 91/2025/QH15, Decree 356/2025)`, `3-minute Demo Script` (+19 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 845 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **20 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `A ↔ B ↔ C Contract (contracts/openapi.yaml)` connect `Hợp đồng A↔B↔C & HttpAgentClient` to `Chat B: hỏi lại, nới tiêu chí, SSE`, `Pipeline chat BFF`, `Phân tích vai trò A (tài liệu 06)`, `Kiểm thử hợp đồng & UiEvent`, `Trang tìm kiếm & chip`, `Ports & adapters ở BFF`?**
  _High betweenness centrality (0.245) - this node is a cross-community bridge._
- **Are the 25 inferred relationships involving `Product` (e.g. with `get_product()` and `AccesstradeTikTokConnector`) actually correct?**
  _`Product` has 25 INFERRED edges - model-reasoned connections that need verification._
- **What connects `momo-outfit`, `momo-ai-agent`, `User Body Info (size / height+weight / measurements)` to the rest of the system?**
  _24 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Chat B: hỏi lại, nới tiêu chí, SSE` be split into smaller, more focused modules?**
  _Cohesion score 0.0350526456084233 - nodes in this community are weakly interconnected._
- **Why does `AgentOrchestrator` connect `Chat B: hỏi lại, nới tiêu chí, SSE` to `Hợp đồng A↔B↔C & HttpAgentClient`, `Connector & thư viện scraping`, `Import Python mơ hồ (nhóm 1)`, `Xếp hạng Bayesian & cổng liên quan`, `Interface Python B↔C`, `Tài liệu tổng quan B (PDF)`, `Trích xuất URL & rủi ro SSRF`?**
  _High betweenness centrality (0.146) - this node is a cross-community bridge._

### Low-confidence Hints
_AMBIGUOUS edges — the extractor was unsure. Verify before acting on these._

- **What is the exact relationship between `get_container()` and `.compose_outfits()`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._
- **What is the exact relationship between `AgentOrchestrator` and `A ↔ B ↔ C Contract (contracts/openapi.yaml)`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._