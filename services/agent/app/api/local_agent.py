from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from app.browser_agent import (
    HarnessEvolveRequest,
    MockVisualBrowserBackend,
    VisualBrowseRequest,
    VisualBrowseResponse,
    is_playwright_installed,
)
from app.harness import HarnessEvolutionResult, is_harness2_installed
from app.providers.llm import EmbeddingOverrideProvider, HybridLLMRouter, OllamaProvider

router = APIRouter(prefix="/v1/local-agent", tags=["local-agent-harness2"])


@router.get("/status")
async def local_agent_status(request: Request) -> dict[str, Any]:
    """Inspect 3-mode LLM routing (`full_local`/`hybrid`/`full_cloud`), Ollama, Harness², and Visual Browser flags."""
    c = request.app.state.container
    cfg = c.settings

    chat_llm = c.llm.chat if isinstance(c.llm, EmbeddingOverrideProvider) else c.llm
    ollama_client: OllamaProvider | None = None
    if isinstance(chat_llm, OllamaProvider):
        ollama_client = chat_llm
    elif isinstance(chat_llm, HybridLLMRouter):
        ollama_client = chat_llm.local

    ollama_reachable = False
    installed_models: list[str] = []
    if ollama_client is not None:
        ollama_reachable, installed_models = await ollama_client.list_installed_models()

    return {
        "llm_mode": cfg.normalized_llm_mode,
        "llm_provider": c.llm.name,
        "gemini_enabled": cfg.uses_gemini,
        "disable_gemini_api": cfg.disable_gemini_api,
        "ollama": {
            "enabled_in_mode": cfg.uses_ollama,
            "base_url": cfg.ollama_base_url,
            "configured_model": cfg.ollama_model,
            "configured_vision_model": cfg.effective_ollama_vision_model,
            "reachable": ollama_reachable,
            "installed_models": installed_models,
        },
        "harness2": {
            "enabled": cfg.enable_harness2,
            "package_installed": is_harness2_installed(),
            "mode": cfg.harness2_mode,
            "recursion_k": cfg.harness2_recursion_k,
            "store": c.harness_store.summary(),
        },
        "visual_browser_agent": {
            "enabled": cfg.enable_visual_browser_agent,
            "playwright_installed": is_playwright_installed(),
            "headless_default": cfg.browser_headless,
            "max_steps_default": cfg.browser_max_steps,
        },
    }


@router.get("/harness/state")
async def get_harness_state(request: Request) -> dict[str, Any]:
    """Read the 8 editable Harness² components and accumulated Experience Reflector memory."""
    c = request.app.state.container
    return {
        "enabled": c.settings.enable_harness2,
        "package_installed": is_harness2_installed(),
        "summary": c.harness_store.summary(),
        "experience_ledger": c.harness_store.read_ledger()[-20:],
    }


@router.post("/browse", response_model=VisualBrowseResponse)
async def run_visual_browser_agent(payload: VisualBrowseRequest, request: Request) -> VisualBrowseResponse:
    """
    Opt-in Full Visual Browser Agent (Screenshot + DOM + Multi-Tab Comparison + Variant Selection).
    DEACTIVATED by default (`ENABLE_VISUAL_BROWSER_AGENT=false`) so Railway cloud stays untouched.
    """
    c = request.app.state.container
    if not c.settings.enable_visual_browser_agent:
        raise HTTPException(
            status_code=503,
            detail=(
                "Visual Browser Agent is currently deactivated (`ENABLE_VISUAL_BROWSER_AGENT=false`). "
                "Set `ENABLE_VISUAL_BROWSER_AGENT=true` in `.env` and install `--extra local-agent` to test locally."
            ),
        )
    return await c.visual_browser_agent.run(payload)


@router.post("/harness/evolve", response_model=HarnessEvolutionResult)
async def evolve_harness2(payload: HarnessEvolveRequest, request: Request) -> HarnessEvolutionResult:
    """
    Opt-in Harness² Recursive Self-Improvement (`Propose -> Probe -> Compose` + `Experience Reflector`).
    DEACTIVATED by default (`ENABLE_HARNESS2=false`) so Railway cloud stays untouched.
    """
    c = request.app.state.container
    if not c.settings.enable_harness2:
        raise HTTPException(
            status_code=503,
            detail=(
                "Harness² recursive evolution is currently deactivated (`ENABLE_HARNESS2=false`). "
                "Set `ENABLE_HARNESS2=true` in `.env` to test locally."
            ),
        )

    urls = payload.start_urls or [
        "https://www.coolmate.me/product/ao-khoac-bomber-excool",
        "https://tiki.vn/coolmate-bomber-excool-reu.html",
    ]

    async def _rollout(label: str, runtime_prompt: str) -> dict[str, Any]:
        browse_req = VisualBrowseRequest(
            query=payload.query,
            start_urls=urls,
            target_color=payload.target_color,
            target_size=payload.target_size,
            compare_multi_tab=payload.compare_multi_tab,
            use_harness2=True,
        )
        backend = MockVisualBrowserBackend() if (payload.use_mock_browser or not is_playwright_installed()) else None
        res = await c.visual_browser_agent.run(
            browse_req,
            backend=backend,
            runtime_prompt_override=runtime_prompt,
        )
        return res.model_dump(mode="json")

    return await c.harness_engine.evolve(query=payload.query, urls=urls, rollout_fn=_rollout)
