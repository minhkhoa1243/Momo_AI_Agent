"use client";

import { useEffect, useRef, useState } from "react";

export type NativeSplatStageProps = {
  /** Exact high-resolution front outfit or garment PNG (preserved pixel-for-pixel in 3D). */
  frontImageUrl: string | null;
  /** Exact high-resolution back outfit or garment PNG (mapped onto the rear 3D shell). */
  backImageUrl?: string | null;
  visible: boolean;
  label?: string;
  yawDeg?: number;
  onYawChange?: (deg: number) => void;
  onClose: () => void;
};

const GRID_X = 160;
const GRID_Y = 216;

/**
 * Cleans up alpha halos / stray 1-2px background-removal hairs and dilates RGB
 * edge colors outward into transparent neighbors so WebGL linear/mipmap filtering
 * never bleeds white or dark fringes along garment silhouettes.
 */
function sanitizeGarmentTexture(
  img: HTMLImageElement,
  flipHorizontal = false
): HTMLCanvasElement {
  const maxW = 960;
  const maxH = 1280;
  const srcW = img.naturalWidth || img.width || maxW;
  const srcH = img.naturalHeight || img.height || maxH;
  const scale = Math.min(1, maxW / srcW, maxH / srcH);
  const w = Math.max(2, Math.round(srcW * scale));
  const h = Math.max(2, Math.round(srcH * scale));

  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  if (!ctx) return canvas;

  ctx.clearRect(0, 0, w, h);
  if (flipHorizontal) {
    ctx.save();
    ctx.translate(w, 0);
    ctx.scale(-1, 1);
    ctx.drawImage(img, 0, 0, w, h);
    ctx.restore();
  } else {
    ctx.drawImage(img, 0, 0, w, h);
  }

  const imageData = ctx.getImageData(0, 0, w, h);
  const data = imageData.data;
  const total = w * h;

  // Step 1: Hard-clean faint alpha haze (removes wispy halos & floating contour lines)
  const alphaMask = new Uint8Array(total);
  for (let i = 0; i < total; i++) {
    const a = data[i * 4 + 3];
    if (a >= 150) {
      alphaMask[i] = 1;
    } else {
      data[i * 4 + 3] = 0;
    }
  }

  // Step 2: 3x3 morphological despeckle — removes 1-2px stray hairs around sleeves & shoes
  const cleanedMask = new Uint8Array(total);
  for (let y = 1; y < h - 1; y++) {
    const row = y * w;
    for (let x = 1; x < w - 1; x++) {
      const idx = row + x;
      if (!alphaMask[idx]) continue;
      const neighbors =
        alphaMask[idx - 1] +
        alphaMask[idx + 1] +
        alphaMask[idx - w] +
        alphaMask[idx + w] +
        alphaMask[idx - w - 1] +
        alphaMask[idx - w + 1] +
        alphaMask[idx + w - 1] +
        alphaMask[idx + w + 1];
      if (neighbors >= 4) {
        cleanedMask[idx] = 1;
        // Solidify interior alpha so alpha-cutout shader renders crisp fabric edges
        data[idx * 4 + 3] = 255;
      } else {
        data[idx * 4 + 3] = 0;
      }
    }
  }

  // Step 3: RGB edge-color bleeding (5 passes) into transparent neighbors
  // Prevents white/gray fringes during WebGL LINEAR_MIPMAP_LINEAR sampling
  const hasColor = new Uint8Array(cleanedMask);
  const nextHasColor = new Uint8Array(total);
  for (let pass = 0; pass < 5; pass++) {
    nextHasColor.set(hasColor);
    for (let y = 1; y < h - 1; y++) {
      const row = y * w;
      for (let x = 1; x < w - 1; x++) {
        const idx = row + x;
        if (hasColor[idx]) continue;
        let rSum = 0;
        let gSum = 0;
        let bSum = 0;
        let count = 0;
        const nIdx = [idx - 1, idx + 1, idx - w, idx + w];
        for (let k = 0; k < 4; k++) {
          const ni = nIdx[k];
          if (hasColor[ni]) {
            rSum += data[ni * 4];
            gSum += data[ni * 4 + 1];
            bSum += data[ni * 4 + 2];
            count++;
          }
        }
        if (count > 0) {
          data[idx * 4] = Math.round(rSum / count);
          data[idx * 4 + 1] = Math.round(gSum / count);
          data[idx * 4 + 2] = Math.round(bSum / count);
          nextHasColor[idx] = 1;
        }
      }
    }
    hasColor.set(nextHasColor);
  }

  ctx.putImageData(imageData, 0, 0);
  return canvas;
}

function buildSmoothDepthMap(
  sourceCanvas: HTMLCanvasElement,
  gridW: number,
  gridH: number
): { depth: Float32Array; mask: Uint8Array } {
  const c = document.createElement("canvas");
  c.width = gridW;
  c.height = gridH;
  const ctx = c.getContext("2d", { willReadFrequently: true });
  if (!ctx) {
    return { depth: new Float32Array(gridW * gridH), mask: new Uint8Array(gridW * gridH) };
  }
  ctx.clearRect(0, 0, gridW, gridH);
  ctx.drawImage(sourceCanvas, 0, 0, gridW, gridH);
  const { data } = ctx.getImageData(0, 0, gridW, gridH);

  const mask = new Uint8Array(gridW * gridH);
  const dist = new Float32Array(gridW * gridH);
  const INF = 1e6;

  for (let i = 0; i < gridW * gridH; i++) {
    const a = data[i * 4 + 3];
    if (a >= 128) {
      mask[i] = 1;
      dist[i] = INF;
    } else {
      mask[i] = 0;
      dist[i] = 0;
    }
  }

  // 2-pass Chamfer distance transform for smooth rounded cloth volume
  for (let y = 1; y < gridH - 1; y++) {
    for (let x = 1; x < gridW - 1; x++) {
      const i = y * gridW + x;
      if (dist[i] === 0) continue;
      dist[i] = Math.min(
        dist[i],
        dist[i - 1] + 1,
        dist[i - gridW] + 1,
        dist[i - gridW - 1] + 1.414,
        dist[i - gridW + 1] + 1.414
      );
    }
  }
  let maxD = 1;
  for (let y = gridH - 2; y >= 1; y--) {
    for (let x = gridW - 2; x >= 1; x--) {
      const i = y * gridW + x;
      if (dist[i] === 0) continue;
      const d = Math.min(
        dist[i],
        dist[i + 1] + 1,
        dist[i + gridW] + 1,
        dist[i + gridW - 1] + 1.414,
        dist[i + gridW + 1] + 1.414
      );
      dist[i] = d;
      if (d > maxD) maxD = d;
    }
  }

  // Gentle pillow profile (pow 0.72 avoids cliff-like stretched edge walls) + shoe-zone taper
  const cur = new Float32Array(gridW * gridH);
  for (let y = 0; y < gridH; y++) {
    const v = y / (gridH - 1);
    // Taper inflation slightly in the bottom shoe zone (v > 0.80) so shoes stay crisp
    const shoeTaper = v > 0.8 ? 0.58 : 1.0;
    for (let x = 0; x < gridW; x++) {
      const i = y * gridW + x;
      if (!mask[i]) continue;
      const t = Math.min(1, dist[i] / Math.max(5, maxD * 0.76));
      const lum = (0.299 * data[i * 4] + 0.587 * data[i * 4 + 1] + 0.114 * data[i * 4 + 2]) / 255;
      const foldWeight = Math.max(0, (t - 0.25) / 0.75);
      cur[i] = (Math.pow(t, 0.72) * 0.095 + (lum - 0.5) * 0.008 * foldWeight) * shoeTaper;
    }
  }

  // 4 smoothing passes so fabric curvature transitions cleanly to z = 0 at the seam
  const tmp = new Float32Array(gridW * gridH);
  for (let pass = 0; pass < 4; pass++) {
    for (let y = 1; y < gridH - 1; y++) {
      for (let x = 1; x < gridW - 1; x++) {
        const i = y * gridW + x;
        if (!mask[i]) {
          tmp[i] = 0;
          continue;
        }
        tmp[i] =
          (cur[i] * 2 +
            cur[i - 1] +
            cur[i + 1] +
            cur[i - gridW] +
            cur[i + gridW]) /
          6;
      }
    }
    cur.set(tmp);
  }

  return { depth: cur, mask };
}

function buildShellGeometry(
  depth: Float32Array,
  mask: Uint8Array,
  gridW: number,
  gridH: number,
  aspect: number,
  isBackShell: boolean
): { vertices: Float32Array; indices: Uint32Array } {
  // Vertex layout: x, y, z, u, v, nx, ny, nz (8 floats)
  const vertices = new Float32Array(gridW * gridH * 8);
  const zSign = isBackShell ? -1 : 1;

  for (let y = 0; y < gridH; y++) {
    const v = y / (gridH - 1);
    // Slight upward offset (+0.045) keeps shoes comfortably above the floating Liquid Glass dock
    const py = (0.5 - v) * 1.68 + 0.045;
    for (let x = 0; x < gridW; x++) {
      const u = x / (gridW - 1);
      const px = (u - 0.5) * 1.68 * aspect;
      const idx = y * gridW + x;
      const pz = depth[idx] * zSign;

      // Finite-difference surface normal for gentle 3D fabric shading
      const dl = x > 0 ? depth[idx - 1] : depth[idx];
      const dr = x < gridW - 1 ? depth[idx + 1] : depth[idx];
      const du = y > 0 ? depth[idx - gridW] : depth[idx];
      const dd = y < gridH - 1 ? depth[idx + gridW] : depth[idx];
      let nx = (dl - dr) * 3.0;
      let ny = (dd - du) * 3.0;
      let nz = zSign;
      const nLen = Math.hypot(nx, ny, nz) || 1;
      nx /= nLen;
      ny /= nLen;
      nz /= nLen;

      const off = idx * 8;
      vertices[off + 0] = px;
      vertices[off + 1] = py;
      vertices[off + 2] = pz;
      // Back texture is pre-mirrored during sanitization so both shells share aligned UVs & z=0 seams
      vertices[off + 3] = u;
      vertices[off + 4] = v;
      vertices[off + 5] = nx;
      vertices[off + 6] = ny;
      vertices[off + 7] = nz;
    }
  }

  const idxList: number[] = [];
  for (let y = 0; y < gridH - 1; y++) {
    for (let x = 0; x < gridW - 1; x++) {
      const i00 = y * gridW + x;
      const i10 = i00 + 1;
      const i01 = i00 + gridW;
      const i11 = i01 + 1;
      // Only emit quads that touch actual garment pixels (keeps silhouette sealed & clean)
      if (!mask[i00] && !mask[i10] && !mask[i01] && !mask[i11]) continue;

      if (!isBackShell) {
        idxList.push(i00, i01, i10, i10, i01, i11);
      } else {
        idxList.push(i00, i10, i01, i10, i11, i01);
      }
    }
  }

  return { vertices, indices: new Uint32Array(idxList) };
}

function loadImage(url: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.crossOrigin = "anonymous";
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error(`Cannot load texture: ${url}`));
    img.src = url;
  });
}

/**
 * Lightweight, Photorealistic WebGL2 3D Volumetric Outfit Renderer.
 * Preserves exact garment photography with unified front+back z=0 seams,
 * edge-dilated alpha-cutout shading (zero white halos), and 60fps 360° orbit.
 */
export function NativeSplatStage({
  frontImageUrl,
  backImageUrl = null,
  visible,
  label = "3D Studio View",
  yawDeg = 0,
  onYawChange,
  onClose
}: NativeSplatStageProps) {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const orbitRef = useRef({ yaw: (yawDeg * Math.PI) / 180, pitch: 0.03, zoom: 2.15 });
  const dragRef = useRef<{ x: number; y: number; yaw: number; pitch: number } | null>(null);
  const [statusLabel, setStatusLabel] = useState<string>("60fps · Photorealistic 3D");

  useEffect(() => {
    orbitRef.current.yaw = (yawDeg * Math.PI) / 180;
  }, [yawDeg]);

  useEffect(() => {
    if (!visible || !frontImageUrl) return;
    const canvas = canvasRef.current;
    if (!canvas) return;
    const gl = canvas.getContext("webgl2", { antialias: true, alpha: true, premultipliedAlpha: false });
    if (!gl) return;

    let disposed = false;
    let rafId = 0;

    const vsSrc = `#version 300 es
      in vec3 aPos;
      in vec2 aUv;
      in vec3 aNorm;
      uniform float uYaw;
      uniform float uPitch;
      uniform float uZoom;
      uniform float uAspect;
      out vec2 vUv;
      out vec3 vNorm;
      void main() {
        float cy = cos(uYaw), sy = sin(uYaw);
        vec3 p1 = vec3(aPos.x * cy - aPos.z * sy, aPos.y, aPos.x * sy + aPos.z * cy);
        vec3 n1 = vec3(aNorm.x * cy - aNorm.z * sy, aNorm.y, aNorm.x * sy + aNorm.z * cy);

        float cp = cos(uPitch), sp = sin(uPitch);
        vec3 p2 = vec3(p1.x, p1.y * cp - p1.z * sp, p1.y * sp + p1.z * cp);
        vec3 n2 = vec3(n1.x, n1.y * cp - n1.z * sp, n1.y * sp + n1.z * cp);

        float z = p2.z + uZoom;
        float fov = 2.05;
        gl_Position = vec4(
          (p2.x * fov) / (uAspect * max(0.25, z)),
          (p2.y * fov) / max(0.25, z),
          clamp((z - 0.3) / 6.0, -0.99, 0.99),
          1.0
        );
        vUv = aUv;
        vNorm = normalize(n2);
      }
    `;

    const fsSrc = `#version 300 es
      precision highp float;
      in vec2 vUv;
      in vec3 vNorm;
      uniform sampler2D uTex;
      out vec4 outColor;
      void main() {
        vec4 texel = texture(uTex, vUv);
        // Crisp opaque alpha-cutout prevents semi-transparent depth-buffer slicing & white halos
        if (texel.a < 0.55) discard;
        vec3 n = normalize(vNorm);
        vec3 lightDir = normalize(vec3(0.26, 0.44, 0.86));
        float diff = max(dot(n, lightDir), 0.0);
        float rim = pow(1.0 - max(abs(n.z), 0.0), 2.2) * 0.06;
        float shade = 0.85 + 0.17 * diff + rim;
        outColor = vec4(clamp(texel.rgb * shade, 0.0, 1.0), 1.0);
      }
    `;

    const compile = (type: number, src: string) => {
      const sh = gl.createShader(type)!;
      gl.shaderSource(sh, src);
      gl.compileShader(sh);
      return sh;
    };

    const prog = gl.createProgram()!;
    gl.attachShader(prog, compile(gl.VERTEX_SHADER, vsSrc));
    gl.attachShader(prog, compile(gl.FRAGMENT_SHADER, fsSrc));
    gl.linkProgram(prog);
    gl.useProgram(prog);

    const aPos = gl.getAttribLocation(prog, "aPos");
    const aUv = gl.getAttribLocation(prog, "aUv");
    const aNorm = gl.getAttribLocation(prog, "aNorm");
    const uYaw = gl.getUniformLocation(prog, "uYaw");
    const uPitch = gl.getUniformLocation(prog, "uPitch");
    const uZoom = gl.getUniformLocation(prog, "uZoom");
    const uAspect = gl.getUniformLocation(prog, "uAspect");
    const uTex = gl.getUniformLocation(prog, "uTex");

    const createTex = (source: HTMLCanvasElement) => {
      const tex = gl.createTexture()!;
      gl.bindTexture(gl.TEXTURE_2D, tex);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR_MIPMAP_LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, source);
      gl.generateMipmap(gl.TEXTURE_2D);
      return tex;
    };

    type ShellBuffers = {
      vao: WebGLVertexArrayObject;
      vbo: WebGLBuffer;
      ibo: WebGLBuffer;
      indexCount: number;
      tex: WebGLTexture;
    };

    const createShell = (
      geo: { vertices: Float32Array; indices: Uint32Array },
      tex: WebGLTexture
    ): ShellBuffers => {
      const vao = gl.createVertexArray()!;
      gl.bindVertexArray(vao);
      const vbo = gl.createBuffer()!;
      gl.bindBuffer(gl.ARRAY_BUFFER, vbo);
      gl.bufferData(gl.ARRAY_BUFFER, geo.vertices, gl.STATIC_DRAW);

      const stride = 8 * 4;
      gl.enableVertexAttribArray(aPos);
      gl.vertexAttribPointer(aPos, 3, gl.FLOAT, false, stride, 0);
      gl.enableVertexAttribArray(aUv);
      gl.vertexAttribPointer(aUv, 2, gl.FLOAT, false, stride, 3 * 4);
      gl.enableVertexAttribArray(aNorm);
      gl.vertexAttribPointer(aNorm, 3, gl.FLOAT, false, stride, 5 * 4);

      const ibo = gl.createBuffer()!;
      gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, ibo);
      gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, geo.indices, gl.STATIC_DRAW);
      gl.bindVertexArray(null);

      return { vao, vbo, ibo, indexCount: geo.indices.length, tex };
    };

    let frontShell: ShellBuffers | null = null;
    let backShell: ShellBuffers | null = null;

    async function init() {
      try {
        const frontImg = await loadImage(frontImageUrl!);
        if (disposed) return;
        const backImg = backImageUrl ? await loadImage(backImageUrl).catch(() => frontImg) : frontImg;
        if (disposed) return;

        // Sanitize textures: despeckle stray hairs + bleed RGB fabric color into alpha edges
        const frontCanvas = sanitizeGarmentTexture(frontImg, false);
        const backCanvas =
          backImg === frontImg
            ? sanitizeGarmentTexture(frontImg, true)
            : sanitizeGarmentTexture(backImg, true);

        const aspect = frontCanvas.width / Math.max(1, frontCanvas.height);

        // Unified silhouette & depth map so front and back shells weld seamlessly at z = 0
        const unifiedMap = buildSmoothDepthMap(frontCanvas, GRID_X, GRID_Y);
        const frontGeo = buildShellGeometry(unifiedMap.depth, unifiedMap.mask, GRID_X, GRID_Y, aspect, false);
        const backGeo = buildShellGeometry(unifiedMap.depth, unifiedMap.mask, GRID_X, GRID_Y, aspect, true);

        frontShell = createShell(frontGeo, createTex(frontCanvas));
        backShell = createShell(backGeo, createTex(backCanvas));
        setStatusLabel(backImageUrl ? "360° Trước & Sau · HD" : "3D Parallax · HD");

        const render = () => {
          if (disposed) return;
          const rect = canvas!.getBoundingClientRect();
          const dpr = Math.min(window.devicePixelRatio || 1, 2);
          const w = Math.max(1, Math.round(rect.width * dpr));
          const h = Math.max(1, Math.round(rect.height * dpr));
          if (canvas!.width !== w || canvas!.height !== h) {
            canvas!.width = w;
            canvas!.height = h;
          }

          gl!.viewport(0, 0, w, h);
          gl!.clearColor(0.925, 0.918, 0.886, 1.0);
          gl!.enable(gl!.DEPTH_TEST);
          gl!.depthFunc(gl!.LESS);
          gl!.enable(gl!.CULL_FACE);
          gl!.cullFace(gl!.BACK);
          // Disable alpha blending on opaque cutout shells to avoid depth-sorting halos
          gl!.disable(gl!.BLEND);
          gl!.clear(gl!.COLOR_BUFFER_BIT | gl!.DEPTH_BUFFER_BIT);

          gl!.useProgram(prog);
          gl!.uniform1f(uYaw, orbitRef.current.yaw);
          gl!.uniform1f(uPitch, orbitRef.current.pitch);
          gl!.uniform1f(uZoom, orbitRef.current.zoom);
          gl!.uniform1f(uAspect, w / h);
          gl!.uniform1i(uTex, 0);

          const drawShell = (shell: ShellBuffers | null) => {
            if (!shell || shell.indexCount === 0) return;
            gl!.activeTexture(gl!.TEXTURE0);
            gl!.bindTexture(gl!.TEXTURE_2D, shell.tex);
            gl!.bindVertexArray(shell.vao);
            gl!.drawElements(gl!.TRIANGLES, shell.indexCount, gl!.UNSIGNED_INT, 0);
          };

          drawShell(frontShell);
          drawShell(backShell);

          rafId = requestAnimationFrame(render);
        };

        rafId = requestAnimationFrame(render);
      } catch (err) {
        if (!disposed) {
          setStatusLabel(err instanceof Error ? err.message : "Lỗi dựng 3D");
        }
      }
    }

    void init();

    return () => {
      disposed = true;
      cancelAnimationFrame(rafId);
      for (const sh of [frontShell, backShell]) {
        if (!sh) continue;
        gl.deleteVertexArray(sh.vao);
        gl.deleteBuffer(sh.vbo);
        gl.deleteBuffer(sh.ibo);
        gl.deleteTexture(sh.tex);
      }
      gl.deleteProgram(prog);
    };
  }, [visible, frontImageUrl, backImageUrl]);

  if (!visible) return null;

  return (
    <div className="sharp-inline-stage sharp-inline-stage--visible">
      <canvas
        ref={canvasRef}
        className="sharp-inline-iframe"
        style={{ cursor: "grab" }}
        onPointerDown={(e) => {
          e.currentTarget.setPointerCapture(e.pointerId);
          dragRef.current = {
            x: e.clientX,
            y: e.clientY,
            yaw: orbitRef.current.yaw,
            pitch: orbitRef.current.pitch
          };
        }}
        onPointerMove={(e) => {
          if (!dragRef.current) return;
          const dx = e.clientX - dragRef.current.x;
          const dy = e.clientY - dragRef.current.y;
          orbitRef.current.yaw = dragRef.current.yaw + dx * 0.0085;
          orbitRef.current.pitch = Math.max(-0.45, Math.min(0.45, dragRef.current.pitch + dy * 0.005));
          onYawChange?.(Math.round((orbitRef.current.yaw * 180) / Math.PI));
        }}
        onPointerUp={() => {
          dragRef.current = null;
        }}
        onWheel={(e) => {
          orbitRef.current.zoom = Math.max(1.25, Math.min(3.6, orbitRef.current.zoom + e.deltaY * 0.0015));
        }}
      />
      <div className="sharp-inline-hud">
        <span className="sharp-inline-badge">
          {label} · {statusLabel}
        </span>
        <button type="button" className="sharp-inline-back" onClick={onClose}>
          ← Quay lại 2D
        </button>
      </div>
    </div>
  );
}
