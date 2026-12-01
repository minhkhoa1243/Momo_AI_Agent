"use client";

import { useRef } from "react";

export type BaseTurntableProps = {
  angle: number;
  viewSide: "front" | "back";
  hasAppendedFront?: boolean;
  hasAppendedBack?: boolean;
  stageMode: "2d" | "3d";
  has3DResult?: boolean;
  isGenerating3D?: boolean;
  sharpModelReady?: boolean;
  showRotation?: boolean;
  showReferenceUpload?: boolean;
  sharpStatusNote?: string;
  onChange: (angle: number) => void;
  onToggleSide: (side: "front" | "back") => void;
  onAppendViewImage: (side: "front" | "back", dataUrl: string) => void;
  onOpenFullOutfit3D?: () => void;
  onToggleStageMode?: (mode: "2d" | "3d") => void;
};

export function BaseTurntable({
  angle,
  viewSide,
  hasAppendedFront = false,
  hasAppendedBack = false,
  stageMode,
  has3DResult = false,
  isGenerating3D = false,
  sharpModelReady = false,
  showRotation = true,
  showReferenceUpload = true,
  sharpStatusNote,
  onChange,
  onToggleSide,
  onAppendViewImage,
  onOpenFullOutfit3D,
  onToggleStageMode
}: BaseTurntableProps) {
  const dragRef = useRef<{ startX: number; startAngle: number } | null>(null);
  const frontInputRef = useRef<HTMLInputElement | null>(null);
  const backInputRef = useRef<HTMLInputElement | null>(null);
  const displayAngle = Math.round(angle % 360);

  const normalize = (deg: number) => {
    let v = ((deg + 180) % 360 + 360) % 360 - 180;
    if (Math.abs(v) < 2) v = 0;
    return Math.round(v);
  };

  const handleFilePick = (side: "front" | "back", file: File | null) => {
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => {
      if (typeof reader.result === "string") {
        onAppendViewImage(side, reader.result);
      }
    };
    reader.readAsDataURL(file);
  };

  return (
    <div
      className="base-turntable"
      aria-label="Xoay toàn bộ outfit 3D và chọn góc trước sau"
      onPointerDown={(e) => {
        if (!showRotation || (e.target as HTMLElement).closest("button")) return;
        e.currentTarget.setPointerCapture(e.pointerId);
        dragRef.current = { startX: e.clientX, startAngle: angle };
      }}
      onPointerMove={(e) => {
        if (!dragRef.current) return;
        const dx = e.clientX - dragRef.current.startX;
        onChange(normalize(dragRef.current.startAngle + dx * 0.65));
      }}
      onPointerUp={() => {
        dragRef.current = null;
      }}
    >
      <input
        ref={frontInputRef}
        type="file"
        accept="image/*"
        hidden
        onChange={(e) => {
          handleFilePick("front", e.currentTarget.files?.[0] ?? null);
          e.currentTarget.value = "";
        }}
      />
      <input
        ref={backInputRef}
        type="file"
        accept="image/*"
        hidden
        onChange={(e) => {
          handleFilePick("back", e.currentTarget.files?.[0] ?? null);
          e.currentTarget.value = "";
        }}
      />

      {sharpStatusNote ? (
        <div className="turntable-status-pill" role="status">
          <span className={`orbit-full3d-dot ${sharpModelReady ? "is-ready" : ""}`} aria-hidden="true" />
          <span>{sharpStatusNote}</span>
        </div>
      ) : null}

      <svg className="base-turntable__arc" viewBox="0 0 320 34" fill="none" aria-hidden="true">
        <path
          d="M 18 10 C 86 30, 234 30, 302 10"
          stroke="currentColor"
          strokeWidth="1.25"
          strokeLinecap="round"
          strokeDasharray="3 4"
        />
      </svg>

      <div className="base-turntable__controls">
        {showRotation && <>
        <button
          type="button"
          className="orbit-btn"
          aria-label="Xoay outfit sang trái"
          onClick={() => onChange(normalize(angle - 30))}
        >
          ⟲
        </button>

        <button
          type="button"
          className="orbit-readout"
          title="Kéo thanh đế để xoay cả outfit · Bấm để về 0°"
          onClick={() => onChange(0)}
        >
          <span>{displayAngle === 0 ? "360° OUTFIT" : `${displayAngle > 0 ? "+" : ""}${displayAngle}°`}</span>
        </button>

        <button
          type="button"
          className="orbit-btn"
          aria-label="Xoay outfit sang phải"
          onClick={() => onChange(normalize(angle + 30))}
        >
          ⟳
        </button>

        <span className="orbit-divider" aria-hidden="true" />

        <div className="side-switch" role="group" aria-label="Góc nhìn trước và sau outfit">
          <button
            type="button"
            className={`side-switch__btn ${viewSide === "front" ? "is-active" : ""}`}
            onClick={() => onToggleSide("front")}
          >
            Trước
          </button>
          <button
            type="button"
            className={`side-switch__btn ${viewSide === "back" ? "is-active" : ""}`}
            onClick={() => onToggleSide("back")}
          >
            Sau
          </button>
        </div>
        </>}

        {showReferenceUpload && (
        <button
          type="button"
          className={`orbit-append-btn ${
            (viewSide === "front" ? hasAppendedFront : hasAppendedBack) ? "has-photo" : ""
          }`}
          title={
            viewSide === "front"
              ? "Gắn ảnh mẫu / outfit mặt trước (dùng cho FASHN VTON v1.5 & TripoSplat 360°)"
              : "Gắn ảnh mẫu / outfit mặt sau (dùng cho FASHN VTON v1.5 & TripoSplat 360°)"
          }
          onClick={() => (viewSide === "front" ? frontInputRef.current?.click() : backInputRef.current?.click())}
        >
          + Ảnh {viewSide === "front" ? "trước" : "sau"}
        </button>
        )}

        {stageMode === "3d" && onToggleStageMode ? (
          <button
            type="button"
            className="orbit-full3d-btn orbit-full3d-btn--active"
            onClick={() => onToggleStageMode("2d")}
          >
            <span>2D Outfit</span>
          </button>
        ) : onOpenFullOutfit3D ? (
          <button
            type="button"
            className="orbit-full3d-btn"
            disabled={isGenerating3D}
            onClick={has3DResult && !isGenerating3D && onToggleStageMode ? () => onOpenFullOutfit3D() : onOpenFullOutfit3D}
            title="Tạo ảnh AI của bộ đồ đã chọn và dựng mannequin xoay 360°"
          >
            <span className={`orbit-full3d-dot ${sharpModelReady ? "is-ready" : ""}`} aria-hidden="true" />
            <span>{isGenerating3D ? "Đang dựng 3D…" : "3D Cả Outfit"}</span>
          </button>
        ) : null}
      </div>
    </div>
  );
}
