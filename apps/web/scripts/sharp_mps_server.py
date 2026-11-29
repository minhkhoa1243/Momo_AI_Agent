#!/usr/bin/env python3
"""
Local Native Apple SHARP (PyTorch MPS / Metal GPU) Server for MoMo Style Studio.

Runs `sharp predict` directly on Mac Mini Apple Silicon GPU (~1-2s per image
instead of loading 2.4 GB ONNX in the browser) and caches `.ply` outputs by
image SHA-256 hash.

Setup (once):
  git clone https://github.com/apple/ml-sharp.git
  cd ml-sharp && pip install -e . fastapi uvicorn python-multipart
  python3 apps/web/scripts/sharp_mps_server.py

Endpoint:
  POST http://localhost:8765/predict
  Body (JSON): { "imageDataUrl": "data:image/png;base64,...", "side": "front" }
  Response: binary `.ply` Gaussian Splat file
"""

import base64
import hashlib
import subprocess
import tempfile
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel

app = FastAPI(title="MoMo Native Apple SHARP MPS Server")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

CACHE_DIR = Path(__file__).resolve().parent / ".sharp_ply_cache"
CACHE_DIR.mkdir(parents=True, exist_ok=True)


class PredictRequest(BaseModel):
    imageDataUrl: str
    side: str = "front"


@app.get("/health")
def health():
    return {"ok": True, "engine": "apple-sharp-mps"}


@app.post("/predict")
def predict(req: PredictRequest):
    if "," not in req.imageDataUrl:
        raise HTTPException(status_code=400, detail="Expected base64 data URL")

    _, b64_payload = req.imageDataUrl.split(",", 1)
    raw_bytes = base64.b64decode(b64_payload)
    digest = hashlib.sha256(raw_bytes).hexdigest()[:16]
    cached_ply = CACHE_DIR / f"{digest}_{req.side}.ply"

    if cached_ply.exists() and cached_ply.stat().st_size > 1024:
        return FileResponse(cached_ply, media_type="application/octet-stream", filename=cached_ply.name)

    with tempfile.TemporaryDirectory() as tmpdir:
        in_dir = Path(tmpdir) / "in"
        out_dir = Path(tmpdir) / "out"
        in_dir.mkdir()
        out_dir.mkdir()
        in_img = in_dir / "garment.png"
        in_img.write_bytes(raw_bytes)

        try:
            subprocess.run(
                ["sharp", "predict", "-i", str(in_dir), "-o", str(out_dir)],
                check=True,
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as exc:
            raise HTTPException(
                status_code=503,
                detail="Apple SHARP CLI (`sharp`) not found. Install apple/ml-sharp first.",
            ) from exc
        except subprocess.CalledProcessError as exc:
            raise HTTPException(status_code=500, detail=f"SHARP predict failed: {exc.stderr[-300:]}") from exc

        ply_files = list(out_dir.glob("*.ply"))
        if not ply_files:
            raise HTTPException(status_code=500, detail="SHARP produced no .ply output")

        cached_ply.write_bytes(ply_files[0].read_bytes())
        return FileResponse(cached_ply, media_type="application/octet-stream", filename=cached_ply.name)


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8765)
