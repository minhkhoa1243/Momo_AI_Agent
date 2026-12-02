from __future__ import annotations

from fastapi.testclient import TestClient

from app.browser_agent import (
    MockVisualBrowserBackend,
    VisualBrowserAgent,
    VisualBrowseRequest,
)
from app.config import Settings
from app.harness import HarnessStore, MomoHarness2Engine
from app.main import create_app
from app.providers.database import LocalSQLiteCatalogRepo
from app.providers.llm import (
    HybridLLMRouter,
    LocalHeuristicProvider,
    OllamaProvider,
    build_llm_provider,
)


def _make_client(tmp_path, **overrides) -> TestClient:
    base_kwargs = {
        "app_env": "local",
        "local_sqlite_path": str(tmp_path / "local_agent.db"),
        "harness2_store_dir": str(tmp_path / "harness2"),
        "gemini_api_key": "",
        "supabase_url": "",
        "upstash_redis_rest_url": "",
    }
    base_kwargs.update(overrides)
    return TestClient(create_app(Settings(_env_file=None, **base_kwargs)))


def test_three_llm_modes_and_gemini_kill_switch():
    """Verify full_local / hybrid / full_cloud routing and DISABLE_GEMINI_API=true guarantee."""
    # 1. full_local -> ALWAYS OllamaProvider, NEVER Gemini even if key is present
    s_local = Settings(_env_file=None, llm_mode="full_local", gemini_api_key="fake-key", disable_gemini_api=False)
    assert s_local.uses_gemini is False
    assert isinstance(build_llm_provider(s_local), OllamaProvider)

    # 2. hybrid with DISABLE_GEMINI_API=true -> HybridLLMRouter with cloud=None
    s_hybrid_no_gem = Settings(_env_file=None, llm_mode="hybrid", gemini_api_key="fake-key", disable_gemini_api=True)
    assert s_hybrid_no_gem.uses_gemini is False
    p_hybrid = build_llm_provider(s_hybrid_no_gem)
    assert isinstance(p_hybrid, HybridLLMRouter)
    assert p_hybrid.cloud is None

    # 3. full_cloud with DISABLE_GEMINI_API=true -> degrades cleanly to LocalHeuristicProvider
    s_cloud_off = Settings(_env_file=None, llm_mode="full_cloud", gemini_api_key="fake-key", disable_gemini_api=True)
    assert s_cloud_off.uses_gemini is False
    assert isinstance(build_llm_provider(s_cloud_off), LocalHeuristicProvider)


def test_experimental_modules_deactivated_by_default(tmp_path):
    """By default, Harness² and Visual Browser Agent are OFF so cloud A/C stays untouched."""
    with _make_client(tmp_path) as client:
        st = client.get("/v1/local-agent/status")
        assert st.status_code == 200
        body = st.json()
        assert body["llm_mode"] == "full_cloud"
        assert body["harness2"]["enabled"] is False
        assert body["visual_browser_agent"]["enabled"] is False

        # Both opt-in execution routes return 503 when deactivated
        r_browse = client.post("/v1/local-agent/browse", json={"query": "áo khoác bomber nam"})
        assert r_browse.status_code == 503

        r_evolve = client.post("/v1/local-agent/harness/evolve", json={"query": "áo khoác bomber nam"})
        assert r_evolve.status_code == 503


async def test_visual_browser_agent_multitab_variants_and_price_compare(tmp_path):
    """Full Visual Browser loop: multi-tab navigation, color/size swatch clicks, size chart, cross-tab price compare."""
    repo = LocalSQLiteCatalogRepo(tmp_path / "visual.db")
    store = HarnessStore(tmp_path / "harness2")
    agent = VisualBrowserAgent(
        llm=LocalHeuristicProvider(),
        harness_store=store,
        repo=repo,
        llm_mode="full_local",
    )

    req = VisualBrowseRequest(
        query="áo khoác bomber nam màu đen size L",
        start_urls=[
            "https://www.coolmate.me/product/ao-khoac-bomber-excool",
            "https://tiki.vn/coolmate-bomber-excool-reu.html",
        ],
        target_color="black",
        target_size="L",
        compare_multi_tab=True,
        max_steps=16,
        save_to_catalog=True,
    )
    res = await agent.run(req, backend=MockVisualBrowserBackend())

    assert res.status == "completed"
    assert len(res.products) == 2
    assert len(res.tabs_visited) == 2
    assert all(p.selected_color == "Màu Đen" for p in res.products)
    assert all(p.selected_size == "L" for p in res.products)
    assert all(len(p.size_chart) == 3 for p in res.products)
    assert all(p.saved_product_id is not None for p in res.products)
    assert res.best_price_summary is not None
    assert "tiki.vn" in res.best_price_summary
    assert "coolmate.me" in res.best_price_summary
    assert any(s.had_screenshot for s in res.steps)
    assert await repo.count_products() == 2


async def test_visual_browser_agent_stops_cleanly_on_captcha(tmp_path):
    """Guardrail verification: agent immediately stops on CAPTCHA and never tries to bypass."""
    store = HarnessStore(tmp_path / "harness2")
    agent = VisualBrowserAgent(llm=LocalHeuristicProvider(), harness_store=store, llm_mode="full_local")

    req = VisualBrowseRequest(
        query="áo khoác bomber nam",
        start_urls=["https://shopee.vn/coolmate-bomber-excool"],
    )
    res = await agent.run(req, backend=MockVisualBrowserBackend(simulate_captcha_domain="shopee.vn"))

    assert res.status == "captcha_or_login_blocked"
    assert res.blocked_reason is not None
    assert "captcha" in res.blocked_reason.lower()
    assert len(res.products) == 0


async def test_harness2_recursive_propose_probe_compose_and_reflect(tmp_path):
    """Harness² Task-level recursion (Propose-Probe-Compose) + Harnessing-level Experience Reflector."""
    store = HarnessStore(tmp_path / "harness2")
    engine = MomoHarness2Engine(store=store, llm=LocalHeuristicProvider(), mode="parallel", recursion_k=1)
    agent = VisualBrowserAgent(llm=LocalHeuristicProvider(), harness_store=store, llm_mode="full_local")

    urls = [
        "https://www.coolmate.me/product/ao-khoac-bomber-excool",
        "https://tiki.vn/coolmate-bomber-excool-reu.html",
    ]

    async def _rollout(label: str, runtime_prompt: str) -> dict:
        res = await agent.run(
            VisualBrowseRequest(
                query="áo khoác bomber nam màu đen size L",
                start_urls=urls,
                target_color="black",
                target_size="L",
                compare_multi_tab=True,
                max_steps=16,
            ),
            backend=MockVisualBrowserBackend(),
            runtime_prompt_override=runtime_prompt,
        )
        return res.model_dump(mode="json")

    evo = await engine.evolve(query="áo khoác bomber nam màu đen size L", urls=urls, rollout_fn=_rollout)

    assert evo.domain == "coolmate.me"
    assert evo.base_outcome.products_found == 2
    assert len(evo.probe_outcomes) == 2
    assert "skills/coolmate-me/SKILL.md" in evo.adopted_edits
    assert evo.experience is not None
    assert "coolmate-me" in evo.active_skills
    assert len(store.read_ledger()) == 1


def test_harness2_evolve_endpoint_when_opted_in(tmp_path):
    """Opt-in API smoke test with ENABLE_HARNESS2=true & LLM_MODE=full_local."""
    with _make_client(
        tmp_path,
        llm_mode="full_local",
        disable_gemini_api=True,
        enable_harness2=True,
        enable_visual_browser_agent=True,
        ollama_base_url="http://127.0.0.1:1",
        ollama_timeout_seconds=0.25,
    ) as client:
        st = client.get("/v1/local-agent/status").json()
        assert st["llm_mode"] == "full_local"
        assert st["gemini_enabled"] is False
        assert st["harness2"]["enabled"] is True

        resp = client.post(
            "/v1/local-agent/harness/evolve",
            json={
                "query": "áo khoác bomber nam màu đen size L",
                "target_color": "black",
                "target_size": "L",
                "use_mock_browser": True,
            },
        )
        assert resp.status_code == 200
        body = resp.json()
        assert "skills/coolmate-me/SKILL.md" in body["adopted_edits"]

        state = client.get("/v1/local-agent/harness/state").json()
        assert "coolmate-me" in state["summary"]["skills"]


async def test_setup_local_app_dry_run(tmp_path):
    from app.jobs.setup_local_app import setup_local_app

    cfg = Settings(
        _env_file=None,
        local_sqlite_path=str(tmp_path / "setup.db"),
        harness2_store_dir=str(tmp_path / "h2"),
        ollama_base_url="http://127.0.0.1:1",  # unreachable port for fast deterministic test
    )
    report = await setup_local_app(
        settings=cfg,
        mode="full_local",
        dry_run=True,
        preset_path=tmp_path / ".env.local-agent",
    )
    assert report["harness_store_initialized"] is True
    assert report["dry_run"] is True
    assert report["mode"] == "full_local"
