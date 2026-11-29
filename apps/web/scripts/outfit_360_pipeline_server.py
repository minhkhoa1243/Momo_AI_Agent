#!/usr/bin/env python3
"""
Commercial-Safe 360° Outfit Gaussian Splat Pipeline Server for MoMo Style Studio.

Embedded 3-stage open-source pipeline:
  1. FASHN VTON v1.5 (Apache 2.0)  — maskless 2D virtual try-on (Front + Back avatar poses)
  2. TripoSplat (MIT)              — single-image to full 360° 3D Gaussian Splat (in-memory hot pipeline)
  3. Niantic SPZ (MIT)             — compresses .ply (~25 MB) to .spz (~2-4 MB) for offline viewing

Runs cross-platform on:
  - macOS Apple Silicon (Metal / MPS)
  - Windows / Linux with NVIDIA GPU (CUDA)
  - CPU fallback

Endpoints:
  GET  /health         -> device + loaded pipeline capability status
  GET  /img-proxy      -> CORS-safe image proxy for garment cutout compositing
  POST /v1/outfit-360  -> runs FASHN VTON v1.5 (if avatar+garments) -> TripoSplat -> SPZ compress
"""

import base64
import hashlib
import io
import os
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel

try:
    import torch

    ACTIVE_DEVICE = (
        "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    )
except Exception:
    ACTIVE_DEVICE = "cpu"

app = FastAPI(title="MoMo Commercial 360° Outfit Pipeline (FASHN VTON v1.5 + TripoSplat + SPZ)")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

ROOT_DIR = Path(__file__).resolve().parent
CACHE_DIR = ROOT_DIR / ".outfit_360_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)

TRIPOSPLAT_DIR = Path(os.environ.get("TRIPOSPLAT_DIR", str(Path.home() / "TripoSplat")))
FASHN_WEIGHTS_DIR = Path(os.environ.get("FASHN_WEIGHTS_DIR", str(Path.home() / "fashn-vton-1.5" / "weights")))
DEFAULT_NUM_GAUSSIANS = int(os.environ.get("TRIPOSPLAT_NUM_GAUSSIANS", "65536"))

if TRIPOSPLAT_DIR.exists() and str(TRIPOSPLAT_DIR) not in sys.path:
    sys.path.insert(0, str(TRIPOSPLAT_DIR))

_vton_pipeline = None
_triposplat_pipeline = None


def get_fashn_vton():
    global _vton_pipeline
    if _vton_pipeline is not None:
        return _vton_pipeline
    try:
        from fashn_vton import TryOnPipeline  # type: ignore

        _vton_pipeline = TryOnPipeline(weights_dir=str(FASHN_WEIGHTS_DIR))
        return _vton_pipeline
    except Exception:
        return None


def get_triposplat():
    global _triposplat_pipeline
    if _triposplat_pipeline is not None:
        return _triposplat_pipeline

    ckpts = TRIPOSPLAT_DIR / "ckpts"
    ckpt_path = ckpts / "diffusion_models" / "triposplat_fp16.safetensors"
    decoder_path = ckpts / "vae" / "triposplat_vae_decoder_fp16.safetensors"
    dinov3_path = ckpts / "clip_vision" / "dino_v3_vit_h.safetensors"
    flux2_vae_path = ckpts / "vae" / "flux2-vae.safetensors"
    rmbg_path = ckpts / "background_removal" / "birefnet.safetensors"

    if not ckpt_path.exists():
        return None

    from triposplat import TripoSplatPipeline  # type: ignore

    _triposplat_pipeline = TripoSplatPipeline(
        ckpt_path=str(ckpt_path),
        decoder_path=str(decoder_path),
        dinov3_path=str(dinov3_path),
        flux2_vae_encoder_path=str(flux2_vae_path),
        rmbg_path=str(rmbg_path),
        device=ACTIVE_DEVICE,
    )
    return _triposplat_pipeline


def decode_data_url(data_url: str) -> bytes:
    if "," in data_url:
        _, payload = data_url.split(",", 1)
    else:
        payload = data_url
    return base64.b64decode(payload)


def compress_ply_to_spz(ply_path: Path, spz_path: Path) -> bool:
    """Compress .ply -> .spz using nianticlabs/spz Python bindings."""
    try:
        import spz  # type: ignore

        cloud = spz.load_splat_from_ply(str(ply_path))
        spz.save_spz(cloud, str(spz_path))
        return spz_path.exists() and spz_path.stat().st_size > 256
    except Exception:
        return False


class GarmentInput(BaseModel):
    category: Literal["tops", "bottoms", "one-pieces"]
    imageDataOrUrl: str


class Outfit360Request(BaseModel):
    imageDataUrl: str
    side: Literal["front", "back"] = "front"
    avatarImageDataUrl: str | None = None
    garments: list[GarmentInput] = []
    compressSpz: bool = True
    numGaussians: int = DEFAULT_NUM_GAUSSIANS


@app.get("/health")
def health():
    has_vton_pkg = False
    try:
        import fashn_vton  # type: ignore # noqa: F401

        has_vton_pkg = FASHN_WEIGHTS_DIR.exists()
    except Exception:
        has_vton_pkg = False

    has_triposplat_ckpts = (
        TRIPOSPLAT_DIR / "ckpts" / "diffusion_models" / "triposplat_fp16.safetensors"
    ).exists()

    try:
        import spz  # type: ignore # noqa: F401

        has_spz = True
    except Exception:
        has_spz = False

    return {
        "ok": True,
        "device": ACTIVE_DEVICE,
        "stages": {
            "fashn_vton_1_5": has_vton_pkg,
            "triposplat": has_triposplat_ckpts,
            "niantic_spz": has_spz,
        },
    }


@app.get("/img-proxy")
def img_proxy(url: str = Query(..., min_length=8)):
    if not (url.startswith("http://") or url.startswith("https://")):
        raise HTTPException(status_code=400, detail="Unsupported protocol")
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
            "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
        "Accept": "image/avif,image/webp,image/apng,image/png,image/*,*/*;q=0.8",
    }
    try:
        import requests  # type: ignore

        resp = requests.get(url, headers=headers, timeout=15)
        if not resp.ok:
            raise HTTPException(status_code=502, detail=f"Upstream HTTP {resp.status_code}")
        return Response(
            content=resp.content,
            media_type=resp.headers.get("Content-Type", "image/png"),
            headers={
                "Access-Control-Allow-Origin": "*",
                "Cache-Control": "public, max-age=3600",
            },
        )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=502, detail=f"Image proxy failed: {exc}") from exc


@app.post("/v1/outfit-360")
def generate_outfit_360(req: Outfit360Request):
    digest_src = req.imageDataUrl + (req.avatarImageDataUrl or "") + req.side + "".join(
        g.category + g.imageDataOrUrl[:64] for g in req.garments
    )
    cache_key = hashlib.sha256(digest_src.encode("utf-8")).hexdigest()[:16]
    cached_spz = CACHE_DIR / f"{cache_key}_{req.side}.spz"
    cached_ply = CACHE_DIR / f"{cache_key}_{req.side}.ply"

    if req.compressSpz and cached_spz.exists() and cached_spz.stat().st_size > 256:
        return FileResponse(
            cached_spz,
            media_type="application/octet-stream",
            filename=cached_spz.name,
            headers={"X-Splat-Format": "spz", "X-Splat-Cache": "HIT"},
        )
    if cached_ply.exists() and cached_ply.stat().st_size > 1024:
        return FileResponse(
            cached_ply,
            media_type="application/octet-stream",
            filename=cached_ply.name,
            headers={"X-Splat-Format": "ply", "X-Splat-Cache": "HIT"},
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        dressed_img_path = tmp / "dressed.png"

        # Stage 1: FASHN VTON v1.5 (Apache 2.0) — dress avatar with flat garments sequentially
        vton = get_fashn_vton()
        if vton is not None and req.avatarImageDataUrl and req.garments:
            from PIL import Image  # type: ignore

            person_img = Image.open(io.BytesIO(decode_data_url(req.avatarImageDataUrl))).convert("RGB")
            for garment in req.garments:
                garment_img = Image.open(io.BytesIO(decode_data_url(garment.imageDataOrUrl))).convert("RGB")
                result = vton(
                    person_image=person_img,
                    garment_image=garment_img,
                    category=garment.category,
                )
                person_img = result.images[0]
            person_img.save(dressed_img_path)
        else:
            dressed_img_path.write_bytes(decode_data_url(req.imageDataUrl))

        # Stage 2: TripoSplat (MIT) — reconstruct full 360° Gaussian Splat in-memory
        pipe = get_triposplat()
        if pipe is None:
            raise HTTPException(
                status_code=503,
                detail=(
                    f"TripoSplat weights missing under {TRIPOSPLAT_DIR / 'ckpts'}. "
                    "Download weights with huggingface_hub snapshot_download('VAST-AI/TripoSplat')."
                ),
            )

        try:
            gaussian, _ = pipe.run(
                str(dressed_img_path),
                steps=14,
                num_gaussians=req.numGaussians,
                show_progress=True,
            )
            gaussian.save_ply(str(cached_ply))
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"TripoSplat inference failed: {exc}") from exc

        # Stage 3: Niantic SPZ (MIT) — compress .ply (~25 MB) -> .spz (~2-4 MB)
        if req.compressSpz and compress_ply_to_spz(cached_ply, cached_spz):
            return FileResponse(
                cached_spz,
                media_type="application/octet-stream",
                filename=cached_spz.name,
                headers={"X-Splat-Format": "spz", "X-Splat-Cache": "MISS"},
            )

        return FileResponse(
            cached_ply,
            media_type="application/octet-stream",
            filename=cached_ply.name,
            headers={"X-Splat-Format": "ply", "X-Splat-Cache": "MISS"},
        )


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8766)
