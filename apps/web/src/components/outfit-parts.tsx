"use client";

import { useState } from "react";

export type OutfitPart = {
  id: "top" | "bottom" | "accessories";
  label: string;
  title: string;
  product: string;
  detail: string;
  price: string;
  swatch: string;
};

const initialParts: OutfitPart[] = [
  { id: "top", label: "01 · LỚP TRÊN", title: "Áo khoác & áo trong", product: "Blazer linen olive", detail: "The BlueT · phom relaxed", price: "649.000 ₫", swatch: "#84966f" },
  { id: "bottom", label: "02 · LỚP DƯỚI", title: "Quần / váy", product: "Jeans ống suông than chì", detail: "Dottie · cạp cao", price: "489.000 ₫", swatch: "#455859" },
  { id: "accessories", label: "03 · HOÀN THIỆN", title: "Giày & phụ kiện", product: "Mary Jane da mềm", detail: "Juno · đen", price: "599.000 ₫", swatch: "#313331" }
];

export function OutfitParts({ onChange }: { onChange: (part: OutfitPart) => void }) {
  const [parts, setParts] = useState(initialParts);
  const rotatePart = (id: OutfitPart["id"]) => {
    const index = parts.findIndex((part) => part.id === id);
    const next = [...parts];
    const current = next[index];
    if (!current) return;
    next[index] = { ...current, product: `${current.product} · option mới` };
    setParts(next);
    onChange(next[index]);
  };

  return <section className="outfit-parts" aria-label="Các phần chính của outfit">
    <div className="parts-heading"><div><span className="eyebrow">XÂY DỰNG OUTFIT</span><h1>Chọn từng phần, tạo một look hoàn chỉnh.</h1></div><span className="parts-count">03 phần chính</span></div>
    <div className="parts-stack">
      {parts.map((part) => <article className={`part-card part-card--${part.id}`} key={part.id}>
        <div className="part-number">{part.label}</div>
        <div className="part-main"><span className="part-swatch" style={{ backgroundColor: part.swatch }} /><div><h2>{part.title}</h2><p>{part.product}</p><small>{part.detail}</small></div></div>
        <div className="part-action"><strong>{part.price}</strong><button onClick={() => rotatePart(part.id)}>Đổi món <span>→</span></button></div>
      </article>)}
    </div>
  </section>;
}
