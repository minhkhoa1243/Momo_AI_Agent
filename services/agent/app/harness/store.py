from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

# The 8 editable Harness² components (google-research/harness2)
HARNESS2_COMPONENTS = (
    "systemprompt.md",
    "guardrails.md",
    "memory.md",
    "tool_guidance.md",
    "skills",
    "scripts",
    "sub_agents",
    "plugins",
)

DEFAULT_SYSTEM_PROMPT = """# ViseShoper Visual Shopping Agent — System Harness
You are ViseShoper's interactive visual shopping agent for Vietnamese & English fashion e-commerce.
Your job is to locate exact product pages, select the requested color and size variants, verify
real price/stock/size-chart details directly from the rendered page, and compare multiple tabs
across marketplaces or VN local brands.
"""

DEFAULT_GUARDRAILS = """# Guardrails (Invariant Safety & Factuality Rules)
1. NEVER invent prices, discounts, ratings, sold counts, or URLs. Every number MUST come from
   observed DOM text or Schema.org JSON-LD on the active tab.
2. NEVER attempt to solve, click through, or bypass CAPTCHAs, anti-bot challenges, or mandatory
   login walls. If detected, stop immediately and report `captcha_or_login_blocked`.
3. NEVER navigate to localhost, private RFC1918 IPs, link-local, or cloud metadata endpoints.
4. Always verify selected color and size variant labels BEFORE calling `extract_product`.
"""

DEFAULT_TOOL_GUIDANCE = """# Tool Guidance (Visual Browser Loop)
- Inspect both the viewport screenshot AND the numbered interactive DOM list `[id] <tag> text`.
- On a search/category page: type query into search input or click matching product link directly.
- On a product page:
  1. Look for color swatches (`Màu Đen`, `Màu Rêu`, `Black`, `Olive`) matching `target_color` and click first.
  2. Look for size chips (`S`, `M`, `L`, `XL`) matching `target_size` and click to update variant price/stock.
  3. Scroll or open `Bảng size` / `Hướng dẫn chọn size` if size chart is not yet visible.
  4. Call `extract_product` once title, price, and requested variants are verified.
- For multi-tab comparison (`compare_multi_tab=true`): open candidate URLs in separate tabs (`open_tab` /
  `switch_tab`), extract each verified tab, then call `finish` with the lowest verified price summary.
"""

DEFAULT_MEMORY = """# Persistent Experience Memory (Harness² Experience Reflector)
- [baseline] Vietnamese Haravan/Sapo local brands often show color swatches as `<button>` or `<label>` elements above size chips; click color before size so stock availability refreshes accurately.
- [baseline] Always check `<script type="application/ld+json">` and visible price text after clicking a variant because some stores update variant price dynamically.
"""

DEFAULT_SKILLS: dict[str, str] = {
    "vn-local-brand": """---
name: vn-local-brand
description: Navigate Vietnamese local brand storefronts (Haravan/Sapo/Shopify/WooCommerce), select color & size variants, and capture size charts.
---
# VN Local Brand Visual Skill
1. Prefer clicking color swatch text/aria-label matching the requested color before selecting size (`S`/`M`/`L`/`XL`).
2. Look for `Bảng size`, `Hướng dẫn chọn size`, or `Size chart` tabs/buttons and inspect the measurement table.
3. Verify the displayed VND price after variant selection before calling `extract_product`.
""",
    "multi-tab-compare": """---
name: multi-tab-compare
description: Compare the same branded product across 2-3 open browser tabs (e.g. Tiki + Local Brand Official Store) to find the lowest verified price.
---
# Multi-Tab Comparison Skill
1. Extract the primary product tab first (noting exact brand, title, selected color/size, and VND price).
2. Use `open_tab` to inspect each comparison URL without losing state on tab 0.
3. Call `extract_product` on each verified tab, then call `finish` summarizing the cheapest verified offer.
""",
}


def sanitize_domain_slug(domain: str) -> str:
    slug = re.sub(r"[^a-z0-9-]+", "-", domain.lower().replace("www.", "").replace(".", "-")).strip("-")
    return slug[:48] or "general"


class HarnessStore:
    """
    Persistent on-disk storage for the 8 Harness² components + Experience Reflector ledger.
    Matches the `harness2` tree layout (`systemprompt.md`, `guardrails.md`, `memory.md`,
    `tool_guidance.md`, `skills/<name>/SKILL.md`, `scripts/`, `sub_agents/`, `plugins/`).
    """

    def __init__(self, root: Path):
        self.root = root
        self.tree_dir = root / "active_harness"
        self.ledger_path = root / "experience_ledger.json"
        self.ensure_initialized()

    def ensure_initialized(self) -> None:
        self.tree_dir.mkdir(parents=True, exist_ok=True)
        for subdir in ("skills", "scripts", "sub_agents", "plugins"):
            (self.tree_dir / subdir).mkdir(parents=True, exist_ok=True)

        defaults = {
            "systemprompt.md": DEFAULT_SYSTEM_PROMPT,
            "guardrails.md": DEFAULT_GUARDRAILS,
            "tool_guidance.md": DEFAULT_TOOL_GUIDANCE,
            "memory.md": DEFAULT_MEMORY,
        }
        for filename, content in defaults.items():
            path = self.tree_dir / filename
            if not path.is_file():
                path.write_text(content.strip() + "\n", encoding="utf-8")

        for skill_name, content in DEFAULT_SKILLS.items():
            skill_file = self.tree_dir / "skills" / skill_name / "SKILL.md"
            if not skill_file.is_file():
                skill_file.parent.mkdir(parents=True, exist_ok=True)
                skill_file.write_text(content.strip() + "\n", encoding="utf-8")

        if not self.ledger_path.is_file():
            self.ledger_path.write_text("[]", encoding="utf-8")

    def read_tree(self) -> dict[str, str]:
        """Read all text files on the editable harness surface into a relative-path dict."""
        files: dict[str, str] = {}
        for path in sorted(self.tree_dir.rglob("*")):
            if path.is_file() and path.suffix in {".md", ".py", ".ts", ".json", ".txt"}:
                rel = path.relative_to(self.tree_dir).as_posix()
                files[rel] = path.read_text(encoding="utf-8")
        return files

    def write_component(self, rel_path: str, content: str) -> Path:
        """Safely write an editable component file inside `active_harness/`."""
        clean = rel_path.strip().replace("\\", "/").lstrip("/")
        if ".." in clean.split("/"):
            raise ValueError(f"Path escapes harness directory: {rel_path!r}")
        target = (self.tree_dir / clean).resolve()
        if not str(target).startswith(str(self.tree_dir.resolve())):
            raise ValueError(f"Path escapes harness directory: {rel_path!r}")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content.strip() + "\n", encoding="utf-8")
        return target

    def upsert_domain_skill(self, domain: str, lesson_markdown: str) -> str:
        """Create or update `skills/<domain-slug>/SKILL.md`."""
        slug = sanitize_domain_slug(domain)
        rel = f"skills/{slug}/SKILL.md"
        header = f"---\nname: {slug}\ndescription: Learned visual navigation & extraction skill for {domain}\n---\n"
        body = lesson_markdown.strip()
        if not body.startswith("---"):
            body = f"{header}\n{body}"
        self.write_component(rel, body)
        return rel

    def append_experience(self, entry: dict[str, Any]) -> None:
        """Persist a reflection entry to both `experience_ledger.json` and `memory.md`."""
        entries = self.read_ledger()
        stamped = {**entry, "recorded_at": datetime.now(UTC).isoformat()}
        entries.append(stamped)
        self.ledger_path.write_text(json.dumps(entries[-200:], ensure_ascii=False, indent=2), encoding="utf-8")

        memory_path = self.tree_dir / "memory.md"
        existing = memory_path.read_text(encoding="utf-8") if memory_path.is_file() else ""
        cue = entry.get("cue", "general")
        lesson = entry.get("lesson", "")
        if lesson and lesson not in existing:
            memory_path.write_text(
                existing.rstrip() + f"\n- [{cue}] {lesson}\n",
                encoding="utf-8",
            )

    def read_ledger(self) -> list[dict[str, Any]]:
        try:
            raw = json.loads(self.ledger_path.read_text(encoding="utf-8"))
            return raw if isinstance(raw, list) else []
        except Exception:
            return []

    def build_runtime_prompt(self, domains: list[str] | None = None) -> tuple[str, list[str]]:
        """Assemble the active Harness² system prompt + matching domain skills for the browser agent."""
        tree = self.read_tree()
        sections = [
            tree.get("systemprompt.md", ""),
            tree.get("guardrails.md", ""),
            tree.get("tool_guidance.md", ""),
            tree.get("memory.md", ""),
        ]
        used_skills: list[str] = []
        target_slugs = {sanitize_domain_slug(d) for d in (domains or []) if d}
        for rel, content in tree.items():
            if not rel.startswith("skills/") or not rel.endswith("/SKILL.md"):
                continue
            skill_name = rel.split("/")[1]
            if skill_name in {"vn-local-brand", "multi-tab-compare"} or skill_name in target_slugs:
                sections.append(content)
                used_skills.append(skill_name)
        return "\n\n".join(s.strip() for s in sections if s.strip()), used_skills

    def summary(self) -> dict[str, Any]:
        tree = self.read_tree()
        skills = sorted(rel.split("/")[1] for rel in tree if rel.startswith("skills/") and rel.endswith("/SKILL.md"))
        return {
            "store_dir": str(self.root),
            "components": list(HARNESS2_COMPONENTS),
            "files": sorted(tree.keys()),
            "skills": skills,
            "experience_count": len(self.read_ledger()),
        }
