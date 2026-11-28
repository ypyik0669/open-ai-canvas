import { icon } from './icons.js';

const clamp = (n, min, max) => Math.max(min, Math.min(max, n));
const rounded = (n) => Math.round(n * 100) / 100;
const radians = (n) => (n * Math.PI) / 180;
const degrees = (n) => (n * 180) / Math.PI;
const tones = ['#e59462', '#7ac0c4'];
const defaults = {
  actors: [
    { x: -0.85, z: 0.05 },
    { x: 0.85, z: -0.4 },
  ],
  yaw: 19,
  pitch: 8,
  distance: 5.7,
  fov: 35,
  targetX: 0,
  targetY: 1.02,
  targetZ: 0,
};
const ranges = {
  yaw: [-180, 180],
  pitch: [-24, 68],
  distance: [0.8, 16],
  fov: [5, 115],
  targetX: [-5, 5],
  targetY: [0.24, 3.4],
  targetZ: [-5, 5],
};
function sanitize(raw) {
  const rig = {
    actors: defaults.actors.map((actor, i) => {
      const a = raw?.actors?.[i];
      return Object.fromEntries(
        ['x', 'z'].map((k) => [k, Number.isFinite(a?.[k]) ? clamp(a[k], -4.5, 4.5) : actor[k]]),
      );
    }),
  };
  for (const [key, [min, max]] of Object.entries(ranges))
    rig[key] = Number.isFinite(raw?.[key]) ? clamp(raw[key], min, max) : defaults[key];
  return rig;
}
function geometrySize(ratio) {
  const [x, y] = String(ratio || '16:9')
    .split(':')
    .map(Number);
  return x > 0 && y > 0 ? clamp(x / y, 0.4, 3) : 16 / 9;
}
function field(key, title, min, max, step, unit) {
  return `<label class="fh-rig-control"><span>${title}<output data-value="${key}"></output></span><input type="range" data-rig="${key}" aria-label="${title}" min="${min}" max="${max}" step="${step}" data-unit="${unit}"></label>`;
}
function studioMarkup() {
  return `<div class="fh-rig"><div class="fh-rig-left"><section class="fh-viewfinder"><div class="fh-view-plate">
    <div class="fh-webgl"></div><div class="fh-gates"></div><div class="fh-actor-tags"><b data-tag="0">A</b><b data-tag="1">B</b></div>
    <span class="fh-monitor-id">CAM 01</span><small class="fh-monitor-readout"></small><div class="fh-webgl-fail" hidden><strong>3D 取景暂不可用</strong><p>请在支持 WebGL 2 的浏览器中启用硬件加速，再重试。你仍可在下方平面图调整走位并保存机位。</p><button type="button" class="fh-btn" data-stage="retry">重试 3D</button></div>
    </div></section><div class="fh-rig-legend"><span>拖动画面环绕机位，滚轮推拉</span><label><input type="checkbox" data-guide checked>取景辅助线</label></div>
    <section class="fh-planblock"><div class="fh-planinfo"><h3>走位平面图</h3><p>拖动 A / B 调整演员位置</p><span class="fh-plan-key"><i></i>机位与视角</span></div><canvas class="fh-floorplan" aria-label="走位平面图，可使用右侧演员位置滑块调整"></canvas></section></div>
    <div class="fh-rig-right"><div class="fh-rig-part"><h3>景别预设</h3><div class="fh-rig-presets"><button data-stage="wide">全景</button><button data-stage="medium">中景</button><button data-stage="shoulder">过肩</button></div></div>
    <div class="fh-rig-part"><h3>摄影机</h3>${field('yaw', '环绕角度', -180, 180, 1, '°')}${field('pitch', '俯仰角度', -24, 68, 1, '°')}${field('distance', '机位距离', 0.8, 16, 0.05, ' m')}${field('focal', '焦距', 14, 105, 1, ' mm')}${field('targetY', '取景中心高度', 0.24, 3.4, 0.02, ' m')}</div>
    <div class="fh-rig-part"><h3>演员走位</h3><div class="fh-actor-choices"><button data-actor="0">演员 A <span></span></button><button data-actor="1">演员 B <span></span></button></div>
    ${field('x', '左右位置', -4.5, 4.5, 0.05, ' m')}${field('z', '前后位置', -4.5, 4.5, 0.05, ' m')}<button type="button" class="fh-simple" data-stage="focus">${icon('focus', 15)}取景对准选中演员</button></div></div></div>
    <p class="fh-msg" role="status" hidden></p><footer class="fh-dlgfoot fh-rig-footer"><span>3D 预演</span><button class="fh-btn" data-stage="save">仅保存机位</button><button class="fh-btn primary" data-stage="capture">绑定取景图</button></footer>`;
}
function buildActor(T, color) {
  const human = new T.Group();
  const fabric = new T.MeshStandardMaterial({ color, roughness: 0.77, metalness: 0.05 });
  const joints = new T.MeshStandardMaterial({ color: 0x353a37, roughness: 0.65 });
  function oval(x, y, z, rx, ry, rz, material = fabric) {
    const mesh = new T.Mesh(new T.SphereGeometry(1, 24, 18), material);
    mesh.position.set(x, y, z);
    mesh.scale.set(rx, ry, rz);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    human.add(mesh);
    return mesh;
  }
  function limb(a, b, base, top, mat = fabric) {
    const pa = new T.Vector3(...a),
      pb = new T.Vector3(...b),
      axis = pb.clone().sub(pa);
    const mesh = new T.Mesh(new T.CylinderGeometry(top, base, axis.length(), 18), mat);
    mesh.position.copy(pa).lerp(pb, 0.5);
    mesh.quaternion.setFromUnitVectors(new T.Vector3(0, 1, 0), axis.normalize());
    mesh.castShadow = true;
    human.add(mesh);
  }
  oval(0, 1.59, 0, 0.119, 0.155, 0.105);
  oval(0, 1.57, 0.096, 0.039, 0.039, 0.038);
  limb([0, 1.34, 0], [0, 1.48, 0], 0.055, 0.056, joints);
  const torso = new T.Mesh(
    new T.LatheGeometry(
      [
        new T.Vector2(0.118, 0.91),
        new T.Vector2(0.14, 1.02),
        new T.Vector2(0.127, 1.11),
        new T.Vector2(0.179, 1.28),
        new T.Vector2(0.178, 1.355),
        new T.Vector2(0.11, 1.39),
      ],
      30,
    ),
    fabric,
  );
  torso.scale.z = 0.68;
  torso.castShadow = true;
  human.add(torso);
  oval(0, 0.89, 0, 0.152, 0.105, 0.103);
  for (const sign of [-1, 1]) {
    const shoulder = [sign * 0.177, 1.32, 0],
      elbow = [sign * 0.235, 1.06, sign * 0.014],
      wrist = [sign * 0.248, 0.842, 0.045];
    oval(...shoulder, 0.082, 0.083, 0.075);
    limb(shoulder, elbow, 0.065, 0.05);
    oval(...elbow, 0.045, 0.046, 0.045, joints);
    limb(elbow, wrist, 0.051, 0.034);
    oval(wrist[0], wrist[1] - 0.047, wrist[2], 0.044, 0.072, 0.035);
    const hip = [sign * 0.092, 0.86, 0],
      knee = [sign * 0.103, 0.486, sign * 0.017 + 0.018],
      ankle = [sign * 0.113, 0.11, -sign * 0.035];
    limb(hip, knee, 0.085, 0.055);
    oval(...knee, 0.059, 0.056, 0.059, joints);
    limb(knee, ankle, 0.063, 0.044);
    oval(ankle[0], 0.056, ankle[2] + 0.047, 0.06, 0.058, 0.115, joints);
  }
  return human;
}
function buildSet(T) {
  const scene = new T.Scene();
  scene.background = new T.Color(0x363d39);
  scene.fog = new T.FogExp2(0x637065, 0.035);
  const env = new T.Group();
  scene.add(env);
  const plane = new T.Mesh(
    new T.PlaneGeometry(80, 80),
    new T.MeshStandardMaterial({ color: 0x596359, roughness: 0.95 }),
  );
  plane.rotation.x = -Math.PI / 2;
  plane.receiveShadow = true;
  env.add(plane);
  const grid = new T.GridHelper(34, 34, 0x929b88, 0x74816e);
  grid.position.y = 0.004;
  grid.material.transparent = true;
  grid.material.opacity = 0.25;
  env.add(grid);
  function box(x, y, z, w, h, d, color) {
    const m = new T.Mesh(new T.BoxGeometry(w, h, d), new T.MeshStandardMaterial({ color, roughness: 0.84 }));
    m.position.set(x, y, z);
    m.castShadow = true;
    m.receiveShadow = true;
    env.add(m);
    return m;
  }
  box(-2.7, 1.8, -5.7, 5.8, 3.6, 0.18, 0x5a655b);
  box(3.6, 1.33, -6, 5.8, 2.66, 0.18, 0x819083);
  for (let i = 0; i < 8; i++) box(-5.7 + i * 0.26, 1.8, -5.47, 0.092, 3.6, 0.13, 0x424e46);
  box(-3.8, 0.32, -2, 0.85, 0.64, 0.8, 0x848f7d);
  box(-3.52, 0.79, -2.12, 0.5, 0.3, 0.54, 0x667565);
  box(3.3, 0.24, -3, 1.45, 0.48, 0.65, 0x879180);
  scene.add(new T.HemisphereLight(0xf2eee0, 0x655c4a, 1.9));
  const key = new T.DirectionalLight(0xffe3b8, 3.35);
  key.position.set(-3, 6, 4);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.normalBias = 0.022;
  Object.assign(key.shadow.camera, { left: -7, right: 7, top: 7, bottom: -7, near: 0.1, far: 20 });
  key.shadow.camera.updateProjectionMatrix();
  scene.add(key);
  const rim = new T.DirectionalLight(0xb7d9dc, 2);
  rim.position.set(3.5, 4.1, -3.3);
  scene.add(rim);
  const actors = tones.map((c) => buildActor(T, c));
  actors.forEach((a) => scene.add(a));
  return { scene, actors };
}
export async function openCameraStage({ showModal, closeModal, shot, ratio, api, onSave, setBusy }) {
  const d = showModal('3D 机位预演 · ' + (shot.title || '镜头'), studioMarkup(), 'fh-rig-dialog');
  const $ = (q) => d.querySelector(q),
    rig = sanitize(shot.stage),
    aspect = geometrySize(ratio);
  const filmHeight = 35 / Math.max(aspect, 1),
    plate = $('.fh-view-plate'),
    floor = $('.fh-floorplan'),
    webgl = $('.fh-webgl'),
    capture = $('[data-stage=capture]');
  const meas = (mm) => degrees(2 * Math.atan(filmHeight / (2 * mm)));
  const lens = () => filmHeight / (2 * Math.tan(radians(rig.fov) * 0.5));
  const yawAngle = () => radians(rig.yaw),
    pitchAngle = () => radians(rig.pitch);
  const cameraPos = () => ({
    x: rig.targetX + rig.distance * Math.cos(pitchAngle()) * Math.sin(yawAngle()),
    y: Math.max(0.1, rig.targetY + rig.distance * Math.sin(pitchAngle())),
    z: rig.targetZ + rig.distance * Math.cos(pitchAngle()) * Math.cos(yawAngle()),
  });
  plate.style.setProperty('--rig-aspect', String(aspect));
  plate.style.width = `min(100%, ${(42 * aspect).toFixed(2)}dvh)`;
  let active = 0,
    T,
    renderer,
    scene,
    camera,
    actors,
    observer,
    disposed = false,
    hold = false,
    initPending = false,
    planeDrag = null,
    pan = null,
    frame = 0,
    widthDrawn = 0,
    heightDrawn = 0;
  const listen = new AbortController(),
    signal = listen.signal;
  const note = (m, issue = false) => {
    const n = $('.fh-msg');
    n.textContent = m;
    n.hidden = !m;
    n.classList.toggle('issue', issue);
  };
  function sizePlan() {
    const w = floor.clientWidth || 240,
      h = floor.clientHeight || 136;
    const cp = cameraPos(),
      spanX = Math.max(14, 2 * Math.abs(cp.x) + 1),
      spanZ = Math.max(11.8, 2 * Math.abs(cp.z) + 1);
    return { w, h, s: Math.min((w - 10) / spanX, (h - 10) / spanZ) };
  }
  function projectPlan(x, z) {
    const { w, h, s } = sizePlan();
    return { x: w / 2 + x * s, y: h / 2 + z * s };
  }
  function positionPlan(x, y) {
    const { w, h, s } = sizePlan();
    return { x: rounded(clamp((x - w / 2) / s, -4.5, 4.5)), z: rounded(clamp((y - h / 2) / s, -4.5, 4.5)) };
  }
  function drawPlan() {
    const { w, h, s } = sizePlan(),
      dpr = Math.min(2, devicePixelRatio || 1);
    if (floor.width !== Math.round(w * dpr) || floor.height !== Math.round(h * dpr)) {
      floor.width = Math.round(w * dpr);
      floor.height = Math.round(h * dpr);
    }
    const ctx = floor.getContext('2d');
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = '#1c241c';
    ctx.fillRect(0, 0, w, h);
    const origin = projectPlan(0, 0);
    ctx.lineWidth = 1;
    for (let i = -20; i <= 20; i++) {
      ctx.strokeStyle = i % 5 ? '#30392d' : '#414a3b';
      ctx.beginPath();
      ctx.moveTo(origin.x + i * s, 0);
      ctx.lineTo(origin.x + i * s, h);
      ctx.moveTo(0, origin.y + i * s);
      ctx.lineTo(w, origin.y + i * s);
      ctx.stroke();
    }
    const cp = cameraPos(),
      a = projectPlan(cp.x, cp.z),
      c = projectPlan(rig.targetX, rig.targetZ);
    const ang = Math.atan2(c.y - a.y, c.x - a.x),
      half = Math.atan(Math.tan(radians(rig.fov) / 2) * aspect),
      far = Math.max(3, rig.distance + 1.5) * s;
    ctx.beginPath();
    ctx.moveTo(a.x, a.y);
    ctx.lineTo(a.x + Math.cos(ang - half) * far, a.y + Math.sin(ang - half) * far);
    ctx.lineTo(a.x + Math.cos(ang + half) * far, a.y + Math.sin(ang + half) * far);
    ctx.closePath();
    ctx.fillStyle = '#cae69a22';
    ctx.strokeStyle = '#bece9a88';
    ctx.fill();
    ctx.stroke();
    ctx.save();
    ctx.translate(a.x, a.y);
    ctx.rotate(ang);
    ctx.fillStyle = '#d3fa68';
    ctx.beginPath();
    ctx.moveTo(6, 0);
    ctx.lineTo(-4, -4);
    ctx.lineTo(-4, 4);
    ctx.closePath();
    ctx.fill();
    ctx.restore();
    rig.actors.forEach((a, i) => {
      const at = projectPlan(a.x, a.z);
      ctx.beginPath();
      ctx.arc(at.x, at.y, i === active ? 8 : 7, 0, Math.PI * 2);
      ctx.fillStyle = tones[i];
      ctx.fill();
      if (i === active) {
        ctx.strokeStyle = '#f5f3df';
        ctx.lineWidth = 1.4;
        ctx.stroke();
      }
      ctx.fillStyle = '#171c17';
      ctx.font = 'bold 9px system-ui';
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(i ? 'B' : 'A', at.x, at.y + 0.5);
    });
  }
  function render() {
    if (disposed) return;
    drawPlan();
    d.querySelectorAll('[data-rig]').forEach((input) => {
      const k = input.dataset.rig,
        val = k === 'focal' ? Math.round(lens()) : k === 'x' || k === 'z' ? rig.actors[active][k] : rig[k];
      input.value = String(val);
      $('[data-value="' + k + '"]').textContent =
        (input.step === '1' ? Math.round(val) : rounded(val)) + input.dataset.unit;
    });
    $('.fh-monitor-readout').textContent = Math.round(lens()) + ' mm　 /　' + (ratio || '16:9');
    d.querySelectorAll('[data-actor]').forEach((b, i) => {
      b.classList.toggle('selected', i === active);
      b.setAttribute('aria-pressed', String(i === active));
      b.querySelector('span').textContent = '';
    });
    d.querySelectorAll('[data-tag]').forEach((b) => (b.hidden = true));
    if (!renderer || !camera || !scene) return;
    const w = plate.clientWidth,
      h = plate.clientHeight;
    if (!w || !h) return;
    if (widthDrawn !== w || heightDrawn !== h) {
      renderer.setSize(w, h, false);
      widthDrawn = w;
      heightDrawn = h;
    }
    camera.aspect = aspect;
    camera.fov = rig.fov;
    camera.updateProjectionMatrix();
    const cp = cameraPos();
    camera.position.set(cp.x, cp.y, cp.z);
    camera.lookAt(rig.targetX, rig.targetY, rig.targetZ);
    camera.updateMatrixWorld();
    const tagsEnabled = $('[data-guide]').checked;
    for (let i = 0; i < 2; i++) {
      const a = rig.actors[i],
        other = rig.actors[1 - i],
        obj = actors[i];
      obj.position.set(a.x, 0, a.z);
      obj.rotation.y = Math.atan2(other.x - a.x, other.z - a.z);
      const head = new T.Vector3(a.x, 1.82, a.z).project(camera),
        chest = new T.Vector3(a.x, 1.1, a.z).project(camera),
        inside = Math.abs(chest.x) < 1 && Math.abs(chest.y) < 1 && Math.abs(chest.z) < 1;
      $('[data-actor="' + i + '"] span').textContent = inside ? '画内' : '画外';
      const tag = $('[data-tag="' + i + '"]');
      tag.hidden = !tagsEnabled || Math.abs(head.x) > 1 || Math.abs(head.y) > 1 || Math.abs(head.z) > 1;
      if (!tag.hidden) {
        tag.style.left = ((head.x + 1) / 2) * 100 + '%';
        tag.style.top = ((1 - head.y) / 2) * 100 + '%';
      }
    }
    renderer.render(scene, camera);
  }
  function drawSoon() {
    if (!frame && !disposed)
      frame = requestAnimationFrame(() => {
        frame = 0;
        render();
      });
  }
  function preset(name) {
    const a = rig.actors[active],
      b = rig.actors[1 - active],
      dx = b.x - a.x,
      dz = b.z - a.z,
      span = Math.max(0.3, Math.hypot(dx, dz));
    if (name === 'wide') {
      rig.targetX = (a.x + b.x) / 2;
      rig.targetZ = (a.z + b.z) / 2;
      rig.targetY = 0.97;
      rig.yaw = 19;
      rig.pitch = 8;
      rig.distance = clamp(3.4 + span * 1.3, 4.6, 14);
      rig.fov = clamp(meas(28), 5, 115);
    } else if (name === 'medium') {
      rig.targetX = a.x;
      rig.targetZ = a.z;
      rig.targetY = 1.21;
      rig.yaw = 23;
      rig.pitch = 3;
      rig.distance = 3.6;
      rig.fov = clamp(meas(43), 5, 115);
    } else {
      rig.targetX = b.x;
      rig.targetZ = b.z;
      rig.targetY = 1.4;
      rig.yaw = clamp(degrees(Math.atan2(-dx, -dz)) - 9, -180, 180);
      rig.pitch = 3;
      rig.distance = clamp(span + 1.0, 1.7, 13);
      rig.fov = clamp(meas(36), 5, 115);
    }
    drawSoon();
  }
  function disposeScene() {
    if (scene) {
      const geometry = new Set(),
        materials = new Set();
      scene.traverse((n) => {
        if (n.geometry) geometry.add(n.geometry);
        if (n.material)
          (Array.isArray(n.material) ? n.material : [n.material]).forEach((m) => materials.add(m));
      });
      geometry.forEach((g) => g.dispose());
      materials.forEach((m) => m.dispose());
    }
    if (renderer) {
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    }
    renderer = scene = camera = actors = null;
    widthDrawn = heightDrawn = 0;
  }
  function clean() {
    if (disposed) return;
    disposed = true;
    cancelAnimationFrame(frame);
    listen.abort();
    observer?.disconnect();
    disposeScene();
  }
  d.addEventListener('close', clean, { once: true });
  async function initialize() {
    if (initPending || disposed) return;
    initPending = true;
    capture.disabled = true;
    $('.fh-webgl-fail').hidden = true;
    try {
      T = await import('./vendor/three.module.min.js');
      if (disposed || !d.isConnected) return;
      disposeScene();
      renderer = new T.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true, alpha: false });
      renderer.shadowMap.enabled = true;
      renderer.shadowMap.type = T.PCFSoftShadowMap;
      renderer.setPixelRatio(Math.min(devicePixelRatio || 1, 1.7));
      renderer.outputColorSpace = T.SRGBColorSpace;
      renderer.toneMapping = T.ACESFilmicToneMapping;
      renderer.toneMappingExposure = 1.06;
      const built = buildSet(T);
      scene = built.scene;
      actors = built.actors;
      camera = new T.PerspectiveCamera(rig.fov, aspect, 0.06, 130);
      webgl.replaceChildren(renderer.domElement);
      renderer.domElement.addEventListener(
        'webglcontextlost',
        (e) => {
          if (disposed || !d.isConnected) return;
          e.preventDefault();
          capture.disabled = true;
          $('.fh-webgl-fail').hidden = false;
        },
        { signal },
      );
      capture.disabled = false;
      render();
    } catch {
      if (!disposed) {
        disposeScene();
        $('.fh-webgl-fail').hidden = false;
        capture.disabled = true;
        drawSoon();
      }
    } finally {
      initPending = false;
    }
  }
  floor.addEventListener(
    'pointerdown',
    (e) => {
      if (hold) return;
      const r = floor.getBoundingClientRect(),
        x = e.clientX - r.left,
        y = e.clientY - r.top;
      const proximity = rig.actors.map((a) => {
        const p = projectPlan(a.x, a.z);
        return Math.hypot(p.x - x, p.y - y);
      });
      const i = proximity[1] < proximity[0] ? 1 : 0;
      if (proximity[i] > 19) return;
      active = i;
      planeDrag = e.pointerId;
      floor.setPointerCapture(e.pointerId);
      drawSoon();
    },
    { signal },
  );
  floor.addEventListener(
    'pointermove',
    (e) => {
      if (planeDrag !== e.pointerId || hold) return;
      const r = floor.getBoundingClientRect();
      rig.actors[active] = positionPlan(e.clientX - r.left, e.clientY - r.top);
      drawSoon();
    },
    { signal },
  );
  const endFloor = () => {
    planeDrag = null;
  };
  floor.addEventListener('pointerup', endFloor, { signal });
  floor.addEventListener('pointercancel', endFloor, { signal });
  plate.addEventListener(
    'pointerdown',
    (e) => {
      if (hold || !renderer || e.target.closest('button')) return;
      pan = { id: e.pointerId, x: e.clientX, y: e.clientY, yaw: rig.yaw, pitch: rig.pitch };
      plate.setPointerCapture(e.pointerId);
    },
    { signal },
  );
  plate.addEventListener(
    'pointermove',
    (e) => {
      if (!pan || pan.id !== e.pointerId || hold) return;
      rig.yaw = ((pan.yaw - (e.clientX - pan.x) * 0.35 + 540) % 360) - 180;
      rig.pitch = clamp(pan.pitch + (e.clientY - pan.y) * 0.2, -24, 68);
      drawSoon();
    },
    { signal },
  );
  const endPan = () => {
    pan = null;
  };
  plate.addEventListener('pointerup', endPan, { signal });
  plate.addEventListener('pointercancel', endPan, { signal });
  plate.addEventListener(
    'wheel',
    (e) => {
      if (hold || !renderer) return;
      e.preventDefault();
      rig.distance = clamp(rig.distance * Math.exp(clamp(e.deltaY, -200, 200) * 0.0015), 0.8, 16);
      drawSoon();
    },
    { signal, passive: false },
  );
  d.addEventListener(
    'input',
    (e) => {
      if (hold) return;
      const k = e.target.dataset.rig;
      if (k) {
        const val = Number(e.target.value);
        if (k === 'x' || k === 'z') rig.actors[active][k] = val;
        else if (k === 'focal') rig.fov = clamp(meas(val), 5, 115);
        else rig[k] = val;
        drawSoon();
      } else if (e.target.matches('[data-guide]')) {
        $('.fh-gates').hidden = !e.target.checked;
        drawSoon();
      }
    },
    { signal },
  );
  async function snapshot() {
    if (!renderer || capture.disabled) throw Error('需要可用的 WebGL 取景才能绑定画面。');
    render();
    const w = aspect >= 1 ? 1280 : Math.round(1280 * aspect),
      h = aspect >= 1 ? Math.round(1280 / aspect) : 1280;
    const dpr = renderer.getPixelRatio();
    let blob;
    try {
      renderer.setPixelRatio(1);
      renderer.setSize(w, h, false);
      renderer.render(scene, camera);
      blob = await new Promise((resolve) => renderer.domElement.toBlob(resolve, 'image/png'));
    } finally {
      if (renderer) {
        renderer.setPixelRatio(dpr);
        widthDrawn = heightDrawn = 0;
        render();
      }
    }
    if (!blob) throw Error('浏览器没有生成取景图。');
    const fd = new FormData();
    fd.append('file', blob, (shot.title || '镜头') + ' · 机位预演.png');
    return api('/api/assets', { method: 'POST', body: fd });
  }
  async function save(withImage) {
    if (hold) return;
    hold = true;
    setBusy(true);
    $('.fh-rig').inert = true;
    $('.fh-rig-footer').inert = true;
    note(withImage ? '正在保存取景图…' : '正在保存机位…');
    try {
      const asset = withImage ? await snapshot() : null;
      await onSave(sanitize(rig), asset);
      closeModal();
    } catch (e) {
      note(e.message || '机位未能保存。', true);
    } finally {
      hold = false;
      setBusy(false);
      if (d.isConnected) {
        $('.fh-rig').inert = false;
        $('.fh-rig-footer').inert = false;
      }
    }
  }
  d.addEventListener(
    'click',
    (e) => {
      if (hold) return;
      const el = e.target.closest('[data-actor],[data-stage]');
      if (!el) return;
      if (el.hasAttribute('data-actor')) {
        active = Number(el.dataset.actor);
        drawSoon();
        return;
      }
      const action = el.dataset.stage;
      if (['wide', 'medium', 'shoulder'].includes(action)) preset(action);
      if (action === 'focus') {
        rig.targetX = rig.actors[active].x;
        rig.targetZ = rig.actors[active].z;
        rig.targetY = 1.24;
        drawSoon();
      }
      if (action === 'retry') initialize();
      if (action === 'save' || action === 'capture') save(action === 'capture');
    },
    { signal },
  );
  observer = new ResizeObserver(drawSoon);
  observer.observe(plate);
  observer.observe(floor);
  render();
  initialize();
  return clean;
}
