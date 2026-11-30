# Graph Report - MOMO AI AGENT  (2026-11-29)

## Corpus Check
- 325 files · ~191,111 words
- Verdict: corpus is large enough that graph structure adds value.
- Unclassified: 16 file(s) not represented in the graph (top: (none) 8, .example 3, .toml 2)

## Summary
- 3294 nodes · 8296 edges · 161 communities (116 shown, 45 thin omitted)
- Extraction: 92% EXTRACTED · 8% INFERRED · 0% AMBIGUOUS · INFERRED: 679 edges (avg confidence: 0.9)
- Token cost: 100,269 input · 0 output

## Community Hubs (Navigation)
- Agentic Web Extractor
- BFF Agent HTTP Client
- BFF Chat Pipeline & Quota
- Catalog DB (SQLite/pgvector)
- Agent Orchestrator & SSE
- Agent Python Imports
- Ranking & Connectors
- Outfit Settings (Agent)
- Outfit Compose Service
- Visual Browser Agent
- Style Studio View (Web A)
- Role C Compose & B Adapter
- Architecture & CI Overview
- Role C Providers & Config
- Outfit Jobs Imports
- Style Studio UI Library (Web A)
- Agent Settings & LLM Modes
- Search & Chip UI
- Harness2 Self-Improvement
- Web Config & Server Libs
- Outfit Tools & Alternatives
- Outfit API & Render Jobs
- Gemini Provider & Embeddings
- Outfit Jobs Workflow (C)
- Try-On Render Providers
- Mannequins & Outfit Contract
- Agent Module Imports
- Cloud Catalog Sync Workflow
- MoMo Style Studio (apps/web)
- Web Store (Memory/Supabase)
- Web Layout & Theme
- Role A Analysis Doc
- Local Agent API
- B-C Python Interfaces
- Apify & Non-Affiliate Data
- Outfit UI Slots (apps/web)
- LookCanvas Demo (apps/web)
- Docker Compose
- Decompose Pipeline (C)
- CI Workflow
- Mock Outfit Client
- Color Matching
- Small: role-c-outfit/app
- Small: apps/web
- Small: role-a-web/src
- Small: role-c-outfit/app #2
- Small: .github/workflows
- Small: .github/workflows #2
- Small: apps/web #2
- Small: role-c-outfit/app #3
- Small: role-c-outfit/app #4
- Small: role-c-outfit/app #5
- Small: services/agent
- Small: role-a-web/src #2
- Small: external
- Small: services/agent #2
- Small: services/agent #3
- Small: services/agent #4
- Small: render.yaml
- Small: apps/web #3
- Small: external #2
- Small: services/agent #5
- Small: role-a-web/tsconfig.json
- Small: role-a-web/scripts
- Small: apps/web #4
- Small: role-a-web/README.md
- Small: role-a-web/package.json
- Small: role-a-web/package.json #2
- Small: role-a-web/src #3
- Small: .github/workflows #3
- Small: role-c-outfit/tests
- Small: services/agent #6
- Small: services/agent #7
- Small: role-a-web/src #4
- Small: role-a-web/src #5
- Small: role-a-web/src #6
- Small: services/agent #8
- Small: services/agent #9
- Small: role-c-outfit/app #6
- Small: role-a-web/src #7
- Small: services/agent #10
- Small: external #3
- Small: services/agent #11
- Small: role-a-web/src #8
- Small: services/agent #12
- Small: apps/web #5
- Small: external #4
- Small: role-a-web/src #9
- Small: external #5
- Small: external #6
- Small: external #7
- Small: README.md
- Small: .github/workflows #4
- Small: .github/workflows #5
- Small: role-c-outfit/tests #2
- Small: external #8
- Small: role-c-outfit/tests #3
- Small: apps/web #6
- Small: apps/web #7
- Small: apps/web #8
- Small: role-a-web/package.json #3
- Small: role-a-web/src #10
- Small: role-a-web/src #11
- Small: role-a-web/src #12
- Small: services/agent #14
- Small: services/agent #15
- Small: services/agent #16
- Small: apps/web #9
- Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md
- Small: .github/workflows #6
- Small: role-a-web/src #13
- Small: role-a-web/src #14
- Small: role-c-outfit/tests #4
- Small: services/agent #17
- Small: role-c-outfit/jobs
- Small: apps/web #10
- Small: apps/web #11
- Small: docs-word/05 - Cloud Handoff & Non-Affiliate Connectors.md
- Small: role-a-web/src #15
- Small: services/agent #18
- Small: services/agent #19
- Small: services/agent #20
- Small: tools/scope_css.py
- Small: apps/web #12
- Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md #2
- Small: .github/workflows #7
- Small: role-a-web/package.json #4
- Small: role-a-web/src #16
- Small: run-local.sh
- Small: apps/web #13
- Small: role-a-web/src #17
- Small: apps/web #14
- Small: apps/web #15
- Small: docs-word/03 - Phân tích vai trò B.md
- Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md #3
- Small: role-a-web/package.json #5
- Small: role-a-web/package.json #6
- Small: role-a-web/src #18
- Small: apps/web #16
- Small: role-a-web/src #19
- Small: role-a-web/src #20
- Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md #4
- Small: role-a-web/package.json #7
- Small: services/agent #24
- Small: role-c-outfit/pyproject.toml

## God Nodes (most connected - your core abstractions)
1. `Product` - 98 edges
2. `ParsedIntent` - 70 edges
3. `ProductSource` - 58 edges
4. `Settings` - 40 edges
5. `build_container()` - 38 edges
6. `BaseConnector` - 37 edges
7. `06 — Role A Analysis & Architecture (web, accounts, UI)` - 35 edges
8. `getViewer()` - 34 edges
9. `RankingEngine` - 33 edges
10. `LLMProvider` - 33 edges

## Surprising Connections (you probably didn't know these)
- `Fake Implementations (FakeProductSearch, FakeImageEmbedder)` --semantically_similar_to--> `FixtureProductSearch`  [INFERRED] [semantically similar]
  ARCHITECTURE.md → services/agent/app/outfit/adapters/product_search.py
- `MockAgentClient` --semantically_similar_to--> `AGENT_MOCK Mock Mode + agent-mock Service`  [INFERRED] [semantically similar]
  role-a-web/src/lib/agent/mock/client.ts → ARCHITECTURE.md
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
- **BFF Chat Pipeline Flow (route → viewer → quota → context → normalize → collect)** — docs_word_06___phân_tích___kiến_trúc_vai_trò_a_chat_pipeline, role_a_web_src_app_api_chat_route, role_a_web_src_lib_auth_viewer_getviewer, role_a_web_src_lib_quota_checkquota, role_a_web_src_lib_chat_pipeline_loadcontext, role_a_web_src_lib_contracts_events_normalizeagentevent, role_a_web_src_lib_chat_pipeline_collector, role_a_web_src_lib_chat_pipeline_chatstream [EXTRACTED 1.00]
- **BFF Ports & Adapters (interfaces + mock/real adapters chosen by config)** — docs_word_06___phân_tích___kiến_trúc_vai_trò_a_ports_and_adapters, role_a_web_src_lib_config_readconfig, role_a_web_src_lib_agent_types_agentclient, role_a_web_src_lib_agent_types_outfitclient, role_a_web_src_lib_store_types_store, role_a_web_src_lib_quota_quotastore, role_a_web_src_lib_agent_http_httpagentclient, role_a_web_src_lib_agent_mock_client_mockagentclient, role_a_web_src_lib_agent_http_httpoutfitclient, role_a_web_src_lib_agent_mock_outfit_mockoutfitclient, role_a_web_src_lib_store_supabase_supabasestore, role_a_web_src_lib_store_memory_memorystore, role_a_web_src_lib_quota_upstashquota, role_a_web_src_lib_quota_memoryquota [EXTRACTED 1.00]
- **Staged Cloud Rollout Phases 0-5** — docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_0_local, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_1_public_url, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_2_supabase_accounts, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_3_upstash_quota, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_4_real_ai, docs_word_07___chạy_service___kiểm_nghiệm_sớm_phase_5_data_monitoring [EXTRACTED 1.00]
- **API Contract Guardrails A <-> B+C** — readme_mock_responses, role_a_web_readme_vitest_suite, role_a_web_readme_contracts_lib, docs_word_07___chạy_service___kiểm_nghiệm_sớm_additive_contract_changes [INFERRED 0.85]
- **Outfit Mixing Flow (decompose -> shuffle combos -> flat-lay -> mannequin render)** — graphify_out_converted_phân_công_ccf1efb6_c4_decompose, graphify_out_converted_phân_công_ccf1efb6_c6_outfit_rules, graphify_out_converted_phân_công_ccf1efb6_c7_flatlay, graphify_out_converted_phân_công_ccf1efb6_c3_mannequin_match, graphify_out_converted_phân_công_ccf1efb6_c8_render_outfit [INFERRED 0.85]
- **Ranking stage: relevance gate → Bayesian/chip score → auto-relaxation** — document_01___pipeline___ranking_deep_dive_relevance_gate, document_01___pipeline___ranking_deep_dive_ranking_score_formula, document_01___pipeline___ranking_deep_dive_bayesian_rating_score, document_01___pipeline___ranking_deep_dive_auto_constraint_relaxation, services_agent_app_pipeline_ranking_rankingengine [EXTRACTED 1.00]
- **Outfit UI Extension Ports wired by role-a-web Studio** — apps_web_src_components_outfit_ui_ui_architecture_and_rules_ports, apps_web_src_components_outfit_ui_ui_architecture_and_rules_chatbottabport, apps_web_src_components_outfit_ui_ui_architecture_and_rules_productinfoport, apps_web_src_components_outfit_ui_ui_architecture_and_rules_splat3dproviderport, role_a_web_readme_style_studio_view [EXTRACTED 1.00]
- **Browser -> BFF -> Unified Agent request flow** — role_a_web_readme_use_agent_chat, role_a_web_readme_bff, role_a_web_readme_chat_pipeline, role_a_web_readme_agent_clients, services_agent_readme_agent_api_key_auth, services_agent_readme_unified_agent_service [INFERRED 0.85]
- **Cloud catalog sync and image embedding pipeline** — services_agent_readme_sync_catalog, services_agent_readme_non_affiliate_connectors, services_agent_readme_embed_images, services_agent_readme_supabase_cloud, services_agent_readme_price_compare [INFERRED 0.85]

## Communities (161 total, 45 thin omitted)

### Community 0 - "Agentic Web Extractor"
Cohesion: 0.06
Nodes (27): Jina Reader fallback (r.jina.ai), Gemini Structured Output (google-genai, JSON per Pydantic schema), 0% fabricated numbers guardrail (ProductCard from DB, LLM 1–2 sentences), Deterministic 0-token baseline (Schema.org JSON-LD, OpenGraph, HTML size table), AgenticWebExtractor 5-step pipeline (fetch/render → baseline → clean markdown → Gemini → normalize/upsert), AgenticWebExtractor, _extract_json_ld_product(), _extract_size_chart_heuristic() (+19 more)

### Community 1 - "BFF Agent HTTP Client"
Cohesion: 0.05
Nodes (64): DebugEvent, errorEvent(), headers(), toAgentProfile(), ALL_SOURCES, BADGE, Base, BASES (+56 more)

### Community 2 - "BFF Chat Pipeline & Quota"
Cohesion: 0.08
Nodes (60): Chat Pipeline (validate → auth → quota → load_context → agent_stream → collect → persist), Guest/User Quota Policy (guest 10/day by cookie & IP×3, user 60/h), Guest Mode Quota (~10 searches, 1 outfit/day), A3 - Guest Mode + Upstash Redis Quota, zod, Body, maxDuration, POST() (+52 more)

### Community 3 - "Catalog DB (SQLite/pgvector)"
Cohesion: 0.04
Nodes (16): Supabase pgvector HNSW + full-text hybrid search (RRF), build_catalog_repository(), CatalogRepository, LocalSQLiteCatalogRepo, _count(), _agg(), _get(), _get() (+8 more)

### Community 4 - "Agent Orchestrator & SSE"
Cohesion: 0.06
Nodes (35): SSE event contract (status, intent, clarify, products, token, done, error), Image-embedding cosine in price comparison (B10 + C5), FastAPI StreamingResponse (SSE) for /v1/chat/stream, Role B task map (G1, G3, B2–B15 → files), Auto constraint relaxation (drop color, then +20% price_max → relaxed_constraints[]), Clarification gate (1 question + quick_replies), 8-step chat pipeline (POST /v1/chat/stream), Multi-platform price comparison (brand + Jaccard ≥ 0.55 → exact_product, else similar_style) (+27 more)

### Community 5 - "Agent Python Imports"
Cohesion: 0.05
Nodes (26): get_settings(), IndexedCatalogConnector, normalize_style(), AppContainer, build_container(), CheckResult, format_report(), _main() (+18 more)

### Community 6 - "Ranking & Connectors"
Cohesion: 0.06
Nodes (23): Per-category Bayesian prior m, Affiliate request signing (Shopee GraphQL SHA256, Lazada HMAC-SHA256), httpx async fan-out (asyncio.gather + wait_for timeout=5.0), Bayesian rating score S_rating (C=20, m=4.5), Ranking formula score = R·(w_p·S_price + w_r·S_rating + w_s·S_sold), Relevance gate (R ∈ [0,1], keep R ≥ 0.35), AccesstradeTikTokConnector, LazadaAffiliateConnector (+15 more)

### Community 7 - "Outfit Settings (Agent)"
Cohesion: 0.05
Nodes (28): get_settings(), OutfitSettings, DecomposeService, build_container(), _default_container(), get_container(), get_embedder(), _make_b_event_emitter() (+20 more)

### Community 8 - "Outfit Compose Service"
Cohesion: 0.06
Nodes (24): FixtureProductSearch, combo_id(), ComposeService, sample_candidates(), normalize(), BackgroundRemover, ImageEmbedder, ImageLoader (+16 more)

### Community 9 - "Visual Browser Agent"
Cohesion: 0.09
Nodes (21): _format_vnd(), _matches_color(), VisualBrowserAgent, BrowserBackend, _classify_element_kind(), MockVisualBrowserBackend, _parse_size_tables(), _parse_vnd_from_text() (+13 more)

### Community 10 - "Style Studio View (Web A)"
Cohesion: 0.09
Nodes (51): StudioPage(), Assistant(), BuyBadge(), noop(), Note, OCCASION_STYLE, OCCASIONS, SavedPanel() (+43 more)

### Community 11 - "Role C Compose & B Adapter"
Cohesion: 0.07
Nodes (18): Outfit Module Architecture Diagram, Pipeline 2: Compose / Shuffle (C6, B11), Greedy Diverse Combo Selection, JobStore Keys & TTLs, BPipelineProductSearch, FixtureProductSearch, combo_id(), ComposeService (+10 more)

### Community 12 - "Architecture & CI Overview"
Cohesion: 0.06
Nodes (40): AGENT_MOCK Mock Mode + agent-mock Service, MOMO AI Agent Architecture, Tools and Shared Setup, CI Workflows (ci, contracts, migrate, smoke, jobs-cron, eval), GitHub Actions Cron Jobs (sync_catalog, embed_images, seed_demo, prerender_demo), CODEOWNERS Ownership Map, Environments (local / preview / production, momo-dev & momo-prod), Integration Schedule, contracts/openapi.yaml API Contract (+32 more)

### Community 13 - "Role C Providers & Config"
Cohesion: 0.09
Nodes (19): Outfit .env Provider Configuration, Role C Library References, get_settings(), OutfitSettings, build_container(), get_embedder(), build_bg_remover(), build_embedder() (+11 more)

### Community 14 - "Outfit Jobs Imports"
Cohesion: 0.08
Nodes (14): Role C Jobs & Acceptance Criteria, Framework Review Results (28/11), main(), boot(), pct(), table(), main(), ai_image() (+6 more)

### Community 15 - "Style Studio UI Library (Web A)"
Cohesion: 0.11
Nodes (29): BaseTurntable(), EdgeShuffleControls(), EdgeShuffleControlsProps, GarmentBackdropSlot(), InsertGapLine(), groupSlotsByLayer(), LayerGroup, OutfitStage() (+21 more)

### Community 16 - "Agent Settings & LLM Modes"
Cohesion: 0.08
Nodes (14): Settings, build_llm_provider(), _build_ollama(), HybridLLMRouter, LLMProvider, LocalHeuristicProvider, _try_build_gemini(), test_30_eval_queries_intent_accuracy() (+6 more)

### Community 17 - "Search & Chip UI"
Cohesion: 0.15
Nodes (27): Search & Chip Re-rank Flow (A5, A7), lucide-react, next-intl, nextConfig, SearchPage(), AppHeader(), logout(), noopSubscribe() (+19 more)

### Community 18 - "Harness2 Self-Improvement"
Cohesion: 0.08
Nodes (8): ExperienceEntry, MomoHarness2Engine, ProbeOutcome, ProposedHarnessEdit, score_browse_result(), HarnessStore, sanitize_domain_slug(), test_harness2_recursive_propose_probe_compose_and_reflect()

### Community 19 - "Web Config & Server Libs"
Cohesion: 0.09
Nodes (26): Risk: Wrong Guest Quota on Multi-instance Vercel, server-only, GET(), GET(), resolvesPublic(), GET(), GET(), createSupabaseServer() (+18 more)

### Community 20 - "Outfit Tools & Alternatives"
Cohesion: 0.12
Nodes (17): Agent Function-calling Tools (search_products, get_product, compare_prices, get_user_profile, decompose_outfit, find_alternatives, compose_outfits, render_outfit), find_alternatives(), compare_prices(), create_event(), get_product(), compute_color_harmony(), _map_occasion(), OutfitToolsService (+9 more)

### Community 21 - "Outfit API & Render Jobs"
Cohesion: 0.10
Nodes (17): Outfit API (/v1/outfit/decompose, compose, render, /v1/mannequins/match), _content_type(), NotFound, render_cache_key(), RenderService, compose(), decompose(), dev_upload() (+9 more)

### Community 22 - "Gemini Provider & Embeddings"
Cohesion: 0.08
Nodes (7): text-embedding-004 deprecation concern, gemini-embedding-001 with output_dimensionality=768 (MRL), _extract_json_block(), GeminiProvider, _call(), OllamaProvider, TokenUsage

### Community 23 - "Outfit Jobs Workflow (C)"
Cohesion: 0.05
Nodes (41): default, description, type, run, BG_REMOVER, FASHN_API_KEY, GEMINI_API_KEY, GEMINI_IMAGE_MODEL (+33 more)

### Community 24 - "Try-On Render Providers"
Cohesion: 0.06
Nodes (13): FASHN Try-On API, Nano Banana (Gemini image model), hex_of(), nearest_color(), ImageLoadError, pixels(), to_jpeg_bytes(), FashnRender (+5 more)

### Community 25 - "Mannequins & Outfit Contract"
Cohesion: 0.13
Nodes (23): Outfit API Contract (C9), 24 Mannequins & BMI-Based Selection, ensure_local_assets(), get_container(), OutfitContainer, all_specs(), body_shape(), build_catalog() (+15 more)

### Community 26 - "Agent Module Imports"
Cohesion: 0.10
Nodes (11): main(), boot(), pct(), table(), from_fixtures(), from_supabase(), main(), main() (+3 more)

### Community 27 - "Cloud Catalog Sync Workflow"
Cohesion: 0.05
Nodes (37): Cloud Catalog Sync cron (every 6h, 0 */6 * * *), run, APIFY_API_TOKEN, APP_ENV, ENABLE_AFFILIATE_CONNECTORS, ENABLE_LIVE_TIKI, GEMINI_API_KEY, GEMINI_EMBEDDING_MODEL (+29 more)

### Community 28 - "MoMo Style Studio (apps/web)"
Cohesion: 0.08
Nodes (27): NEXT_PUBLIC_AGENT_API_URL optional live agent connection, public/garment-backs back-view cutouts, /api/img-proxy CORS-safe image proxy (apps/web), public/blender-icons Apple Liquid Glass 3D UI kit, MoMo Style Studio (apps/web, Next.js 15), NEXT_PUBLIC_OUTFIT_360_API_URL auxiliary 3D server, tools/scope_css.py (scope CSS under .momo-style-studio), Integration into role-a-web /studio page (+19 more)

### Community 29 - "Web Store (Memory/Supabase)"
Cohesion: 0.13
Nodes (20): ComboItem, GuestConversation, g, UserData, check(), Row, SupabaseStore, toConv() (+12 more)

### Community 30 - "Web Layout & Theme"
Cohesion: 0.09
Nodes (22): next-themes, font, metadata, RootLayout(), viewport, LoginPage(), LoginView(), GuestHistoryMerge() (+14 more)

### Community 31 - "Role A Analysis Doc"
Cohesion: 0.09
Nodes (30): SSE -> AI SDK Stream Adapter (stream.ts), Role A Backlog (Vercel deploy, Supabase, Upstash/UptimeRobot, Playwright 390px CI, P1 features), Bugs Found & Fixed During Review, 06 — Role A Analysis & Architecture (web, accounts, UI), Extension Points (where to change for new events, pages, providers, languages, themes), Four Debug Tools (?debug=1, BFF step log, /api/health + /api/config, smoke.mjs), History, Guest & Login Flows (A2, A6), Outfit Studio Flow (upload → decompose → compose → mannequin → render → poll) (+22 more)

### Community 32 - "Local Agent API"
Cohesion: 0.09
Nodes (10): evolve_harness2(), get_harness_state(), local_agent_status(), run_visual_browser_agent(), is_playwright_installed(), HarnessEvolutionResult, is_harness2_installed(), build_local_env_preset() (+2 more)

### Community 33 - "B-C Python Interfaces"
Cohesion: 0.09
Nodes (25): Fake Implementations (FakeProductSearch, FakeImageEmbedder), ImageEmbedder Protocol, ImageProvider Protocol, LLMProvider Protocol, OutfitRules Protocol, ProductSearch Protocol, B<->C Python Interfaces (interfaces.py), Agent Search Pipeline (8 steps, 1 branch) (+17 more)

### Community 34 - "Apify & Non-Affiliate Data"
Cohesion: 0.12
Nodes (9): Per-platform data source strategy (demo phase vs affiliate approved), ApifyManagedConnector, SerperShoppingConnector, TikiPublicConnector, WooCommerceStoreConnector, YodyPublicConnector, run_sync(), ProductSource (+1 more)

### Community 35 - "Outfit UI Slots (apps/web)"
Cohesion: 0.14
Nodes (18): GarmentBackdropSlot(), InsertGapLine(), InsertGapLineProps, ChatBotTabPort, OutfitStagePorts, ProductInfoPort, ProductInfoPortContext, ProductMetadata (+10 more)

### Community 36 - "LookCanvas Demo (apps/web)"
Cohesion: 0.15
Nodes (26): Home(), buildDemoSlots(), LAYER_SPEC, LookCanvas(), pickOffset(), toSlot(), toUiItem(), uiItemToSlot() (+18 more)

### Community 37 - "Docker Compose"
Cohesion: 0.07
Nodes (28): build, condition, environment, ports, NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY, NEXT_PUBLIC_SUPABASE_URL, args, context (+20 more)

### Community 38 - "Decompose Pipeline (C)"
Cohesion: 0.15
Nodes (16): AI Illustration Label, Pipeline 1: Decompose (C4), Role C Tasks C1-C12, UI Render Polling Requirements, DecomposeService, crop(), normalize(), VisionProvider (+8 more)

### Community 39 - "CI Workflow"
Cohesion: 0.08
Nodes (27): run, PGPASSWORD, POSTGRES_PASSWORD, jobs, test-agent, test-postgres-migrations, name, on (+19 more)

### Community 40 - "Mock Outfit Client"
Cohesion: 0.11
Nodes (23): productImage(), combos, compose(), decompose(), HEX, jobs, mannequin(), mannequinSvg() (+15 more)

### Community 41 - "Color Matching"
Cohesion: 0.10
Nodes (9): hex_of(), nearest_color(), pixels(), to_jpeg_bytes(), FashnRender, figure_bbox(), LocalCompositeRender, _corner_bg() (+1 more)

### Community 42 - "Small: role-c-outfit/app"
Cohesion: 0.11
Nodes (14): Role C Backlog, role-c-outfit Directory Layout, Role C Architecture & Framework, Image Embedding (C5) for B, Merge Steps into Role B Repo, 002_outfit.sql Migration, Providers Not Yet Verified Live, ClipEmbedder (+6 more)

### Community 43 - "Small: apps/web"
Cohesion: 0.10
Nodes (24): dependencies, next@15.1.6, react@19.0.0, react-dom@19.0.0, @types/node@22.10.1, @types/react@19.0.2, @types/react-dom@19.0.2, typescript@5.7.2 (+16 more)

### Community 44 - "Small: role-a-web/src"
Cohesion: 0.12
Nodes (13): BFF->Agent Headers (Bearer AGENT_API_KEY, X-User-Id, X-Request-Id), A ↔ B ↔ C Contract (contracts/openapi.yaml), click_out Event (unit economics B13), Open Contract Items for B (gender clarify, min_rating/min_sold, why_recommended, vi-only price summary, LLM titles), GET(), HttpAgentClient, HttpOutfitClient, ping() (+5 more)

### Community 45 - "Small: role-c-outfit/app #2"
Cohesion: 0.14
Nodes (9): Flat-lay Composite (C7), Garment Crops for Locked Items, FlatlayService, fmt_vnd(), item_label(), get_font(), strip_accents(), text_for() (+1 more)

### Community 46 - "Small: .github/workflows"
Cohesion: 0.08
Nodes (24): description, required, BASE_URL, SMOKE_USER, base_url, user_flow, jobs, smoke (+16 more)

### Community 47 - "Small: .github/workflows #2"
Cohesion: 0.09
Nodes (24): defaults, runs-on, steps, run, needs, runs-on, steps, jobs (+16 more)

### Community 48 - "Small: apps/web #2"
Cohesion: 0.13
Nodes (14): BaseTurntable(), EdgeShuffleControls(), EdgeShuffleControlsProps, groupSlotsByLayer(), LayerGroup, OutfitStage(), buildEllipticalArrow(), PodiumTurnRing() (+6 more)

### Community 49 - "Small: role-c-outfit/app #3"
Cohesion: 0.17
Nodes (15): Outfit Extension Points, Outfit Scoring Rules (color/formality/occasion), draw_mannequin(), draw_product(), _garment_polygon(), mannequin_prompt(), hue_deg(), is_neutral() (+7 more)

### Community 50 - "Small: role-c-outfit/app #4"
Cohesion: 0.21
Nodes (10): Render Cache Key, Render Cost Event (emit_event), Pipeline 3: Render on Mannequin (C8, C10), _content_type(), NotFound, render_cache_key(), RenderService, Combo (+2 more)

### Community 51 - "Small: role-c-outfit/app #5"
Cohesion: 0.09
Nodes (4): Outfit Storage Paths, Storage, LocalStorage, SupabaseStorage

### Community 52 - "Small: services/agent"
Cohesion: 0.13
Nodes (10): Flat-lay Combo Preview, C7 - Flat-lay Preview Collage, crop(), FlatlayService, fmt_vnd(), item_label(), get_font(), strip_accents() (+2 more)

### Community 53 - "Small: role-a-web/src #2"
Cohesion: 0.15
Nodes (11): vitest, ChatContext, chatStream(), encodeSse(), parseJson(), readSse(), SseMessage, SseParser (+3 more)

### Community 54 - "Small: external"
Cohesion: 0.11
Nodes (6): main(), _default_out_dir(), main(), main(), outfit_png(), test_full_flow()

### Community 55 - "Small: services/agent #2"
Cohesion: 0.14
Nodes (5): Upstash Redis serverless REST cache (TTL 300s), build_cache_provider(), CacheProvider, InMemoryTTLCache, UpstashRedisCache

### Community 56 - "Small: services/agent #3"
Cohesion: 0.15
Nodes (7): _is_public_ip(), UnsafeURLError, validate_public_http_url(), HttpImageLoader, ImageLoadError, test_ssrf_guard_blocks_unsafe_urls(), test_ssrf_guard_ipv6_mapped_and_image_loader_cloud_hardening()

### Community 57 - "Small: services/agent #4"
Cohesion: 0.16
Nodes (10): draw_mannequin(), draw_product(), ensure_local_assets(), _garment_polygon(), all_specs(), body_shape(), build_catalog(), height_band() (+2 more)

### Community 58 - "Small: render.yaml"
Cohesion: 0.10
Nodes (20): paths, fromService, generateValue, key, sync, value, envVarKey, name (+12 more)

### Community 59 - "Small: apps/web #3"
Cohesion: 0.14
Nodes (9): compress_ply_to_spz(), decode_data_url(), GarmentInput, generate_outfit_360(), get_fashn_vton(), get_triposplat(), health(), img_proxy() (+1 more)

### Community 60 - "Small: external #2"
Cohesion: 0.15
Nodes (3): main(), load_scenarios(), resolve_scenarios()

### Community 61 - "Small: services/agent #5"
Cohesion: 0.13
Nodes (17): Role B (Agent / Data / Cloud, FastAPI), Role C (Image / Mannequin / Outfit), api/outfit/[...slug] fixed proxy to C /v1/outfit/*, AgenticWebExtractor (POST /v1/extract/url), Bayesian + chip ranking, BPipelineProductSearch (B<->C join point), app.jobs.outfit.cleanup_uploads (24h retention, ND 356/2025), app.jobs.outfit.embed_images (OpenCLIP 512d) (+9 more)

### Community 62 - "Small: role-a-web/tsconfig.json"
Cohesion: 0.11
Nodes (18): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+10 more)

### Community 63 - "Small: role-a-web/scripts"
Cohesion: 0.15
Nodes (11): Option B - Agent on Render, Web on Netlify (untested), Phase 1 - Public URL, Still 0 AI Keys, Option A - Agent + Web on Render Blueprint (recommended), BASE, chat(), jars, main(), ok() (+3 more)

### Community 64 - "Small: apps/web #4"
Cohesion: 0.11
Nodes (17): compilerOptions, allowJs, esModuleInterop, incremental, isolatedModules, jsx, lib, module (+9 more)

### Community 65 - "Small: role-a-web/README.md"
Cohesion: 0.17
Nodes (15): ARCHITECTURE.md, docs-word documentation set (03-07), tools/md2docx.py (Markdown to Word export), MOMO AI Agent Monorepo, contracts/openapi.yaml (unified API contract A <-> B+C), Role A (Web + Accounts, Next.js + Supabase Auth), run-local.sh (one-command local system), BFF (Next.js Route Handlers) (+7 more)

### Community 66 - "Small: role-a-web/package.json"
Cohesion: 0.11
Nodes (18): class-variance-authority, clsx, @supabase/supabase-js, tailwind-merge, @upstash/redis, dependencies, class-variance-authority@^0.7.1, clsx@^2.1.1 (+10 more)

### Community 67 - "Small: role-a-web/package.json #2"
Cohesion: 0.15
Nodes (17): tailwindcss, @tailwindcss/turbopack, devDependencies, tailwindcss@4.3.3, @tailwindcss/turbopack@4.3.3, @types/node@^22.20.7, @types/react@^19, @types/react-dom@^19 (+9 more)

### Community 68 - "Small: role-a-web/src #3"
Cohesion: 0.15
Nodes (12): A1–A13 Task → File Map, ConversationPage(), Home(), ChatApp(), mutate(), newChat(), onTheme(), remove() (+4 more)

### Community 69 - "Small: .github/workflows #3"
Cohesion: 0.12
Nodes (17): env, BG_REMOVER, FASHN_API_KEY, GEMINI_API_KEY, GEMINI_IMAGE_MODEL, GEMINI_MODEL, GEMINI_VISION_MODEL, IMAGE_EMBEDDER (+9 more)

### Community 70 - "Small: role-c-outfit/tests"
Cohesion: 0.19
Nodes (7): Render Provider Fallback Chain, Boom, _combo(), Slow, test_all_fail_gives_flatlay(), test_falls_through_to_next_provider(), test_global_timeout()

### Community 71 - "Small: services/agent #6"
Cohesion: 0.23
Nodes (9): hue_deg(), is_neutral(), rgb_of(), color_score(), formality_level(), formality_score(), occasion_score(), score_combo() (+1 more)

### Community 72 - "Small: services/agent #7"
Cohesion: 0.22
Nodes (6): Haravan /collections/all/products.json vs Sapo /products.json, LocalBrandConfig, parse_shopify_or_haravan_price(), ShopifyHaravanConnector, test_shopify_haravan_normalizer(), test_haravan_and_sapo_normalizers_emit_canonical_outfit_attributes()

### Community 73 - "Small: role-a-web/src #4"
Cohesion: 0.17
Nodes (13): Props, ChatMessage, ChatPhase, guestProfileHint(), useAgentChat(), UseAgentChatOptions, isUiEvent(), EMPTY (+5 more)

### Community 74 - "Small: role-a-web/src #5"
Cohesion: 0.28
Nodes (12): comparePieces(), PriceCompareLine(), ProductCard(), SOURCE_STYLE, SourceBadge(), trackClickOut(), Badge(), PriceCompare (+4 more)

### Community 76 - "Small: services/agent #8"
Cohesion: 0.19
Nodes (6): Boom, _combo(), Slow, test_all_fail_gives_flatlay(), test_falls_through_to_next_provider(), test_global_timeout()

### Community 77 - "Small: services/agent #9"
Cohesion: 0.17
Nodes (6): B↔C integration contract, 7 canonical categories (tops, bottoms, outerwear, dresses, shoes, bags, accessories), Attribute normalization (16 color keys, 5 style levels), Local 0-key Vietnamese/English intent parsing, BPipelineProductSearch, cosine()

### Community 78 - "Small: role-c-outfit/app #6"
Cohesion: 0.26
Nodes (5): Symptom-Cause-Fix Debug Table, Pipeline Trace Debugging, TraceStep, Tracer, Outfit Quick Debug

### Community 80 - "Small: services/agent #10"
Cohesion: 0.21
Nodes (7): 03 — Phân tích vai trò B (Role B analysis), 00 — MOMO AI Agent Overview & Docs Hub (Role B), 01 — Pipeline 8 bước, Ranking & Price Compare deep dive, Prompt-injection guardrail (web content treated as passive data), 02 — Hybrid Ingestion & Agentic Web Extractor (B4, B5, B12), extract_product_from_url(), URLParseRequest

### Community 81 - "Small: external #3"
Cohesion: 0.18
Nodes (3): health(), lifespan(), Run Outfit Server on Port 8001

### Community 82 - "Small: services/agent #11"
Cohesion: 0.21
Nodes (12): supabase/migrations (001 products/events, 002 outfit, 003 web accounts), AgentClient / OutfitClient (http.ts | mock), Mock catalog (lib/agent/mock/catalog.ts, fake data), AGENT_API_KEY Bearer auth on /v1/*, app.jobs.bootstrap_cloud, Cloud handoff checklist to C & A, app.jobs.outfit.generate_mannequins, Langfuse observability (+4 more)

### Community 83 - "Small: role-a-web/src #8"
Cohesion: 0.24
Nodes (10): ProfilePage(), AssistantMessage(), searchHref(), noop(), ProfileForm(), ProfileView(), SIZES, STYLES (+2 more)

### Community 84 - "Small: services/agent #12"
Cohesion: 0.21
Nodes (4): cleanup_expired_uploads(), collect_expired_paths(), main(), test_cleanup_uploads_recursive_folders_and_pagination()

### Community 85 - "Small: apps/web #5"
Cohesion: 0.29
Nodes (10): buildInstantDepthReliefPlyBlob(), imageSrcToDataUrl(), loadImageCorsSafe(), momoSplat3DProvider, toAbsoluteUrl(), CachedSplatEntry, computeSplatCacheKey(), getCachedSplat() (+2 more)

### Community 86 - "Small: external #4"
Cohesion: 0.21
Nodes (4): add_inline(), convert(), shade(), split_row()

### Community 87 - "Small: role-a-web/src #9"
Cohesion: 0.29
Nodes (10): buildInstantDepthReliefPlyBlob(), imageSrcToDataUrl(), loadImageCorsSafe(), momoSplat3DProvider, toAbsoluteUrl(), CachedSplatEntry, computeSplatCacheKey(), getCachedSplat() (+2 more)

### Community 88 - "Small: external #5"
Cohesion: 0.22
Nodes (4): Outfit Test Suite (15 tests), client(), container(), settings()

### Community 89 - "Small: external #6"
Cohesion: 0.22
Nodes (3): client(), container(), settings()

### Community 90 - "Small: external #7"
Cohesion: 0.25
Nodes (3): health(), predict(), PredictRequest

### Community 91 - "Small: README.md"
Cohesion: 0.20
Nodes (10): Phase 0 - Run Whole System Locally (0 keys), docker-compose.yml (agent + web), GitHub Actions workflows (ci, sync-catalog, outfit-jobs, web-ci, smoke-deployed), contracts/mock_responses.json (mock SSE for A), render.yaml Render Blueprint, role-c-outfit standalone (original C code), Unified repo structure (web A + B + C in one FastAPI service), Deploy targets (Render recommended, Netlify, Vercel, Railway, Docker) (+2 more)

### Community 92 - "Small: .github/workflows #4"
Cohesion: 0.20
Nodes (10): default, description, type, args, job, default, options, type (+2 more)

### Community 93 - "Small: .github/workflows #5"
Cohesion: 0.22
Nodes (10): steps, run-outfit-job, if, runs-on, steps, timeout-minutes, name, run (+2 more)

### Community 96 - "Small: role-c-outfit/tests #3"
Cohesion: 0.33
Nodes (6): Budget Applies Only to Add-on Purchases, demo_request(), test_compose_is_deterministic_per_seed(), test_compose_keeps_locked_item_and_budget(), test_impossible_budget_is_relaxed_not_empty(), test_trace_lists_every_step()

### Community 98 - "Small: apps/web #6"
Cohesion: 0.31
Nodes (6): buildShellGeometry(), buildSmoothDepthMap(), loadImage(), NativeSplatStage(), init(), NativeSplatStageProps

### Community 100 - "Small: apps/web #8"
Cohesion: 0.36
Nodes (7): initialSuggestions, SearchPanel(), Suggestion, Button(), ButtonProps, IconButton(), Pill()

### Community 101 - "Small: role-a-web/package.json #3"
Cohesion: 0.22
Nodes (9): scripts, build, check, dev, lint, start, test, test:watch (+1 more)

### Community 102 - "Small: role-a-web/src #10"
Cohesion: 0.31
Nodes (6): buildShellGeometry(), buildSmoothDepthMap(), loadImage(), NativeSplatStage(), init(), NativeSplatStageProps

### Community 104 - "Small: role-a-web/src #12"
Cohesion: 0.42
Nodes (8): channel(), contrastRatio(), luminance(), parseHex(), readableTextOn(), textForGradient(), ThemePreset, themeVars()

### Community 107 - "Small: services/agent #16"
Cohesion: 0.36
Nodes (4): _make_client(), test_demo_search_and_price_comparison(), test_health_and_autoseed(), test_sse_chat_stream_and_clarify_branch()

### Community 109 - "Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md"
Cohesion: 0.25
Nodes (6): /api/health Aggregate Health Endpoint, click_out Events -> /v1/metrics/unit-economics, Phase 5 - Real Data & Monitoring, Incident Triage via /api/health and Request ID (rid), 07 - Run Service First, Validate Early, proxy.ts (X-Request-Id + Supabase session refresh)

### Community 110 - "Small: .github/workflows #6"
Cohesion: 0.25
Nodes (8): defaults, if, runs-on, timeout-minutes, run, cleanup-uploads, defaults, working-directory

### Community 112 - "Small: role-a-web/src #14"
Cohesion: 0.43
Nodes (7): composeFullOutfitDataUrl(), drawContained(), getSnapBoxForSlot(), isLocalDev(), loadImageCorsSafe(), TileBox, toAbsoluteUrl()

### Community 114 - "Small: services/agent #17"
Cohesion: 0.48
Nodes (5): demo_request(), test_compose_is_deterministic_per_seed(), test_compose_keeps_locked_item_and_budget(), test_impossible_budget_is_relaxed_not_empty(), test_trace_lists_every_step()

### Community 115 - "Small: role-c-outfit/jobs"
Cohesion: 0.38
Nodes (3): from_fixtures(), from_supabase(), main()

### Community 116 - "Small: apps/web #10"
Cohesion: 0.48
Nodes (6): composeFullOutfitDataUrl(), drawContained(), getSnapBoxForSlot(), loadImageCorsSafe(), TileBox, toAbsoluteUrl()

### Community 118 - "Small: docs-word/05 - Cloud Handoff & Non-Affiliate Connectors.md"
Cohesion: 0.29
Nodes (5): 05 — Cloud Handoff (B ↔ C) & Non-Affiliate Connectors, Cloud handoff B→C (Supabase, Upstash, Railway, GitHub Secrets, bootstrap), Supabase migrations 001_init_products_and_events + 002_outfit, jobs, name

### Community 120 - "Small: services/agent #18"
Cohesion: 0.38
Nodes (6): install-local-app.sh script, Gemini API (gemini-2.5-flash, gemini-embedding-001 768d), Google Research Harness2 (Propose-Probe-Compose + Experience Reflector), 3-mode LLM switch (LLM_MODE full_local/hybrid/full_cloud), Ollama local models (gemma3:4b, nomic-embed-text), Full Visual Browser Agent (Playwright)

### Community 123 - "Small: tools/scope_css.py"
Cohesion: 0.38
Nodes (3): blocks(), render(), scope_sel()

### Community 125 - "Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md #2"
Cohesion: 0.33
Nodes (5): 3-minute Demo Script (§14.1), Guest History Merge on Login, Phase 2 - Real Accounts (Supabase), Row Level Security Account Isolation, 004_saved_outfits.sql (Save Outfit in Studio)

### Community 126 - "Small: .github/workflows #7"
Cohesion: 0.33
Nodes (6): on, schedule, workflow_run, cron, types, workflows

### Community 127 - "Small: role-a-web/package.json #4"
Cohesion: 0.33
Nodes (5): eslint, eslint-config-next, eslintConfig, eslint@^9, eslint-config-next@16.4.6

### Community 129 - "Small: run-local.sh"
Cohesion: 0.53
Nodes (4): need(), port_busy(), run-local.sh script, wait_for()

### Community 134 - "Small: docs-word/03 - Phân tích vai trò B.md"
Cohesion: 0.50
Nodes (3): AGENT_API_KEY Bearer auth on /v1/*, Langfuse observability + per-turn AI cost (unit economics, VND), bearer_auth_middleware()

### Community 135 - "Small: docs-word/07 - Chạy service & kiểm nghiệm sớm.md #3"
Cohesion: 0.50
Nodes (4): Product Acceptance Criteria (Overview §14.2), ?debug=1 Event Timing Panel, eval/eval_queries.json (30-query relevance eval), Phase 4 - Enable Real AI (Gemini, Vision, FASHN) with Spend Caps

### Community 136 - "Small: role-a-web/package.json #5"
Cohesion: 0.50
Nodes (3): @supabase/ssr, @supabase/ssr@^0.12.7, config

### Community 137 - "Small: role-a-web/package.json #6"
Cohesion: 0.33
Nodes (4): @upstash/ratelimit, next@16.4.6, @upstash/ratelimit@^2.2.3, next

## Ambiguous Edges - Review These
- `get_container()` → `.compose_outfits()`  [AMBIGUOUS]
  docs-word/04 - Kiến trúc & Framework vai trò C.md · relation: references
- `AgentOrchestrator` → `A ↔ B ↔ C Contract (contracts/openapi.yaml)`  [AMBIGUOUS]
  docs-word/06 - Phân tích & Kiến trúc vai trò A.md · relation: references

## Knowledge Gaps
- **48 isolated node(s):** `momo-outfit`, `momo-ai-agent`, `Integration Schedule`, `text-embedding-004 deprecation concern`, `role-c-outfit Directory Layout` (+43 more)
  These have ≤1 connection - possible missing edges or undocumented components. (Counts symbols only; 1128 node(s) total have ≤1 connection when file, concept and rationale nodes are included.)
- **45 thin communities (<3 nodes) omitted from report** — run `graphify query` to explore isolated nodes.

## Suggested Questions
_Questions this graph is uniquely positioned to answer:_

- **Why does `A ↔ B ↔ C Contract (contracts/openapi.yaml)` connect `Small: role-a-web/src` to `BFF Agent HTTP Client`, `BFF Chat Pipeline & Quota`, `Agent Orchestrator & SSE`, `Role A Analysis Doc`?**
  _High betweenness centrality (0.358) - this node is a cross-community bridge._
- **Are the 26 inferred relationships involving `Product` (e.g. with `get_product()` and `VisualBrowserAgent`) actually correct?**
  _`Product` has 26 INFERRED edges - model-reasoned connections that need verification._
- **What connects `momo-outfit`, `momo-ai-agent`, `Integration Schedule` to the rest of the system?**
  _48 weakly-connected nodes found - possible documentation gaps or missing edges._
- **Should `Agentic Web Extractor` be split into smaller, more focused modules?**
  _Cohesion score 0.06147732585320243 - nodes in this community are weakly interconnected._
- **Why does `AgentOrchestrator` connect `Agent Orchestrator & SSE` to `B-C Python Interfaces`, `Catalog DB (SQLite/pgvector)`, `Agent Python Imports`, `Ranking & Connectors`, `Small: role-a-web/src`, `Agent Settings & LLM Modes`, `Gemini Provider & Embeddings`?**
  _High betweenness centrality (0.230) - this node is a cross-community bridge._

### Low-confidence Hints
_AMBIGUOUS edges — the extractor was unsure. Verify before acting on these._

- **What is the exact relationship between `get_container()` and `.compose_outfits()`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._
- **What is the exact relationship between `AgentOrchestrator` and `A ↔ B ↔ C Contract (contracts/openapi.yaml)`?**
  _Edge tagged AMBIGUOUS (relation: references) - confidence is low._