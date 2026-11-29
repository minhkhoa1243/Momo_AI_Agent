#!/usr/bin/env node
/**
 * Smoke test end-to-end cho web + BFF (vai trò A). Chạy được với máy local hoặc URL đã deploy.
 *
 *   node scripts/smoke.mjs                         # mặc định http://localhost:3000
 *   BASE_URL=https://momo.vercel.app node scripts/smoke.mjs
 *   SMOKE_USER=1 node scripts/smoke.mjs            # thêm luồng đăng nhập dev (cần ALLOW_DEV_LOGIN=true)
 *   SMOKE_OUTFIT=1 node scripts/smoke.mjs          # thêm luồng Studio outfit (render tốn tiền nếu dùng model thật!)
 *
 * Mỗi bước in ✓/✗; thoát mã 1 nếu có bước lỗi (dùng trong GitHub Actions smoke.yml).
 * KHÔNG chạy SMOKE_OUTFIT=1 lên production có model thật trừ khi chấp nhận tốn 1 lượt render.
 */
const BASE = (process.env.BASE_URL ?? "http://localhost:3000").replace(/\/$/, "");
let failed = 0;
let warned = 0;
const jars = { guest: new Map(), user: new Map() };

function ok(cond, label, extra = "") {
  console.log(`${cond ? "✓" : "✗"} ${label}${extra ? ` — ${extra}` : ""}`);
  if (!cond) failed++;
  return cond;
}

/** Lệch đặc tả nhưng không chặn demo — in ⚠ để đội quyết định, không làm lệnh thất bại. */
function warn(cond, label, extra = "") {
  if (!cond) {
    warned++;
    console.log(`⚠ ${label}${extra ? ` — ${extra}` : ""}`);
  } else console.log(`✓ ${label}`);
  return cond;
}

async function req(jar, method, path, body) {
  const cookie = [...jar].map(([k, v]) => `${k}=${v}`).join("; ");
  const res = await fetch(BASE + path, {
    method,
    headers: { ...(body !== undefined ? { "Content-Type": "application/json" } : {}), ...(cookie ? { Cookie: cookie } : {}) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  for (const sc of res.headers.getSetCookie?.() ?? []) {
    const [pair] = sc.split(";");
    const i = pair.indexOf("=");
    const v = pair.slice(i + 1);
    if (v) jar.set(pair.slice(0, i), v);
    else jar.delete(pair.slice(0, i));
  }
  return res;
}

async function sse(res) {
  const text = await res.text();
  return text
    .split("\n\n")
    .map((b) => b.split("\n").find((l) => l.startsWith("data: ")))
    .filter(Boolean)
    .map((l) => JSON.parse(l.slice(6)));
}

async function chat(jar, body) {
  const res = await req(jar, "POST", "/api/chat", body);
  return { res, events: res.ok ? await sse(res) : [], json: res.ok ? null : await res.json() };
}

async function main() {
  console.log(`Smoke test → ${BASE}\n`);

  const h = await req(jars.guest, "GET", "/api/health");
  const hj = await h.json();
  ok(h.status === 200 && hj.status === "ok", "GET /api/health", JSON.stringify(hj.modes ?? {}));

  const home = await req(jars.guest, "GET", "/");
  ok(home.status === 200 && (await home.text()).includes("MOMO"), "Trang chủ trả HTML");

  const me = await (await req(jars.guest, "GET", "/api/me")).json();
  ok(me.viewer?.kind === "guest", "Khách: /api/me", `auth=${me.auth}`);

  const c1 = await chat(jars.guest, { message: "áo khoác bomber nam dưới 500k, đánh giá cao" });
  const types = c1.events.map((e) => e.type);
  ok(types[0] === "meta", "Chat: event đầu là meta");
  ok(types.filter((t) => t === "done" || t === "error").length === 1 && types.at(-1) === "done", "Chat: đúng 1 event kết thúc (done)", types.join(","));
  const products = c1.events.find((e) => e.type === "products");
  ok(products?.items?.length > 0, "Chat: có thẻ sản phẩm", `${products?.items?.length ?? 0} thẻ, ${products?.priceCompare?.length ?? 0} nhóm so sánh giá`);
  ok(products?.items?.every((p) => p.url && p.price > 0), "Chat: mọi thẻ có giá + link (từ dữ liệu nguồn)");

  const c2 = await chat(jars.guest, { message: "tìm giúp mình một bộ đồ đi đám cưới" });
  const cl = c2.events.find((e) => e.type === "clarify");
  ok(cl && cl.quickReplies.length > 0, "Chat quá mơ hồ → hỏi lại 1 câu kèm chip trả lời nhanh", cl?.question);
  ok(c2.events.at(-1)?.type === "done" && !c2.events.some((e) => e.type === "products"), "Clarify: dừng ở done, không trả sản phẩm");

  const c3 = await chat(jars.guest, { message: "áo khoác bomber" });
  warn(c3.events.some((e) => e.type === "clarify"), "Đặc tả §3.1: thiếu giới tính với đồ có phân giới → nên hỏi lại", "agent hiện tìm luôn — cần B quyết (tài liệu 03, rủi ro 8)");

  const bad = await req(jars.guest, "POST", "/api/chat", { message: "" });
  ok(bad.status === 400, "Body sai → 400");

  const s = await req(jars.guest, "POST", "/api/search", { query: "áo khoác bomber nam", chips: ["best_selling"], limit: 5 });
  const sj = await s.json();
  const sold = (sj.items ?? []).map((p) => p.sold_count ?? 0);
  ok(s.status === 200 && sold.join() === [...sold].sort((a, b) => b - a).join(), "Search + chip Bán chạy → giảm dần theo lượt bán", sold.join(" > "));

  const trav = await fetch(`${BASE}/api/outfit/render/..%2F..%2Fhealth`);
  ok(trav.status === 404, "BFF outfit chặn đường dẫn lạ (..%2F)", `HTTP ${trav.status}`);

  const outfitBody = {
    comboId: "smoke-combo", totalPrice: 450000, reason: "Smoke test", occasion: "work", sourceImageUrl: null, flatlayUrl: null, renderUrl: null,
    items: [{ slot: "bottoms", locked: false, product: { id: "p1", source: "tiki", title: "Quần smoke", category: "bottoms", price: 450000, url: "https://tiki.vn/p1", images: [] } }],
  };
  const gSave = await req(jars.guest, "POST", "/api/outfits", outfitBody);
  ok(gSave.status === 401, "Khách bấm Lưu outfit → 401 (cần đăng nhập)", `HTTP ${gSave.status}`);

  if (process.env.SMOKE_USER === "1") {
    const login = await req(jars.user, "POST", "/api/dev-login", { email: "smoke@team.dev" });
    if (ok(login.status === 200, "Đăng nhập dev")) {
      const u1 = await chat(jars.user, { message: "áo khoác bomber nam dưới 500k" });
      const cid = u1.events[0]?.conversationId;
      ok(Boolean(cid), "User: hội thoại được tạo", cid);
      const u2 = await chat(jars.user, { conversationId: cid, message: "rẻ hơn chút" });
      const intent = u2.events.find((e) => e.type === "intent")?.intent;
      // Agent có thể hiểu "rẻ hơn" bằng cách hạ trần giá HOẶC bật chip Rẻ nhất — chấp nhận cả hai
      const cheaper = (intent?.price_max ?? Infinity) < 500000 || (intent?.chips ?? []).includes("cheapest");
      ok(intent?.category === "outerwear" && cheaper, "User: lượt 2 dùng ý định đã lưu ở server (giữ danh mục, rẻ hơn)", JSON.stringify({ category: intent?.category, price_max: intent?.price_max, chips: intent?.chips }));
      const conv = await (await req(jars.user, "GET", `/api/conversations/${cid}`)).json();
      ok(conv.messages?.length === 4 && conv.messages[1].parts.some((p) => p.type === "products"), "User: lịch sử lưu đủ 4 tin + thẻ sản phẩm");
      const patch = await (await req(jars.user, "PATCH", `/api/conversations/${cid}`, { title: "Smoke", pinned: true, theme: { preset: "ocean" } })).json();
      ok(patch.title === "Smoke" && patch.pinned && patch.theme?.preset === "ocean", "User: đổi tên + ghim + theme");
      const badTheme = await req(jars.user, "PATCH", `/api/conversations/${cid}`, { theme: { preset: "<script>" } });
      ok(badTheme.status === 400, "User: theme không hợp lệ → 400");
      const prof = await req(jars.user, "PUT", "/api/profile", { gender: "male", size: "M", height_cm: 170, weight_kg: 62, styles: ["street"], default_budget: 1200000, preferred_sources: ["shopee"], onboarded: true });
      ok(prof.status === 200, "User: lưu hồ sơ");
      const imp = await (await req(jars.user, "POST", "/api/conversations/import", { conversations: [{ title: "Từ khách", pinned: false, createdAt: "2026-11-27T00:00:00Z", updatedAt: "2026-11-27T00:00:00Z", messages: [{ id: "m1", role: "user", content: "giày", parts: [], createdAt: "2026-11-27T00:00:00Z" }] }] })).json();
      ok(imp.imported === 1, "User: gộp lịch sử khách");
      const other = await req(jars.guest, "GET", `/api/conversations/${cid}`);
      ok(other.status === 401, "Khách không đọc được hội thoại của user");
      const del = await req(jars.user, "DELETE", `/api/conversations/${cid}`);
      ok(del.status === 204, "User: xóa hội thoại");
      const sv = await req(jars.user, "POST", "/api/outfits", outfitBody);
      const svj = await sv.json();
      ok(sv.status === 201 && svj.id, "User: lưu outfit", `HTTP ${sv.status}`);
      const list = await (await req(jars.user, "GET", "/api/outfits")).json();
      ok(list.items?.[0]?.id === svj.id && list.items[0].items[0].product.url === "https://tiki.vn/p1", "User: outfit đã lưu giữ đủ link mua");
      const evil = await req(jars.user, "POST", "/api/outfits", { ...outfitBody, flatlayUrl: "javascript:alert(1)" });
      ok(evil.status === 400, "User: URL không phải http(s) → 400");
      const odel = await req(jars.user, "DELETE", `/api/outfits/${svj.id}`);
      ok(odel.status === 204, "User: xóa outfit đã lưu");
    }
  }

  if (process.env.SMOKE_OUTFIT === "1") {
    const png = process.env.SMOKE_IMAGE;
    const image_url = png ? `data:image/png;base64,${(await import("node:fs")).readFileSync(png).toString("base64")}` : "https://example.com/outfit.png";
    const d = await (await req(jars.user, "POST", "/api/outfit/decompose", { image_url, gender: "male" })).json();
    ok(d.items?.length > 0, "Outfit: tách món", `${d.provider}: ${(d.items ?? []).map((i) => `${i.category}/${i.color}`).join(", ")}`);
    const items = (d.items ?? []).map((i, n) => ({ ...i, locked: n === 0 }));
    const c = await (await req(jars.user, "POST", "/api/outfit/compose", { items, gender: "male", constraints: { budget: 1500000, occasion: "casual" }, seed: 1, num_combos: 3 })).json();
    ok(c.combos?.length > 0, "Outfit: shuffle combo", `${c.combos?.length} combo, flat-lay: ${Boolean(c.combos?.[0]?.flatlay_url)}`);
    const m = await (await req(jars.user, "GET", "/api/outfit/mannequins/match?gender=male&height_cm=170&weight_kg=62")).json();
    ok(m.id === "male_medium_regular", "Outfit: hình nhân 1m70/62kg", m.id);
    let job = await (await req(jars.user, "POST", "/api/outfit/render", { combo_id: c.combos[0].id, combo: c.combos[0], mannequin_id: m.id })).json();
    for (let i = 0; i < 40 && !["done", "failed"].includes(job.status); i++) {
      await new Promise((r) => setTimeout(r, 500));
      job = await (await req(jars.user, "GET", `/api/outfit/render/${job.render_id}`)).json();
    }
    ok(job.status === "done" && job.image_url, "Outfit: render xong", `${job.provider}, ${job.duration_ms}ms, ${String(job.image_url).slice(0, 60)}`);
    ok(String(job.ai_label ?? "").includes("AI"), "Outfit: có nhãn ảnh minh họa AI");
  }

  console.log(`\n${failed ? `✗ ${failed} bước lỗi` : "✓ Tất cả bước bắt buộc đạt"}${warned ? ` · ⚠ ${warned} cảnh báo lệch đặc tả` : ""}`);
  process.exit(failed ? 1 : 0);
}

main().catch((e) => {
  console.error("✗ Smoke test dừng vì lỗi:", e);
  process.exit(1);
});
