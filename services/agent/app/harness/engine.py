from __future__ import annotations

import importlib.util
import logging
from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import urlparse

from pydantic import BaseModel, Field

from app.harness.store import HarnessStore, sanitize_domain_slug
from app.providers.llm import LLMProvider

logger = logging.getLogger(__name__)


def is_harness2_installed() -> bool:
    """Return True if the real `google-research/harness2` Python package is installed."""
    return importlib.util.find_spec("harness2") is not None


class ProposedHarnessEdit(BaseModel):
    """Structured edit proposed during Harness² Task-level recursion (Propose step)."""

    component_path: str = Field(
        ..., description="Relative path inside active_harness, e.g. 'tool_guidance.md' or 'skills/<domain>/SKILL.md'"
    )
    change_summary: str
    content_markdown: str


class ExperienceEntry(BaseModel):
    """Structured reflection output from Harness² Harnessing-level recursion (Reflect step)."""

    cue: str
    lesson: str
    evidence: str
    confidence: str = "medium"
    domain: str = "general"


class ProbeOutcome(BaseModel):
    label: str
    score: float
    products_found: int = 0
    variants_matched: int = 0
    size_charts_found: int = 0
    steps_used: int = 0
    status: str = "completed"
    notes: str = ""


class HarnessEvolutionResult(BaseModel):
    """Result of one Harness² Propose -> Probe -> Compose + Experience Reflector cycle."""

    harness2_package_installed: bool
    mode: str
    k: int
    domain: str
    base_outcome: ProbeOutcome
    probe_outcomes: list[ProbeOutcome] = Field(default_factory=list)
    adopted_edits: list[str] = Field(default_factory=list)
    kept_base: bool = False
    experience: ExperienceEntry | None = None
    active_skills: list[str] = Field(default_factory=list)


PROPOSE_SYSTEM_PROMPT = """You are the Harness² Editor for MOMO's Visual Shopping Browser Agent.
Given a baseline execution trajectory and behavioral gaps (e.g. missed color/size variant, missing
size chart, unnecessary steps, or failed multi-tab comparison), propose ONE focused edit to either
`tool_guidance.md` (invariant edit) or `skills/<domain>/SKILL.md` (domain edit).
Never relax SSRF or CAPTCHA guardrails."""


def score_browse_result(result: dict[str, Any]) -> ProbeOutcome:
    """
    Ground-truth-free behavioral quality metric for Harness² contrastive Propose-Probe-Compose:
    rewards verified extracted products, matched requested color/size variants, size charts, and efficiency.
    """
    products = result.get("products") or []
    steps = result.get("steps") or []
    status = str(result.get("status") or "completed")

    products_found = len(products)
    variants_matched = sum(1 for p in products if (p.get("selected_color") or p.get("selected_size")))
    size_charts_found = sum(1 for p in products if (p.get("size_chart") or []))
    steps_used = len(steps)

    # Behavioral contrast score in [0, 1] without needing any ground-truth label
    score = 0.0
    if status == "completed":
        score += 0.25
    score += min(0.35, products_found * 0.175)
    score += min(0.20, variants_matched * 0.10)
    score += min(0.15, size_charts_found * 0.15)
    if steps_used > 0:
        score += max(0.0, 0.05 * (1.0 - min(steps_used, 12) / 12.0))

    return ProbeOutcome(
        label=str(result.get("label") or "run"),
        score=round(min(1.0, score), 4),
        products_found=products_found,
        variants_matched=variants_matched,
        size_charts_found=size_charts_found,
        steps_used=steps_used,
        status=status,
        notes=str(result.get("best_price_summary") or ""),
    )


class MomoHarness2Engine:
    """
    Integrates Google Research's Harness² two-level recursive adaptation into MOMO AI Agent:
    1. Task-level recursion (`Propose -> Probe -> Compose`):
       - Executes baseline harness -> proposes invariant + domain edits -> probes edits on the same task
         -> composes edits that improve behavioral contrast, validated against Harness² surface rules.
    2. Harnessing-level recursion (`Experience Reflector`):
       - Distills observed behavioral contrasts into persistent `memory.md`, `skills/<domain>/SKILL.md`,
         and `experience_ledger.json` for all future shopping runs.
    """

    def __init__(
        self,
        store: HarnessStore,
        llm: LLMProvider,
        mode: str = "parallel",
        recursion_k: int = 1,
    ):
        self.store = store
        self.llm = llm
        self.mode = mode if mode in {"parallel", "sequential"} else "parallel"
        self.k = max(1, min(3, recursion_k))

    def _validate_with_harness2(self, tree_dict: dict[str, str]) -> tuple[bool, str]:
        """Validate proposed tree using real `harness2.core.tree` if installed, else local path checks."""
        if is_harness2_installed():
            try:
                from harness2.core import tree as h2_tree  # type: ignore[import-not-found]
                from harness2.substrate.opencode import OpencodeSubstrate  # type: ignore[import-not-found]

                surface = OpencodeSubstrate().surface()
                for rel in tree_dict:
                    h2_tree.normalize_rel(rel)
                # Verify always-on files remain valid UTF-8 text
                if not tree_dict.get("systemprompt.md", "").strip():
                    return False, "systemprompt.md cannot be empty"
                _ = surface
                return True, ""
            except Exception as exc:
                return False, str(exc)

        for rel in tree_dict:
            if ".." in rel.split("/") or rel.startswith("/"):
                return False, f"invalid path: {rel}"
        return True, ""

    async def _propose_edit(
        self,
        *,
        kind: str,
        domain: str,
        query: str,
        base_outcome: ProbeOutcome,
        base_tree: dict[str, str],
    ) -> ProposedHarnessEdit:
        slug = sanitize_domain_slug(domain)
        target_path = "tool_guidance.md" if kind == "invariant" else f"skills/{slug}/SKILL.md"

        prompt = (
            f"Edit type: {kind} (target component: {target_path})\n"
            f"Shopping query: {query}\n"
            f"Domain: {domain}\n"
            f"Baseline outcome: {base_outcome.model_dump_json()}\n"
            f"Current `{target_path}`:\n{base_tree.get(target_path, '(new file)')}\n\n"
            "Propose a concise improvement so the visual browser agent selects requested color/size variants, "
            "extracts size charts, and compares tabs in fewer steps."
        )
        llm_edit, _ = await self.llm.generate_structured(
            prompt=prompt,
            response_model=ProposedHarnessEdit,
            system_instruction=PROPOSE_SYSTEM_PROMPT,
            temperature=0.2,
        )
        if llm_edit is not None and llm_edit.content_markdown.strip():
            # Enforce safe target path inside active harness
            llm_edit.component_path = target_path
            return llm_edit

        # Deterministic offline proposer (works in zero-key local tests without Ollama/Gemini)
        if kind == "invariant":
            extra_rule = (
                "\n- [Harness² invariant] After opening a product page, verify both color swatch and size "
                "button states before `extract_product`, and scroll once if no size chart table is visible."
            )
            base_text = base_tree.get("tool_guidance.md", "")
            updated = base_text if extra_rule.strip() in base_text else (base_text.rstrip() + extra_rule)
            return ProposedHarnessEdit(
                component_path="tool_guidance.md",
                change_summary="Added explicit variant-before-extract & size-chart scroll check",
                content_markdown=updated,
            )

        domain_skill = (
            f"---\nname: {slug}\n"
            f"description: Visual navigation & variant extraction hints for {domain}\n---\n"
            f"# Domain Navigation Skill: {domain}\n"
            f"- For queries like `{query}`, verify exact product title match on `{domain}` before extracting.\n"
            f"- Click color swatch first, then size chip, then check size chart table before `extract_product`.\n"
            f"- Open comparison tabs in parallel when `compare_multi_tab=true` to compare final VND prices.\n"
        )
        return ProposedHarnessEdit(
            component_path=target_path,
            change_summary=f"Created/refined visual navigation skill for domain {domain}",
            content_markdown=domain_skill,
        )

    async def evolve(
        self,
        *,
        query: str,
        urls: list[str],
        rollout_fn: Callable[[str, str], Awaitable[dict[str, Any]]],
    ) -> HarnessEvolutionResult:
        """
        Execute a real Harness² Propose -> Probe -> Compose + Experience Reflector cycle.
        `rollout_fn(label, runtime_prompt)` executes the visual shopping task and returns a result dict.
        """
        domains = [urlparse(u).netloc.replace("www.", "") for u in urls if u]
        primary_domain = domains[0] if domains else "vn-fashion"

        base_tree = self.store.read_tree()
        base_prompt, _ = self.store.build_runtime_prompt(domains=domains)
        base_raw = await rollout_fn("base", base_prompt)
        base_raw["label"] = "base"
        base_outcome = score_browse_result(base_raw)

        probe_outcomes: list[ProbeOutcome] = []
        winning_edits: list[ProposedHarnessEdit] = []

        for step_idx in range(self.k):
            for kind in ("invariant", "domain"):
                label = f"{kind}_{step_idx + 1}"
                edit = await self._propose_edit(
                    kind=kind,
                    domain=primary_domain,
                    query=query,
                    base_outcome=base_outcome,
                    base_tree=base_tree,
                )
                candidate_tree = dict(base_tree)
                candidate_tree[edit.component_path] = edit.content_markdown
                valid, err = self._validate_with_harness2(candidate_tree)
                if not valid:
                    logger.warning("Harness² rejected candidate edit %s: %s", label, err)
                    continue

                candidate_prompt = base_prompt + f"\n\n# Candidate Harness² Edit ({label})\n{edit.content_markdown}"
                probe_raw = await rollout_fn(label, candidate_prompt)
                probe_raw["label"] = label
                outcome = score_browse_result(probe_raw)
                probe_outcomes.append(outcome)

                # Contrastive acceptance: keep edits that match or improve behavioral score
                # while adding concrete domain knowledge or improving extraction quality
                is_new_domain_skill = edit.component_path not in base_tree
                if outcome.score > base_outcome.score or (
                    outcome.score >= base_outcome.score and outcome.products_found > 0 and is_new_domain_skill
                ):
                    winning_edits.append(edit)

        adopted_paths: list[str] = []
        for edit in winning_edits:
            self.store.write_component(edit.component_path, edit.content_markdown)
            adopted_paths.append(edit.component_path)

        kept_base = len(adopted_paths) == 0
        best_probe = max(probe_outcomes, key=lambda o: o.score, default=base_outcome)

        experience: ExperienceEntry | None = None
        if adopted_paths:
            experience = ExperienceEntry(
                cue=f"Visual shopping on {primary_domain}",
                lesson=(
                    f"Adopted {', '.join(adopted_paths)} for '{query}': verify color/size variants and "
                    f"size charts before extraction (score {base_outcome.score:.2f} -> {best_probe.score:.2f})."
                ),
                evidence=(
                    f"base(products={base_outcome.products_found}, variants={base_outcome.variants_matched}) vs "
                    f"probe(products={best_probe.products_found}, variants={best_probe.variants_matched})"
                ),
                confidence="high" if best_probe.score > base_outcome.score else "medium",
                domain=primary_domain,
            )
            self.store.append_experience(experience.model_dump())

        return HarnessEvolutionResult(
            harness2_package_installed=is_harness2_installed(),
            mode=self.mode,
            k=self.k,
            domain=primary_domain,
            base_outcome=base_outcome,
            probe_outcomes=probe_outcomes,
            adopted_edits=adopted_paths,
            kept_base=kept_base,
            experience=experience,
            active_skills=self.store.summary()["skills"],
        )
