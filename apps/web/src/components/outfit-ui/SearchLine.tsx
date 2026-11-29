"use client";

import type { OutfitItemData } from "./types";

function SuggestionGlyph({ hint }: { hint?: OutfitItemData["iconHint"] }) {
  switch (hint) {
    case "hat":
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M3 13.5h14" />
          <path d="M5.5 13.5a4.5 4.5 0 0 1 9 0" />
        </svg>
      );
    case "eyewear":
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
          <rect x="2.5" y="7.5" width="6" height="4.5" rx="1.6" />
          <rect x="11.5" y="7.5" width="6" height="4.5" rx="1.6" />
          <path d="M8.5 9.5h3" />
        </svg>
      );
    case "necklace":
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M5 4.5c0 4.5 2.2 7.5 5 7.5s5-3 5-7.5" />
          <circle cx="10" cy="14.5" r="2" />
        </svg>
      );
    case "bag":
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
          <rect x="4" y="7" width="12" height="9.5" rx="2" />
          <path d="M7.5 7V5.8a2.5 2.5 0 0 1 5 0V7" />
        </svg>
      );
    default:
      return (
        <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
          <path d="M13.5 6.5L16.5 9.5L13.5 12.5" />
          <path d="M4 5.5v2a2 2 0 0 0 2 2h10.5" />
        </svg>
      );
  }
}

export type SearchLineProps = {
  isOpen: boolean;
  query: string;
  placeholder: string;
  ariaLabel: string;
  recommendations: OutfitItemData[];
  selectedItemId?: string;
  isSearching?: boolean;
  onQueryChange: (value: string) => void;
  onFocusChange: (focused: boolean) => void;
  onPreview: (item: OutfitItemData | null) => void;
  onSelect: (item: OutfitItemData) => void;
};

export function SearchLine({
  isOpen,
  query,
  placeholder,
  ariaLabel,
  recommendations,
  selectedItemId,
  isSearching = false,
  onQueryChange,
  onFocusChange,
  onPreview,
  onSelect
}: SearchLineProps) {
  return (
    <>
      <form
        className="search-line"
        onSubmit={(e) => {
          e.preventDefault();
          if (recommendations[0]) onSelect(recommendations[0]);
        }}
      >
        <span className="search-icon" aria-hidden="true">
          ⌕
        </span>
        <input
          value={query}
          onFocus={() => onFocusChange(true)}
          onBlur={() => setTimeout(() => onFocusChange(false), 150)}
          onChange={(e) => onQueryChange(e.target.value)}
          aria-label={ariaLabel}
          placeholder={placeholder}
        />
        {query && (
          <button
            type="button"
            className="search-clear"
            aria-label="Xóa từ khóa"
            onClick={() => onQueryChange("")}
          >
            ×
          </button>
        )}
        <span className="search-line-track" aria-hidden="true" />
      </form>

      <ul className="rec-list" aria-label={ariaLabel}>
        {isSearching ? (
          <li className="rec-empty">Đang tìm trong kho đồ &amp; AI Agent…</li>
        ) : recommendations.length > 0 ? (
          recommendations.slice(0, 3).map((rec, idx) => (
            <li key={rec.id} style={{ transitionDelay: `${isOpen ? 80 + idx * 45 : 0}ms` }}>
              <button
                type="button"
                className={`rec-row ${selectedItemId === rec.id ? "rec-row--selected" : ""}`}
                onMouseEnter={() => onPreview(rec)}
                onMouseLeave={() => onPreview(null)}
                onFocus={() => onPreview(rec)}
                onBlur={() => onPreview(null)}
                onClick={() => onSelect(rec)}
              >
                <span className="rec-glyph" aria-hidden="true">
                  <SuggestionGlyph hint={rec.iconHint} />
                </span>
                <span className="rec-label">
                  {rec.name} <span className="rec-brand">· {rec.brand}</span>
                </span>
              </button>
            </li>
          ))
        ) : (
          <li className="rec-empty">Không tìm thấy món phù hợp</li>
        )}
      </ul>
    </>
  );
}
