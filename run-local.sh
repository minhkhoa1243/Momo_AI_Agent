#!/usr/bin/env bash
# =============================================================================
# MOMO AI Agent — CHẠY CẢ HỆ THỐNG TRÊN MÁY BẰNG 1 LỆNH (0 API key, 0 tài khoản cloud)
#
#   ./run-local.sh            # agent B+C (:8000) + web A (:3000, next dev) — dùng để phát triển
#   ./run-local.sh --prod     # như trên nhưng web chạy bản build production (giống Vercel hơn)
#   ./run-local.sh --mock     # CHỈ web A với agent/outfit giả (không cần Python/uv)
#   ./run-local.sh --smoke    # khởi động, chạy smoke test end-to-end, rồi tắt (dùng trước khi demo)
#
# Ctrl+C tắt tất cả. Log nằm trong $TMPDIR/momo-run-logs/ (đổi bằng MOMO_LOG_DIR).
# Yêu cầu: Node.js ≥ 22 + npm; uv (https://docs.astral.sh/uv/) cho agent Python.
# =============================================================================
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
AGENT_DIR="$ROOT/services/agent"
WEB_DIR="$ROOT/role-a-web"
LOG_DIR="${MOMO_LOG_DIR:-${TMPDIR:-/tmp}/momo-run-logs}"
AGENT_PORT="${AGENT_PORT:-8000}"
WEB_PORT="${WEB_PORT:-3000}"
MODE="dev"
SMOKE=0
for arg in "$@"; do
  case "$arg" in
    --prod) MODE="prod" ;;
    --mock) MODE="mock" ;;
    --smoke) SMOKE=1; MODE="prod" ;;
    -h|--help) sed -n 2,13p "$0"; exit 0 ;;
    *) echo "Không hiểu tham số: $arg (xem --help)"; exit 2 ;;
  esac
done

mkdir -p "$LOG_DIR"
PIDS=()
cleanup() {
  for pid in "${PIDS[@]:-}"; do [ -n "$pid" ] && kill "$pid" 2>/dev/null || true; done
  # next/uvicorn sinh tiến trình con → tắt nốt theo cổng
  for port in "$AGENT_PORT" "$WEB_PORT"; do
    for pid in $( (ss -ltnp 2>/dev/null || true) | grep ":$port " | grep -o 'pid=[0-9]*' | cut -d= -f2 | sort -u); do kill "$pid" 2>/dev/null || true; done
    command -v lsof >/dev/null && lsof -ti tcp:"$port" 2>/dev/null | xargs -r kill 2>/dev/null || true
  done
}
trap cleanup EXIT INT TERM

need() { command -v "$1" >/dev/null || { echo "✗ Thiếu '$1'. $2"; exit 1; }; }
port_busy() { (ss -ltn 2>/dev/null || netstat -ltn 2>/dev/null || true) | grep -q ":$1 "; }
wait_for() { # url, tên, số giây
  for _ in $(seq 1 "$3"); do curl -sf "$1" >/dev/null 2>&1 && { echo "✓ $2 sẵn sàng: $1"; return 0; }; sleep 1; done
  echo "✗ $2 không lên sau $3 giây — xem log trong $LOG_DIR"; return 1
}

need node "Cài Node.js 22: https://nodejs.org"
need npm "Cài kèm Node.js"
need curl "Cài curl"
[ "$(node -p 'process.versions.node.split(".")[0]')" -ge 22 ] || { echo "✗ Cần Node.js ≥ 22 (đang có $(node -v))"; exit 1; }
for port in "$WEB_PORT" $([ "$MODE" != mock ] && echo "$AGENT_PORT"); do
  port_busy "$port" && { echo "✗ Cổng $port đang bận. Tắt tiến trình đang dùng cổng, hoặc đặt WEB_PORT/AGENT_PORT khác."; exit 1; }
done

# ---------- 1. Agent B + C (FastAPI) ----------
if [ "$MODE" != "mock" ]; then
  need uv "Cài uv: curl -LsSf https://astral.sh/uv/install.sh | sh"
  echo "→ Cài thư viện Python (lần đầu mất ~1 phút)…"
  (cd "$AGENT_DIR" && env -u VIRTUAL_ENV uv sync --extra dev >"$LOG_DIR/agent-install.log" 2>&1)
  echo "→ Chạy agent B+C ở cổng $AGENT_PORT (SQLite + dữ liệu demo, không cần key)…"
  (cd "$AGENT_DIR" && exec env -u VIRTUAL_ENV PUBLIC_BASE_URL="http://localhost:$AGENT_PORT" \
     uv run uvicorn app.main:app --host 127.0.0.1 --port "$AGENT_PORT" >"$LOG_DIR/agent.log" 2>&1) &
  PIDS+=($!)
  wait_for "http://localhost:$AGENT_PORT/health" "Agent B+C" 90
fi

# ---------- 2. Web A (Next.js) ----------
echo "→ Cài thư viện web (lần đầu mất ~1 phút)…"
(cd "$WEB_DIR" && { [ -d node_modules ] || npm ci; } >"$LOG_DIR/web-install.log" 2>&1)

WEB_ENV=(ALLOW_DEV_LOGIN=true)
if [ "$MODE" != "mock" ]; then
  WEB_ENV+=(AGENT_MODE=http "AGENT_URL=http://localhost:$AGENT_PORT" OUTFIT_MODE=http "OUTFIT_URL=http://localhost:$AGENT_PORT" AGENT_API_KEY=)
fi

if [ "$MODE" = "dev" ]; then
  echo "→ Chạy web (next dev) ở cổng ${WEB_PORT}…"
  (cd "$WEB_DIR" && exec env "${WEB_ENV[@]}" npx next dev -p "$WEB_PORT" >"$LOG_DIR/web.log" 2>&1) &
else
  echo "→ Build web production (~30 giây)…"
  (cd "$WEB_DIR" && npx next build >"$LOG_DIR/web-build.log" 2>&1) || { echo "✗ Build lỗi — xem $LOG_DIR/web-build.log"; exit 1; }
  # Chạy đúng như image Docker/Railway: server standalone + file tĩnh chép vào cạnh nó
  rm -rf "$WEB_DIR/.next/standalone/.next/static" "$WEB_DIR/.next/standalone/public"
  cp -r "$WEB_DIR/.next/static" "$WEB_DIR/.next/standalone/.next/static"
  cp -r "$WEB_DIR/public" "$WEB_DIR/.next/standalone/public"
  echo "→ Chạy web (standalone, giống production) ở cổng ${WEB_PORT}…"
  (cd "$WEB_DIR/.next/standalone" && exec env "${WEB_ENV[@]}" NODE_ENV=production PORT="$WEB_PORT" HOSTNAME=127.0.0.1 node server.js >"$LOG_DIR/web.log" 2>&1) &
fi
PIDS+=($!)
wait_for "http://localhost:$WEB_PORT/api/health" "Web A" 120

# ---------- 3. Smoke test (tùy chọn) ----------
if [ "$SMOKE" = 1 ]; then
  echo
  (cd "$WEB_DIR" && BASE_URL="http://localhost:$WEB_PORT" SMOKE_USER=1 SMOKE_OUTFIT=1 \
     SMOKE_IMAGE="$ROOT/eval/outfits/sample_01.png" node scripts/smoke.mjs) && code=0 || code=$?
  exit "$code"
fi

cat <<EOF

=====================================================================
  MOMO đang chạy  ($MODE)
  Web (A)         http://localhost:$WEB_PORT            ← mở trên trình duyệt / điện thoại cùng wifi
  Debug chat      http://localhost:$WEB_PORT/?debug=1
  Health web      http://localhost:$WEB_PORT/api/health
$( [ "$MODE" != mock ] && printf '  Agent (B+C)     http://localhost:%s/docs  ← Swagger, bấm thử từng API\n' "$AGENT_PORT" )
  Log             $LOG_DIR/
  Đăng nhập dev   /login → nhập email bất kỳ (chỉ có khi chạy local)
  Tắt             Ctrl+C
=====================================================================
EOF
wait
