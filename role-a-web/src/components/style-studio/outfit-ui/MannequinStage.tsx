"use client";

import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { GLTFLoader } from "three/addons/loaders/GLTFLoader.js";
type Status = "loading" | "ready" | "unavailable";

function disposeModel(model: THREE.Object3D) {
  const geometries = new Set<THREE.BufferGeometry>();
  const materials = new Set<THREE.Material>();
  const textures = new Set<THREE.Texture>();
  model.traverse((object) => {
    if (!(object instanceof THREE.Mesh)) return;
    geometries.add(object.geometry);
    for (const material of [object.material].flat()) {
      materials.add(material);
      for (const value of Object.values(material)) {
        if (value instanceof THREE.Texture) textures.add(value);
      }
    }
  });
  geometries.forEach((geometry) => geometry.dispose());
  textures.forEach((texture) => texture.dispose());
  materials.forEach((material) => material.dispose());
}

function fitModel(model: THREE.Object3D): THREE.Group | null {
  const box = new THREE.Box3().setFromObject(model);
  if (box.isEmpty()) return null;
  const size = box.getSize(new THREE.Vector3());
  const scale = 1.78 / Math.max(size.y, size.x, size.z);
  if (!Number.isFinite(scale)) return null;
  const center = box.getCenter(new THREE.Vector3());
  const normalized = new THREE.Group();
  normalized.scale.setScalar(scale);
  normalized.position.set(-center.x * scale, -box.min.y * scale, -center.z * scale);
  normalized.add(model);
  const pivot = new THREE.Group();
  pivot.add(normalized);
  return pivot;
}

export default function MannequinStage({ modelUrl, yaw, onYawChange }: {
  modelUrl: string;
  yaw: number;
  onYawChange: (angle: number) => void;
}) {
  const t = useTranslations("styleStudio");
  const hostRef = useRef<HTMLDivElement>(null);
  const modelRef = useRef<THREE.Object3D | null>(null);
  const drawRef = useRef<() => void>(() => {});
  const yawRef = useRef(yaw);
  const dragRef = useRef<{ id: number; x: number; yaw: number } | null>(null);
  const [status, setStatus] = useState<Status>("loading");

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true });
    } catch {
      const frame = requestAnimationFrame(() => setStatus("unavailable"));
      return () => cancelAnimationFrame(frame);
    }
    let disposed = false;
    const scene = new THREE.Scene();
    const camera = new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 12);
    camera.position.set(0, 1.20, 4.8);
    camera.lookAt(0, 0.89, 0);
    // Ánh sáng studio mềm: môi trường phòng (IBL) cho phản xạ dịu + đèn key/fill trung tính, ấm nhẹ
    // để hình nhân hòa vào canvas editorial (giấy alabaster / than chì) thay vì ánh xanh lạnh.
    const pmrem = new THREE.PMREMGenerator(renderer);
    const roomEnv = new RoomEnvironment();
    const envMap = pmrem.fromScene(roomEnv, 0.04).texture;
    roomEnv.dispose();
    scene.environment = envMap;
    scene.environmentIntensity = 0.55;
    scene.add(new THREE.HemisphereLight(0xfffcf5, 0xd9d6cf, 1.35));
    const key = new THREE.DirectionalLight(0xfff6ea, 1.7);
    key.position.set(-2.2, 3.3, 4);
    const fill = new THREE.DirectionalLight(0xf5f4f0, 0.7);
    fill.position.set(2.5, 2.4, -2);
    scene.add(key, fill);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    renderer.toneMapping = THREE.ACESFilmicToneMapping;
    renderer.toneMappingExposure = 1.03;
    renderer.domElement.setAttribute("aria-hidden", "true");
    host.appendChild(renderer.domElement);
    const draw = () => {
      if (modelRef.current) modelRef.current.rotation.y = -THREE.MathUtils.degToRad(yawRef.current);
      renderer.render(scene, camera);
    };
    drawRef.current = draw;
    const resize = () => {
      const width = host.clientWidth, height = host.clientHeight;
      if (!width || !height) return;
      const halfHeight = Math.max(1.02, 0.44 * height / width);
      const halfWidth = halfHeight * width / height;
      camera.left = -halfWidth; camera.right = halfWidth;
      camera.bottom = -halfHeight; camera.top = halfHeight;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height);
      draw();
    };
    const observer = new ResizeObserver(resize);
    observer.observe(host);
    const contextLost = (event: Event) => { event.preventDefault(); setStatus("unavailable"); };
    renderer.domElement.addEventListener("webglcontextlost", contextLost);
    void new GLTFLoader().loadAsync(modelUrl).then(({ scene: model }) => {
      if (disposed) { disposeModel(model); return; }
      const normalized = fitModel(model);
      if (!normalized) {
        disposeModel(model);
        setStatus("unavailable");
        return;
      }
      modelRef.current = normalized;
      scene.add(normalized);
      resize();
      setStatus("ready");
    }).catch(() => { if (!disposed) setStatus("unavailable"); });

    return () => {
      disposed = true;
      observer.disconnect();
      renderer.domElement.removeEventListener("webglcontextlost", contextLost);
      if (modelRef.current) disposeModel(modelRef.current);
      modelRef.current = null;
      drawRef.current = () => {};
      envMap.dispose();
      pmrem.dispose();
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    };
  }, [modelUrl]);

  useEffect(() => {
    yawRef.current = yaw;
    drawRef.current();
  }, [yaw]);

  return (
    <div className="studio-mannequin">
      <div
        ref={hostRef}
        className="studio-mannequin__viewport"
        role="region"
        aria-label={t("mannequinLabel")}
        tabIndex={0}
        onPointerDown={(event) => {
          if (status !== "ready" || !event.isPrimary || event.button !== 0) return;
          dragRef.current = { id: event.pointerId, x: event.clientX, yaw };
          event.currentTarget.setPointerCapture(event.pointerId);
        }}
        onPointerMove={(event) => {
          const drag = dragRef.current;
          if (drag?.id === event.pointerId) onYawChange(drag.yaw + (event.clientX - drag.x) * 0.65);
        }}
        onLostPointerCapture={() => { dragRef.current = null; }}
        onKeyDown={(event) => {
          if (status !== "ready" || !["ArrowLeft", "ArrowRight", "Home"].includes(event.key)) return;
          event.preventDefault();
          onYawChange(event.key === "Home" ? 0 : yaw + (event.key === "ArrowLeft" ? -15 : 15));
        }}
      />
      <p role="status" className="studio-mannequin__status">
        {t(status === "ready" ? "mannequinHint" : status === "loading" ? "mannequinLoading" : "mannequinUnavailable")}
      </p>
    </div>
  );
}
