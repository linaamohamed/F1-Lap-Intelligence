/* F1 Lap Intelligence — real-time 3D intro (Three.js r160, MIT).
 * Night circuit: start/finish straight with grid + light gantry, grandstands full of animated fans,
 * floodlights, a hairpin with kerbs and gravel where the car drifts (tyre smoke + skid marks),
 * cinematic camera shots and bloom lighting. Loaded as an ES module by f1fx.js; the "__X__"
 * specifiers are replaced at load time with blob URLs of the vendored three.js files.
 */
import * as THREE from "__THREE__";
import { EffectComposer } from "__EffectComposer__";
import { RenderPass } from "__RenderPass__";
import { UnrealBloomPass } from "__UnrealBloomPass__";
import { OutputPass } from "__OutputPass__";

export function webglOK() {
  try { const c = document.createElement("canvas"); return !!c.getContext("webgl2"); } catch (e) { return false; }
}

/* ------------------------------------------------------------------ track geometry */
const TW = 14;                 // track width (m)
const R = 22;                  // hairpin radius
const HP_Z = -86;              // z where the hairpin starts
const CX = R;                  // hairpin centre x
const Z0 = 70;                 // start of the main straight
const LEN_A = Z0 - HP_Z;       // straight length
const ARC = Math.PI * R;
const LEN = 2 * LEN_A + ARC;
const GRID_Z = 10, LINE_Z = 0;
const S0 = Z0 - GRID_Z;        // car start distance along the path

function pathAt(s, out) {
  const o = out || { x: 0, z: 0, dx: 0, dz: -1 };
  if (s <= LEN_A) { o.x = 0; o.z = Z0 - s; o.dx = 0; o.dz = -1; }
  else if (s <= LEN_A + ARC) {
    const f = Math.PI + (s - LEN_A) / R;
    o.x = CX + R * Math.cos(f); o.z = HP_Z + R * Math.sin(f); o.dx = -Math.sin(f); o.dz = Math.cos(f);
  } else { o.x = 2 * R; o.z = HP_Z + (s - LEN_A - ARC); o.dx = 0; o.dz = 1; }
  return o;
}

const clamp = (v, a, b) => Math.max(a, Math.min(b, v));
const ease = x => x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
const lerp = (a, b, k) => a + (b - a) * k;
function rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

function canvasTex(w, h, draw, repeat) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c);
  t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8;
  if (repeat) { t.wrapS = t.wrapT = THREE.RepeatWrapping; }
  return t;
}

/* ribbon along the path between lateral offsets a..b (metres, + = right of travel) */
function ribbon(s0, s1, a, b, y, vScale) {
  const n = Math.max(2, Math.ceil((s1 - s0) / 1.0));
  const pos = [], uv = [], idx = [], p = {};
  for (let i = 0; i <= n; i++) {
    const s = s0 + (s1 - s0) * i / n; pathAt(s, p);
    const nx = -p.dz, nz = p.dx;           // right-hand normal
    pos.push(p.x + nx * a, y, p.z + nz * a, p.x + nx * b, y, p.z + nz * b);
    uv.push(0, s / vScale, 1, s / vScale);
    if (i < n) { const k = i * 2; idx.push(k, k + 1, k + 2, k + 1, k + 3, k + 2); }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  g.setIndex(idx); g.computeVertexNormals();
  return g;
}

/* ================================================================== the scene */
export function createIntro3D(canvas) {
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 0.95;
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;

  const scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x0a0710, 0.0048);
  const camera = new THREE.PerspectiveCamera(48, 1, 0.1, 1500);
  const disposables = [];
  const keep = o => { disposables.push(o); return o; };

  /* ---------- sky dome + stars ---------- */
  const sky = new THREE.Mesh(new THREE.SphereGeometry(900, 32, 16), new THREE.ShaderMaterial({
    side: THREE.BackSide, depthWrite: false, fog: false,
    vertexShader: "varying vec3 vP; void main(){ vP = normalize(position); gl_Position = projectionMatrix*modelViewMatrix*vec4(position,1.); }",
    fragmentShader: "varying vec3 vP; void main(){ float h = clamp(vP.y,0.,1.);" +
      "vec3 top = vec3(0.012,0.012,0.03); vec3 hor = vec3(0.16,0.035,0.05);" +
      "vec3 c = mix(hor, top, pow(h,0.45)); c += vec3(0.25,0.02,0.02)*exp(-h*14.)*0.6; gl_FragColor = vec4(c,1.); }"
  }));
  scene.add(sky);
  {
    const r = rng(11), n = 1400, p = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) {
      const th = r() * Math.PI * 2, ph = Math.acos(1 - r() * 0.9);
      p[i * 3] = 850 * Math.sin(ph) * Math.cos(th); p[i * 3 + 1] = 850 * Math.cos(ph) + 40; p[i * 3 + 2] = 850 * Math.sin(ph) * Math.sin(th);
    }
    const g = new THREE.BufferGeometry(); g.setAttribute("position", new THREE.BufferAttribute(p, 3));
    scene.add(new THREE.Points(g, new THREE.PointsMaterial({ color: 0xffffff, size: 1.6, sizeAttenuation: false, fog: false, transparent: true, opacity: 0.8 })));
  }

  /* ---------- lights ---------- */
  scene.add(new THREE.HemisphereLight(0x6a78a8, 0x140a08, 0.55));
  scene.add(new THREE.AmbientLight(0x221822, 0.6));
  const moon = new THREE.DirectionalLight(0x9fb4ff, 0.35); moon.position.set(-80, 120, 60); scene.add(moon);
  function spot(x, y, z, tx, tz, intensity, shadow) {
    const L = new THREE.SpotLight(0xfff1e0, intensity, 260, Math.PI / 4.2, 0.55, 1.15);
    L.position.set(x, y, z); L.target.position.set(tx, 0, tz);
    if (shadow) { L.castShadow = true; L.shadow.mapSize.set(1024, 1024); L.shadow.bias = -0.0004; L.shadow.camera.near = 10; L.shadow.camera.far = 200; }
    scene.add(L, L.target); return L;
  }
  spot(-30, 46, 22, 0, 2, 1300, true);         // grid
  spot(30, 46, -30, 6, -46, 800, false);      // straight
  spot(-10, 50, -108, CX, -98, 800, true);    // hairpin
  spot(70, 44, -60, 2 * R, -40, 700, false);  // back straight
  const gantryGlow = new THREE.PointLight(0xff1a00, 0, 34, 1.6); gantryGlow.position.set(0, 6.4, LINE_Z + 2); scene.add(gantryGlow);

  /* ---------- ground, gravel, track ---------- */
  const grassTex = canvasTex(256, 256, (g, w, h) => {
    g.fillStyle = "#0d1a10"; g.fillRect(0, 0, w, h); const r = rng(3);
    for (let i = 0; i < 5000; i++) { g.fillStyle = `rgba(${20 + r() * 30},${40 + r() * 40},${20 + r() * 20},.5)`; g.fillRect(r() * w, r() * h, 1.5, 1.5); }
  }, true);
  grassTex.repeat.set(160, 160);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(1600, 1600), new THREE.MeshStandardMaterial({ map: grassTex, roughness: 1 }));
  ground.rotation.x = -Math.PI / 2; ground.receiveShadow = true; scene.add(ground);

  const gravelTex = canvasTex(256, 256, (g, w, h) => {
    g.fillStyle = "#4a4032"; g.fillRect(0, 0, w, h); const r = rng(5);
    for (let i = 0; i < 9000; i++) { const v = 50 + r() * 70; g.fillStyle = `rgb(${v},${v * .9},${v * .72})`; g.fillRect(r() * w, r() * h, 2, 2); }
  }, true);
  gravelTex.repeat.set(1, 6);
  const gravelMat = new THREE.MeshStandardMaterial({ map: gravelTex, roughness: 1 });
  const gravel = new THREE.Mesh(ribbon(LEN_A - 30, LEN_A + ARC + 30, -TW / 2 - 24, -TW / 2 - 1.3, 0.012, 6), gravelMat);
  gravel.receiveShadow = true; scene.add(gravel);

  const asphaltTex = canvasTex(512, 512, (g, w, h) => {
    g.fillStyle = "#3a3a42"; g.fillRect(0, 0, w, h); const r = rng(9);
    for (let i = 0; i < 26000; i++) { const v = 30 + r() * 60; g.fillStyle = `rgba(${v},${v},${v + 6},.55)`; g.fillRect(r() * w, r() * h, 1.6, 1.6); }
    const gr = g.createLinearGradient(0, 0, w, 0);            // darker rubbered racing line
    gr.addColorStop(0, "rgba(0,0,0,0)"); gr.addColorStop(.42, "rgba(0,0,0,.28)"); gr.addColorStop(.58, "rgba(0,0,0,.28)"); gr.addColorStop(1, "rgba(0,0,0,0)");
    g.fillStyle = gr; g.fillRect(0, 0, w, h);
  }, true);
  const asphalt = new THREE.MeshStandardMaterial({ map: asphaltTex, roughness: 0.78, metalness: 0.05, color: 0x9a9aa2 });
  const track = new THREE.Mesh(ribbon(0, LEN, -TW / 2, TW / 2, 0.02, 9), asphalt);
  track.receiveShadow = true; scene.add(track);

  const lineMat = new THREE.MeshStandardMaterial({ color: 0xcfcfcf, roughness: 0.7 });
  [[-TW / 2 + 0.25, -TW / 2 + 0.5], [TW / 2 - 0.5, TW / 2 - 0.25]].forEach(([a, b]) => {
    const m = new THREE.Mesh(ribbon(0, LEN, a, b, 0.03, 9), lineMat); m.receiveShadow = true; scene.add(m);
  });

  const kerbTex = canvasTex(64, 128, (g, w, h) => { g.fillStyle = "#c80500"; g.fillRect(0, 0, w, h); g.fillStyle = "#d4d4d4"; g.fillRect(0, 0, w, h / 2); }, true);
  const kerbMat = new THREE.MeshStandardMaterial({ map: kerbTex, roughness: 0.75 });
  [[-TW / 2 - 1.3, -TW / 2], [TW / 2, TW / 2 + 1.0]].forEach(([a, b]) => {
    const k = new THREE.Mesh(ribbon(LEN_A - 18, LEN_A + ARC + 18, a, b, 0.05, 2.6), kerbMat); k.receiveShadow = true; scene.add(k);
  });
  [[-TW / 2 - 1.1, -TW / 2], [TW / 2, TW / 2 + 1.1]].forEach(([a, b]) => scene.add(new THREE.Mesh(ribbon(S0 - 18, S0 + 6, a, b, 0.05, 2.6), kerbMat)));

  // start/finish: white line + painted chequered band, grid boxes
  const cheq = canvasTex(256, 32, (g, w, h) => { for (let i = 0; i < 16; i++) for (let j = 0; j < 2; j++) { g.fillStyle = (i + j) % 2 ? "#111" : "#eee"; g.fillRect(i * 16, j * 16, 16, 16); } });
  const band = new THREE.Mesh(new THREE.PlaneGeometry(TW, 1.6), new THREE.MeshStandardMaterial({ map: cheq, roughness: 0.6 }));
  band.rotation.x = -Math.PI / 2; band.position.set(0, 0.035, LINE_Z - 1.4); scene.add(band);
  const sline = new THREE.Mesh(new THREE.PlaneGeometry(TW, 0.45), lineMat); sline.rotation.x = -Math.PI / 2; sline.position.set(0, 0.036, LINE_Z); scene.add(sline);
  for (let i = 0; i < 8; i++) {
    const gx = i % 2 ? 3.3 : -0.1, gz = GRID_Z - 1.9 + i * 8;
    const box = new THREE.Group();
    const a = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 0.22), lineMat); a.rotation.x = -Math.PI / 2;
    const b1 = new THREE.Mesh(new THREE.PlaneGeometry(0.22, 1.2), lineMat); b1.rotation.x = -Math.PI / 2; b1.position.set(-1.0, 0, 0.6);
    const b2 = b1.clone(); b2.position.x = 1.0;
    box.add(a, b1, b2); box.position.set(gx - (i === 0 ? 0 : 0), 0.036, gz); scene.add(box);
  }

  /* ---------- barriers, tyre walls, catch-fence posts ---------- */
  const armco = new THREE.MeshStandardMaterial({ color: 0xbfc3cc, metalness: 0.7, roughness: 0.35 });
  const wallRed = new THREE.MeshStandardMaterial({ color: 0xc30500, roughness: 0.6 });
  const wallWhite = new THREE.MeshStandardMaterial({ color: 0xe8e8ec, roughness: 0.6 });
  [[-TW / 2 - 2.2], [TW / 2 + 2.2]].forEach(([x]) => {
    const rail = new THREE.Mesh(new THREE.BoxGeometry(0.15, 0.32, LEN_A - 24), armco);
    rail.position.set(x, 0.62, Z0 - (LEN_A - 24) / 2); rail.castShadow = true; scene.add(rail);
    const wall = new THREE.Mesh(new THREE.BoxGeometry(0.4, 1.0, LEN_A - 24), new THREE.MeshStandardMaterial({ color: 0x3a3a44, roughness: 0.9 }));
    wall.position.set(x + Math.sign(x) * 0.35, 0.5, Z0 - (LEN_A - 24) / 2); scene.add(wall);
  });
  { // TecPro blocks around the hairpin (outside, behind the gravel)
    const p = {}, geo = new THREE.BoxGeometry(1.0, 1.0, 1.9);
    for (let s = LEN_A - 24, i = 0; s < LEN_A + ARC + 24; s += 2.0, i++) {
      pathAt(s, p); const off = -TW / 2 - 25.5; const nx = -p.dz, nz = p.dx;
      const m = new THREE.Mesh(geo, i % 2 ? wallRed : wallWhite);
      m.position.set(p.x + nx * off, 0.5, p.z + nz * off); m.rotation.y = Math.atan2(p.dx, p.dz); m.castShadow = true; m.receiveShadow = true; scene.add(m);
    }
  }

  /* ---------- floodlight towers (bloom does the glow) ---------- */
  const lampMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(5, 4.6, 4), toneMapped: false });
  const poleMat = new THREE.MeshStandardMaterial({ color: 0x24242c, metalness: 0.6, roughness: 0.5 });
  const towers = [[-26, 30], [-26, -20], [18, 40], [18, -10], [-20, -70], [CX, -150], [-12, -140], [56, -140], [70, -70], [70, 10], [62, 60], [-26, 75]];
  towers.forEach(([x, z]) => {
    const pole = new THREE.Mesh(new THREE.CylinderGeometry(0.25, 0.4, 32, 8), poleMat); pole.position.set(x, 16, z); scene.add(pole);
    const head = new THREE.Group();
    const frame = new THREE.Mesh(new THREE.BoxGeometry(5.4, 2.4, 0.4), poleMat); head.add(frame);
    for (let i = 0; i < 4; i++) for (let j = 0; j < 2; j++) {
      const l = new THREE.Mesh(new THREE.PlaneGeometry(1.05, 0.8), lampMat); l.position.set(-1.9 + i * 1.27, -0.55 + j * 1.1, 0.21); head.add(l);
    }
    head.position.set(x, 32.5, z); head.lookAt(x * 0.2 + CX * 0.2, 0, z * 0.6 - 20); scene.add(head);
  });

  /* ---------- distant city skyline ---------- */
  {
    const winTex = canvasTex(64, 128, (g, w, h) => {
      g.fillStyle = "#07070b"; g.fillRect(0, 0, w, h); const r = rng(21);
      for (let y = 4; y < h; y += 8) for (let x = 4; x < w; x += 8) if (r() < 0.33) { g.fillStyle = r() < 0.75 ? "#ffcf8a" : "#9ec2ff"; g.fillRect(x, y, 4, 4); }
    }, true);
    const r = rng(33);
    for (let i = 0; i < 70; i++) {
      const a = r() * Math.PI * 2, d = 380 + r() * 160, h = 30 + r() * 110, w = 18 + r() * 30;
      const t = winTex.clone(); t.needsUpdate = true; t.repeat.set(w / 14, h / 28); keep(t);
      const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, w), new THREE.MeshStandardMaterial({ color: 0x0a0a10, emissive: 0xffffff, emissiveMap: t, emissiveIntensity: 1.25 }));
      m.position.set(Math.cos(a) * d, h / 2, Math.sin(a) * d - 40); scene.add(m);
    }
  }

  /* ---------- grandstands + crowd ---------- */
  const fans = [];               // base transforms for the instanced crowd
  const standMat = new THREE.MeshStandardMaterial({ color: 0x1a1a20, roughness: 0.85 });
  const seatMat = new THREE.MeshStandardMaterial({ color: 0x170405, roughness: 0.9 });
  const roofMat = new THREE.MeshStandardMaterial({ color: 0x15151b, metalness: 0.5, roughness: 0.4 });
  const stripMat = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.6, 2.4, 2.2), toneMapped: false });
  const redStrip = new THREE.MeshBasicMaterial({ color: new THREE.Color(2.2, 0.08, 0.04), toneMapped: false });
  function grandstand(x, z, len, rows, rotY, seed) {
    const g = new THREE.Group(); const r = rng(seed);
    for (let i = 0; i < rows; i++) {
      const tier = new THREE.Mesh(new THREE.BoxGeometry(len, 0.55 + i * 0.62, 0.95), i % 2 ? seatMat : standMat);
      tier.position.set(len / 2, (0.55 + i * 0.62) / 2, -i * 0.95); tier.receiveShadow = true; g.add(tier);
      for (let xx = 0.5; xx < len - 0.3; xx += 0.62) {
        if (r() < 0.08) continue;
        fans.push({ g, lx: xx + (r() - 0.5) * 0.15, ly: 0.55 + i * 0.62, lz: -i * 0.95 + 0.1, ph: r() * Math.PI * 2, sp: 5 + r() * 4, c: r() });
      }
    }
    const depth = rows * 0.95, top = 0.55 + rows * 0.62;
    const back = new THREE.Mesh(new THREE.BoxGeometry(len, top + 2.5, 0.4), standMat); back.position.set(len / 2, (top + 2.5) / 2, -depth); g.add(back);
    const roof = new THREE.Mesh(new THREE.BoxGeometry(len + 2, 0.35, depth + 3), roofMat);
    roof.position.set(len / 2, top + 3.4, -depth / 2 + 0.6); roof.rotation.x = -0.06; g.add(roof);
    const strip = new THREE.Mesh(new THREE.BoxGeometry(len, 0.08, 0.12), stripMat); strip.position.set(len / 2, top + 3.15, 1.6); g.add(strip);
    const fascia = new THREE.Mesh(new THREE.BoxGeometry(len + 2, 0.5, 0.1), redStrip); fascia.position.set(len / 2, top + 3.55, 2.15); g.add(fascia);
    for (let px = 0; px <= len; px += len / 6) {
      const col = new THREE.Mesh(new THREE.CylinderGeometry(0.15, 0.15, top + 3.4, 6), roofMat); col.position.set(px, (top + 3.4) / 2, -depth + 0.3); g.add(col);
    }
    const front = new THREE.Mesh(new THREE.BoxGeometry(len, 1.1, 0.12), new THREE.MeshStandardMaterial({ color: 0x111116 })); front.position.set(len / 2, 0.55, 0.6); g.add(front);
    g.position.set(x, 0, z); g.rotation.y = rotY; scene.add(g); g.updateMatrixWorld(true);
    return g;
  }
  grandstand(-TW / 2 - 7, 46, 104, 14, Math.PI / 2, 7);          // main straight, facing the track
  grandstand(-18, -HP_Z * -1 - R - 33, 82, 16, 0, 8);            // behind the hairpin
  grandstand(2 * R + TW / 2 + 9, -64, 90, 10, -Math.PI / 2, 9);  // back straight, facing in

  const FAN_COLS = [0x161619, 0x1b1b20, 0x202026, 0x121214, 0x26262c, 0x1d1a1a, 0x3a0a08, 0x2a2a30];   // night: dark clothing, a few dim red team shirts
  const nFans = fans.length;
  const bodyGeo = new THREE.CapsuleGeometry(0.17, 0.42, 3, 8);
  const headGeo = new THREE.SphereGeometry(0.12, 10, 8);
  const bodies = new THREE.InstancedMesh(bodyGeo, new THREE.MeshStandardMaterial({ roughness: 0.95 }), nFans);
  const heads = new THREE.InstancedMesh(headGeo, new THREE.MeshStandardMaterial({ roughness: 0.95 }), nFans);
  const tmpC = new THREE.Color(), skin = [0x2b211c, 0x241b16, 0x1e1713, 0x30251f, 0x1a1411];   // faces in shadow
  const fanWorld = new Float32Array(nFans * 3);
  {
    const v = new THREE.Vector3();
    fans.forEach((f, i) => {
      bodies.setColorAt(i, tmpC.setHex(FAN_COLS[Math.floor(f.c * FAN_COLS.length)]));
      heads.setColorAt(i, tmpC.setHex(skin[i % skin.length]));
      v.set(f.lx, f.ly, f.lz); f.g.localToWorld(v); fanWorld[i * 3] = v.x; fanWorld[i * 3 + 1] = v.y; fanWorld[i * 3 + 2] = v.z;
    });
  }
  bodies.instanceMatrix.setUsage(THREE.DynamicDrawUsage); heads.instanceMatrix.setUsage(THREE.DynamicDrawUsage);
  // night race: the crowd figures are not drawn (stands stay dark); only their phone flashes and the crowd sound remain
  const dummy = new THREE.Object3D();
  function updateCrowd(t, excite) {
    return;
    for (let i = 0; i < nFans; i++) {
      const f = fans[i];
      const jump = excite * Math.max(0, Math.sin(t * f.sp + f.ph)) * 0.32;
      const sway = Math.sin(t * 1.3 + f.ph) * 0.05 * (0.4 + excite);
      const x = fanWorld[i * 3], y = fanWorld[i * 3 + 1] + jump, z = fanWorld[i * 3 + 2];
      dummy.position.set(x, y + 0.38, z); dummy.rotation.set(0, 0, sway); dummy.updateMatrix(); bodies.setMatrixAt(i, dummy.matrix);
      dummy.position.set(x + sway * 0.6, y + 0.82, z); dummy.updateMatrix(); heads.setMatrixAt(i, dummy.matrix);
    }
    bodies.instanceMatrix.needsUpdate = true; heads.instanceMatrix.needsUpdate = true;
  }

  // phone-camera flashes in the stands
  const NF = 260, flashPos = new Float32Array(NF * 3), flashA = new Float32Array(NF), flashT = new Float32Array(NF);
  const flashIdx = new Int32Array(NF);
  { const r = rng(44); for (let i = 0; i < NF; i++) { flashIdx[i] = Math.floor(r() * nFans); flashT[i] = r() * 8; } }
  const flashGeo = new THREE.BufferGeometry();
  flashGeo.setAttribute("position", new THREE.BufferAttribute(flashPos, 3));
  flashGeo.setAttribute("aA", new THREE.BufferAttribute(flashA, 1));
  const flashes = new THREE.Points(flashGeo, new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { uScale: { value: 400 } },
    vertexShader: "attribute float aA; varying float vA; uniform float uScale; void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv; gl_PointSize = 1.2*uScale/-mv.z; vA = aA; }",
    fragmentShader: "varying float vA; void main(){ float d = length(gl_PointCoord-.5); float a = smoothstep(.5,0.,d); gl_FragColor = vec4(vec3(6.,6.,7.)*a*vA, a*vA); }"
  }));
  flashes.frustumCulled = false; scene.add(flashes);
  function updateFlashes(t, rate) {
    for (let i = 0; i < NF; i++) {
      const k = flashIdx[i];
      flashPos[i * 3] = fanWorld[k * 3]; flashPos[i * 3 + 1] = fanWorld[k * 3 + 1] + 1.05; flashPos[i * 3 + 2] = fanWorld[k * 3 + 2];
      const ph = (t * rate + flashT[i]) % 8;
      flashA[i] = ph < 0.08 ? 1 - ph / 0.08 : 0;
    }
    flashGeo.attributes.position.needsUpdate = true; flashGeo.attributes.aA.needsUpdate = true;
  }

  /* ---------- start-light gantry ---------- */
  const lamps = [];
  {
    const g = new THREE.Group(), metal = new THREE.MeshStandardMaterial({ color: 0x1b1b22, metalness: 0.6, roughness: 0.45 });
    [-TW / 2 - 2.6, TW / 2 + 2.6].forEach(x => { const p = new THREE.Mesh(new THREE.BoxGeometry(0.5, 8.4, 0.5), metal); p.position.set(x, 4.2, 0); p.castShadow = true; g.add(p); });
    const beam = new THREE.Mesh(new THREE.BoxGeometry(TW + 5.8, 0.7, 0.6), metal); beam.position.set(0, 8.1, 0); g.add(beam);
    const panel = new THREE.Mesh(new THREE.BoxGeometry(5.6, 1.6, 0.35), new THREE.MeshStandardMaterial({ color: 0x07070a, roughness: 0.5 })); panel.position.set(0, 7.0, 0.1); g.add(panel);
    const lampGeo = new THREE.CircleGeometry(0.22, 24);
    for (let i = 0; i < 5; i++) {
      const col = [];
      const pod = new THREE.Mesh(new THREE.BoxGeometry(0.78, 1.35, 0.2), new THREE.MeshStandardMaterial({ color: 0x111116 }));
      pod.position.set(-2.2 + i * 1.1, 7.0, 0.3); g.add(pod);
      for (let j = 0; j < 2; j++) {
        const m = new THREE.Mesh(lampGeo, new THREE.MeshBasicMaterial({ color: 0x2a0505, toneMapped: false }));
        m.position.set(-2.2 + i * 1.1, 7.3 - j * 0.6, 0.41); g.add(m); col.push(m);
      }
      lamps.push(col);
    }
    g.position.z = LINE_Z; scene.add(g);
  }
  function setLights(n) {
    lamps.forEach((col, i) => col.forEach(m => m.material.color.copy(i < n ? new THREE.Color(7, 0.25, 0.08) : new THREE.Color(0x2a0505))));
    gantryGlow.intensity = n * 7;
  }

  /* ---------- the car ---------- */
  const car = new THREE.Group(), body = new THREE.Group(); car.add(body);
  const paint = new THREE.MeshPhysicalMaterial({ color: 0xd40500, metalness: 0.45, roughness: 0.28, clearcoat: 1, clearcoatRoughness: 0.08 });
  const carbon = new THREE.MeshStandardMaterial({ color: 0x0e0e12, metalness: 0.35, roughness: 0.42 });
  const white = new THREE.MeshStandardMaterial({ color: 0xf2f2f2, metalness: 0.2, roughness: 0.35 });
  const shadowAll = o => { o.traverse(m => { if (m.isMesh) { m.castShadow = true; m.receiveShadow = true; } }); return o; };
  { // floor
    const f = new THREE.Mesh(new THREE.BoxGeometry(1.45, 0.05, 3.7), carbon); f.position.set(0, 0.1, -0.35); body.add(f);
  }
  { // monocoque + sidepods: extruded top-view outline
    const pts = [[0.2, 1.05], [0.3, 0.75], [0.44, 0.35], [0.72, 0.15], [0.74, -0.55], [0.62, -1.05], [0.36, -1.6], [0.2, -2.15]];
    const sh = new THREE.Shape();
    sh.moveTo(-pts[0][0], -pts[0][1]);
    pts.forEach(([x, z]) => sh.lineTo(x, -z));
    for (let i = pts.length - 1; i >= 0; i--) sh.lineTo(-pts[i][0], -pts[i][1]);
    const g = new THREE.ExtrudeGeometry(sh, { depth: 0.36, bevelEnabled: true, bevelThickness: 0.07, bevelSize: 0.07, bevelSegments: 4, curveSegments: 4 });
    g.rotateX(-Math.PI / 2); const m = new THREE.Mesh(g, paint); m.position.y = 0.16; body.add(m);
  }
  { // nose
    const g = new THREE.CylinderGeometry(0.07, 0.21, 1.75, 16); g.rotateX(Math.PI / 2);
    const m = new THREE.Mesh(g, paint); m.scale.set(1.25, 0.62, 1); m.position.set(0, 0.36, 1.92); m.rotation.x = 0.07; body.add(m);
    const tip = new THREE.Mesh(new THREE.SphereGeometry(0.09, 12, 8), paint); tip.scale.set(1.2, 0.6, 1.4); tip.position.set(0, 0.3, 2.78); body.add(tip);
  }
  { // engine cover, airbox, fin, cockpit, helmet, halo
    const cov = new THREE.Mesh(new THREE.SphereGeometry(1, 24, 16), paint); cov.scale.set(0.33, 0.36, 1.35); cov.position.set(0, 0.6, -0.85); body.add(cov);
    const air = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.24, 0.32), carbon); air.position.set(0, 0.95, -0.22); body.add(air);
    const fin = new THREE.Mesh(new THREE.BoxGeometry(0.025, 0.32, 1.2), paint); fin.position.set(0, 0.92, -1.35); body.add(fin);
    const stripe = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.012, 2.0), white); stripe.position.set(0, 0.97, -0.95); stripe.rotation.x = -0.08; body.add(stripe);
    const pit = new THREE.Mesh(new THREE.SphereGeometry(1, 20, 12), new THREE.MeshStandardMaterial({ color: 0x050506, roughness: 0.3 }));
    pit.scale.set(0.27, 0.12, 0.52); pit.position.set(0, 0.62, 0.38); body.add(pit);
    const helmet = new THREE.Mesh(new THREE.SphereGeometry(0.15, 20, 14), new THREE.MeshPhysicalMaterial({ color: 0xffd12e, metalness: 0.2, roughness: 0.2, clearcoat: 1 }));
    helmet.position.set(0, 0.72, 0.28); body.add(helmet);
    const visor = new THREE.Mesh(new THREE.SphereGeometry(0.152, 16, 8, -0.9, 1.8, 1.2, 0.5), new THREE.MeshPhysicalMaterial({ color: 0x111111, metalness: 0.9, roughness: 0.1 }));
    visor.position.copy(helmet.position); visor.rotation.y = 0; body.add(visor);
    const ti = new THREE.MeshStandardMaterial({ color: 0x1a1a1f, metalness: 0.7, roughness: 0.3 });
    const ring = new THREE.Mesh(new THREE.TorusGeometry(0.34, 0.035, 8, 28, Math.PI), ti); ring.rotation.x = -Math.PI / 2; ring.rotation.z = Math.PI; ring.position.set(0, 0.86, 0.22); body.add(ring);
    const strut = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.035, 0.42, 8), ti); strut.position.set(0, 0.73, 0.63); strut.rotation.x = 0.6; body.add(strut);
  }
  { // wings
    const fw = new THREE.Group();
    const main = new THREE.Mesh(new THREE.BoxGeometry(1.95, 0.035, 0.5), carbon); main.position.y = 0.11; fw.add(main);
    const flap = new THREE.Mesh(new THREE.BoxGeometry(1.9, 0.03, 0.26), paint); flap.position.set(0, 0.2, -0.14); flap.rotation.x = 0.32; fw.add(flap);
    const flap2 = new THREE.Mesh(new THREE.BoxGeometry(1.85, 0.025, 0.18), white); flap2.position.set(0, 0.27, -0.26); flap2.rotation.x = 0.5; fw.add(flap2);
    [-0.98, 0.98].forEach(x => { const e = new THREE.Mesh(new THREE.BoxGeometry(0.03, 0.28, 0.62), paint); e.position.set(x, 0.2, -0.05); fw.add(e); });
    fw.position.z = 2.62; body.add(fw);
    const rw = new THREE.Group();
    const p1 = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.04, 0.36), carbon); p1.position.y = 0.86; rw.add(p1);
    const p2 = new THREE.Mesh(new THREE.BoxGeometry(1.0, 0.03, 0.22), paint); p2.position.set(0, 0.99, 0.12); p2.rotation.x = -0.45; rw.add(p2);
    [-0.52, 0.52].forEach(x => { const e = new THREE.Mesh(new THREE.BoxGeometry(0.035, 0.62, 0.62), paint); e.position.set(x, 0.72, 0.02); rw.add(e); });
    const beam = new THREE.Mesh(new THREE.BoxGeometry(0.8, 0.03, 0.18), carbon); beam.position.set(0, 0.42, 0.05); rw.add(beam);
    const pylon = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.5, 0.2), carbon); pylon.position.set(0, 0.62, 0.12); rw.add(pylon);
    const rain = new THREE.Mesh(new THREE.BoxGeometry(0.12, 0.06, 0.04), new THREE.MeshBasicMaterial({ color: new THREE.Color(4, 0.12, 0.05), toneMapped: false }));
    rain.position.set(0, 0.42, -0.18); rw.add(rain);
    rw.position.z = -2.58; body.add(rw);
  }
  // wheels
  const tyreMat = new THREE.MeshStandardMaterial({ color: 0x101012, roughness: 0.92 });
  const rimMat = new THREE.MeshStandardMaterial({ color: 0x1c1c22, metalness: 0.85, roughness: 0.3 });
  const softMark = new THREE.MeshStandardMaterial({ color: 0xff2a1a, emissive: 0x330000, roughness: 0.5 });
  function wheel(r, w) {
    const g = new THREE.Group(), spin = new THREE.Group(); g.add(spin);
    const t = new THREE.Mesh(new THREE.CylinderGeometry(r, r, w, 40, 1), tyreMat); t.rotation.z = Math.PI / 2; spin.add(t);
    [-1, 1].forEach(sd => {
      const rim = new THREE.Mesh(new THREE.CylinderGeometry(r * 0.62, r * 0.62, 0.02, 24), rimMat); rim.rotation.z = Math.PI / 2; rim.position.x = sd * (w / 2 + 0.002); spin.add(rim);
      const mark = new THREE.Mesh(new THREE.TorusGeometry(r * 0.8, 0.014, 6, 40), softMark); mark.rotation.y = Math.PI / 2; mark.position.x = sd * (w / 2 + 0.004); spin.add(mark);
      const spoke = new THREE.Mesh(new THREE.BoxGeometry(0.025, r * 1.1, 0.06), rimMat); spoke.position.x = sd * (w / 2 + 0.01); spin.add(spoke);
    });
    return { g, spin, r };
  }
  const wheels = [
    Object.assign(wheel(0.36, 0.34), { x: 0.82, z: 1.72, front: true }), Object.assign(wheel(0.36, 0.34), { x: -0.82, z: 1.72, front: true }),
    Object.assign(wheel(0.37, 0.42), { x: 0.8, z: -1.55 }), Object.assign(wheel(0.37, 0.42), { x: -0.8, z: -1.55 })
  ];
  wheels.forEach(wh => {
    wh.g.position.set(wh.x, wh.r, wh.z); car.add(wh.g);
    const arm = new THREE.Mesh(new THREE.CylinderGeometry(0.018, 0.018, Math.abs(wh.x) - 0.25, 6), carbon);
    arm.rotation.z = Math.PI / 2; arm.position.set(wh.x / 2 + Math.sign(wh.x) * 0.1, wh.r + 0.04, wh.z); car.add(arm);
    const arm2 = arm.clone(); arm2.position.y -= 0.12; arm2.position.z += 0.08; car.add(arm2);
  });
  shadowAll(car); scene.add(car);

  /* ---------- tyre smoke (soft point sprites) ---------- */
  const MAXP = 1800;
  const sp = { pos: new Float32Array(MAXP * 3), vel: new Float32Array(MAXP * 3), age: new Float32Array(MAXP), life: new Float32Array(MAXP),
    size: new Float32Array(MAXP), grow: new Float32Array(MAXP), alpha: new Float32Array(MAXP), n: 0, head: 0 };
  sp.life.fill(-1);
  const smokeGeo = new THREE.BufferGeometry();
  smokeGeo.setAttribute("position", new THREE.BufferAttribute(sp.pos, 3).setUsage(THREE.DynamicDrawUsage));
  smokeGeo.setAttribute("aSize", new THREE.BufferAttribute(sp.size, 1).setUsage(THREE.DynamicDrawUsage));
  smokeGeo.setAttribute("aAlpha", new THREE.BufferAttribute(sp.alpha, 1).setUsage(THREE.DynamicDrawUsage));
  const smokeMat = new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, uniforms: { uScale: { value: 400 } },
    vertexShader: "attribute float aSize; attribute float aAlpha; varying float vA; uniform float uScale;" +
      "void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv; gl_PointSize = aSize*uScale/-mv.z; vA = aAlpha; }",
    fragmentShader: "varying float vA; void main(){ vec2 c = gl_PointCoord-.5; float d = length(c); float a = smoothstep(.5,.05,d);" +
      "float n = .85 + .15*sin(c.x*19.+c.y*13.); gl_FragColor = vec4(vec3(.62,.62,.68)*n, a*vA*.55); }"
  });
  const smoke = new THREE.Points(smokeGeo, smokeMat); smoke.frustumCulled = false; scene.add(smoke);
  function puff(x, y, z, vx, vz, big) {
    const i = sp.head; sp.head = (sp.head + 1) % MAXP;
    sp.pos[i * 3] = x; sp.pos[i * 3 + 1] = y; sp.pos[i * 3 + 2] = z;
    sp.vel[i * 3] = vx + (Math.random() - 0.5) * 1.6; sp.vel[i * 3 + 1] = 0.6 + Math.random() * 1.2; sp.vel[i * 3 + 2] = vz + (Math.random() - 0.5) * 1.6;
    sp.age[i] = 0; sp.life[i] = (big ? 2.6 : 1.8) + Math.random() * 1.2; sp.size[i] = 0.9 + Math.random() * 0.6; sp.grow[i] = (big ? 3.4 : 2.4) + Math.random() * 1.5;
  }
  function updateSmoke(dt) {
    for (let i = 0; i < MAXP; i++) {
      if (sp.life[i] < 0) { sp.alpha[i] = 0; continue; }
      sp.age[i] += dt;
      if (sp.age[i] > sp.life[i]) { sp.life[i] = -1; sp.alpha[i] = 0; continue; }
      const k = sp.age[i] / sp.life[i];
      sp.pos[i * 3] += sp.vel[i * 3] * dt; sp.pos[i * 3 + 1] += sp.vel[i * 3 + 1] * dt; sp.pos[i * 3 + 2] += sp.vel[i * 3 + 2] * dt;
      sp.vel[i * 3] *= 0.985; sp.vel[i * 3 + 2] *= 0.985; sp.vel[i * 3 + 1] *= 0.995;
      sp.size[i] += sp.grow[i] * dt;
      sp.alpha[i] = Math.min(1, sp.age[i] * 6) * Math.pow(1 - k, 1.5);
    }
    smokeGeo.attributes.position.needsUpdate = true; smokeGeo.attributes.aSize.needsUpdate = true; smokeGeo.attributes.aAlpha.needsUpdate = true;
  }

  /* ---------- skid marks ---------- */
  const MAXS = 1400;
  const skidPos = new Float32Array(MAXS * 2 * 6 * 3);
  const skidGeo = new THREE.BufferGeometry(); skidGeo.setAttribute("position", new THREE.BufferAttribute(skidPos, 3).setUsage(THREE.DynamicDrawUsage));
  skidGeo.setDrawRange(0, 0);
  const skid = new THREE.Mesh(skidGeo, new THREE.MeshBasicMaterial({ color: 0x030303, transparent: true, opacity: 0.72, depthWrite: false, polygonOffset: true, polygonOffsetFactor: -2, side: THREE.DoubleSide }));
  skid.frustumCulled = false; scene.add(skid);
  let skidN = 0; const lastEdge = [null, null];
  function addSkid(i, x, z, nx, nz, w) {
    const L = { lx: x - nx * w, lz: z - nz * w, rx: x + nx * w, rz: z + nz * w };
    const p = lastEdge[i]; lastEdge[i] = L;
    if (!p || skidN >= MAXS * 2) return;
    const o = skidN * 18, y = 0.045;
    skidPos.set([p.lx, y, p.lz, L.lx, y, L.lz, p.rx, y, p.rz, p.rx, y, p.rz, L.lx, y, L.lz, L.rx, y, L.rz], o);
    skidN++; skidGeo.setDrawRange(0, skidN * 6); skidGeo.attributes.position.needsUpdate = true;
  }

  /* ---------- fireworks for the title slam ---------- */
  const NFW = 900, fw = { pos: new Float32Array(NFW * 3), vel: new Float32Array(NFW * 3), age: new Float32Array(NFW).fill(9), col: new Float32Array(NFW * 3), a: new Float32Array(NFW) };
  const fwGeo = new THREE.BufferGeometry();
  fwGeo.setAttribute("position", new THREE.BufferAttribute(fw.pos, 3).setUsage(THREE.DynamicDrawUsage));
  fwGeo.setAttribute("aC", new THREE.BufferAttribute(fw.col, 3));
  fwGeo.setAttribute("aA", new THREE.BufferAttribute(fw.a, 1).setUsage(THREE.DynamicDrawUsage));
  const fwPts = new THREE.Points(fwGeo, new THREE.ShaderMaterial({
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending, uniforms: { uScale: { value: 400 } },
    vertexShader: "attribute vec3 aC; attribute float aA; varying vec3 vC; varying float vA; uniform float uScale; void main(){ vec4 mv = modelViewMatrix*vec4(position,1.); gl_Position = projectionMatrix*mv; gl_PointSize = 1.6*uScale/-mv.z; vC = aC; vA = aA; }",
    fragmentShader: "varying vec3 vC; varying float vA; void main(){ float d = length(gl_PointCoord-.5); float a = smoothstep(.5,0.,d); gl_FragColor = vec4(vC*a*vA, a*vA); }"
  }));
  fwPts.frustumCulled = false; scene.add(fwPts);
  let fwHead = 0;
  function burst(x, y, z, color) {
    for (let k = 0; k < 150; k++) {
      const i = fwHead; fwHead = (fwHead + 1) % NFW;
      const th = Math.random() * Math.PI * 2, ph = Math.acos(2 * Math.random() - 1), v = 14 + Math.random() * 6;
      fw.pos.set([x, y, z], i * 3); fw.vel.set([v * Math.sin(ph) * Math.cos(th), v * Math.cos(ph), v * Math.sin(ph) * Math.sin(th)], i * 3);
      fw.col.set(color, i * 3); fw.age[i] = 0;
    }
    fwGeo.attributes.aC.needsUpdate = true;
  }
  function updateFireworks(dt) {
    for (let i = 0; i < NFW; i++) {
      if (fw.age[i] > 2.2) { fw.a[i] = 0; continue; }
      fw.age[i] += dt; fw.vel[i * 3 + 1] -= 9.8 * dt;
      for (let j = 0; j < 3; j++) { fw.vel[i * 3 + j] *= 0.975; fw.pos[i * 3 + j] += fw.vel[i * 3 + j] * dt; }
      fw.a[i] = Math.max(0, 1 - fw.age[i] / 2.2) * (0.6 + 0.4 * Math.sin(fw.age[i] * 40 + i));
    }
    fwGeo.attributes.position.needsUpdate = true; fwGeo.attributes.aA.needsUpdate = true;
  }

  /* ---------- post-processing ---------- */
  const composer = new EffectComposer(renderer);
  composer.addPass(new RenderPass(scene, camera));
  const bloom = new UnrealBloomPass(new THREE.Vector2(512, 512), 0.6, 0.4, 1.5);
  composer.addPass(bloom);
  composer.addPass(new OutputPass());

  function resize() {
    const w = window.innerWidth, h = window.innerHeight;
    renderer.setSize(w, h, false); composer.setSize(w, h);
    camera.aspect = w / h; camera.updateProjectionMatrix();
    const sc = h * renderer.getPixelRatio() / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2));
    smokeMat.uniforms.uScale.value = sc; flashes.material.uniforms.uScale.value = sc; fwPts.material.uniforms.uScale.value = sc;
  }
  window.addEventListener("resize", resize);
  resize();

  /* ================================================================ animation */
  let plan = null, goAt = 0, raf = 0, dead = false, last = performance.now();
  const t0 = performance.now();
  const P = {}, camPos = new THREE.Vector3(), camLook = new THREE.Vector3(), tmpV = new THREE.Vector3(), tmpL = new THREE.Vector3();
  let camInit = false, lastShot = -1, spinAng = 0, lastS = S0, fireworksDone = false, burnout = 0;

  // distance along the path as a function of time since lights out
  function motion(tau) {
    const p = plan, vmax = p.vmax || 64, la = p.brake - p.out, br = p.d0 - p.brake, vd = ARC / p.dd;
    if (tau <= 0) return { s: S0, v: 0 };
    if (tau < la) { const a = vmax / la; return { s: S0 + 0.5 * a * tau * tau, v: a * tau }; }
    const s1 = S0 + 0.5 * vmax * la;
    if (tau < la + br) { const u = tau - la, a = (vd - vmax) / br; return { s: s1 + vmax * u + 0.5 * a * u * u, v: vmax + a * u }; }
    const s2 = s1 + (vmax + vd) / 2 * br;
    if (tau < la + br + p.dd) { const u = tau - la - br; return { s: s2 + vd * u, v: vd }; }
    const u = tau - la - br - p.dd, s3 = s2 + vd * p.dd;
    return { s: s3 + vd * u + 15 * u * u, v: vd + 30 * u };
  }
  function slip(tau) {
    const p = plan, u = (tau - (p.d0 - p.out)) / p.dd;
    if (u < -0.08 || u > 1.08) return 0;
    return 0.82 * Math.pow(Math.sin(Math.PI * clamp((u + 0.08) / 1.12, 0, 1)), 0.65);
  }

  function frame(now) {
    if (dead) return;
    raf = requestAnimationFrame(frame);
    const dt = Math.min(0.05, (now - last) / 1000); last = now;
    const T = (now - t0) / 1000;
    let excite = 0.18, flashRate = 0.6;

    // ----- car state -----
    let st = { s: S0, v: 0 }, beta = 0, tl = -1;
    if (plan) {
      tl = (now - goAt) / 1000;
      const tau = tl - plan.out;
      st = motion(tau); beta = slip(tau);
      let n = 0; plan.L.forEach(l => { if (tl >= l) n++; }); if (tl >= plan.out) n = 0; setLights(n);
      excite = tl < plan.out ? 0.25 + n * 0.05 : (tl < plan.exit ? 1.0 : 0.7);
      flashRate = tl < plan.out ? 1.2 : 3.5;
      if (tau > 0 && tau < 0.7) burnout = 1 - tau / 0.7; else burnout = 0;
      if (tl >= plan.slam && !fireworksDone) {
        fireworksDone = true;
        const cols = [[7, 0.4, 0.15], [6, 6, 6.5], [7, 2.2, 0.3]];
        [0, 1, 2, 3, 4].forEach(k => setTimeout(() => !dead && burst(-8 + k * 14 + Math.random() * 6, 34 + Math.random() * 10, -150 - Math.random() * 10, cols[k % 3]), k * 260));
      }
    } else setLights(0);

    pathAt(st.s, P);
    const yaw = Math.atan2(P.dx, P.dz) - beta;
    car.position.set(P.x, 0, P.z); car.rotation.y = yaw;
    const accel = (st.v - (car.userData.v || 0)) / Math.max(dt, 1e-3); car.userData.v = st.v;
    body.rotation.x = clamp(-accel * 0.0009, -0.03, 0.03);
    body.rotation.z = -beta * 0.06;
    body.position.y = plan && tl < plan.out ? Math.sin(T * 55) * 0.004 : 0;   // idling shake
    spinAng += (st.v + burnout * 40) * dt / 0.36;
    wheels.forEach(wh => { wh.spin.rotation.x = spinAng; if (wh.front) wh.g.rotation.y = beta * 0.75; });

    // ----- smoke + skid marks from the rear tyres -----
    const sinY = Math.sin(yaw), cosY = Math.cos(yaw);
    if (beta > 0.12 || burnout > 0) {
      const vx = P.dx * st.v, vz = P.dz * st.v;
      [-0.8, 0.8].forEach((lx, i) => {
        const wx = P.x + lx * cosY + (-1.55) * sinY, wz = P.z - lx * sinY + (-1.55) * cosY;
        const n = burnout > 0 ? (Math.random() < burnout ? 1 : 0) : Math.ceil(beta * 4);
        for (let k = 0; k < n; k++) puff(wx, 0.25, wz, -vx * 0.04, -vz * 0.04, burnout > 0);
        addSkid(i, wx, wz, cosY, -sinY, 0.19);
      });
    } else { lastEdge[0] = lastEdge[1] = null; }
    updateSmoke(dt); updateFireworks(dt);
    updateCrowd(T, excite); updateFlashes(T, flashRate);

    // ----- camera shots -----
    let shot, pos = tmpV, look = tmpL, fov = 48, smooth = 0.08;
    if (!plan) {
      shot = 0; const a = T * 0.1 + 0.6;
      pos.set(Math.sin(a) * 12 + 1, 3.2 + Math.sin(T * 0.35) * 0.9, GRID_Z + Math.cos(a) * 12);
      look.set(0, 1.4, GRID_Z - 4); fov = 46;
    } else if (tl < 2.4) {
      shot = 1; const k = ease(clamp(tl / 2.4, 0, 1));
      pos.set(lerp(5.5, 3.6, k), lerp(0.75, 0.95, k), GRID_Z - lerp(7.5, 5.2, k)); look.set(0, 0.7, GRID_Z); fov = 42;
    } else if (tl < plan.out) {
      shot = 2; const k = clamp((tl - 2.4) / (plan.out - 2.4), 0, 1);
      pos.set(0.9, lerp(1.0, 1.15, k), GRID_Z + lerp(6.2, 4.8, k)); look.set(-0.2, lerp(4.6, 5.2, k), LINE_Z); fov = 46;
    } else if (tl < plan.brake) {
      shot = 3;
      const back = 7.2, up = 1.9;
      pos.set(P.x - P.dx * back, up, P.z - P.dz * back); look.set(P.x + P.dx * 12, 0.8, P.z + P.dz * 12);
      fov = 52 + clamp(st.v / 64, 0, 1) * 22; smooth = 0.25;
      const sh = clamp(st.v / 64, 0, 1) * 0.06; pos.x += (Math.random() - 0.5) * sh; pos.y += (Math.random() - 0.5) * sh;
    } else if (tl < plan.slam) {
      shot = 4; const k = ease(clamp((tl - plan.brake) / (plan.slam - plan.brake), 0, 1));
      pos.set(lerp(-9, CX - 2, k), lerp(2.4, 30, k), lerp(HP_Z + 6, HP_Z + 34, k));
      look.set(P.x, 0.6, P.z); fov = lerp(50, 46, k); smooth = 0.12;
    } else {
      shot = 5; const k = clamp((tl - plan.slam) / 3, 0, 1);
      pos.set(CX - 2, 30 + k * 3, HP_Z + 34 + k * 2);
      look.set(lerp(P.x, CX, Math.min(1, k * 2)), lerp(0.6, 7, k), lerp(P.z, HP_Z - 40, Math.min(1, k * 2))); fov = 46; smooth = 0.05;
    }
    if (!camInit || shot !== lastShot && shot !== 4 && shot !== 5) { camPos.copy(pos); camLook.copy(look); camInit = true; }
    else { camPos.lerp(pos, smooth); camLook.lerp(look, smooth); }
    lastShot = shot;
    camera.position.copy(camPos); camera.lookAt(camLook);
    if (Math.abs(camera.fov - fov) > 0.05) { camera.fov = lerp(camera.fov, fov, 0.15); resize(); }

    composer.render(dt);
  }
  raf = requestAnimationFrame(frame);

  return {
    go(p, startMs) { plan = p; goAt = startMs; camInit = false; fireworksDone = false; },
    dispose() {
      dead = true; cancelAnimationFrame(raf); window.removeEventListener("resize", resize);
      scene.traverse(o => {
        if (o.geometry) o.geometry.dispose();
        if (o.material) (Array.isArray(o.material) ? o.material : [o.material]).forEach(m => { if (m.map) m.map.dispose(); if (m.emissiveMap) m.emissiveMap.dispose(); m.dispose(); });
      });
      disposables.forEach(d => d.dispose && d.dispose());
      composer.dispose && composer.dispose(); renderer.dispose();
      try { renderer.forceContextLoss(); } catch (e) { /* ignore */ }
    }
  };
}
