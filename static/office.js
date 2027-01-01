// The live 3D office. Everything is built in code (metres). Characters act out what the real agents are doing.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoundedBoxGeometry } from "three/addons/geometries/RoundedBoxGeometry.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

const C = {white:"#ffffff", wall:"#eef2fb", navy:"#0b1b3f", blue:"#2156f5", sky:"#a9c4ff", red:"#e5383b", wood:"#e2b98a", woodDark:"#b98a5b", grey:"#9aa5bd",
  dark:"#2a3554", green:"#3f9b62", leaf:"#2f8152", amber:"#f2b01e", paper:"#fbfaf4", screen:"#35b46a"};
const STATUS = {idle:"#b9c3d8", waiting:"#9aa5bd", working:"#2156f5", asking:"#f2b01e", done:"#1f9d61", failed:"#e5383b", skipped:"#9aa5bd", stopped:"#9aa5bd"};
const ROLES = ["researcher", "strategist", "writer", "image", "video", "instagram", "youtube", "replies", "earner"];
const DOING = {lead:"Leading the team", researcher:"Researching", strategist:"Planning", writer:"Writing", image:"Designing", video:"Filming", instagram:"Preparing post", youtube:"Preparing upload", replies:"Writing replies", earner:"Finding income"};
const COLS = [-6, 0, 6], ROWS = [-1.9, 1.9, 5.7], SEAT = -.8, LEAD_Z = -6, LEAD_LANE = -4.55, LANES = [LEAD_LANE, ...ROWS.map(z => z + SEAT - .93)];
const WEST = -10, EAST = 17, NORTH = -8.6, SOUTH = 8.4, HALLS = [-3.1, 3.1, 9.4], DOOR = 9.3, MEET = [14, 5.3];
const LOOKS = { // shirt, trousers, hair colour, skin, hair style, extra
  lead:["#0b1b3f", "#2a3554", "#2b1d16", "#c98f66", "short", "suit"], researcher:["#4f7df9", "#2a3554", "#1d1715", "#8d5a3b", "bun", "glasses"],
  strategist:["#f4f6fb", "#31508f", "#5b3a24", "#e5b48f", "short", "tie"], writer:["#e5383b", "#2a3554", "#201a19", "#b87a52", "long", "scarf"],
  image:["#f2b01e", "#31508f", "#7a3b22", "#f0c4a2", "long", "beret"], video:["#26345a", "#8a93a8", "#161313", "#9a6541", "cap", "headset"],
  instagram:["#d9578f", "#2a3554", "#3b2418", "#d9a07a", "long", "badge"], youtube:["#c9252b", "#31508f", "#17130f", "#a86f49", "curly", "badge"],
  replies:["#4fae8b", "#2a3554", "#4a2b1a", "#e9ba97", "bun", "headset"], earner:["#1f7a4d", "#2a3554", "#0f0d0c", "#7c4c30", "short", "glasses"]};
const LIGHT = { // sky, sun colour, sun power, sun place, sky light, reflections, night amount, exposure
  day:["#d7e1f6", "#fff3e0", 2.5, [8, 15, 10], 1.5, .45, 0, 1], evening:["#f3e2d8", "#ffb070", 2.5, [15, 8.5, 9], 1.05, .32, .4, 1], night:["#141d3c", "#8fa8ff", .55, [6, 14, 8], .42, .1, 1, 1.05]};

const tint = (g, color) => { // colour lives in the vertices, so a whole object can be one mesh
  const c = new THREE.Color(color), n = g.attributes.position.count, a = new Float32Array(n * 3);
  for (let i = 0; i < n; i++) c.toArray(a, i * 3);
  g.setAttribute("color", new THREE.BufferAttribute(a, 3)); return g;
};
const flat = g => { g = g.index ? g.toNonIndexed() : g; g.deleteAttribute("uv"); g.deleteAttribute("uv1"); return g; };
const mat = new THREE.MeshStandardMaterial({vertexColors:true, roughness:.62});
class Parts { // collects shapes and merges them into a single mesh
  list = [];
  add(g, color, x = 0, y = 0, z = 0, rx = 0, ry = 0, rz = 0) { g = tint(flat(g), color); g.rotateX(rx); g.rotateY(ry); g.rotateZ(rz); g.translate(x, y, z); this.list.push(g); return this; }
  box(w, h, d, color, x, y, z, r = .03, ry = 0) { return this.add(r ? new RoundedBoxGeometry(w, h, d, 2, Math.min(r, w / 2, h / 2, d / 2)) : new THREE.BoxGeometry(w, h, d), color, x, y, z, 0, ry); }
  cyl(r1, r2, h, color, x, y, z, rx = 0, rz = 0) { return this.add(new THREE.CylinderGeometry(r1, r2, h, 18), color, x, y, z, rx, 0, rz); }
  ball(r, color, x, y, z, sy = 1) { const g = new THREE.SphereGeometry(r, 20, 14); g.scale(1, sy, 1); return this.add(g, color, x, y, z); }
  cap(r, len, color, x, y, z, rx = 0, rz = 0) { return this.add(new THREE.CapsuleGeometry(r, len, 5, 14), color, x, y, z, rx, 0, rz); }
  ring(r, t, color, x, y, z, rx = 0, arc = Math.PI * 2, rz = 0) { return this.add(new THREE.TorusGeometry(r, t, 8, 24, arc), color, x, y, z, rx, 0, rz); }
  mesh(shadow = true) { const m = new THREE.Mesh(mergeGeometries(this.list), mat); m.castShadow = shadow; m.receiveShadow = true; return m; }
}
function seeded(seed) { return () => (seed = seed * 16807 % 2147483647) / 2147483647; }
function canvasTex(w, h, draw) {
  const c = document.createElement("canvas"); c.width = w; c.height = h; draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; return t;
}
const planks = () => { const t = canvasTex(1024, 1024, (g, w, h) => {
  const rnd = seeded(7), rows = 8, rh = h / rows;
  for (let r = 0; r < rows; r++) for (let x = -rnd() * 300; x < w;) {
    const len = 260 + rnd() * 260; g.fillStyle = `hsl(${31 + rnd() * 5},${34 + rnd() * 9}%,${73 + rnd() * 8}%)`; g.fillRect(x, r * rh, len, rh);
    g.strokeStyle = "rgba(120,80,40,.07)"; for (let i = 0; i < 5; i++) { const y = r * rh + rnd() * rh; g.beginPath(); g.moveTo(x, y); g.bezierCurveTo(x + len / 3, y + 6 - rnd() * 12, x + len / 1.5, y + 6 - rnd() * 12, x + len, y); g.stroke(); }
    g.strokeStyle = "rgba(95,62,30,.3)"; g.lineWidth = 2; g.strokeRect(x, r * rh, len, rh); g.lineWidth = 1; x += len;
  } }); t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(6, 4); return t; };
const city = night => canvasTex(1024, 512, (g, w, h) => {
  const rnd = seeded(21), sky = g.createLinearGradient(0, 0, 0, h); sky.addColorStop(0, night ? "#0d1638" : "#9cc4ff"); sky.addColorStop(1, night ? "#35406f" : "#eef5ff"); g.fillStyle = sky; g.fillRect(0, 0, w, h);
  for (const [lo, hi, a, b] of [[170, 300, "#b9cdef", "#1d2750"], [90, 220, "#8eabdc", "#121a3c"]]) for (let x = -10; x < w;) {
    const bw = 45 + rnd() * 65, bh = lo + rnd() * (hi - lo); g.fillStyle = night ? b : a; g.fillRect(x, h - bh, bw, bh);
    for (let y = h - bh + 12; y < h; y += 20) for (let i = x + 8; i < x + bw - 10; i += 15) { const on = rnd() < .45; g.fillStyle = night ? (on ? "#ffd98a" : "#26315d") : "rgba(255,255,255,.4)"; g.fillRect(i, y, 7, 10); }
    x += bw + 5;
  } });

// ---------- the building ----------
function buildRoom(scene) {
  const p = new Parts(), W = EAST - WEST, D = SOUTH - NORTH, midX = (EAST + WEST) / 2, midZ = (NORTH + SOUTH) / 2;
  p.box(W + .5, .3, D + .5, C.navy, midX, -.17, midZ, .05);
  const ground = new THREE.Mesh(new THREE.PlaneGeometry(W, D), new THREE.MeshStandardMaterial({map:planks(), roughness:.55})); ground.rotation.x = -Math.PI / 2; ground.position.set(midX, 0, midZ); ground.receiveShadow = true; scene.add(ground);
  const wall = (from, to, holes, place) => { // pieces above, below and between real window openings
    let at = from;
    for (const [a, b, low] of [...holes, [to, to, 0]]) {
      if (a > at) place((at + a) / 2, 1.75, a - at, 3.5);
      if (b > a) { if (low) place((a + b) / 2, low / 2, b - a, low); place((a + b) / 2, 3.125, b - a, .75); }
      at = b;
    }
  };
  const back = [[-9, -5.2, .95], [4.2, 7.4, .95], [8.6, 10, 0]], left = [[-7.2, -3.4, .95], [-2.2, 1.6, .95], [2.8, 6.6, .95]];
  wall(WEST - .2, EAST, back, (x, y, w, h) => p.box(w, h, .2, C.wall, x, y, NORTH - .1, 0));
  wall(NORTH, SOUTH, left, (z, y, w, h) => p.box(.2, h, w, C.wall, WEST - .1, y, z, 0));
  const day = new THREE.MeshBasicMaterial({map:city(false), toneMapped:false}), dark = new THREE.MeshBasicMaterial({map:city(true), toneMapped:false, transparent:true, opacity:0});
  let slice = 0;
  const pane = (w, h, x, y, z, ry) => [day, dark].forEach((m, i) => {
    const g = new THREE.PlaneGeometry(w, h), uv = g.attributes.uv; for (let k = 0; k < uv.count; k++) uv.setXY(k, (slice % 3) * .3 + uv.getX(k) * .36, .05 + uv.getY(k) * .6);
    const q = new THREE.Mesh(g, m), off = .01 * i; q.position.set(x + Math.sin(ry) * off, y, z + Math.cos(ry) * off); q.rotation.y = ry; scene.add(q); if (i) slice++;
  });
  for (const [a, b, low] of back.slice(0, 2)) { const x = (a + b) / 2; pane(b - a, 2.75 - low, x, (2.75 + low) / 2, NORTH - .16, 0); p.box(.06, 1.8, .08, C.white, x, 1.85, NORTH - .09, 0).box(b - a, .05, .08, C.white, x, 2.1, NORTH - .09, 0).box(b - a + .2, .07, .32, C.white, x, .95, NORTH); }
  for (const [a, b, low] of left) { const z = (a + b) / 2; pane(b - a, 2.75 - low, WEST - .16, (2.75 + low) / 2, z, Math.PI / 2); p.box(.08, 1.8, .06, C.white, WEST - .09, 1.85, z, 0).box(.08, .05, b - a, C.white, WEST - .09, 2.1, z, 0).box(.32, .07, b - a + .2, C.white, WEST, .95, z); }
  pane(1.4, 2.75, DOOR, 1.37, NORTH - .16, 0);
  p.box(.1, 2.8, .26, C.navy, 8.6, 1.4, NORTH - .08).box(.1, 2.8, .26, C.navy, 10, 1.4, NORTH - .08).box(1.5, .1, .26, C.navy, DOOR, 2.78, NORTH - .08);
  p.box(18.6, .14, .06, C.navy, -.7, .07, NORTH + .03, 0).box(7, .14, .06, C.navy, 13.5, .07, NORTH + .03, 0).box(.06, .14, D, C.navy, WEST + .03, .07, midZ, 0);
  // Flat things first: rugs
  const r = new Parts(); r.cyl(2.9, 2.9, .03, C.sky, 0, .012, -6.3).cyl(2.6, 2.6, .03, "#8fb0f5", 0, .018, -6.3).box(5.3, .03, 3.4, "#dfe7fb", 14.1, .012, -.55).box(4.9, .03, 3, "#f3c9cb", 14.1, .018, -.55).cyl(2.75, 2.75, .03, "#d5e0fa", MEET[0], .012, MEET[1]);
  for (const x of COLS) for (const z of ROWS) r.box(3, .02, 2.2, "#cfdaf3", x, .008, z - .3, .01);
  // Coffee bar
  p.box(2.8, .95, .65, C.white, -7.1, .475, -8.15).box(2.9, .06, .75, C.woodDark, -7.1, .97, -8.15).box(.5, .55, .42, C.dark, -7.8, 1.27, -8.2).box(.3, .06, .2, C.red, -7.8, 1.42, -7.96).cyl(.17, .17, .3, C.sky, -6, 1.15, -8.2).box(1.3, .05, .24, C.woodDark, -3.9, 2.1, -8.48);
  for (const x of [-7.1, -6.9, -6.7]) p.cyl(.05, .04, .1, x === -6.9 ? C.red : C.white, x, 1.05, -8.05);
  for (let i = 0; i < 4; i++) p.cyl(.07, .06, .16, [C.red, C.white, C.blue, C.amber][i], -4.35 + i * .3, 2.2, -8.48);
  // Lounge
  p.box(2.7, .4, .85, C.blue, 14.3, .25, -1.55, .12).box(2.7, .85, .26, C.blue, 14.3, .5, -1.95, .12).box(.26, .6, .85, C.blue, 12.95, .36, -1.55, .1).box(.26, .6, .85, C.blue, 15.65, .36, -1.55, .1).box(.42, .4, .14, C.amber, 13.35, .62, -1.72, .07, .2).box(.42, .4, .14, C.red, 15.25, .62, -1.72, .07, -.2);
  p.cyl(.44, .44, .05, C.wood, 14.3, .4, -.5).cyl(.05, .05, .4, C.dark, 14.3, .2, -.5).box(.3, .03, .22, C.red, 14.25, .44, -.5, .005, .4).ball(.4, C.red, 12.2, .25, .95, .68);
  p.box(.72, 1.75, .8, C.navy, 16.45, .875, -.55, .05).box(.06, .5, .62, C.sky, 16.08, 1.3, -.55, .02).box(.35, .08, .7, C.red, 16.02, .95, -.55, .02).box(.4, .22, .72, C.amber, 16.25, 1.66, -.55, .03).ball(.045, C.white, 15.95, 1.04, -.7).ball(.03, C.amber, 15.93, 1, -.4);
  p.ring(.34, .09, "#8a5a3b", 11.75, .1, -1.75, Math.PI / 2).cyl(.33, .33, .06, C.amber, 11.75, .05, -1.75);
  // Studio: green screen, product stand, two soft lights
  p.box(3.6, 2.5, .06, C.screen, 14.2, 1.6, NORTH + .12, 0).box(3.6, .03, 1.9, C.screen, 14.2, .03, NORTH + 1.05, 0).cyl(.06, .06, 3.8, C.grey, 14.2, 2.88, NORTH + .14, 0, Math.PI / 2);
  p.cyl(.3, .34, .8, C.white, 14.2, .4, -7.5).box(.24, .42, .1, C.red, 14.2, 1.03, -7.5, .03).cyl(.05, .05, .1, C.navy, 14.2, 1.29, -7.5);
  for (const s of [-1, 1]) { const x = 14.2 + s * 2.05; p.cyl(.025, .03, 1.9, C.dark, x, .95, -6.6).cyl(.3, .34, .04, C.dark, x, .03, -6.6).box(.75, .75, .2, C.dark, x, 1.95, -6.6, .05, -s * .7); }
  p.box(1, .36, .1, C.navy, 11.6, 2.5, NORTH + .05, .03);
  // Meeting area: standing table, moving whiteboard, low glass walls
  p.cyl(1.05, 1.05, .07, C.wood, MEET[0], 1, MEET[1]).cyl(.1, .1, 1, C.navy, MEET[0], .5, MEET[1]).cyl(.55, .6, .05, C.navy, MEET[0], .03, MEET[1]).box(.42, .02, .3, C.paper, MEET[0] - .3, 1.05, MEET[1] + .3, .005, .4).box(.42, .02, .3, C.sky, MEET[0] + .4, 1.05, MEET[1] - .2, .005, -.5).cyl(.05, .04, .1, C.red, MEET[0] + .2, 1.09, MEET[1] + .55);
  const wb = new Parts().box(1.9, 1.15, .06, C.white, 0, 1.45, 0).box(1.96, .05, .1, C.grey, 0, .87, .02);
  for (const s of [-1, 1]) wb.box(.05, 1.9, .05, C.grey, s * .9, .95, -.06).box(.05, .05, .6, C.grey, s * .9, .04, 0);
  [[C.amber, -.65, 1.7], [C.sky, -.35, 1.7], [C.red, -.05, 1.7], [C.sky, -.65, 1.38], [C.amber, -.35, 1.38], [C.sky, -.05, 1.38]].forEach(([c, x, y]) => wb.box(.22, .22, .01, c, x, y, .036, 0)); wb.box(.5, .04, .01, C.navy, .5, 1.75, .036, 0).box(.5, .025, .01, C.grey, .5, 1.6, .036, 0).box(.36, .025, .01, C.grey, .43, 1.48, .036, 0).box(.44, .025, .01, C.grey, .47, 1.36, .036, 0);
  const whiteboard = wb.mesh(); whiteboard.position.set(16.35, 0, 4.1); whiteboard.rotation.y = -.75; scene.add(whiteboard);
  const glass = new THREE.MeshStandardMaterial({color:"#bcd3ff", transparent:true, opacity:.2, roughness:.1, depthWrite:false});
  const screenWall = (w, d, x, z, h = 1.9) => { const m = new THREE.Mesh(new THREE.BoxGeometry(w, h, d), glass); m.position.set(x, h / 2 + .05, z); scene.add(m); p.box(w + .04, .06, d + .04, C.navy, x, .04, z, 0).box(w + .04, .05, d + .04, C.navy, x, h + .06, z, 0); };
  screenWall(5.9, .05, 14.05, 2.35); screenWall(.05, 3.3, 11.1, 6.65); screenWall(.05, .7, 11.1, 2.72); screenWall(.05, 2.6, 11, -7.25);
  for (const [x, z, s] of [[-9.3, -5.6, 1], [-9.4, 7.5, 1.2], [-3.5, -8, .9], [3.6, -8, .9], [7.9, -8, 1], [10.4, 7.6, 1], [16.3, 1.6, 1], [16.4, 7.7, 1.1], [16.4, -4, 1]]) {
    p.cyl(.26 * s, .19 * s, .45 * s, C.white, x, .225 * s, z).cyl(.03, .04, .6 * s, C.woodDark, x, .7 * s, z);
    for (const [dx, dy, dz, q] of [[0, 1.25, 0, .34], [.2, 1.02, .12, .25], [-.2, 1.05, -.06, .26], [.02, .98, -.22, .22]]) p.ball(q * s, dy > 1.1 ? C.green : C.leaf, x + dx * s, dy * s, z + dz * s, 1.1);
  }
  // Framed picture
  p.box(.75, .95, .05, C.navy, 3.6, 2, NORTH + .03).box(.63, .83, .03, C.paper, 3.6, 2, NORTH + .05, 0).cyl(.17, .17, .03, C.red, 3.6, 2.1, NORTH + .06, Math.PI / 2);
  scene.add(r.mesh(false), p.mesh());
  const lit = (w, h, color, x, y, z, ry = 0) => { const m = new THREE.Mesh(new THREE.PlaneGeometry(w, h), new THREE.MeshBasicMaterial({color, toneMapped:false})); m.position.set(x, y, z); m.rotation.y = ry; scene.add(m); return m; };
  const soft = [-1, 1].map(s => lit(.64, .64, "#c8d0e2", 14.2 + s * 2.05 - s * .072, 1.95, -6.6 + .085 * 1, -s * .7));
  const sign = canvasTex(256, 92, (g, w, h) => { g.fillStyle = "#fff"; g.fillRect(0, 0, w, h); g.fillStyle = "#0b1b3f"; g.font = '700 58px "Segoe UI",sans-serif'; g.textAlign = "center"; g.fillText("FILMING", w / 2, 66); });
  const air = lit(.92, .28, "#55617d", 11.6, 2.5, NORTH + .11); air.material.map = sign;
  return {soft, air, dark, glass};
}

function buildDesk(scene, x, z, lead, bulbs) {
  const p = new Parts(), w = lead ? 2.9 : 2.1;
  p.box(w, .07, .85, lead ? C.woodDark : C.wood, x, .75, z, .03).box(w - .2, .42, .04, lead ? C.navy : C.white, x, .5, z + .36);
  for (const s of [-1, 1]) p.box(.07, .72, .72, lead ? C.navy : C.white, x + s * (w / 2 - .09), .36, z);
  p.box(.36, .5, .5, lead ? C.dark : C.white, x + w / 2 - .33, .3, z - .05).box(.12, .02, .02, C.grey, x + w / 2 - .33, .42, z - .31, 0).box(.12, .02, .02, C.grey, x + w / 2 - .33, .22, z - .31, 0); // drawers
  p.cyl(.05, .042, .11, lead ? C.red : C.blue, x - w / 2 + .55, .84, z + .12).ring(.03, .009, lead ? C.red : C.blue, x - w / 2 + .61, .84, z + .12); // mug
  p.box(.3, .03, .22, C.paper, x + w / 2 - .35, .8, z + .05, .005, .2).box(.3, .03, .22, C.sky, x + w / 2 - .33, .83, z + .05, .005, -.1);
  p.box(.56, .025, .38, C.grey, x, .8, z - .17, .01).box(.48, .008, .2, C.dark, x, .816, z - .2, 0); // laptop
  const lx = x - w / 2 + .24; // lamp
  p.cyl(.09, .1, .025, C.navy, lx, .8, z + .2).cap(.013, .36, C.navy, lx, 1, z + .2).cap(.013, .2, C.navy, lx + .09, 1.22, z + .2, 0, -1.1).add(new THREE.ConeGeometry(.1, .13, 16, 1, true), C.navy, lx + .2, 1.24, z + .2);
  bulbs.ball(.05, C.white, lx + .2, 1.19, z + .2);
  const s = z + SEAT; // chair
  p.box(.52, .09, .5, C.navy, x, .47, s, .04).box(.48, .62, .07, C.navy, x, .88, s - .29, .04).cyl(.035, .035, .36, C.grey, x, .25, s);
  for (const e of [-1, 1]) p.box(.05, .04, .3, C.dark, x + e * .29, .66, s - .03).box(.03, .2, .04, C.dark, x + e * .29, .56, s - .1, 0);
  for (let i = 0; i < 5; i++) { const a = i * 1.257; p.cap(.022, .2, C.dark, x + Math.sin(a) * .14, .07, s + Math.cos(a) * .14, Math.PI / 2 * Math.cos(a), -Math.PI / 2 * Math.sin(a)).ball(.035, C.dark, x + Math.sin(a) * .27, .035, s + Math.cos(a) * .27); }
  scene.add(p.mesh());
  const screen = new THREE.Mesh(new THREE.BoxGeometry(.56, .37, .02), new THREE.MeshStandardMaterial({color:C.dark, emissive:C.blue, emissiveIntensity:0, roughness:.35}));
  screen.position.set(x, .98, z + .05); screen.rotation.x = .22; screen.castShadow = true; scene.add(screen);
  const light = new THREE.Mesh(new THREE.BoxGeometry(w - .3, .05, .03), new THREE.MeshBasicMaterial({color:STATUS.idle, toneMapped:false})); light.position.set(x, .66, z + .395); scene.add(light);
  return {screen, light, lamp:new THREE.Vector3(lx + .2, 1.16, z + .2)};
}

const PROPS = { // one thing beside each desk that says what the agent does
  researcher:p => { p.box(.75, 1.7, .36, C.woodDark, 0, .85, 0); for (let s = 0; s < 4; s++) { p.box(.66, .3, .05, C.dark, 0, .28 + s * .4, .17, 0); for (let i = 0; i < 6; i++) p.box(.075, .2 + (i * 7 % 3) * .03, .1, [C.blue, C.red, C.white, C.amber, C.sky][(i + s) % 5], -.25 + i * .1, .26 + s * .4, .2, .005); } },
  strategist:p => { p.box(1.1, .8, .05, C.white, 0, 1.3, 0).box(1.16, .05, .09, C.grey, 0, .9, 0); for (const s of [-1, 1]) p.box(.04, 1.7, .04, C.grey, s * .5, .85, -.05); [.18, .3, .25, .48].forEach((h, i) => p.box(.12, h, .02, i === 3 ? C.red : C.blue, -.33 + i * .2, 1 + h / 2, .035, .005)); },
  writer:p => { p.box(.5, .5, .42, C.white, 0, .25, 0); for (let i = 0; i < 7; i++) p.box(.34, .03, .26, i % 3 ? C.paper : C.sky, (i % 2) * .03, .52 + i * .032, 0, .004, i * .09); p.cyl(.05, .04, .13, C.navy, .16, .8, .02).add(new THREE.ConeGeometry(.02, .2, 8), C.red, .17, .9, .02, 0, 0, .2); },
  image:p => { for (const s of [-1, 1]) p.add(new THREE.BoxGeometry(.05, 1.7, .05), C.woodDark, s * .2, .84, .02, 0, 0, s * .1); p.add(new THREE.BoxGeometry(.05, 1.6, .05), C.woodDark, 0, .78, -.24, .28); p.box(.85, .66, .05, C.paper, 0, 1.15, .08).box(.7, .2, .03, C.blue, 0, .97, .1, 0).box(.7, .3, .03, C.sky, 0, 1.22, .1, 0); p.ball(.09, C.amber, .17, 1.24, .1); p.box(.7, .05, .14, C.woodDark, 0, .8, .1); },
  video:p => { for (let i = 0; i < 3; i++) { const a = i * 2.1; p.add(new THREE.CylinderGeometry(.02, .025, 1.15, 8), C.dark, Math.sin(a) * .2, .55, Math.cos(a) * .2, -Math.cos(a) * .35, 0, Math.sin(a) * .35); } p.box(.26, .26, .46, C.navy, 0, 1.25, 0).cyl(.1, .12, .2, C.dark, 0, 1.25, .3, Math.PI / 2).cyl(.11, .11, .05, C.grey, 0, 1.46, -.1, 0, Math.PI / 2).cyl(.11, .11, .05, C.grey, 0, 1.46, .14, 0, Math.PI / 2).ball(.025, C.red, .09, 1.35, .23); },
  instagram:p => { p.box(.72, 1.4, .08, C.navy, 0, .85, 0, .09).box(.63, 1.22, .03, C.white, 0, .86, .035, .05).box(.53, .5, .02, "#f3a6c4", 0, 1.02, .055, .03).box(.53, .06, .02, C.grey, 0, .67, .055, .01).box(.36, .06, .02, C.grey, -.085, .56, .055, .01).ball(.06, C.red, -.19, .41, .05); p.box(.6, .1, .35, C.grey, 0, .08, 0); },
  youtube:p => { p.box(.95, .58, .07, C.navy, 0, 1.05, 0, .04).box(.95, .14, .07, C.white, 0, 1.45, 0, .02); for (let i = 0; i < 4; i++) p.box(.1, .13, .075, C.navy, -.36 + i * .24, 1.45, 0, 0, 0); p.add(new THREE.CylinderGeometry(.17, .17, .03, 3), C.white, 0, 1.05, .05, Math.PI / 2, 0, -Math.PI / 2); p.box(.06, .8, .06, C.grey, 0, .4, -.03).box(.5, .06, .36, C.grey, 0, .03, 0); },
  replies:p => { p.box(.85, .5, .14, C.blue, .06, 1.35, 0, .07).add(new THREE.ConeGeometry(.1, .2, 4), C.blue, -.2, 1.04, 0, Math.PI).box(.6, .36, .12, C.white, .24, .86, .13, .06); for (let i = 0; i < 3; i++) { p.ball(.05, C.white, -.14 + i * .2, 1.36, .07).ball(.035, C.navy, .1 + i * .14, .86, .19); } p.box(.05, 1, .05, C.grey, 0, .5, -.06).box(.5, .06, .36, C.grey, 0, .03, 0); },
  earner:p => { p.box(.7, .75, .6, C.navy, 0, .4, 0, .05).box(.56, .6, .04, C.dark, 0, .4, .3, .03).cyl(.1, .1, .05, C.grey, .05, .42, .34, Math.PI / 2); [5, 8, 3].forEach((n, s) => { for (let i = 0; i < n; i++) p.cyl(.1, .1, .035, i % 2 ? C.amber : "#d99a12", -.2 + s * .22, .8 + i * .037, .02); }); },
};

// ---------- people ----------
function buildPerson([shirt, trousers, hair, skin, style, extra], small) {
  const root = new THREE.Group(), body = new THREE.Group(); root.add(body);
  const pivot = (parent, x, y, z, parts) => { const g = new THREE.Group(); g.position.set(x, y, z); g.add(parts.mesh()); parent.add(g); return g; };
  const shade = c => "#" + new THREE.Color(c).multiplyScalar(.72).getHexString();
  const t = new Parts().box(.4, .5, .25, shirt, 0, .29, 0, .115).box(.35, .2, .245, trousers, 0, .02, 0, .08).box(.36, .035, .255, shade(trousers), 0, .1, 0, .015).cyl(.065, .075, .14, skin, 0, .56, 0).ring(.085, .026, extra === "suit" ? C.white : shade(shirt), 0, .525, .005, Math.PI / 2);
  if (extra === "suit") t.box(.11, .3, .02, C.white, 0, .36, .12, .008).box(.045, .26, .02, C.red, 0, .34, .132, .008);
  if (extra === "tie") t.box(.05, .28, .02, C.blue, 0, .34, .126, .008);
  if (extra === "scarf") t.ring(.1, .05, C.sky, 0, .54, .01, Math.PI / 2).box(.09, .26, .05, C.sky, .08, .38, .13, .02);
  if (extra === "badge") t.box(.012, .2, .012, C.navy, -.05, .42, .125, 0).box(.012, .2, .012, C.navy, .05, .42, .125, 0).box(.1, .13, .014, C.white, 0, .27, .132, .005).box(.06, .03, .016, C.blue, 0, .29, .134, 0);
  const torso = pivot(body, 0, .76, 0, t);
  const h = new Parts().ball(.235, skin, 0, .2, 0, 1.05).ball(.032, skin, 0, .165, .236);
  for (const s of [-1, 1]) h.ball(.045, skin, s * .235, .18, 0).cap(.011, .05, hair, s * .088, .3, .212, 0, Math.PI / 2 - s * .14).ball(.03, "#e8908a", s * .135, .135, .183, .6);
  const cap = new THREE.SphereGeometry(.257, 24, 12, 0, Math.PI * 2, 0, 1.35); cap.rotateX(-.42); h.add(cap, hair, 0, .22, -.015);
  if (style !== "cap" && extra !== "beret") h.add(new THREE.SphereGeometry(.13, 16, 10).scale(1.25, .5, .7), hair, -.05, .4, .11, .5, 0, .2);
  if (style === "bun") h.ball(.115, hair, 0, .46, -.13);
  if (style === "long") h.box(.45, .46, .17, hair, 0, .08, -.15, .085);
  if (style === "curly") for (let i = 0; i < 14; i++) { const a = i * 2.4, q = .07 + (i % 7) * .027; h.ball(.088, hair, Math.sin(a) * q, .44 - q * .35, Math.cos(a) * q - .04); }
  if (style === "cap") { const c = new THREE.SphereGeometry(.268, 24, 10, 0, Math.PI * 2, 0, 1.2); h.add(c, C.red, 0, .235, -.01).box(.28, .025, .22, C.red, 0, .33, .26, .012); }
  if (extra === "beret") h.add(new THREE.SphereGeometry(.25, 20, 12).scale(1.1, .36, 1.1), C.navy, .05, .42, -.03, 0, 0, -.16).ball(.025, C.navy, .07, .52, -.03);
  if (extra === "glasses") { for (const s of [-1, 1]) h.ring(.058, .009, C.navy, s * .088, .215, .24).box(.01, .012, .2, C.navy, s * .17, .22, .15, 0); h.box(.05, .012, .012, C.navy, 0, .225, .245, 0); }
  if (extra === "headset") h.ring(.265, .016, C.navy, 0, .2, 0, 0, Math.PI).box(.05, .12, .11, C.navy, -.262, .18, 0, .02).box(.05, .12, .11, C.navy, .262, .18, 0, .02).cap(.008, .16, C.navy, -.2, .1, .13, 1.1, -.35);
  const head = pivot(torso, 0, .59, 0, h);
  const face = (x, y, z, parts) => { const g = new THREE.Group(); g.position.set(x, y, z); g.add(parts.mesh(false)); head.add(g); return g; };
  const eyes = face(0, .215, .213, new Parts().ball(.03, "#151a2b", -.085, 0, 0, 1.25).ball(.03, "#151a2b", .085, 0, 0, 1.25).ball(.01, C.white, -.077, .013, .026).ball(.01, C.white, .093, .013, .026));
  const mouth = face(0, .1, .212, new Parts().ring(.042, .009, "#7d2f2b", 0, .02, 0, 0, Math.PI, Math.PI));
  const arm = s => { const sh = pivot(torso, s * .235, .47, 0, new Parts().cap(.058, .17, shirt, 0, -.1, 0)); const el = pivot(sh, 0, -.23, 0, new Parts().cap(.05, .06, shirt, 0, -.03, 0).cap(.04, .14, skin, 0, -.13, 0).ball(.053, skin, 0, -.255, 0).cap(.016, .03, skin, -s * .04, -.255, .025, .4)); return {sh, el}; };
  const leg = s => { const hip = pivot(body, s * .1, .76, 0, new Parts().cap(.078, .26, trousers, 0, -.18, 0)); const knee = pivot(hip, 0, -.37, 0, new Parts().cap(.065, .22, trousers, 0, -.14, 0).box(.14, .1, .26, C.white, 0, -.325, .045, .045).box(.145, .03, .265, shade(shirt), 0, -.37, .045, .012)); return {hip, knee}; };
  const P = {root, body, torso, head, eyes, mouth, armL:arm(-1), armR:arm(1), legL:leg(-1), legR:leg(1)};
  P.paper = new Parts().box(.27, .35, .02, C.paper, 0, 0, 0, .005).box(.19, .025, .024, C.blue, 0, .09, 0, 0).box(.19, .018, .024, C.grey, 0, .02, 0, 0).box(.13, .018, .024, C.grey, -.03, -.04, 0, 0).mesh();
  P.paper.position.set(0, .3, .4); P.paper.visible = false; torso.add(P.paper);
  P.cup = new Parts().cyl(.045, .036, .1, C.white, 0, 0, 0).cyl(.047, .047, .03, C.red, 0, .02, 0).mesh(); P.cup.position.set(0, -.27, .06); P.cup.rotation.x = 1.3; P.cup.visible = false; P.armR.el.add(P.cup);
  if (small) root.scale.setScalar(.85);
  return P;
}
function buildDog() {
  const root = new THREE.Group(), fur = "#d99b5c", light = "#f6e4cc";
  const body = new THREE.Group(); body.position.y = .27; root.add(body); body.add(new Parts().cap(.11, .26, fur, 0, 0, 0, Math.PI / 2).ball(.1, light, 0, -.02, .15).ring(.085, .018, C.red, 0, .07, .2, .6).mesh());
  const head = new THREE.Group(); head.position.set(0, .15, .24); body.add(head);
  head.add(new Parts().ball(.115, fur, 0, .03, 0).box(.1, .08, .13, light, 0, 0, .11, .035).ball(.022, "#151a2b", 0, .03, .175).ball(.017, "#151a2b", -.05, .065, .096).ball(.017, "#151a2b", .05, .065, .096).box(.05, .12, .07, "#a8693a", -.105, .03, -.01, .025).box(.05, .12, .07, "#a8693a", .105, .03, -.01, .025).mesh());
  const tail = new THREE.Group(); tail.position.set(0, .06, -.22); body.add(tail); tail.add(new Parts().cap(.025, .16, fur, 0, .09, -.03, -.35).mesh());
  const legs = [[-1, 1], [1, 1], [-1, -1], [1, -1]].map(([s, f]) => { const g = new THREE.Group(); g.position.set(s * .07, -.03, f * .15); g.add(new Parts().cap(.03, .15, fur, 0, -.11, 0).ball(.036, light, 0, -.2, .012, .7).mesh()); body.add(g); return g; });
  return {root, body, head, tail, legs};
}

export function createOffice(box, {onPick, names}) {
  const renderer = new THREE.WebGLRenderer({antialias:true, powerPreference:"high-performance"});
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.toneMapping = THREE.NeutralToneMapping;
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFShadowMap;
  renderer.domElement.setAttribute("aria-hidden", "true"); // the agent list below shows the same in text
  const labels = document.createElement("div"); labels.className = "labels"; labels.setAttribute("aria-hidden", "true");
  box.prepend(renderer.domElement, labels);
  const scene = new THREE.Scene(); scene.background = new THREE.Color(LIGHT.day[0]);
  const pmrem = new THREE.PMREMGenerator(renderer); scene.environment = pmrem.fromScene(new RoomEnvironment(), .04).texture; pmrem.dispose();
  const hemi = new THREE.HemisphereLight("#ffffff", "#c9b9a4", 1); scene.add(hemi);
  const sun = new THREE.DirectionalLight("#fff", 2.5); sun.castShadow = true; sun.target.position.set(3.5, 0, 0); scene.add(sun, sun.target);
  sun.shadow.mapSize.set(3072, 3072); sun.shadow.normalBias = .03; sun.shadow.radius = 4; Object.assign(sun.shadow.camera, {left:-18, right:18, top:14, bottom:-14, near:1, far:50});
  const camera = new THREE.PerspectiveCamera(32, 1, 1, 140);
  const controls = new OrbitControls(camera, renderer.domElement);
  Object.assign(controls, {enableDamping:true, minDistance:5, maxDistance:95, maxPolarAngle:1.38, minAzimuthAngle:-.6, maxAzimuthAngle:1.3, enablePan:false, enableZoom:false});
  renderer.domElement.style.touchAction = "pan-y"; // a phone can still scroll past the office
  const portraits = {}; { // a small photo of everyone for the cards below the office
    const s = new THREE.Scene(), cam = new THREE.PerspectiveCamera(24, 1, .1, 20), key = new THREE.DirectionalLight("#fff6ea", 2.6); s.background = new THREE.Color("#dbe6fc"); s.environment = scene.environment; s.environmentIntensity = .5;
    key.position.set(2, 4, 4); cam.position.set(.55, 1.62, 2.5); cam.lookAt(0, 1.47, 0); s.add(key, new THREE.HemisphereLight("#ffffff", "#c9b9a4", 1.4));
    const ratio = renderer.getPixelRatio(); renderer.setPixelRatio(1); renderer.setSize(160, 160, false);
    for (const [role, look] of Object.entries(LOOKS)) { const P = buildPerson(look); s.add(P.root); renderer.render(s, cam); portraits[role] = renderer.domElement.toDataURL("image/png"); s.remove(P.root); P.root.traverse(m => m.geometry?.dispose()); }
    renderer.setPixelRatio(ratio);
  }
  const room = buildRoom(scene), bulbs = new Parts();

  // Big screen behind the lead
  const board = document.createElement("canvas"); board.width = 1280; board.height = 460;
  const boardTex = new THREE.CanvasTexture(board); boardTex.colorSpace = THREE.SRGBColorSpace; boardTex.anisotropy = 8;
  const tv = new THREE.Mesh(new THREE.PlaneGeometry(5.5, 1.977), new THREE.MeshBasicMaterial({map:boardTex, toneMapped:false})); tv.position.set(0, 2.3, -8.5);
  scene.add(new Parts().box(5.7, 2.15, .1, C.navy, 0, 2.3, -8.57).mesh(), tv);
  function drawBoard(run) {
    const g = board.getContext("2d"), font = '"Segoe UI","Nirmala UI",sans-serif';
    g.fillStyle = "#0b1b3f"; g.fillRect(0, 0, 1280, 460);
    const jobs = run ? run.nodes.filter(n => n.id !== "lead") : [], done = jobs.filter(n => n.status === "done").length;
    const title = !run ? "Ready for work" : {running:jobs.length ? "Team at work" : "Planning", done:"Work finished", failed:"Work failed", stopped:"Stopped"}[run.state];
    g.fillStyle = "#fff"; g.font = `700 92px ${font}`; g.fillText(title, 60, 140);
    g.fillStyle = "#a9c4ff"; g.font = `400 46px ${font}`;
    let text = run ? run.task.replace(/\s+/g, " ") : "Give the team a task to begin";
    while (g.measureText(text).width > 1150) text = text.replace(/.…?$/u, "…");
    g.fillText(text, 60, 225);
    if (jobs.length) {
      const w = (1160 - (jobs.length - 1) * 12) / jobs.length;
      jobs.forEach((n, i) => { g.fillStyle = {done:"#35c481", working:"#4f7df9", asking:"#f2b01e", failed:"#ff5b5e"}[n.status] || "#33446f"; g.fillRect(60 + i * (w + 12), 290, w, 44); });
      g.fillStyle = "#fff"; g.font = `600 44px ${font}`; g.fillText(`${done} of ${jobs.length} done`, 60, 405);
    }
    boardTex.needsUpdate = true;
  }

  // ---------- who sits where ----------
  const people = new Map(), desks = {lead:{x:0, z:LEAD_Z, lane:LEAD_LANE, ...buildDesk(scene, 0, LEAD_Z, true, bulbs)}};
  ROLES.forEach((r, i) => {
    const x = COLS[i % 3], z = ROWS[Math.floor(i / 3)];
    desks[r] = {x, z, lane:LANES[1 + Math.floor(i / 3)], ...buildDesk(scene, x, z, false, bulbs)};
    const p = new Parts(); PROPS[r](p); const m = p.mesh(); m.position.set(x + 1.65, 0, z + .1); m.rotation.y = -.12; scene.add(m);
  });
  { const p = new Parts(); PROPS.video(p); const m = p.mesh(); m.position.set(14.2, 0, -5.35); m.rotation.y = Math.PI; scene.add(m); } // studio camera
  const bulb = new THREE.Mesh(mergeGeometries(bulbs.list), new THREE.MeshBasicMaterial({color:"#dfe4ee", toneMapped:false})); scene.add(bulb);
  const glowTex = canvasTex(64, 64, g => { const r = g.createRadialGradient(32, 32, 0, 32, 32, 32); r.addColorStop(0, "rgba(255,214,140,.9)"); r.addColorStop(.35, "rgba(255,196,110,.28)"); r.addColorStop(1, "rgba(255,190,100,0)"); g.fillStyle = r; g.fillRect(0, 0, 64, 64); });
  const glow = new THREE.SpriteMaterial({map:glowTex, blending:THREE.AdditiveBlending, depthWrite:false, transparent:true, opacity:0});
  Object.values(desks).forEach(d => { const s = new THREE.Sprite(glow); s.position.copy(d.lamp); s.scale.setScalar(1.5); scene.add(s); });
  const lamps = [[-6, -1], [0, -5.2], [0, 2.4], [-6, 5], [6, 1], [6, 6], [14.2, -1], [14, 5.3]].map(([x, z]) => { const l = new THREE.PointLight("#ffc98a", 0, 9, 2); l.position.set(x, 2.5, z); l.visible = false; scene.add(l); return l; });

  const v = (x, z) => new THREE.Vector2(x, z);
  const seatOf = d => ({sit:true, say:["Walking back to the desk", ""], face:v(0, 1), pos:v(d.x, d.z + SEAT), out:d === desks.lead ? [v(1.9, d.z + SEAT), v(1.9, d.lane)] : [v(d.x + .6, d.z + SEAT), v(d.x + .6, d.lane)]});
  const spot = (x, z, lane, look, more = {}) => ({pos:v(x, z), out:[v(x, lane)], look:v(...look), ...more});
  const visitOf = (d, i) => d === desks.lead ? spot(-1.5 + (i % 4), LEAD_LANE - .4, LEAD_LANE, [0, LEAD_Z]) : spot(d.x - .8, d.lane + .25, d.lane, [d.x, d.z + SEAT]);
  const helperSpot = (d, i) => { const [dx, dz] = [[-1.5, -.55], [-1.5, .35], [1.35, -.95], [-2.15, -.1]][i % 4]; return spot(d.x + dx, d.z + dz, d.lane, [d.x, d.z]); };
  const BREAKS = [spot(-7, -7.45, LEAD_LANE, [-7, -8.5], {coffee:true, say:["Going for a coffee", "Having a coffee"]}), spot(13.55, -1.28, LANES[2], [13.55, 2], {sit:true, say:["Going to the sofa", "Resting on the sofa"]}), spot(15.6, -.55, LANES[2], [16.4, -.55], {play:true, say:["Going to the arcade", "Playing the arcade"]}), spot(14.95, -1.28, LANES[2], [14.95, 2], {sit:true, say:["Going to the sofa", "Resting on the sofa"]})];
  const STUDIO = spot(14.2, -4.68, LEAD_LANE, [14.2, -7.5], {film:true, say:["Going to the studio", "Filming in the studio"]});
  const ENTRANCE = {say:["Leaving the office", ""], pos:v(DOOR, NORTH + .4), out:[v(DOOR, LEAD_LANE)]};
  const ringPoint = a => v(MEET[0] + Math.cos(a) * 1.72, MEET[1] + Math.sin(a) * 1.72);
  const meetSpot = i => { // around the table; the lead (0) stands by the whiteboard
    const a = -.45 + i * Math.PI * 2 / 10, way = []; let turnBy = Math.atan2(Math.sin(a - 3.75), Math.cos(a - 3.75)); const steps = Math.ceil(Math.abs(turnBy) / .5);
    for (let k = steps - 1; k >= 0; k--) way.push(ringPoint(3.75 + turnBy * k / Math.max(1, steps)));
    return {pos:ringPoint(a), out:[...way, v(11.5, LANES[3])], look:v(...MEET), meet:true, say:["Going to the meeting", "Planning with the team"]};
  };
  function route(from, to) { // walk in the aisles only, never through a desk
    const a = from.out.at(-1), b = to.out.at(-1), pts = [...from.out];
    if (Math.abs(a.y - b.y) > .01) { const x = HALLS.reduce((m, h) => Math.abs(a.x - h) + Math.abs(b.x - h) < Math.abs(a.x - m) + Math.abs(b.x - m) ? h : m); pts.push(v(x, a.y), v(x, b.y)); }
    return [...pts, ...[...to.out].reverse(), to.pos];
  }
  function interrupt(o) { // stop what they are doing, and continue from where they really stand
    if (o.queue[0]?.path?.length) {
      const r = o.P.root.position, here = v(r.x, r.z), lane = LANES.reduce((m, l) => Math.abs(l - r.z) < Math.abs(m - r.z) ? l : m);
      o.at = {pos:here, out:[HALLS.some(h => Math.abs(h - r.x) < .15) ? here : v(r.x, lane)]};
    }
    o.queue.length = 0; o.out = false; o.cheer = 0; o.P.paper.visible = false;
  }
  function person(id, role, look, home, small, from) {
    const P = buildPerson(look, small), el = document.createElement("div"); el.className = "tag";
    el.append(document.createElement("b"), document.createElement("span")); labels.append(el); scene.add(P.root);
    const o = {id, role, P, el, home, post:home, at:from || home, queue:[], status:"idle", t:Math.random() * 9, sit:home.sit && !from ? 1 : 0, helper:!!small};
    P.root.position.set(o.at.pos.x, 0, o.at.pos.y); P.root.traverse(m => m.userData.person = o); people.set(id, o); return o;
  }
  person("lead", "lead", LOOKS.lead, seatOf(desks.lead));
  ROLES.forEach(r => person(r, r, LOOKS[r], seatOf(desks[r])));
  const go = (o, to, then, wait = 0) => o.queue.push({to, then, wait});
  const station = (o, post) => { o.post = post; if (o.at !== post || o.queue.length) go(o, post); };

  // ---------- live agents -> people ----------
  let speaker = null, runId = null, actors = new Map(), still = false, current = null, meeting = false, planning = 0; // actors: agent id -> person
  const residents = () => [...people.values()].filter(o => !o.helper);
  const leave = o => { interrupt(o); go(o, ENTRANCE, () => { o.gone = true; }); };
  function endMeeting() { if (!meeting) return; meeting = false; residents().forEach((o, i) => { interrupt(o); o.queue.push({hold:i * .12}); station(o, o.home); }); }
  function setRun(run) {
    if (run.id !== runId) {
      runId = run.id; planning = 0; for (const o of people.values()) { if (o.helper) leave(o); o.status = "idle"; o.node = null; } actors = new Map();
    }
    current = run; if (run.nodes.length > 1 || run.state !== "running") planning = 0; if (run.nodes.length > 1 || run.state !== "running") endMeeting();
    run.nodes.forEach(n => {
      let o = actors.get(n.id);
      if (!o) {
        const free = people.get(n.role);
        if (free && !free.node) o = free;
        else { // a sub-agent, or a second agent with the same job, comes in through the door
          const i = [...actors.values()].filter(a => a.helper && a.role === n.role).length, look = [...LOOKS[n.role]];
          look[2] = ["#3b2418", "#17130f", "#8a5a34", "#5b3a24"][i % 4]; look[3] = ["#e5b48f", "#8d5a3b", "#c98f66", "#f0c4a2"][i % 4]; look[4] = ["long", "short", "bun", "curly"][i % 4]; look[5] = "badge";
          const place = helperSpot(desks[n.role], i);
          o = person(run.id + n.id, n.role, look, place, true, still ? place : ENTRANCE); if (!still) go(o, place);
        }
        actors.set(n.id, o);
      }
      const before = o.node?.status; o.node = n; o.status = n.status;
      if (before === n.status) return;
      if (n.status === "working" && !o.helper && !meeting) {
        const post = n.role === "video" ? STUDIO : o.home; // filming happens in the studio
        if (o.out || o.post !== post) { interrupt(o); station(o, post); }
      }
      if (before && n.status === "done" && !still && n.id !== "lead") {
        o.cheer = 1.4;
        const next = run.nodes.find(k => k.depends_on.includes(n.id)), to = n.parent !== "lead" ? n.role : next ? next.role : "lead", who = to === "lead" ? "the lead" : "the " + names[to].replace(/^[A-Z](?=[a-z])/, c => c.toLowerCase());
        o.queue.push({hold:1.3}, {paper:true}); go(o, {...visitOf(desks[to], ROLES.indexOf(o.role)), say:[`Taking the finished work to ${who}`, `Giving the work to ${who}`]}, () => { o.P.paper.visible = false; }, .9); station(o, o.home); // hand the work over
      } else if (["failed", "stopped"].includes(n.status) && o.post !== o.home) station(o, o.home);
    });
    drawBoard(run);
  }

  // ---------- animation ----------
  const ease = (from, to, dt, speed = 9) => from + (to - from) * (1 - Math.exp(-dt * speed));
  const turn = (o, x, z, dt) => { const r = (o.P?.root || o.root), want = Math.atan2(x, z), d = Math.atan2(Math.sin(want - r.rotation.y), Math.cos(want - r.rotation.y)); r.rotation.y += d * (1 - Math.exp(-dt * 9)); };
  function animate(o, dt) {
    const {P} = o, r = P.root.position; o.t += dt; let walking = false;
    const job = o.queue[0];
    if (job?.hold !== undefined) { if ((job.hold -= dt) <= 0) o.queue.shift(); }
    else if (job?.paper) { P.paper.visible = true; o.queue.shift(); }
    else if (job) {
      job.path ??= route(o.at, job.to);
      const next = job.path[0];
      if (next) {
        if (o.sit > .15) o.sit = ease(o.sit, 0, dt, 8); // stand up first
        else {
          walking = true; const dx = next.x - r.x, dz = next.y - r.z, d = Math.hypot(dx, dz), step = dt * (meeting || o.queue.length > 2 ? 3.6 : 2.6);
          if (d <= step) { r.x = next.x; r.z = next.y; job.path.shift(); } else { r.x += dx / d * step; r.z += dz / d * step; turn(o, dx, dz, dt); }
        }
      } else {
        o.at = job.to;
        if (!job.did) { job.did = true; job.then?.(); }
        if ((job.wait -= dt) <= 0) o.queue.shift();
      }
    }
    const here = !walking && !job?.path?.length ? o.at : null, posted = here && here === o.post && !o.queue.length, s = posted ? o.status : "idle", t = o.t, lead = o.id === "lead";
    if (here) { if (here.face) turn(o, here.face.x, here.face.y, dt); else if (here.look) turn(o, here.look.x - r.x, here.look.y - r.z, dt); }
    const sitting = here?.sit && s !== "asking" && !(o.cheer > 0);
    if (!walking && !job?.path?.length) o.sit = ease(o.sit, sitting ? 1 : 0, dt, 6);
    // target pose: shoulders, elbows, arms out, legs, knees, head, torso, smile
    let aL = -.05, aR = -.05, eL = -.2, eR = -.2, oL = .08, oR = .08, lL = 0, lR = 0, kL = 0, kR = 0, hx = 0, hy = 0, tx = 0, bob = Math.sin(t * 1.7) * .005, smile = 1;
    if (walking) {
      const w = Math.sin(t * 10.5); lL = w * .62; lR = -w * .62; kL = Math.max(0, -w) * .8; kR = Math.max(0, w) * .8; aL = -w * .5; aR = w * .5; eL = eR = -.55; bob = Math.abs(Math.cos(t * 10.5)) * .035; tx = .06;
      if (P.cup.visible) { aR = -.5; eR = -1.25; }
    } else if (o.cheer > 0) { o.cheer -= dt; aL = aR = -2.7; eL = eR = -.25; oL = oR = .35 + Math.sin(t * 16) * .14; bob = Math.abs(Math.sin(t * 9)) * .14; hx = -.15; smile = 1.5; }
    else if (here?.meet) {
      hy = lead ? Math.sin(t * .9) * .7 : Math.sin(t * .5 + o.home.pos.x) * .25; hx = lead ? -.05 : Math.sin(t * 2.2 + o.home.pos.y) > .82 ? .22 : .02; // the others nod
      if (lead) { aR = -1.25 + Math.sin(t * 2.3) * .35; eR = -.35; aL = -.45 + Math.sin(t * 1.7) * .25; eL = -1.1; } else { aL = aR = -.35; eL = eR = -1.5; oL = oR = -.3; }
    } else if (here?.film && s === "working") { aL = -1.15; aR = -1.2 + Math.sin(t * 1.3) * .08; eL = eR = -.45; oL = oR = -.18; tx = .14; hx = .02; hy = Math.sin(t * .7) * .1; }
    else if (s === "working") {
      aL = aR = -.52; eL = -1.1 + Math.sin(t * 17) * .09; eR = -1.1 + Math.sin(t * 19 + 1) * .09; oL = oR = -.08; tx = .1; hx = .13 + Math.sin(t * 1.1) * .04; hy = Math.sin(t * .6) * .16; smile = .6;
      if (o.helper) { aL = aR = -.6; eL = -1.15; eR = -1.2 + Math.sin(t * 14) * .12; P.paper.visible = true; hx = .3; }
      else if (Math.sin(t * .37) > .93) { eR = -2.35; aR = -.75; hx = -.12; hy = .35; } // stops to think
    } else if (s === "asking") { aR = -2.75; eR = -.25; oR = .25 + Math.sin(t * 9) * .32; hx = -.1; }
    else if (s === "failed") { hx = .55; tx = .2; aL = aR = -.4; eL = eR = -1.2; smile = -1; }
    else if (here?.coffee) { aR = -.55; eR = -1.4 - Math.max(0, Math.sin(t * 1.3)) * .7; hx = -Math.max(0, Math.sin(t * 1.3)) * .12; }
    else if (here?.play) { aL = aR = -.75; eL = -.8 + Math.sin(t * 13) * .1; eR = -.8 + Math.sin(t * 15) * .14; hy = Math.sin(t * 3) * .08; smile = 1.4; }
    else { aL = aR = -.3 * o.sit - .05; eL = eR = -.2 - .85 * o.sit; hy = Math.sin(t * .45) * .5; hx = Math.sin(t * .8) * .05; }
    if (o === speaker) { smile = .5 + Math.abs(Math.sin(t * 13) + Math.sin(t * 7.3)) * 1.1; hy *= .3; if (!walking && s !== "working" && !(o.cheer > 0)) { aR = -.75 + Math.sin(t * 3.1) * .22; eR = -1.15 + Math.sin(t * 4.3) * .25; } } // talking
    if (o.helper && s !== "working" && !o.queue.length) P.paper.visible = false;
    if (P.paper.visible && walking) { aL = aR = -.6; eL = eR = -1.05; oL = oR = -.12; }
    const k = o.sit, q = (a, b) => ease(a, b, dt, 12), legs = (L, a, n) => { L.hip.rotation.x = q(L.hip.rotation.x, a * (1 - k) - 1.5 * k); L.knee.rotation.x = q(L.knee.rotation.x, n * (1 - k) + 1.5 * k); };
    legs(P.legL, lL, kL); legs(P.legR, lR, kR);
    for (const [A, a, e, out] of [[P.armL, aL, eL, -oL], [P.armR, aR, eR, oR]]) { A.sh.rotation.x = q(A.sh.rotation.x, a); A.sh.rotation.z = q(A.sh.rotation.z, out); A.el.rotation.x = q(A.el.rotation.x, e); }
    P.head.rotation.x = q(P.head.rotation.x, hx); P.head.rotation.y = ease(P.head.rotation.y, hy, dt, 4); P.torso.rotation.x = q(P.torso.rotation.x, tx);
    P.body.position.y = -.2 * k + bob; P.eyes.scale.y = t % 3.7 < .11 ? .1 : 1; P.mouth.scale.y = ease(P.mouth.scale.y, smile, dt, 8);
  }
  let breakIn = 4, tour = 0;
  function sendOnBreak(o, b) { o.out = b; go(o, b, () => { o.P.cup.visible = !!b.coffee; }, b.coffee ? 5 : 9); go(o, o.home, () => { o.out = false; o.P.cup.visible = false; }); }
  function breaks(dt) { // people with nothing to do take a break: coffee, sofa or the arcade
    if ((breakIn -= dt) > 0) return; breakIn = 4 + Math.random() * 5;
    const busy = residents().filter(o => o.out); if (meeting || planning || busy.length > 2) return;
    const free = residents().filter(o => o.id !== "lead" && !o.queue.length && o.at === o.home && ["idle", "done"].includes(o.status));
    const star = free.includes(subject) ? subject : null, o = star || free[Math.floor(Math.random() * free.length)], open = BREAKS.filter(b => !busy.some(p => p.out.pos.equals(b.pos))), b = star ? open[tour++ % open.length] : open[Math.floor(Math.random() * open.length)]; if (!o || !b) return;
    sendOnBreak(o, b);
  }
  function gather(dt) { // while the lead is really planning, the team stands around the table
    if (!current || current.state !== "running" || current.nodes.length > 1 || meeting || still) return;
    if ((planning += dt) < .8) return;
    meeting = true; residents().forEach((o, i) => { interrupt(o); o.P.cup.visible = false; station(o, meetSpot(i)); });
  }
  const dog = {...buildDog(), at:spot(11.75, -1.75, LANES[2], [13, 2]), path:null, rest:7, t:0, nap:1}; dog.bed = dog.at; dog.root.position.set(11.75, .05, -1.75); scene.add(dog.root);
  function animateDog(dt) {
    dog.t += dt; const r = dog.root.position, next = dog.path?.[0], t = dog.t;
    if (next) {
      const dx = next.x - r.x, dz = next.y - r.z, d = Math.hypot(dx, dz), step = dt * 1.7; dog.nap = ease(dog.nap, 0, dt, 6); r.y = ease(r.y, 0, dt, 6);
      if (d <= step) { r.x = next.x; r.z = next.y; dog.path.shift(); } else { r.x += dx / d * step; r.z += dz / d * step; turn(dog, dx, dz, dt); }
      if (!dog.path.length) { dog.at = dog.to; dog.rest = dog.at === dog.bed ? 12 + Math.random() * 8 : 3 + Math.random() * 4; }
    } else {
      dog.nap = ease(dog.nap, dog.at === dog.bed ? 1 : 0, dt, 3); if (dog.at === dog.bed) r.y = ease(r.y, .05, dt, 3);
      if ((dog.rest -= dt) < 0) { const d = desks[ROLES[Math.floor(Math.random() * 9)]]; dog.to = dog.at !== dog.bed && Math.random() < .45 ? dog.bed : spot(d.x - 1.15, d.lane + .3, d.lane, [d.x, d.z]); dog.path = route(dog.at, dog.to); }
    }
    dog.legs.forEach((g, i) => { g.rotation.x = next ? Math.sin(t * 15 + (i % 3 ? Math.PI : 0)) * .6 : ease(g.rotation.x, dog.nap * (i < 2 ? -1.45 : 1.45), dt, 6); });
    dog.body.position.y = .27 - dog.nap * .14; dog.tail.rotation.z = Math.sin(t * (next ? 14 : 7)) * .5 * (1 - dog.nap * .9); dog.head.rotation.x = dog.nap * .3 + (next ? Math.sin(t * 7) * .05 : 0); dog.head.rotation.z = next ? 0 : Math.sin(t * .8) * .18 * (1 - dog.nap);
  }

  // ---------- light ----------
  const now = {sky:new THREE.Color(), sun:new THREE.Color(), n:{}}; let mood = "day";
  const hour = new Date().getHours() + new Date().getMinutes() / 60, byClock = hour >= 7 && hour < 16.5 ? "day" : hour >= 5.5 && hour < 19 ? "evening" : "night";
  const warm = new THREE.Color("#ffdf9e"), off = new THREE.Color("#dfe4ee");
  function light(dt) {
    const [sky, tone, power, place, up, env, night, exp] = LIGHT[mood], f = dt === null ? 1 : 1 - Math.exp(-dt * 3), n = now.n, mix = (k, to) => n[k] = (n[k] ?? to) + (to - (n[k] ?? to)) * f;
    scene.background.lerp(now.sky.set(sky), f); sun.color.lerp(now.sun.set(tone), f); sun.intensity = mix("power", power); sun.position.set(3.5 + mix("x", place[0]), mix("y", place[1]), mix("z", place[2]));
    hemi.intensity = mix("up", up); scene.environmentIntensity = mix("env", env); renderer.toneMappingExposure = mix("exp", exp);
    const k = mix("night", night); room.dark.opacity = k; glow.opacity = k * .85; bulb.material.color.copy(off).lerp(warm, k);
    lamps.forEach(l => { l.intensity = k * 9; l.visible = k > .02; });
  }
  function decorate() {
    for (const [role, d] of Object.entries(desks)) {
      const o = people.get(role), s = o.status; d.light.material.color.set(STATUS[s]);
      d.screen.material.emissiveIntensity = s === "working" && o.at === o.home ? .8 + (still ? 0 : Math.sin(o.t * 6) * .12) : s === "asking" ? .4 : .06;
    }
    const film = people.get("video"), rolling = film.status === "working" && film.at === STUDIO; room.air.material.color.set(rolling ? "#ff5b5e" : "#6a7693"); room.soft.forEach(m => m.material.color.set(rolling ? "#fffbe8" : "#c8d0e2"));
  }
  const SAY = {asking:"Needs you", done:"Done", failed:"Failed", waiting:"Waiting", skipped:"Skipped", stopped:"Stopped"}, at = new THREE.Vector3();
  const saying = o => o.status === "working" ? (meeting || current?.nodes.length === 1 ? "Planning with the team" : o.node?.note || DOING[o.role]) : SAY[o.status] || "";
  function placeLabels() {
    const w = box.clientWidth, h = box.clientHeight, tiny = w < 620, seen = [];
    for (const o of people.values()) {
      at.set(o.P.root.position.x, o.helper ? 1.66 : 2.02 - .2 * o.sit, o.P.root.position.z).project(camera);
      const show = at.z < 1 && Math.abs(at.x) < 1.05 && Math.abs(at.y) < 1.05 && !((tiny || meeting || movie) && !["working", "asking", "failed"].includes(o.status)) && !(movie && o === subject) || o === speaker; o.el.hidden = !show; if (!show) continue;
      const name = o.helper ? (o.node?.title || names[o.role]) : o.id === "lead" ? "Lead" : names[o.role], say = saying(o), cls = "tag " + o.status + (o.helper ? " helper" : "") + (o === speaker ? " talking" : ""), key = name + say + cls;
      if (o.key !== key) { o.key = key; o.el.className = cls; o.el.firstChild.textContent = name; o.el.lastChild.textContent = say; o.w = o.el.offsetWidth; o.h = o.el.offsetHeight; }
      seen.push({o, x:(at.x + 1) / 2 * w, y:(1 - at.y) / 2 * h, z:at.z});
    }
    seen.sort((a, b) => b.y - a.y).forEach((s, i) => { // nearest first; the ones behind move up
      for (let pass = 0; pass < 6; pass++) { const hit = seen.slice(0, i).find(q => Math.abs(q.x - s.x) < (q.o.w + s.o.w) / 2 + 3 && s.y > q.y - q.o.h - 3 && s.y - s.o.h < q.y + 3); if (!hit) break; s.y = hit.y - hit.o.h - 4; }
      s.o.el.style.transform = `translate(-50%,-100%) translate(${s.x.toFixed(1)}px,${Math.max(s.o.h + 4, s.y).toFixed(1)}px)`; s.o.el.style.zIndex = Math.round((1 - s.z) * 1e5);
    });
  }

  // ---------- camera ----------
  const HOME_AT = new THREE.Vector3(3.3, 0, .35), aim = new THREE.Vector3(), eye = new THREE.Vector3(), gaze = new THREE.Vector3(), WIDE = 32, FILM = 40;
  let movie = null, subject = null, shot = null, held = 0, clock = 0, closer = 1, cut = false, leaving = 0, changed = () => {}; // movie: null, "busy" or a person's id
  const film = document.createElement("div"), filmName = document.createElement("b"), filmText = document.createElement("span"); film.className = "film"; film.hidden = true; film.setAttribute("role", "status"); film.append(filmName, filmText); box.append(film);
  const fullDistance = () => Math.min(92, Math.max(34, 66 / (box.clientWidth / box.clientHeight)));
  const homeEye = v => v.set(.3, .82, 1).normalize().multiplyScalar(fullDistance()).add(HOME_AT);
  const lens = f => { if (camera.fov !== f) { camera.fov = f; camera.updateProjectionMatrix(); } };
  function resetView() { movie = subject = null; leaving = 0; controls.enabled = true; film.hidden = true; box.classList.remove("cinema"); lens(WIDE); controls.target.copy(HOME_AT); homeEye(camera.position); controls.update(); }
  // Each shot: angle from where the person looks, distance, camera height, height we look at, slow drift
  const SHOTS = {
    walk:[[2.65, 3.5, 2.15, 1.15, 0], [.45, 3.9, 1.6, 1.05, 0], [1.45, 4.3, 1.9, 1, 0], [-2.5, 5.2, 3.1, .9, 0]],
    desk:[[.6, 3.5, 1.95, 1, .05], [-.55, 2.8, 1.6, 1.1, -.04], [2.55, 2.5, 2.1, .95, .04], [1.05, 6.4, 3.7, .8, .05], [-1.15, 3.3, 1.5, 1, .05]],
    stand:[[.55, 3.3, 1.75, 1.15, .05], [2.5, 3.6, 2.1, 1, -.05], [-1.2, 4, 1.7, 1, .05], [-2.5, 5, 2.9, 1, .05]],
    meet:[[.35, 5.2, 3.7, .85, .1], [-.9, 4.7, 3.3, .9, .1], [1.3, 4.9, 3.4, .9, -.1]]};
  const spotFor = (s, out) => {
    const p = s.kind === "meet" ? MEET : [subject.P.root.position.x, subject.P.root.position.z], a = (s.kind === "meet" ? 0 : s.kind === "walk" ? subject.P.root.rotation.y : s.facing) + s.v[0] + s.v[4] * s.age, d = s.v[1] * closer;
    return out.set(p[0] + Math.sin(a) * d, s.v[2] * (.5 + closer / 2), p[1] + Math.cos(a) * d);
  };
  const inside = v => v.x > WEST + .5 && v.z > NORTH + .6; // never film from behind a wall
  function pickShot(kind) {
    const list = SHOTS[kind], from = shot?.kind === kind ? shot.i + 1 : 0; let best = null;
    for (let k = 0; k < list.length && !best; k++) { const i = (from + k) % list.length, s = {kind, i, v:list[i], age:0, facing:subject.P.root.rotation.y}; if (inside(spotFor(s, eye))) best = s; }
    best ??= {kind, i:0, v:list[0], age:0, facing:subject.P.root.rotation.y};
    cut = !!shot; shot = best; held = kind === "walk" ? 4.5 : 6.5; // the first move is a flight, the next ones are film cuts
  }
  function chooseStar(dt) {
    clock -= dt; const busy = [...people.values()].filter(o => ["working", "asking"].includes(o.status) && (o.id !== "lead" || meeting || current?.nodes.every(n => n.id === "lead" || n.status !== "working")));
    const urgent = busy.find(o => o.status === "asking"), gone = !subject || !people.has(subject.id), finished = busy.length && !busy.includes(subject) && !subject?.queue.length;
    if (clock > 0 && !gone && !finished && !(urgent && subject !== urgent)) return;
    const from = busy.length ? busy : residents(), next = urgent || from[(from.indexOf(subject) + 1) % from.length]; clock = 13;
    if (next !== subject) { subject = next; if (shot) { shot = {...shot, kind:""}; } }
  }
  function caption(o, walking) {
    const job = o.queue[0], say = job?.to?.say, where = walking ? say?.[0] || "Coming in to help" : (o.at?.say?.[1] && o.status !== "asking" ? o.at.say[1] : "");
    const text = where || (o.cheer > 0 ? "Finished!" : o.status === "working" ? o.node?.note || DOING[o.role] : {asking:"Needs your answer", done:"Work is done", failed:"Could not finish", waiting:"Waiting for the others", idle:"At the desk, ready for work"}[o.status] || "At the desk");
    const name = o.helper ? o.node?.title || names[o.role] : o.id === "lead" ? "Lead" : names[o.role], full = text + (!walking && o.status === "working" && o.node?.title && o.id !== "lead" && !meeting ? ": " + o.node.title : "");
    if (filmName.textContent !== name) filmName.textContent = name; if (filmText.textContent !== full) filmText.textContent = full;
  }
  function steer(dt) {
    if (leaving > 0) { // fly back to the whole office, then give the mouse its control back
      leaving -= dt; homeEye(eye); camera.position.lerp(eye, 1 - Math.exp(-dt * 3.2)); gaze.lerp(HOME_AT, 1 - Math.exp(-dt * 3.2)); lens(ease(camera.fov, WIDE, dt, 3)); camera.lookAt(gaze);
      if (leaving <= 0 || camera.position.distanceTo(eye) < .15) resetView(); return;
    }
    if (!movie) return;
    if (movie === "busy") chooseStar(dt); else if (!people.has(movie)) { watch(null); return; }
    if (!subject) return;
    const walking = !!subject.queue[0]?.path?.length && subject.sit < .3, kind = subject.at?.meet && !walking ? "meet" : walking ? "walk" : subject.at?.sit && !(subject.cheer > 0) && subject.status !== "asking" ? "desk" : "stand";
    held -= dt; if (!shot || shot.kind !== kind || held <= 0) pickShot(kind);
    if (!still) shot.age += dt;
    spotFor(shot, eye); eye.x = Math.max(WEST + .5, eye.x); eye.z = Math.max(NORTH + .6, eye.z);
    if (kind === "meet") aim.set(MEET[0], shot.v[3], MEET[1]); else aim.set(subject.P.root.position.x, shot.v[3] - subject.sit * .08, subject.P.root.position.z);
    const k = cut ? 1 : 1 - Math.exp(-dt * (kind === "walk" ? 3.2 : 2.6)), g = cut ? 1 : 1 - Math.exp(-dt * 5); cut = false;
    camera.position.lerp(eye, k); gaze.lerp(aim, g); lens(Math.abs(camera.fov - FILM) < .1 ? FILM : ease(camera.fov, FILM, dt, 3)); camera.lookAt(gaze); caption(subject, walking);
  }
  function watch(id) {
    if (!id) { if (movie) { movie = subject = shot = null; film.hidden = true; box.classList.remove("cinema"); leaving = 3; } changed(null); return; }
    if (!movie && !leaving) gaze.copy(controls.target);
    leaving = 0; movie = id; subject = id === "busy" ? null : people.get(id) || null; if (shot) shot.kind = ""; held = clock = 0; closer = 1; breakIn = Math.min(breakIn, 5); controls.enabled = false; film.hidden = false; box.classList.add("cinema"); changed(id);
  }
  let sized = false;
  new ResizeObserver(() => { const w = box.clientWidth, h = box.clientHeight; if (!w || !h) return; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); if (!sized || (!movie && !leaving)) resetView(); sized = true; frame(0); }).observe(box);

  // ---------- clicking a person ----------
  const ray = new THREE.Raycaster(), mouse = new THREE.Vector2(); let down = null;
  const hit = e => { const b = renderer.domElement.getBoundingClientRect(); mouse.set((e.clientX - b.left) / b.width * 2 - 1, 1 - (e.clientY - b.top) / b.height * 2); ray.setFromCamera(mouse, camera); return ray.intersectObjects([...people.values()].map(o => o.P.root), true)[0]?.object.userData.person; };
  renderer.domElement.addEventListener("pointerdown", e => { down = [e.clientX, e.clientY]; });
  renderer.domElement.addEventListener("pointerup", e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) < 6) { const o = hit(e); if (o) { watch(o.id); if (o.node) onPick(o.node.id); } } down = null; });
  renderer.domElement.addEventListener("pointermove", e => { if (!e.buttons) renderer.domElement.style.cursor = hit(e) ? "pointer" : "grab"; });

  function frame(dt) {
    for (const [id, o] of people) {
      if (o.gone) { scene.remove(o.P.root); o.P.root.traverse(m => m.geometry?.dispose()); o.el.remove(); people.delete(id); continue; }
      animate(o, dt);
    }
    animateDog(dt); decorate(); if (!movie && !leaving) controls.update(); placeLabels(); renderer.render(scene, camera);
  }
  let last = 0, visible = true, slow = 0, tier = 0, turnNo = 0;
  new IntersectionObserver(e => { visible = e[0].isIntersecting; }).observe(box);
  renderer.setAnimationLoop(time => {
    const raw = (time - last) / 1000, dt = Math.min(.05, raw); last = time; if (!visible) return;
    if (raw > 2 && !still) { settle(); if (shot) shot.kind = ""; } // the page was hidden: go straight to where everyone should be now
    slow = raw > .03 && raw < .3 ? slow + raw : Math.max(0, slow - raw * 2); // a slow computer gets a lighter picture
    if (slow > 2 && tier < 2) { tier++; slow = 0; renderer.setPixelRatio(Math.min(renderer.getPixelRatio(), tier === 1 ? 1 : .8)); renderer.shadowMap.autoUpdate = tier < 2; }
    if (tier === 2 && ++turnNo % 3 === 0) renderer.shadowMap.needsUpdate = true;
    light(still ? null : dt); steer(still ? 1 : dt);
    if (!still) { gather(dt); breaks(dt); }
    frame(still ? 0 : dt);
  });
  function settle() { // no movement: everyone is simply in place, in the right pose
    const acting = new Set(actors.values()); meeting = false;
    for (const o of people.values()) {
      if (o.helper && !acting.has(o)) { o.gone = true; continue; }
      o.queue.length = 0; o.out = false; o.cheer = 0; o.P.cup.visible = o.P.paper.visible = false; o.post = o.role === "video" && !o.helper && o.status === "working" ? STUDIO : o.home; o.at = o.post; o.P.root.position.set(o.at.pos.x, 0, o.at.pos.y);
      for (let i = 0; i < 40; i++) animate(o, .05);
    }
  }
  drawBoard(null); mood = byClock; light(null);
  return {
    portraits,
    update(run) { setRun(run); if (still) settle(); },
    setStill(on) { still = on; if (on) settle(); },
    talk(id) { // the camera films whoever speaks when it follows the action
      if (id && movie === "busy") { const s = actors.get(id) || people.get(id); if (s && s !== subject && !meeting) { subject = s; clock = 8; if (shot) shot.kind = ""; } }
      speaker = id ? actors.get(id) || people.get(id) || null : null; },
    setMood(m) { mood = m; }, mood:() => mood,
    watch, watching:() => movie, onWatchChange(f) { changed = f; },
    resetView() { resetView(); changed(null); },
    zoom(f) { if (movie) { closer = THREE.MathUtils.clamp(closer * f, .6, 2.2); return; } const d = camera.position.clone().sub(controls.target); d.setLength(THREE.MathUtils.clamp(d.length() * f, 5, 95)); camera.position.copy(controls.target).add(d); },
    debug:() => ({meeting, movie, subject:subject?.id, shot:shot && shot.kind + shot.i, caption:filmText.textContent, camera:camera.position.toArray().map(n => +n.toFixed(2)), people:[...people.values()].map(o => ({id:o.id, status:o.status, queue:o.queue.length, x:+o.P.root.position.x.toFixed(2), z:+o.P.root.position.z.toFixed(2), posted:o.at === o.post && !o.queue.length})), calls:renderer.info.render.calls, triangles:renderer.info.render.triangles}),
  };
}
