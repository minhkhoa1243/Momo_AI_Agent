"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import type { OutfitItemData } from "./types";

export type SharpModelState = "idle" | "loading" | "loaded" | "error";

export type SharpEngineStatus = {
  modelLoadState: SharpModelState;
  modelLoaded: boolean;
  isBusy: boolean;
  statusText: string;
  errorText: string | null;
  hasResult: boolean;
  generationKey: number;
};

export type SharpFullViewModalProps = {
  item: OutfitItemData | null;
  /** When true and a 3D splat is ready, reveals the inline 3D Gaussian Splat right on the main stage. */
  visible: boolean;
  localSharpUrl?: string;
  onStatusChange?: (status: SharpEngineStatus) => void;
  onClose: () => void;
};

function toAbsoluteUrl(src: string): string {
  if (src.startsWith("http://") || src.startsWith("https://") || src.startsWith("data:")) {
    return src;
  }
  if (typeof window === "undefined") return src;
  return `${window.location.origin}${src.startsWith("/") ? src : `/${src}`}`;
}

export function SharpFullViewModal({
  item,
  visible,
  localSharpUrl = "http://localhost:5173",
  onStatusChange,
  onClose
}: SharpFullViewModalProps) {
  const [iframeLoaded, setIframeLoaded] = useState(false);
  const iframeRef = useRef<HTMLIFrameElement | null>(null);
  const lastDispatchedKeyRef = useRef<string | null>(null);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (event.data?.type === "MOMO_SHARP_STATUS") {
        onStatusChange?.({
          modelLoadState: (event.data.modelLoadState as SharpModelState) ?? "idle",
          modelLoaded: Boolean(event.data.modelLoaded),
          isBusy: Boolean(event.data.isBusy),
          statusText: String(event.data.statusText ?? ""),
          errorText: event.data.errorText ? String(event.data.errorText) : null,
          hasResult: Boolean(event.data.hasResult),
          generationKey: Number(event.data.generationKey ?? 0)
        });
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, [onStatusChange]);

  // Persistent clean inline embed matching MoMo Style's studio background (#eceae2)
  const persistentIframeSrc = `${localSharpUrl.replace(/\/$/, "")}/?auto=1&preload=1&clean=1&bg=%23eceae2`;

  const dispatchItemToSharp = useCallback((targetItem: OutfitItemData) => {
    const win = iframeRef.current?.contentWindow;
    if (!win) return;
    const absoluteImg = toAbsoluteUrl(targetItem.image);
    const dispatchKey = `${targetItem.id}:${absoluteImg.slice(0, 64)}`;
    if (lastDispatchedKeyRef.current === dispatchKey) return;
    lastDispatchedKeyRef.current = dispatchKey;

    const payload = {
      type: "MOMO_SHARP_AUTO_GENERATE",
      imageUrl: absoluteImg,
      name: targetItem.name,
      brand: targetItem.brand,
      autoGenerate: true
    };
    win.postMessage(payload, "*");
    window.setTimeout(() => win.postMessage(payload, "*"), 550);
  }, []);

  useEffect(() => {
    if (!item) return;
    if (iframeLoaded) {
      dispatchItemToSharp(item);
    }
  }, [item, iframeLoaded, dispatchItemToSharp]);

  return (
    <div
      className={`sharp-inline-stage ${visible ? "sharp-inline-stage--visible" : ""}`}
      aria-hidden={!visible}
    >
      <iframe
        ref={iframeRef}
        src={persistentIframeSrc}
        onLoad={() => {
          setIframeLoaded(true);
          if (item) dispatchItemToSharp(item);
        }}
        title="Apple SHARP 3D Gaussian Splat Inline Stage"
        className="sharp-inline-iframe"
        allow="cross-origin-isolated; webgpu"
      />

      {visible && item ? (
        <div className="sharp-inline-hud">
          <span className="sharp-inline-badge">
            3D GAUSSIAN SPLAT · {item.name}
          </span>
          <button
            type="button"
            className="sharp-inline-back"
            onClick={onClose}
          >
            ← Quay lại 2D
          </button>
        </div>
      ) : null}
    </div>
  );
}
