"use client";

import { FormEvent, useState } from "react";
import { Button, Pill } from "./ui";

export type Suggestion = { name: string; detail: string; price: string; color: string };

const initialSuggestions: Suggestion[] = [
  { name: "Áo khoác denim relaxed", detail: "Coolmate · Denim xanh nhạt", price: "549.000 ₫", color: "#93a9c5" },
  { name: "Áo thun cotton rib", detail: "LÌVEN · Kem vanilla", price: "219.000 ₫", color: "#ede5d5" },
  { name: "Túi shoulder mini", detail: "Juno · Đen", price: "399.000 ₫", color: "#2d3037" }
];

export function SearchPanel({ onPick }: { onPick: (item: Suggestion) => void }) {
  const [query, setQuery] = useState("");
  const [submitted, setSubmitted] = useState(false);
  const submit = (event: FormEvent) => { event.preventDefault(); setSubmitted(true); };
  const shown = query.trim() ? initialSuggestions.filter((x) => x.name.toLowerCase().includes(query.toLowerCase()) || x.detail.toLowerCase().includes(query.toLowerCase())) : initialSuggestions;

  return <section className="side-card search-panel" aria-labelledby="search-heading">
    <div className="eyebrow">KHÁM PHÁ</div>
    <h2 id="search-heading">Thêm vào outfit</h2>
    <form onSubmit={submit} className="search-field">
      <span aria-hidden="true">⌕</span>
      <input value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm áo, quần, phụ kiện…" aria-label="Tìm sản phẩm" />
      <button aria-label="Tìm kiếm">→</button>
    </form>
    <div className="chip-row"><Pill active>Phù hợp outfit</Pill><Pill>Local brand</Pill><Pill>Dưới 600k</Pill></div>
    <div className="recommendations" aria-live="polite">
      <p className="section-label">{submitted ? "Kết quả phù hợp" : "Gợi ý cho bạn"}</p>
      {shown.length ? shown.map((item) => <button className="product-row" onClick={() => onPick(item)} key={item.name}>
        <span className="product-swatch" style={{ background: item.color }} aria-hidden="true" />
        <span className="product-copy"><strong>{item.name}</strong><small>{item.detail}</small></span>
        <span className="product-price">{item.price}<b>+</b></span>
      </button>) : <p className="empty-state">Chưa có kết quả. Thử tìm màu hoặc kiểu dáng khác.</p>}
    </div>
    <Button tone="quiet" className="browse-button">Xem tất cả sản phẩm <span>↗</span></Button>
  </section>;
}
