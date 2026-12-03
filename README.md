# ViseShoper

A chat-based fashion shopping assistant: find items by text or photo, get products with prices and buy links, build outfits in Style Studio with a floating Styling assistant, and keep single items in the Cart and full looks as saved outfit sets.

> The codebase and internal identifiers still use the project's former name, MOMO (for example `momo-*` CSS classes, storage keys and the `momo-web` deployment). The product name shown to users is ViseShoper.

## 1. How to run

### Use it online (recommended)

**👉 [https://momo-web.onrender.com](https://momo-web.onrender.com)**

- Open the link and start right away; nothing to install.
- **Sign in** (Google or email) to **keep your chat history, Cart and outfits on every device** and to ask **more than 10 questions a day** (guests are limited to 10 a day and their data stays in the current browser).
- The server runs on a free plan and sleeps after 15 minutes without traffic, so the first visit can take about 1 minute.

### Run from source

Requires Node.js ≥ 22 and [uv](https://docs.astral.sh/uv/).

```bash
./run-local.sh          # agent (:8000) + web (:3000) → open http://localhost:3000
./run-local.sh --mock   # web only, with a mock agent (no Python needed)
docker compose up --build
```

Without API keys the system still runs: it uses sample data and a rule-based query parser. Add keys to `services/agent/.env` (see `.env.example`) to enable AI and live web search.

User guide (one page, English): [document/03-Hướng dẫn sử dụng ViseShoper.pdf](document/03-Hướng%20dẫn%20sử%20dụng%20ViseShoper.pdf).

## 2. Main features

| Feature | Where |
|---|---|
| Search by natural-language question or by photo; results show name, price, store and buy link | **Chat** tab |
| Conversations stay open when you switch to Style Studio or Cart and come back, even mid-answer | **Chat** tab |
| Click a garment once to open (or close) its replacement search; arrows swap items or the whole look | **Style studio** tab |
| Compact cart icon on every garment adds it to the Cart | **Style studio** tab |
| Styling assistant in a draggable floating window that always stays on screen | **Style studio** tab |
| Cart (formerly "Saved"): click anywhere on a product card to open the product page; saved outfit sets below | **Cart** tab |
| Light/dark mode toggle on every screen size, custom chat colours, assistant nickname, Vietnamese/English | Top bar / Chat |

## 3. Technology

| Technology | Used for |
|---|---|
| **Next.js 16 + React 19 + TypeScript** (`role-a-web/`) | Web UI and BFF (API layer between the browser and the agent) |
| **Tailwind CSS 4** | Styling, light/dark mode, custom chat colours |
| **Python 3.12 + FastAPI** (`services/agent/`) | Agent: understands questions, searches, ranks, compares prices, composes outfits |
| **Server-Sent Events (SSE)** | Streaming chat replies in real time |
| **Supabase** (Postgres + pgvector, Auth, Storage) | Sign-in, chat history, Cart and outfits, product catalogue, vector search |
| **SQLite** | Product catalogue when running locally without Supabase |
| **Upstash Redis** | Guest rate limits, search result cache |
| **Langfuse** | Cost and latency tracing for AI calls |
| **Docker, Render, GitHub Actions** | Packaging, deployment, CI and scheduled jobs (catalogue sync, image processing) |

## 4. Open-source libraries

**Web** (`role-a-web/package.json`)

| Library | Used for |
|---|---|
| `next`, `react`, `react-dom` | Web framework |
| `tailwindcss`, `class-variance-authority`, `clsx`, `tailwind-merge` | Styles and component variants |
| `next-intl` | Vietnamese/English UI |
| `next-themes` | Light/dark mode |
| `@supabase/supabase-js`, `@supabase/ssr` | Sign-in and Supabase data access |
| `@upstash/ratelimit`, `@upstash/redis` | Usage limits |
| `zod` | API data validation |
| `lucide-react` | Icons |
| `vitest`, `eslint`, `typescript` | Tests, linting, type checking |

**Agent** (`services/agent/pyproject.toml`)

| Library | Used for |
|---|---|
| `fastapi`, `uvicorn`, `pydantic`, `pydantic-settings` | API server, schemas, configuration |
| `httpx` | Calling marketplace and AI APIs |
| `beautifulsoup4`, `html2text` | Reading product pages, extracting price/image/name |
| `pillow` | Image processing |
| `google-genai` | Gemini |
| `supabase`, `upstash-redis`, `langfuse` | Cloud service clients |
| `rembg`, `open_clip_torch`, `torch` | Offline jobs: product background removal, image embeddings |
| `crawl4ai` | Offline job: catalogue crawling |
| `playwright` | Optional local web-browsing agent mode |
| `pytest`, `ruff` | Tests and linting |

## 5. Bundled assets

| Path | Contents |
|---|---|
| `role-a-web/src/app/icon.svg`, `role-a-web/src/components/shell/brand-mark.tsx` | ViseShoper logo (favicon and in-app logo) |
| `role-a-web/public/blender-icons/` | "Liquid Glass" icons and backdrops rendered in Blender (script: `tools/blender_boutique_backdrops.py`), light and dark |
| `role-a-web/public/garment-backs/` | Back-view images of garments and accessories used in Style Studio |
| `services/agent/app/outfit/fixtures/` | Sample products and demo outfit scenarios (JSON) |
| `services/agent/app/jobs/seed_demo.py` | Demo product data loaded when running locally |
| `eval/` | 30 test questions (Vietnamese/English) and sample outfit images for evaluation |
| `contracts/` | API contract (`openapi.yaml`) and mock data for the web app |

## 6. AI tools

**Built into the product** (switched on by environment variables)

| Tool | Used for |
|---|---|
| **Google Gemini** (`gemini-3.5-flash-lite`) | Understanding questions, recognising items in photos, writing short answers |
| **Gemini + Google Search Grounding** | Finding products on fashion websites |
| **Gemini Embedding** (`gemini-embedding-001`) | Semantic (vector) search |
| **OpenCLIP**, **rembg** | Image embeddings for similar items; product background removal |
| **Serper** (Google Shopping API) | Additional shopping results |
| OpenAI (`gpt-4o-mini`), Ollama (`gemma3:4b`) | Optional alternative providers |

The agent still contains studio image and 3D generation endpoints (Gemini Image, Meshy), but the web app no longer exposes them: 3D/360° view and mannequin try-on were removed from Style Studio.

**Development tools:** Claude Code (coding, review, documentation), graphify (codebase knowledge graph, `graphify-out/`).

---

Detailed documentation for the development team (mostly in Vietnamese): [ARCHITECTURE.md](ARCHITECTURE.md), [docs-word/](docs-word/), [services/agent/README.md](services/agent/README.md), [role-a-web/README.md](role-a-web/README.md). Rules for AI agents: [AGENTS.md](AGENTS.md), progress log: [PROGRESS.md](PROGRESS.md).
