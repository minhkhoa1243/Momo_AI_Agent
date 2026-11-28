#!/usr/bin/env bash
set -euo pipefail

# One-command installer for MOMO Local Agent Mode:
# - Installs Python deps + Google Research Harness² + Playwright Chromium
# - Checks Ollama & auto-pulls local multimodal model (default: gemma3:4b)
# - Seeds local catalog, initializes 8-component Harness² store, writes .env.local-agent

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
AGENT_DIR="${ROOT_DIR}/services/agent"
MODE="${1:-full_local}"
LOCAL_MODEL="${OLLAMA_MODEL:-gemma3:4b}"

echo "=== [1/4] Installing Python dependencies + google-research/harness2 + Playwright ==="
cd "${AGENT_DIR}"
uv sync --extra dev --extra local-agent

echo "=== [2/4] Installing Playwright Chromium browser ==="
uv run playwright install chromium

echo "=== [3/4] Checking Ollama local model runtime (${LOCAL_MODEL}) ==="
if ! command -v ollama >/dev/null 2>&1; then
  echo "[!] Ollama CLI not found. Install from https://ollama.com/download (macOS: brew install ollama)."
  echo "    After installing, run: ollama serve & ollama pull ${LOCAL_MODEL}"
fi

echo "=== [4/4] Bootstrapping Harness² store, demo catalog, and auto-pulling model ==="
uv run python -m app.jobs.setup_local_app --mode "${MODE}" --model "${LOCAL_MODEL}" --skip-browser

echo ""
echo "Done! To run MOMO in ${MODE} mode with Harness² + Visual Browser Agent enabled:"
echo "  cd services/agent"
echo "  set -a && source .env.local-agent && set +a"
echo "  uv run uvicorn app.main:app --reload --port 8000"
