import { useEffect, useMemo, useRef } from 'react';
import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { useI18n } from '../i18n/useI18n';
import { buildFlightPath, type FlightPath3D } from '../utils/flight3d';

interface Flight3DProps {
  trace: Array<[number, number, number]>;
}

/** One loop of the ball-marker animation, seconds. */
const LOOP_SECONDS = 3;

function buildScene(container: HTMLDivElement, path: FlightPath3D): () => void {
  const renderer = new THREE.WebGLRenderer({ antialias: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(container.clientWidth || 1, container.clientHeight || 1);
  container.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0e1013);

  const camera = new THREE.PerspectiveCamera(
    50,
    (container.clientWidth || 1) / (container.clientHeight || 1),
    0.1,
    300
  );
  const focus = new THREE.Vector3(
    path.landing[0] / 2,
    Math.max(path.apex[1] / 2, 0.5),
    0
  );
  camera.position.set(focus.x - 9, 7.5, 10);
  camera.lookAt(focus);

  scene.add(new THREE.AmbientLight(0xffffff, 0.75));
  const sun = new THREE.DirectionalLight(0xffffff, 0.9);
  sun.position.set(-6, 12, 6);
  scene.add(sun);

  const grid = new THREE.GridHelper(60, 60, 0x2a2f36, 0x1a1e24);
  scene.add(grid);

  // Target line: straight from the tee to the landing downrange.
  const targetGeometry = new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(0, 0.01, 0),
    new THREE.Vector3(path.landing[0], 0.01, 0),
  ]);
  const targetLine = new THREE.Line(
    targetGeometry,
    new THREE.LineBasicMaterial({ color: 0x4a5560 })
  );
  scene.add(targetLine);

  // Flight path.
  const pathGeometry = new THREE.BufferGeometry().setFromPoints(
    path.points.map(([x, y, z]) => new THREE.Vector3(x, y, z))
  );
  const pathLine = new THREE.Line(
    pathGeometry,
    new THREE.LineBasicMaterial({ color: 0xffd400 })
  );
  scene.add(pathLine);

  const startMarker = new THREE.Mesh(
    new THREE.SphereGeometry(0.09, 16, 16),
    new THREE.MeshBasicMaterial({ color: 0x8b949e })
  );
  startMarker.position.set(...path.points[0]);
  scene.add(startMarker);

  const landingMarker = new THREE.Mesh(
    new THREE.SphereGeometry(0.14, 16, 16),
    new THREE.MeshBasicMaterial({ color: 0xff6b4a })
  );
  landingMarker.position.set(...path.landing);
  scene.add(landingMarker);

  // Ball marker looping along the path.
  const ball = new THREE.Mesh(
    new THREE.SphereGeometry(0.11, 16, 16),
    new THREE.MeshBasicMaterial({ color: 0xffffff })
  );
  scene.add(ball);

  const controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(focus);
  controls.enableDamping = true;
  controls.update();

  const observer = new ResizeObserver(() => {
    const width = container.clientWidth || 1;
    const height = container.clientHeight || 1;
    renderer.setSize(width, height);
    camera.aspect = width / height;
    camera.updateProjectionMatrix();
  });
  observer.observe(container);

  const segmentCount = path.points.length - 1;
  let frame = 0;
  const startedAt = performance.now();

  const animate = (now: number) => {
    const progress = ((now - startedAt) / 1000 / LOOP_SECONDS) % 1;
    const position = progress * segmentCount;
    const index = Math.min(Math.floor(position), segmentCount - 1);
    const blend = position - index;
    const from = path.points[index];
    const to = path.points[index + 1];
    ball.position.set(
      from[0] + (to[0] - from[0]) * blend,
      from[1] + (to[1] - from[1]) * blend,
      from[2] + (to[2] - from[2]) * blend
    );
    controls.update();
    renderer.render(scene, camera);
    frame = requestAnimationFrame(animate);
  };
  frame = requestAnimationFrame(animate);

  return () => {
    cancelAnimationFrame(frame);
    observer.disconnect();
    controls.dispose();
    scene.traverse((object) => {
      if (object instanceof THREE.Mesh || object instanceof THREE.Line) {
        object.geometry.dispose();
        const material = object.material;
        if (Array.isArray(material)) material.forEach((entry) => entry.dispose());
        else material.dispose();
      }
    });
    renderer.dispose();
    container.removeChild(renderer.domElement);
  };
}

/**
 * Three.js ball-flight scene (Phase 5): the persisted `trajectory_3d`
 * path over a ground grid, with orbit controls and a looping ball marker.
 * Loaded lazily so the kiosk only pays the Three.js bundle when the view
 * is opened.
 */
export default function Flight3D({ trace }: Flight3DProps) {
  const containerRef = useRef<HTMLDivElement>(null);
  const { t } = useI18n();
  // Memoized so a parent re-render never rebuilds the WebGL scene.
  const path = useMemo(() => buildFlightPath(trace), [trace]);

  useEffect(() => {
    const container = containerRef.current;
    if (!container || !path) return;
    return buildScene(container, path);
  }, [path]);

  return (
    <div ref={containerRef} className="flight3d__canvas" role="img" aria-label={t('flight3d.scene')} />
  );
}