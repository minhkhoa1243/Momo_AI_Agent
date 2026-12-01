# Graph Report - MOMO AI AGENT  (2026-11-30)

## Corpus Check
- 337 files · ~206,061 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 16 file(s) not represented in the graph (top: (none) 8, .example 3, .toml 2)

## Summary
- 3471 nodes · 8721 edges · 163 communities (121 shown, 42 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 703 edges (avg confidence: 0.9)
- Token cost: 98,312 input · 0 output

## Community Hubs (Navigation)
- Product Model & Connectors
- Catalog Repository & Sync Jobs
- Web Agent Chat Pipeline
- Agentic Web Extractor Core
- Agent Container & Ranking
- Visual Browser Agent
- Role C Outfit Container
- Agent Outfit Container
- LLM Provider Settings
- Local App Harness
- Product Spec & Architecture
- Web Topbar & Profile UI
- Web Search & Message UI
- Outfit Ports & Product Search
- Supabase Catalog Repo
- Role C Garment Decompose
- Blender Backdrops & Doc Tools
- Web BFF Viewer & Outfit Routes
- Outfit Schemas & Vision
- Role C Tasks & Jobs
- Gemini Provider
- Role C Render Service
- URL Extract API
- Web Mock Agent & Intent
- Web Outfit Contracts & Mocks
- Web Store & Supabase Store
- Outfit Jobs Deploy Config
- Catalog Sync Workflow
- Outfit Tools Service
- Integration Tests & URL Safety
- Role C Compose Pipeline
- OpenAI & Heuristic Provider Tests
- Chat App & History
- apps/web Outfit UI Types
- Web Memory Store
- Web Agent Config & Client
- Role C Outfit API & Mannequins
- Role C Render Providers
- Outfit Batch Jobs Common
- Look Canvas & Catalog Client
- Web BFF API Routes
- Price Compare & Ranking
- Agent Outfit Router
- Role C Scoring Rules
- Docker Compose
- CI Workflow
- Image Loading Providers
- Role C Architecture Doc
- Agent Render Service
- Style Studio Outfit UI Types
- apps/web Package
- Outfit UI Design Rules
- Deployed Smoke Workflow
- Web CI Workflow
- apps/web OutfitStage Components
- Role C Flatlay
- Decompose Eval
- Agent Compose Service
- Web Quota & Theme
- Role A Web README
- Style Studio Catalog Mapping
- Render Deploy Config
- Style Studio OutfitStage
- Agent Mannequin Assets
- Login View
- Agent Flatlay
- Outfit 360 Splat Pipeline
- Web Auth & HTTP Errors
- role-a-web tsconfig
- Mannequin Generation Jobs
- Web Smoke Script
- apps/web tsconfig
- Role C Spec Tasks
- Agent README Roles
- Agent README Setup
- Studio Demo Slots
- Outfit Jobs Env Secrets
- Style Studio View
- Agent Health API Tests
- Agent Color Rules
- Role A Architecture Doc
- Run & Verify Guide
- Outfit API Flow Tests
- Agent Render Fallback Tests
- Role C Render Fallback Tests
- Role C Storage
- role-a-web Dependencies
- Outfit Scenarios
- Tailwind Dev Deps
- Style Studio Splat3D
- Role C Server Entry
- apps/web README
- apps/web Splat3D Cache
- Next & React Deps
- Role C Test Fixtures
- Agent Outfit Test Fixtures
- Sharp MPS Server
- Outfit Jobs Inputs
- apps/web NativeSplatStage
- apps/web OutfitStage Props
- Studio Pipeline Concepts
- Search Panel UI
- Image Proxy SSRF Guard
- role-a-web Scripts
- Sample Outfits UI
- Style Studio NativeSplatStage
- Style Studio OutfitStage Props
- Supabase Storage
- Role C Mannequin Rule Tests
- Agent Compose Tests
- Role C Compose Tests
- Upload Cleanup Job
- apps/web Backdrop Slot Props
- Agent App Factory & Auth
- Health & Incident Triage
- Cleanup Uploads Job Config
- Supabase Web Deps
- Style Studio Backdrop Slot Props
- Style Studio Compositor
- Image Embedding Job
- apps/web Compositor
- apps/web ChatBot Port
- Outfit Job Runner
- Style Studio ChatBot Port
- Local Agent Status API
- Local Storage
- apps/web Turntable Props
- Outfit Job Steps
- Outfit Job Triggers
- ESLint Config
- Style Studio Turntable Props
- run-local Script
- apps/web SearchLine Props
- Style Studio SearchLine Props
- Outfit Parts UI
- Acceptance & Eval Phase
- InsertGapLine Props
- Cleanup Uploads Tests
- apps/web Image Proxy
- Role A Debug & Next16 Rules
- PodiumTurnRing Props
- Guest Quota Phase
- InsertGapLine
- Agent pyproject
- Outfit pyproject

## God Nodes (most connected - your core abstractions)
1. `Product` - 98 edges
2. `ParsedIntent` - 71 edges
3. `ProductSource` - 60 edges
4. `Settings` - 55 edges
5. `LLMProvider` - 43 edges
6. `build_container()` - 38 edges
7. `BaseConnector` - 37 edges
8. `OutfitSettings` - 36 edges
9. `TokenUsage` - 35 edges
10. `RankingEngine` - 34 edges

## Surprising Connections (you probably didn't know these)
- `MockAgentClient` --semantically_similar_to--> `AGENT_MOCK Mock Mode + agent-mock Service`  [INFERRED] [semantically similar]
  role-a-web/src/lib/agent/mock/client.ts → ARCHITECTURE.md
- `Fake Implementations (FakeProductSearch, FakeImageEmbedder)` --semantically_similar_to--> `FixtureProductSearch`  [INFERRED] [semantically similar]
  ARCHITECTURE.md → services/agent/app/outfit/adapters/product_search.py
- `Outfit Scoring Rules (color/formality/occasion)` --semantically_similar_to--> `compute_color_harmony()`  [INFERRED] [semantically similar]
  docs-word/04 - Kiến trúc & Framework vai trò C.md → services/agent/app/pipeline/outfit_tools.py
- `Per-platform data source strategy (demo phase vs affiliate approved)` --semantically_similar_to--> `Non-Affiliate-First data strategy`  [INFERRED] [semantically similar]
  document/02 - Hybrid Ingestion & Agentic Web Extractor.pdf → docs-word/05 - Cloud Handoff & Non-Affiliate Connectors.md
- `headers()` --implements--> `BFF->Agent Headers (Bearer AGENT_API_KEY, X-User-Id, X-Request-Id)`  [INFERRED]
  role-a-web/src/lib/agent/http.ts → ARCHITECTURE.md

## Import Cycles
- None detected.

## Hyperedges (group relationships)
- **B<->C Python Interface Protocols in interfaces.py** — architecture_productsearch_protocol, architecture_imageembedder_protocol, architecture_outfitrules_protocol, architecture_llmprovider_protocol, architecture_imageprovider_protocol [EXTRACTED 1.00]
- **Outfit Ports (interfaces resolved by deps.py)** — role_c_outfit_app_outfit_ports_visionprovider, role_c_outfit_app_outfit_ports_productsearch, role_c_outfit_app_outfit_ports_renderprovider, role_c_outfit_app_outfit_ports_storage, role_c_outfit_app_outfit_ports_jobstore, role_c_outfit_app_outfit_ports_backgroundremover, role_c_outfit_app_outfit_ports_imageembedder, role_c_outfit_app_outfit_deps [EXTRACTED 1.00]
- **Render Fallback Flow (nano_banana -> fashn -> local -> flat-lay)** — role_c_outfit_app_outfit_providers_render_nanobananarender, role_c_outfit_app_outfit_providers_render_fashnrender, role_c_outfit_app_outfit_providers_render_localcompositerender, role_c_outfit_app_outfit_flatlay_flatlayservice, role_c_outfit_app_outfit_render_service_renderservice [EXTRACTED 1.00]
- **Outfit User Flow: decompose -> compose -> mannequin -> render** — docs_word_04___kiến_trúc___framework_vai_trò_c_decompose_pipeline, docs_word_04___kiến_trúc___framework_vai_trò_c_compose_pipeline, docs_word_04___kiến_trúc___framework_vai_trò_c_mannequin_selection, docs_word_04___kiến_trúc___framework_vai_trò_c_render_pipeline, docs_word_04___kiến_trúc___framework_vai_trò_c_flatlay [INFERRED 0.85]
- **Non-affiliate public connectors feeding the indexed catalog** — services_agent_app_connectors_shopify_haravan_shopifyharavanconnector, services_agent_app_connectors_woocommerce_woocommercestoreconnector, services_agent_app_connectors_yody_yodypublicconnector, services_agent_app_connectors_tiki_tikipublicconnector, services_agent_app_connectors_agentic_extractor_agenticwebextractor, services_agent_app_connectors_catalog_indexedcatalogconnector, services_agent_app_connectors_normalizers [EXTRACTED 1.00]
- **B↔C integration seams (product search adapter, image cosine, compose rules, observability)** — services_agent_app_outfit_adapters_product_search_bpipelineproductsearch, services_agent_app_outfit_providers_embedding_cosine, services_agent_app_pipeline_price_compare, services_agent_app_outfit_rules_score_combo, services_agent_app_pipeline_outfit_tools_outfittoolsservice, services_agent_app_outfit_render_service_renderservice, services_agent_app_providers_observability_observabilityservice_log_event [EXTRACTED 1.00]
- **Staged Cloud Rollout Phases 0-5** — docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_0_local, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_1_public_url, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_2_supabase_accounts, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_3_upstash_quota, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_4_real_ai, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_5_data_monitoring [EXTRACTED 1.00]
- **API Contract Guardrails A <-> B+C** — readme_mock_responses, role_a_web_readme_vitest_suite, role_a_web_readme_contracts_lib, docs_word_07___chạy_service___kiểm_nghiệm_sớm_additive_contract_changes [INFERRED 0.85]
- **Outfit Mixing Flow (decompose -> shuffle combos -> flat-lay -> mannequin render)** — graphify_out_converted_phân_công_ccf1efb6_c4_decompose, graphify_out_converted_phân_công_ccf1efb6_c6_outfit_rules, graphify_out_converted_phân_công_ccf1efb6_c7_flatlay, graphify_out_converted_phân_công_ccf1efb6_c3_mannequin_match, graphify_out_converted_phân_công_ccf1efb6_c8_render_outfit [INFERRED 0.85]
- **Browser -> BFF -> Unified Agent request flow** — role_a_web_readme_use_agent_chat, role_a_web_readme_bff, role_a_web_readme_chat_pipeline, role_a_web_readme_agent_clients, services_agent_readme_agent_api_key_auth, services_agent_readme_unified_agent_service [INFERRED 0.85]
- **Cloud catalog sync and image embedding pipeline** — services_agent_readme_sync_catalog, services_agent_readme_non_affiliate_connectors, services_agent_readme_embed_images, services_agent_readme_supabase_cloud, services_agent_readme_price_compare [INFERRED 0.85]
- **Ranking stage: relevance gate → Bayesian/chip score → auto-relaxation** — document_01___pipeline___ranking_deep_dive_relevance_gate, document_01___pipeline___ranking_deep_dive_ranking_score_formula, document_01___pipeline___ranking_deep_dive_bayesian_rating_score, document_01___pipeline___ranking_deep_dive_auto_constraint_relaxation, services_agent_app_pipeline_ranking_rankingengine [EXTRACTED 1.00]
- **BFF ports & adapters interfaces selected by lib/config.ts** — docs_word_06___phân_tích___kiến_trúc_vai_trò_a_agentclient, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_outfitclient, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_store, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_quotastore, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_lib_config [EXTRACTED 1.00]
- **Style Studio Extension Ports and their implementations** — apps_web_src_components_outfit_ui_ui_architecture_and_rules_chatbottabport, apps_web_src_components_outfit_ui_ui_architecture_and_rules_productinfoport, apps_web_src_components_outfit_ui_ui_architecture_and_rules_splat3dproviderport, apps_web_src_components_outfit_ui_ui_architecture_and_rules_assistant, apps_web_src_components_outfit_ui_ui_architecture_and_rules_buybadge, apps_web_src_components_outfit_ui_ui_architecture_and_rules_nativesplatstage [EXTRACTED 1.00]
- **Chat SSE stream normalization and contract-testing flow** — docs_word_06___phân_tích___kiến_trúc_vai_trò_a_chat_pipeline, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_normalizeagentevent, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_uievent, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_contract_test, docs_word_06___phân_tích___kiến_trúc_vai_trò_a_stream_invariants [EXTRACTED 1.00]

## Communities (163 total, 42 thin omitted)

### Community 0 - "Product Model & Connectors"
Cohesion: 0.04
Nodes (29): Haravan /collections/all/products.json vs Sapo /products.json, Affiliate request signing (Shopee GraphQL SHA256, Lazada HMAC-SHA256), Per-platform data source strategy (demo phase vs affiliate approved), AccesstradeTikTokConnector, ApifyManagedConnector, LazadaAffiliateConnector, ShopeeAffiliateConnector, BaseConnector (+21 more)

### Community 1 - "Catalog Repository & Sync Jobs"
Cohesion: 0.05
Nodes (24): 05 — Cloud Handoff (B ↔ C) & Non-Affiliate Connectors, Cloud handoff B→C (Supabase, Upstash, Railway, GitHub Secrets, bootstrap), Supabase migrations 001_init_products_and_events + 002_outfit, Upstash Redis serverless REST cache (TTL 300s), get_settings(), normalize_color(), normalize_style(), CheckResult (+16 more)

### Community 2 - "Web Agent Chat Pipeline"
Cohesion: 0.06
Nodes (45): vitest, Props, DebugEvent, errorEvent(), headers(), sleep(), toAgentProfile(), WAKING_STATUSES (+37 more)

### Community 3 - "Agentic Web Extractor Core"
Cohesion: 0.09
Nodes (21): _parse_vnd(), classify_fashion_title(), infer_category(), infer_color(), infer_gender(), infer_material(), infer_style(), _match_color() (+13 more)

### Community 4 - "Agent Container & Ranking"
Cohesion: 0.07
Nodes (33): Per-category Bayesian prior m, SSE event contract (status, intent, clarify, products, token, done, error), FastAPI StreamingResponse (SSE) for /v1/chat/stream, httpx async fan-out (asyncio.gather + wait_for timeout=5.0), Role B task map (G1, G3, B2–B15 → files), Auto constraint relaxation (drop color, then +20% price_max → relaxed_constraints[]), Bayesian rating score S_rating (C=20, m=4.5), Clarification gate (1 question + quick_replies) (+25 more)

### Community 5 - "Visual Browser Agent"
Cohesion: 0.08
Nodes (24): evolve_harness2(), run_visual_browser_agent(), _format_vnd(), _matches_color(), VisualBrowserAgent, BrowserBackend, _classify_element_kind(), is_playwright_installed() (+16 more)

### Community 6 - "Role C Outfit Container"
Cohesion: 0.06
Nodes (23): Outfit .env Provider Configuration, FASHN Try-On API, Role C Library References, Nano Banana (Gemini image model), Render Provider Fallback Chain, get_settings(), OutfitSettings, build_container() (+15 more)

### Community 7 - "Agent Outfit Container"
Cohesion: 0.06
Nodes (26): ImageEmbedder Protocol, get_settings(), OutfitSettings, build_container(), _default_container(), get_container(), get_embedder(), _make_b_event_emitter() (+18 more)

### Community 8 - "LLM Provider Settings"
Cohesion: 0.07
Nodes (23): Settings, _build_chat_provider(), _build_embedder(), build_llm_provider(), _build_ollama(), EmbeddingOverrideProvider, HybridLLMRouter, LLMProvider (+15 more)

### Community 9 - "Local App Harness"
Cohesion: 0.06
Nodes (13): ExperienceEntry, HarnessEvolutionResult, is_harness2_installed(), MomoHarness2Engine, ProbeOutcome, ProposedHarnessEdit, score_browse_result(), HarnessStore (+5 more)

### Community 10 - "Product Spec & Architecture"
Cohesion: 0.05
Nodes (45): AGENT_MOCK Mock Mode + agent-mock Service, MOMO AI Agent Architecture, Tools and Shared Setup, CI Workflows (ci, contracts, migrate, smoke, jobs-cron, eval), GitHub Actions Cron Jobs (sync_catalog, embed_images, seed_demo, prerender_demo), CODEOWNERS Ownership Map, Environments (local / preview / production, momo-dev & momo-prod), Integration Schedule, contracts/openapi.yaml API Contract (+37 more)

### Community 11 - "Web Topbar & Profile UI"
Cohesion: 0.07
Nodes (46): display, font, metadata, mono, RootLayout(), viewport, ProfilePage(), signOut() (+38 more)

### Community 12 - "Web Search & Message UI"
Cohesion: 0.11
Nodes (37): metadata, lucide-react, next-intl, nextConfig, SavedPage(), SearchPage(), AssistantMessage(), compareFor() (+29 more)

### Community 13 - "Outfit Ports & Product Search"
Cohesion: 0.06
Nodes (18): Fake Implementations (FakeProductSearch, FakeImageEmbedder), ImageProvider Protocol, LLMProvider Protocol, ProductSearch Protocol, B<->C Python Interfaces (interfaces.py), BPipelineProductSearch, FixtureProductSearch, BackgroundRemover (+10 more)

### Community 14 - "Supabase Catalog Repo"
Cohesion: 0.05
Nodes (10): Supabase pgvector HNSW + full-text hybrid search (RRF), _count(), _agg(), _get(), _get(), _write(), _query(), _write() (+2 more)

### Community 15 - "Role C Garment Decompose"
Cohesion: 0.08
Nodes (19): Pipeline 1: Decompose (C4), nearest_color(), DecomposeService, crop(), normalize(), VisionProvider, HttpImageLoader, ImageLoadError (+11 more)

### Community 16 - "Blender Backdrops & Doc Tools"
Cohesion: 0.11
Nodes (28): arch_panel(), arch_window(), area_light(), box(), camera(), cubby_shelf(), curtain(), cyl() (+20 more)

### Community 17 - "Web BFF Viewer & Outfit Routes"
Cohesion: 0.10
Nodes (37): server-only, zod, DELETE(), GET(), Patch, PATCH(), userOr401(), Body (+29 more)

### Community 18 - "Outfit Schemas & Vision"
Cohesion: 0.08
Nodes (16): nearest_color(), DecomposeService, normalize(), pixels(), _corner_bg(), dominant_color(), HeuristicVision, _LLMItem (+8 more)

### Community 19 - "Role C Tasks & Jobs"
Cohesion: 0.08
Nodes (15): Role C Jobs & Acceptance Criteria, Framework Review Results (28/11), Role C Tasks C1-C12, main(), boot(), pct(), table(), main() (+7 more)

### Community 20 - "Gemini Provider"
Cohesion: 0.08
Nodes (7): text-embedding-004 deprecation concern, gemini-embedding-001 with output_dimensionality=768 (MRL), _extract_json_block(), GeminiProvider, _call(), TokenUsage, _FakeProvider

### Community 21 - "Role C Render Service"
Cohesion: 0.10
Nodes (19): AI Illustration Label, Outfit Module Architecture Diagram, JobStore Keys & TTLs, Render Cache Key, Render Cost Event (emit_event), Pipeline 3: Render on Mannequin (C8, C10), UI Render Polling Requirements, JobStore (+11 more)

### Community 22 - "URL Extract API"
Cohesion: 0.07
Nodes (18): 03 — Phân tích vai trò B (Role B analysis), Jina Reader fallback (r.jina.ai), 00 — MOMO AI Agent Overview & Docs Hub (Role B), Gemini Structured Output (google-genai, JSON per Pydantic schema), 01 — Pipeline 8 bước, Ranking & Price Compare deep dive, 0% fabricated numbers guardrail (ProductCard from DB, LLM 1–2 sentences), Prompt-injection guardrail (web content treated as passive data), 02 — Hybrid Ingestion & Agentic Web Extractor (B4, B5, B12) (+10 more)

### Community 23 - "Web Mock Agent & Intent"
Cohesion: 0.08
Nodes (33): MockProduct, publicCard(), CAT_EN, CAT_VI, MockAgentClient, sleep(), CATEGORY_RULES, CHIP_RULES (+25 more)

### Community 24 - "Web Outfit Contracts & Mocks"
Cohesion: 0.08
Nodes (35): ALL_SOURCES, BADGE, Base, BASES, buildCatalog(), COLOR_HEX, getCatalog(), productImage() (+27 more)

### Community 25 - "Web Store & Supabase Store"
Cohesion: 0.11
Nodes (23): EMPTY, GuestConversation, readAll(), subscribe(), useGuestConversations(), g, UserData, check() (+15 more)

### Community 26 - "Outfit Jobs Deploy Config"
Cohesion: 0.05
Nodes (41): default, description, type, run, BG_REMOVER, FASHN_API_KEY, GEMINI_API_KEY, GEMINI_IMAGE_MODEL (+33 more)

### Community 27 - "Catalog Sync Workflow"
Cohesion: 0.05
Nodes (37): Cloud Catalog Sync cron (every 6h, 0 */6 * * *), run, APIFY_API_TOKEN, APP_ENV, ENABLE_AFFILIATE_CONNECTORS, ENABLE_LIVE_TIKI, GEMINI_API_KEY, GEMINI_EMBEDDING_MODEL (+29 more)

### Community 28 - "Outfit Tools Service"
Cohesion: 0.14
Nodes (15): Agent Function-calling Tools (search_products, get_product, compare_prices, get_user_profile, decompose_outfit, find_alternatives, compose_outfits, render_outfit), B11 - find_alternatives + compose_outfits Tools (with C), find_alternatives(), compare_prices(), create_event(), get_product(), OutfitToolsService, ComposeOutfitsRequest (+7 more)

### Community 29 - "Integration Tests & URL Safety"
Cohesion: 0.10
Nodes (15): _is_public_ip(), UnsafeURLError, validate_public_http_url(), _local_outfit_settings(), _local_settings(), test_b_pipeline_product_search_and_role_c_compose_end_to_end(), test_bearer_auth_and_ssrf_http_endpoints(), test_cors_preflight_allowed_even_with_agent_api_key() (+7 more)

### Community 30 - "Role C Compose Pipeline"
Cohesion: 0.12
Nodes (14): Budget Applies Only to Add-on Purchases, Pipeline 2: Compose / Shuffle (C6, B11), Greedy Diverse Combo Selection, Outfit Extension Points, BPipelineProductSearch, FixtureProductSearch, combo_id(), ComposeService (+6 more)

### Community 31 - "OpenAI & Heuristic Provider Tests"
Cohesion: 0.09
Nodes (14): LocalHeuristicProvider, OpenAIProvider, test_base_embedding_backend_values(), test_30_eval_queries_intent_accuracy(), test_multiturn_query_refinement(), test_party_dress_and_clarification_reply_keep_search_scope(), _MockOpenAIState, _patch_httpx_mock() (+6 more)

### Community 32 - "Chat App & History"
Cohesion: 0.10
Nodes (25): ConversationPage(), Home(), ChatApp(), mutate(), newChat(), onTheme(), remove(), DebugPanel() (+17 more)

### Community 33 - "apps/web Outfit UI Types"
Cohesion: 0.14
Nodes (18): GarmentBackdropSlot(), InsertGapLine(), InsertGapLineProps, ChatBotTabPort, OutfitStagePorts, ProductInfoPort, ProductInfoPortContext, ProductMetadata (+10 more)

### Community 34 - "Web Memory Store"
Cohesion: 0.09
Nodes (5): ViewerContext, ChatContext, MemoryStore, Store, newId()

### Community 35 - "Web Agent Config & Client"
Cohesion: 0.12
Nodes (17): BFF->Agent Headers (Bearer AGENT_API_KEY, X-User-Id, X-Request-Id), GET(), GET(), GET(), HttpAgentClient, HttpOutfitClient, ping(), getAgent() (+9 more)

### Community 36 - "Role C Outfit API & Mannequins"
Cohesion: 0.14
Nodes (18): Outfit API Contract (C9), 24 Mannequins & BMI-Based Selection, mannequin_prompt(), get_container(), OutfitContainer, body_shape(), height_band(), match() (+10 more)

### Community 37 - "Role C Render Providers"
Cohesion: 0.09
Nodes (11): Providers Not Yet Verified Live, BackgroundRemover, ImageEmbedder, ImageLoader, RenderGarment, RenderProvider, build_bg_remover(), ClipEmbedder (+3 more)

### Community 38 - "Outfit Batch Jobs Common"
Cohesion: 0.10
Nodes (8): main(), boot(), pct(), table(), from_fixtures(), from_supabase(), main(), main()

### Community 39 - "Look Canvas & Catalog Client"
Cohesion: 0.15
Nodes (26): Home(), buildDemoSlots(), LAYER_SPEC, LookCanvas(), pickOffset(), toSlot(), toUiItem(), uiItemToSlot() (+18 more)

### Community 40 - "Web BFF API Routes"
Cohesion: 0.15
Nodes (20): Guest Mode Quota (~10 searches, 1 outfit/day), Upstash Redis (cache, rate limit), A3 - Guest Mode + Upstash Redis Quota, Body, maxDuration, POST(), POST(), Body (+12 more)

### Community 41 - "Price Compare & Ranking"
Cohesion: 0.11
Nodes (15): Image-embedding cosine in price comparison (B10 + C5), Multi-platform price comparison (brand + Jaccard ≥ 0.55 → exact_product, else similar_style), _format_vnd(), group_and_compare_prices(), _jaccard(), _title_tokens(), compute_chip_weights(), compute_relevance() (+7 more)

### Community 42 - "Agent Outfit Router"
Cohesion: 0.10
Nodes (12): Outfit API (/v1/outfit/decompose, compose, render, /v1/mannequins/match), HttpImageLoader, ImageLoadError, compose(), decompose(), dev_upload(), mannequin_match(), mannequins() (+4 more)

### Community 43 - "Role C Scoring Rules"
Cohesion: 0.14
Nodes (18): Outfit Scoring Rules (color/formality/occasion), draw_mannequin(), draw_product(), ensure_local_assets(), _garment_polygon(), hex_of(), hue_deg(), is_neutral() (+10 more)

### Community 44 - "Docker Compose"
Cohesion: 0.07
Nodes (28): build, condition, environment, ports, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, NEXT_PUBLIC_SUPABASE_URL, args, context (+20 more)

### Community 45 - "CI Workflow"
Cohesion: 0.08
Nodes (27): run, PGPASSWORD, POSTGRES_PASSWORD, jobs, test-agent, test-postgres-migrations, name, on (+19 more)

### Community 46 - "Image Loading Providers"
Cohesion: 0.12
Nodes (7): crop(), to_jpeg_bytes(), to_png_bytes(), FashnRender, figure_bbox(), LocalCompositeRender, NanoBananaRender

### Community 47 - "Role C Architecture Doc"
Cohesion: 0.14
Nodes (14): Role C Backlog, role-c-outfit Directory Layout, Role C Architecture & Framework, Image Embedding (C5) for B, Merge Steps into Role B Repo, 002_outfit.sql Migration, Symptom-Cause-Fix Debug Table, Pipeline Trace Debugging (+6 more)

### Community 48 - "Agent Render Service"
Cohesion: 0.19
Nodes (9): flatlay_path(), _content_type(), NotFound, render_cache_key(), RenderService, Combo, Mannequin, RenderJob (+1 more)

### Community 49 - "Style Studio Outfit UI Types"
Cohesion: 0.18
Nodes (16): GarmentBackdropSlot(), InsertGapLine(), ChatBotTabPort, OutfitStagePorts, ProductInfoPort, ProductInfoPortContext, ProductMetadata, Splat3DGarmentInput (+8 more)

### Community 50 - "apps/web Package"
Cohesion: 0.10
Nodes (24): dependencies, next@15.1.6, react@19.0.0, react-dom@19.0.0, @types/node@22.10.1, @types/react@19.0.2, @types/react-dom@19.0.2, typescript@5.7.2 (+16 more)

### Community 51 - "Outfit UI Design Rules"
Cohesion: 0.09
Nodes (17): BaseTurntable.tsx, BuyBadge component, EdgeShuffleControls.tsx, Extension Ports (ports.ts / types.ts), FALLBACK_CATALOG (demo fallback slots), GarmentBackdropSlot.tsx, MoMo Style Studio, OutfitStage.tsx (+9 more)

### Community 52 - "Deployed Smoke Workflow"
Cohesion: 0.08
Nodes (24): description, required, BASE_URL, SMOKE_USER, base_url, user_flow, jobs, smoke (+16 more)

### Community 53 - "Web CI Workflow"
Cohesion: 0.09
Nodes (24): defaults, runs-on, steps, run, needs, runs-on, steps, jobs (+16 more)

### Community 54 - "apps/web OutfitStage Components"
Cohesion: 0.13
Nodes (14): BaseTurntable(), EdgeShuffleControls(), EdgeShuffleControlsProps, groupSlotsByLayer(), LayerGroup, OutfitStage(), buildEllipticalArrow(), PodiumTurnRing() (+6 more)

### Community 55 - "Role C Flatlay"
Cohesion: 0.15
Nodes (9): Flat-lay Composite (C7), Garment Crops for Locked Items, FlatlayService, fmt_vnd(), item_label(), get_font(), strip_accents(), text_for() (+1 more)

### Community 56 - "Decompose Eval"
Cohesion: 0.12
Nodes (7): _default_eval_dir(), evaluate_images(), main(), score_items(), test_acceptance_rejects_correct_labels_returned_by_fallback(), test_eval_counts_repeated_categories_and_matches_colors_without_order(), test_eval_records_extra_items_even_if_expected_category_and_color_match()

### Community 57 - "Agent Compose Service"
Cohesion: 0.13
Nodes (10): B↔C integration contract, 7 canonical categories (tops, bottoms, outerwear, dresses, shoes, bags, accessories), Attribute normalization (16 color keys, 5 style levels), Local 0-key Vietnamese/English intent parsing, combo_id(), ComposeService, sample_candidates(), cosine() (+2 more)

### Community 58 - "Web Quota & Theme"
Cohesion: 0.15
Nodes (16): g, getQuotaStore(), MemoryQuota, QuotaKind, QuotaResult, QuotaStore, UpstashQuota, channel() (+8 more)

### Community 59 - "Role A Web README"
Cohesion: 0.14
Nodes (18): ARCHITECTURE.md, docs-word documentation set (03-07), tools/md2docx.py (Markdown to Word export), contracts/mock_responses.json (mock SSE for A), MOMO AI Agent Monorepo, contracts/openapi.yaml (unified API contract A <-> B+C), Role A (Web + Accounts, Next.js + Supabase Auth), Role B (Agent / Data / Cloud, FastAPI) (+10 more)

### Community 60 - "Style Studio Catalog Mapping"
Cohesion: 0.14
Nodes (20): save(), catalogToUi(), LAYER_SPEC, parseVnd(), pick(), ProductLike, savableUrl(), slotToCategory() (+12 more)

### Community 61 - "Render Deploy Config"
Cohesion: 0.10
Nodes (20): paths, fromService, generateValue, key, sync, value, envVarKey, name (+12 more)

### Community 62 - "Style Studio OutfitStage"
Cohesion: 0.15
Nodes (13): BaseTurntable(), EdgeShuffleControls(), EdgeShuffleControlsProps, groupSlotsByLayer(), LayerGroup, OutfitStage(), buildEllipticalArrow(), PodiumTurnRing() (+5 more)

### Community 63 - "Agent Mannequin Assets"
Cohesion: 0.17
Nodes (10): draw_mannequin(), draw_product(), ensure_local_assets(), _garment_polygon(), all_specs(), body_shape(), build_catalog(), height_band() (+2 more)

### Community 64 - "Login View"
Cohesion: 0.17
Nodes (17): LoginPage(), Divider(), Field(), GoogleMark(), LoginView(), after(), resend(), run() (+9 more)

### Community 65 - "Agent Flatlay"
Cohesion: 0.16
Nodes (6): fmt_vnd(), item_label(), get_font(), strip_accents(), text_for(), ComboItem

### Community 66 - "Outfit 360 Splat Pipeline"
Cohesion: 0.15
Nodes (9): compress_ply_to_spz(), decode_data_url(), GarmentInput, generate_outfit_360(), get_fashn_vton(), get_triposplat(), health(), img_proxy() (+1 more)

### Community 67 - "Web Auth & HTTP Errors"
Cohesion: 0.19
Nodes (11): GET(), OTP_TYPES, AUTH_ERROR_KEYS, AuthErrorKey, authErrorKey(), BY_CODE, callbackErrorKey(), RESET_PATH (+3 more)

### Community 68 - "role-a-web tsconfig"
Cohesion: 0.11
Nodes (18): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+10 more)

### Community 69 - "Mannequin Generation Jobs"
Cohesion: 0.15
Nodes (6): ai_image(), main(), upsert_table(), _default_out_dir(), main(), main()

### Community 70 - "Web Smoke Script"
Cohesion: 0.15
Nodes (11): Option B - Agent on Render, Web on Netlify (untested), Phase 1 - Public URL, Still 0 AI Keys, Option A - Agent + Web on Render Blueprint (recommended), BASE, chat(), jars, main(), ok() (+3 more)

### Community 71 - "apps/web tsconfig"
Cohesion: 0.11
Nodes (17): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+9 more)

### Community 72 - "Role C Spec Tasks"
Cohesion: 0.15
Nodes (17): OutfitRules Protocol, Agent Search Pipeline (8 steps, 1 branch), User Body Info (size / height+weight / measurements), FASHN Virtual Try-on, Flat-lay Combo Preview, Gemini (LLM / vision), Pre-built Mannequin Library (16-24 faceless mannequins), Mannequin Outfit Render (multi-image edit model, try-on fallback) (+9 more)

### Community 73 - "Agent README Roles"
Cohesion: 0.14
Nodes (16): Role C (Image / Mannequin / Outfit), api/outfit/[...slug] fixed proxy to C /v1/outfit/*, AgenticWebExtractor (POST /v1/extract/url), Bayesian + chip ranking, BPipelineProductSearch (B<->C join point), app.jobs.outfit.cleanup_uploads (24h retention, ND 356/2025), app.jobs.outfit.embed_images (OpenCLIP 512d), Jina Reader (ENABLE_JINA_READER) (+8 more)

### Community 74 - "Agent README Setup"
Cohesion: 0.15
Nodes (16): AgentClient / OutfitClient (http.ts | mock), Mock catalog (lib/agent/mock/catalog.ts, fake data), install-local-app.sh script, AGENT_API_KEY Bearer auth on /v1/*, app.jobs.bootstrap_cloud, Cloud handoff checklist to C & A, Gemini API (gemini-2.5-flash, gemini-embedding-001 768d), app.jobs.outfit.generate_mannequins (+8 more)

### Community 75 - "Studio Demo Slots"
Cohesion: 0.27
Nodes (17): initialStyleIndex(), seededSlots(), Studio(), compose(), onPrompt(), openSaved(), parseStudioPrompt(), buildDemoSlots() (+9 more)

### Community 76 - "Outfit Jobs Env Secrets"
Cohesion: 0.12
Nodes (17): env, BG_REMOVER, FASHN_API_KEY, GEMINI_API_KEY, GEMINI_IMAGE_MODEL, GEMINI_MODEL, GEMINI_VISION_MODEL, IMAGE_EMBEDDER (+9 more)

### Community 77 - "Style Studio View"
Cohesion: 0.16
Nodes (12): StudioPage(), noop(), Note, OCCASION_STYLE, OCCASIONS, StudioFromUrl(), STYLE_OCCASION, StyleStudioView() (+4 more)

### Community 78 - "Agent Health API Tests"
Cohesion: 0.18
Nodes (6): main(), _make_client(), test_demo_search_and_price_comparison(), test_dress_search_keeps_scope_after_replying_to_a_legacy_chip(), test_health_and_autoseed(), test_sse_chat_stream_and_clarify_branch()

### Community 79 - "Agent Color Rules"
Cohesion: 0.23
Nodes (10): hex_of(), hue_deg(), is_neutral(), rgb_of(), color_score(), formality_level(), formality_score(), occasion_score() (+2 more)

### Community 80 - "Role A Architecture Doc"
Cohesion: 0.14
Nodes (15): AgentClient (HttpAgentClient / MockAgentClient), Chat Pipeline (POST /api/chat SSE), Contract Test (tests/contract.test.ts on mock_responses.json), Guest Mode + Quota (A3), GuestHistoryMerge, lib/config.ts (single mode-config file), normalizeAgentEvent (lib/contracts/events.ts), contracts/openapi.yaml (A-B-C contract) (+7 more)

### Community 81 - "Run & Verify Guide"
Cohesion: 0.12
Nodes (15): 3-minute Demo Script (§14.1), Guest History Merge on Login, Phase 0 - Run Whole System Locally (0 keys), Phase 2 - Real Accounts (Supabase), Row Level Security Account Isolation, 004_saved_outfits.sql (Save Outfit in Studio), docker-compose.yml (agent + web), GitHub Actions workflows (ci, sync-catalog, outfit-jobs, web-ci, smoke-deployed) (+7 more)

### Community 82 - "Outfit API Flow Tests"
Cohesion: 0.17
Nodes (4): outfit_png(), test_full_flow(), outfit_png(), test_full_flow()

### Community 83 - "Agent Render Fallback Tests"
Cohesion: 0.19
Nodes (6): Boom, _combo(), Slow, test_all_fail_gives_flatlay(), test_falls_through_to_next_provider(), test_global_timeout()

### Community 84 - "Role C Render Fallback Tests"
Cohesion: 0.19
Nodes (6): Boom, _combo(), Slow, test_all_fail_gives_flatlay(), test_falls_through_to_next_provider(), test_global_timeout()

### Community 85 - "Role C Storage"
Cohesion: 0.14
Nodes (3): Outfit Storage Paths, Storage, LocalStorage

### Community 86 - "role-a-web Dependencies"
Cohesion: 0.13
Nodes (15): class-variance-authority, clsx, next-themes, @upstash/ratelimit, @upstash/redis, dependencies, class-variance-authority@^0.7.1, clsx@^2.1.1 (+7 more)

### Community 87 - "Outfit Scenarios"
Cohesion: 0.18
Nodes (3): load_scenarios(), resolve_scenarios(), selected_scenarios()

### Community 88 - "Tailwind Dev Deps"
Cohesion: 0.14
Nodes (14): tailwindcss, @tailwindcss/turbopack, devDependencies, tailwindcss@4.3.3, @tailwindcss/turbopack@4.3.3, @types/node@^22.20.7, @types/react@^19, @types/react-dom@^19 (+6 more)

### Community 89 - "Style Studio Splat3D"
Cohesion: 0.23
Nodes (11): Splat3DProviderPort, buildInstantDepthReliefPlyBlob(), imageSrcToDataUrl(), loadImageCorsSafe(), momoSplat3DProvider, toAbsoluteUrl(), CachedSplatEntry, computeSplatCacheKey() (+3 more)

### Community 90 - "Role C Server Entry"
Cohesion: 0.18
Nodes (3): health(), lifespan(), Run Outfit Server on Port 8001

### Community 92 - "apps/web README"
Cohesion: 0.18
Nodes (13): NEXT_PUBLIC_AGENT_API_URL optional live agent connection, public/garment-backs back-view cutouts, /api/img-proxy CORS-safe image proxy (apps/web), public/blender-icons Apple Liquid Glass 3D UI kit, MoMo Style Studio (apps/web, Next.js 15), NEXT_PUBLIC_OUTFIT_360_API_URL auxiliary 3D server, tools/scope_css.py (scope CSS under .momo-style-studio), Integration into role-a-web /studio page (+5 more)

### Community 93 - "apps/web Splat3D Cache"
Cohesion: 0.29
Nodes (10): buildInstantDepthReliefPlyBlob(), imageSrcToDataUrl(), loadImageCorsSafe(), momoSplat3DProvider, toAbsoluteUrl(), CachedSplatEntry, computeSplatCacheKey(), getCachedSplat() (+2 more)

### Community 94 - "Next & React Deps"
Cohesion: 0.17
Nodes (11): tailwind-merge, next@16.4.6, react@19.3.0, react-dom@19.3.0, tailwind-merge@^3.7.1, next, react, react-dom (+3 more)

### Community 95 - "Role C Test Fixtures"
Cohesion: 0.22
Nodes (4): Outfit Test Suite (15 tests), client(), container(), settings()

### Community 96 - "Agent Outfit Test Fixtures"
Cohesion: 0.22
Nodes (3): client(), container(), settings()

### Community 97 - "Sharp MPS Server"
Cohesion: 0.25
Nodes (3): health(), predict(), PredictRequest

### Community 98 - "Outfit Jobs Inputs"
Cohesion: 0.20
Nodes (10): default, description, type, args, job, default, options, type (+2 more)

### Community 100 - "apps/web NativeSplatStage"
Cohesion: 0.31
Nodes (6): buildShellGeometry(), buildSmoothDepthMap(), loadImage(), NativeSplatStage(), init(), NativeSplatStageProps

### Community 102 - "Studio Pipeline Concepts"
Cohesion: 0.22
Nodes (8): /api/img-proxy (SSRF-guarded, net-guard.ts), NativeSplatStage.tsx, outfitCompositor.ts, Splat3DProviderPort (ports.splat3D), OutfitClient (HttpOutfitClient / MockOutfitClient), resolveOutfitEndpoint (fixed endpoint allowlist), Role C Outfit Module (/v1/outfit/*, /v1/mannequins/match), Studio Outfit Pipeline (A9, /api/outfit/* -> C)

### Community 103 - "Search Panel UI"
Cohesion: 0.36
Nodes (7): initialSuggestions, SearchPanel(), Suggestion, Button(), ButtonProps, IconButton(), Pill()

### Community 104 - "Image Proxy SSRF Guard"
Cohesion: 0.42
Nodes (5): GET(), resolvesPublic(), checkProxyUrl(), isPublicIp(), v4()

### Community 105 - "role-a-web Scripts"
Cohesion: 0.22
Nodes (9): scripts, build, check, dev, lint, start, test, test:watch (+1 more)

### Community 106 - "Sample Outfits UI"
Cohesion: 0.31
Nodes (7): OUTFITS, SampleOutfits(), Assistant(), BuyBadge(), formatVnd(), outfitTotal(), OUTFIT_STYLES

### Community 107 - "Style Studio NativeSplatStage"
Cohesion: 0.31
Nodes (6): buildShellGeometry(), buildSmoothDepthMap(), loadImage(), NativeSplatStage(), init(), NativeSplatStageProps

### Community 111 - "Agent Compose Tests"
Cohesion: 0.43
Nodes (6): demo_request(), test_compose_is_deterministic_per_seed(), test_compose_keeps_locked_item_and_budget(), test_impossible_budget_is_relaxed_not_empty(), test_legacy_combo_total_is_recomputed_from_items(), test_trace_lists_every_step()

### Community 112 - "Role C Compose Tests"
Cohesion: 0.39
Nodes (5): demo_request(), test_compose_is_deterministic_per_seed(), test_compose_keeps_locked_item_and_budget(), test_impossible_budget_is_relaxed_not_empty(), test_trace_lists_every_step()

### Community 113 - "Upload Cleanup Job"
Cohesion: 0.36
Nodes (3): cleanup_expired_uploads(), collect_expired_paths(), main()

### Community 115 - "Agent App Factory & Auth"
Cohesion: 0.25
Nodes (4): AGENT_API_KEY Bearer auth on /v1/*, Langfuse observability + per-turn AI cost (unit economics, VND), create_app(), bearer_auth_middleware()

### Community 116 - "Health & Incident Triage"
Cohesion: 0.25
Nodes (6): /api/health Aggregate Health Endpoint, click_out Events -> /v1/metrics/unit-economics, Phase 5 - Real Data & Monitoring, Incident Triage via /api/health and Request ID (rid), 07 - Run Service First, Validate Early, proxy.ts (X-Request-Id + Supabase session refresh)

### Community 117 - "Cleanup Uploads Job Config"
Cohesion: 0.25
Nodes (8): defaults, if, runs-on, timeout-minutes, run, cleanup-uploads, defaults, working-directory

### Community 118 - "Supabase Web Deps"
Cohesion: 0.25
Nodes (5): @supabase/ssr, @supabase/supabase-js, @supabase/ssr@^0.12.7, @supabase/supabase-js@^2.119.2, config

### Community 120 - "Style Studio Compositor"
Cohesion: 0.43
Nodes (7): composeFullOutfitDataUrl(), drawContained(), getSnapBoxForSlot(), isLocalDev(), loadImageCorsSafe(), TileBox, toAbsoluteUrl()

### Community 121 - "Image Embedding Job"
Cohesion: 0.38
Nodes (3): from_fixtures(), from_supabase(), main()

### Community 122 - "apps/web Compositor"
Cohesion: 0.48
Nodes (6): composeFullOutfitDataUrl(), drawContained(), getSnapBoxForSlot(), loadImageCorsSafe(), TileBox, toAbsoluteUrl()

### Community 124 - "Outfit Job Runner"
Cohesion: 0.29
Nodes (6): jobs, run-outfit-job, name, if, runs-on, timeout-minutes

### Community 129 - "Outfit Job Steps"
Cohesion: 0.40
Nodes (6): steps, steps, name, run, shell, uses

### Community 130 - "Outfit Job Triggers"
Cohesion: 0.33
Nodes (6): on, schedule, workflow_run, cron, types, workflows

### Community 131 - "ESLint Config"
Cohesion: 0.33
Nodes (5): eslint, eslint-config-next, eslintConfig, eslint@^9, eslint-config-next@16.4.6

### Community 133 - "run-local Script"
Cohesion: 0.53
Nodes (4): need(), port_busy(), run-local.sh script, wait_for()

### Community 137 - "Acceptance & Eval Phase"
Cohesion: 0.50
Nodes (4): Product Acceptance Criteria (Overview §14.2), ?debug=1 Event Timing Panel, eval/eval_queries.json (30-query relevance eval), Phase 4 - Enable Real AI (Gemini, Vision, FASHN) with Spend Caps

## Ambiguous Edges - Review These
- `get_container()` → `.compose_outfits()`  [AMBIGUOUS]
  docs-word/04 - Kiến trúc & Framework vai trò C.md · relation: references

## Knowledge Gaps
- **58 isolated node(s):** `momo-outfit`, `momo-ai-agent`, `Integration Schedule`, `ARCHITECTURE.md`, `tools/md2docx.py (Markdown to Word export)` (+53 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1189 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **42 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `ChatApp()` connect `Chat App & History` to `Product Spec & Architecture`, `Web Topbar & Profile UI`, `Web Search & Message UI`, `Sample Outfits UI`, `Web Store & Supabase Store`, `Web Quota & Theme`?**
  _High betweenness centrality (0.246) - this node is a cross-community bridge._
- **Are the 26 inferred relationships involving `Product` (e.g. with `get_product()` and `VisualBrowserAgent`) actually correct?**
  _`Product` has 26 INFERRED edges - model-reasoned connections that need verification._
- **What connects `momo-outfit`, `momo-ai-agent`, `Integration Schedule` to the rest of the system?**
  _58 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Product Model & Connectors` be split into smaller, more focused modules?**
  _Cohesion score 0.040204549462175984 - nodes in this community are weakly interconnected._
- **Why does `Multi-marketplace Product Search Agent` connect `Product Spec & Architecture` to `Chat App & History`, `Agent Container & Ranking`?**
  _High betweenness centrality (0.246) - this node is a cross-community bridge._
- **Are the 21 inferred relationships involving `ParsedIntent` (e.g. with `AccesstradeTikTokConnector` and `LazadaAffiliateConnector`) actually correct?**
  _`ParsedIntent` has 21 INFERRED edges - model-reasoned connections that need verification._

### Low-confidence Hints
_AMBIGUOUS edges — the extractor was unsure. Verify before acting on these._

- **What is the exact relationship between `get_container()` and `.compose_outfits()`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._