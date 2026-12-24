/** LAN-257: the architecture in space. Knows nothing of React: it is told what to light and says what was pressed. */
import {
  ACESFilmicToneMapping,
  AdditiveBlending,
  BoxGeometry,
  CanvasTexture,
  CatmullRomCurve3,
  Color,
  DirectionalLight,
  Group,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PCFShadowMap,
  PerspectiveCamera,
  PlaneGeometry,
  PMREMGenerator,
  PointLight,
  Raycaster,
  RepeatWrapping,
  Scene,
  SphereGeometry,
  Sprite,
  SpriteMaterial,
  SRGBColorSpace,
  Texture,
  Vector2,
  Vector3,
  WebGLRenderer,
  type WebGLRenderTarget,
} from "three";
import {
  EDGES,
  levelOf,
  litOf,
  MAP,
  nodesInScope,
  numberOf,
  placeNames,
  PLATES,
  toX,
  toZ,
  type Box,
  type Lit,
  type Name,
  type Scope,
} from "../../lib/arch";
import { MIN_W, NODES, STAGES, type ArchNode } from "../../../lib/archmap";
import { buildBody, dimmer, materials, roundedBox, type Body } from "./shapes";
import { buildWire, LAMP, paintWire, patrolPoints, type Wire } from "./wires";

const clamp = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value));

/** Below this width the page puts its controls around the picture, not on it, and names become numbers. */
export const NARROW = 700;

/** Where one looks from: turn, height, distance, and the point looked at. */
interface View {
  turn: number;
  tilt: number;
  far: number;
  x: number;
  z: number;
}
const VIEW_KEYS = ["turn", "tilt", "far", "x", "z"] as const;
const HOME = { turn: -0.215, tilt: 0.72 };
/** On a phone nearly straight and more from above, so that the map fills the width. */
const HOME_NARROW = { turn: -0.13, tilt: 1 };
const FAR = [12, 130] as const;

interface Stand {
  node: ArchNode;
  body: Body;
  paint: ReturnType<typeof materials>;
  dim: (light: number) => void;
  shade: Mesh<PlaneGeometry, MeshBasicMaterial>;
  hit: Mesh;
  /** Height of the plate it stands on. */
  floor: number;
  light: number;
  lift: number;
  name: HTMLElement;
  sub: HTMLElement;
  /** Foot of the name on the screen, and how far the name stands from it. */
  at: Vector3;
  offset: { x: number; y: number } | null;
  wanted: { x: number; y: number };
  place: number | null;
  shown: string;
}

export interface ArchView {
  scope: Scope;
  picked: string | null;
}

export class ArchScene {
  private readonly renderer: WebGLRenderer;
  private readonly scene = new Scene();
  private readonly camera = new PerspectiveCamera(17, 1, 1, 200);
  private readonly root = new Group();
  private readonly surroundings: WebGLRenderTarget;
  private readonly key = new DirectionalLight(0xffffff, 2.5);
  private readonly stands: Stand[];
  private readonly wires: Wire[];
  /** Points along all lines, close enough that a name on a line covers some. */
  private readonly along: Vector3[];
  private readonly lamp: { bulb: Mesh; halo: Sprite; light: PointLight; path: CatmullRomCurve3; length: number };
  private readonly watch: { disconnect(): void }[] = [];
  private readonly unhook: (() => void)[] = [];

  private view: ArchView = { scope: { part: "all", step: -1 }, picked: null };
  private lit: Lit = litOf(this.view.scope, null);
  private hover: string | null = null;
  private readonly now: View = { ...HOME, far: 40, x: 0, z: 0 };
  private readonly goal: View = { ...this.now };
  private readonly lean = { x: 0, y: 0 };
  /** Turned, moved or zoomed by hand since the last time the scene chose where to stand. */
  private own = false;
  private narrow = false;
  private width = 0;
  private height = 0;

  private still = false;
  /** Hardware too slow for a moving picture. */
  private worn = false;
  private inView = true;
  private frame = 0;
  private last = 0;
  private drawn = 0;
  private touched = 0;
  private time = 0;
  private entry = 0;
  private lampHeight = 0.3;
  private named = 0;
  private shadowsDue = true;
  private pace = 1 / 60;
  private level = 0;
  private stuck = false;
  private gone = false;

  constructor(
    private readonly canvas: HTMLCanvasElement,
    private readonly names: HTMLElement,
    private readonly onPick: (id: string | null) => void,
    onLost: () => void,
  ) {
    // Throws where the browser has no WebGL; the page then shows the picture taken in advance.
    this.renderer = new WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
    this.renderer.toneMapping = ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.12;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = PCFShadowMap;
    this.renderer.shadowMap.autoUpdate = false;
    this.surroundings = studio(this.renderer);
    this.scene.environment = this.surroundings.texture;
    this.scene.environmentIntensity = 0.8;
    this.scene.add(this.root);
    this.lights();
    this.floor();
    this.stands = NODES.map((node) => this.stand(node));
    this.wires = EDGES.map(buildWire);
    for (const wire of this.wires) this.root.add(wire.tube, wire.halo);
    this.along = this.wires.flatMap(({ curve, length }) => curve.getSpacedPoints(Math.ceil(length / 0.18)));
    this.lamp = this.buildLamp();
    this.listen(onLost);
  }

  /* ----------------------------------------------------------- what the page asks */

  show(view: ArchView): void {
    const elsewhere = view.scope !== this.view.scope;
    this.view = view;
    this.relight();
    // Left as it stood, the whole picture makes room for the details; a distance set by hand stays.
    if (elsewhere || !this.own) this.aim();
    else if (view.picked) this.nudge(view.picked);
  }
  setHover(id: string | null): void {
    if (this.hover === id) return;
    this.hover = id;
    this.canvas.style.cursor = id ? "pointer" : "";
    this.relight();
  }
  setStill(still: boolean): void {
    this.still = still;
    this.wake();
  }
  zoom(factor: number): void {
    this.goal.far = clamp(this.goal.far * factor, ...FAR);
    this.own = true;
    this.wake();
  }
  home(): void {
    Object.assign(this.goal, this.narrow ? HOME_NARROW : HOME);
    this.aim();
  }
  /** For the check that leaving the page leaves nothing behind. */
  get memory(): { geometries: number; textures: number } {
    return this.renderer.info.memory;
  }
  dispose(): void {
    this.gone = true;
    cancelAnimationFrame(this.frame);
    for (const observer of this.watch) observer.disconnect();
    for (const undo of this.unhook) undo();
    const textures = new Set<Texture>();
    this.scene.traverse((object) => {
      if (!(object instanceof Mesh || object instanceof Sprite)) return;
      object.geometry.dispose();
      for (const material of [object.material].flat()) {
        if (material.map) textures.add(material.map);
        material.dispose();
      }
    });
    for (const texture of textures) texture.dispose();
    this.key.dispose();
    this.surroundings.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.names.replaceChildren();
  }

  /* ------------------------------------------------------------------- building */

  private lights(): void {
    const { key } = this;
    key.position.set(-9, 15, -5);
    key.castShadow = true;
    key.shadow.mapSize.set(2048, 2048);
    Object.assign(key.shadow.camera, { left: -12, right: 12, top: 12, bottom: -12, near: 1, far: 40 });
    key.shadow.bias = -0.0004;
    key.shadow.normalBias = 0.02;
    key.shadow.radius = 5;
    const rim = new DirectionalLight(0xcfd8ff, 0.55);
    rim.position.set(10, 7, 9);
    this.scene.add(key, key.target, rim);
  }

  private floor(): void {
    for (const { layer, from, to, left } of PLATES) {
      const top = levelOf(from);
      const width = toX(MIN_W) - toX(left) + 0.5;
      const depth = toZ(to) - toZ(from);
      const x = (toX(MIN_W) + toX(left)) / 2;
      const z = toZ((from + to) / 2);
      const plate = new Mesh(roundedBox(width, 0.3, depth, 0.07), new MeshStandardMaterial({ color: 0x131314, metalness: 0, roughness: 0.94, envMapIntensity: 0.7 }));
      plate.position.set(x, top - 0.15, z);
      plate.receiveShadow = true;
      plate.castShadow = true;
      const map = dots();
      map.repeat.set(width / 0.36, depth / 0.36);
      const grid = new Mesh(
        new PlaneGeometry(width - 0.2, depth - 0.2),
        new MeshBasicMaterial({ map, transparent: true, opacity: 0.34, blending: AdditiveBlending, depthWrite: false, color: 0x9a9a9a }),
      );
      grid.rotation.x = -Math.PI / 2;
      grid.position.set(x, top + 0.002, z);
      const edge = new Mesh(new BoxGeometry(width - 0.14, 0.012, 0.012), new MeshBasicMaterial({ color: 0x6d6d6d }));
      edge.position.set(x, top - 0.018, toZ(to) - 0.012);
      this.root.add(plate, grid, edge);
      if (layer === "main") STAGES.forEach((stage, i) => this.letters(stage.name, toX(MAP.cols[i]) + (i ? 1.46 : 0.98), top, toZ(30)));
      else this.letters(layer === "ai" ? "本地 AI" : "云端演示", toX(left + (layer === "ai" ? 24 : 20)) + 1.46, top, toZ(from + 9) + (layer === "ai" ? 0.3 : 1.28));
    }
  }

  private letters(text: string, x: number, top: number, z: number): void {
    const map = drawn(1024, 200, (ink) => {
      ink.font = `500 104px ${getComputedStyle(this.canvas).fontFamily}`;
      ink.fillStyle = "#fff";
      ink.textBaseline = "middle";
      ink.fillText(text, 6, 104);
    });
    map.anisotropy = 8;
    const mesh = new Mesh(new PlaneGeometry(2.9, (2.9 * 200) / 1024), new MeshBasicMaterial({ map, transparent: true, opacity: 0.72, depthWrite: false }));
    mesh.rotation.x = -Math.PI / 2;
    mesh.position.set(x, top + 0.006, z);
    this.root.add(mesh);
  }

  private stand(node: ArchNode): Stand {
    const box = MAP.boxes[node.id];
    const middle = box.y + box.h / 2;
    const floor = levelOf(middle);
    const paint = materials();
    const body = buildBody(node.id, paint);
    const deep = body.front > 1;
    body.group.position.set(toX(box.x + box.w / 2), floor, toZ(middle));
    const hit = new Mesh(new BoxGeometry(1.7, body.height + 0.1, deep ? 2.7 : 1.1), new MeshBasicMaterial({ visible: false }));
    hit.position.y = body.height / 2;
    hit.userData.id = node.id;
    body.group.add(hit);
    const shade = new Mesh(new PlaneGeometry(2.3, deep ? 3.5 : 1.75), new MeshBasicMaterial({ map: contactShade(), transparent: true, opacity: 0.75, depthWrite: false }));
    shade.rotation.x = -Math.PI / 2;
    shade.position.set(body.group.position.x, floor + 0.004, body.group.position.z);
    this.root.add(shade, body.group);

    const name = document.createElement("div");
    const sub = document.createElement("small");
    name.className = "arch-name";
    name.append("", sub);
    this.names.append(name);
    return {
      node,
      body,
      paint,
      dim: dimmer(paint),
      shade,
      hit,
      floor,
      light: 1,
      lift: 0,
      name,
      sub,
      at: new Vector3(),
      offset: null,
      wanted: { x: 0, y: 0 },
      place: null,
      shown: "",
    };
  }

  private buildLamp(): ArchScene["lamp"] {
    const path = new CatmullRomCurve3(patrolPoints(this.wires), false, "centripetal");
    const bulb = new Mesh(new SphereGeometry(0.085, 24, 16), new MeshBasicMaterial({ color: 0xffa477 }));
    const map = drawn(128, 128, (ink) => {
      const glow = ink.createRadialGradient(64, 64, 0, 64, 64, 64);
      glow.addColorStop(0, "rgba(255,150,95,1)");
      glow.addColorStop(0.18, "rgba(255,106,43,.55)");
      glow.addColorStop(0.5, "rgba(255,106,43,.13)");
      glow.addColorStop(1, "rgba(255,106,43,0)");
      ink.fillStyle = glow;
      ink.fillRect(0, 0, 128, 128);
    });
    const halo = new Sprite(new SpriteMaterial({ map, blending: AdditiveBlending, depthWrite: false, transparent: true, opacity: 0 }));
    halo.scale.setScalar(1.5);
    const light = new PointLight(LAMP, 0, 3.4, 1.6);
    this.root.add(bulb, halo, light);
    return { bulb, halo, light, path, length: path.getLength() };
  }

  /* -------------------------------------------------------------- mouse and keys */

  private listen(onLost: () => void): void {
    const { canvas, goal, lean } = this;
    const on = <K extends keyof HTMLElementEventMap>(type: K, call: (event: HTMLElementEventMap[K]) => void, options?: AddEventListenerOptions) => {
      canvas.addEventListener(type, call, options);
      this.unhook.push(() => canvas.removeEventListener(type, call, options));
    };
    const size = new ResizeObserver(() => this.resize());
    size.observe(canvas);
    const seen = new IntersectionObserver(([entry]) => {
      this.inView = entry.isIntersecting;
      this.wake();
    });
    seen.observe(canvas);
    this.watch.push(size, seen);

    const lost = (event: Event) => {
      event.preventDefault();
      if (!this.gone) onLost();
    };
    canvas.addEventListener("webglcontextlost", lost);
    this.unhook.push(() => canvas.removeEventListener("webglcontextlost", lost));

    const ray = new Raycaster();
    const hits = this.stands.map((stand) => stand.hit);
    const under = (event: PointerEvent): string | null => {
      const box = canvas.getBoundingClientRect();
      ray.setFromCamera(new Vector2(((event.clientX - box.left) / box.width) * 2 - 1, 1 - ((event.clientY - box.top) / box.height) * 2), this.camera);
      return (ray.intersectObjects(hits)[0]?.object.userData.id as string | undefined) ?? null;
    };
    const down = new Map<number, [number, number]>();
    let moved = 0;
    let apart = 0;
    on("pointerdown", (event) => {
      canvas.setPointerCapture(event.pointerId);
      down.set(event.pointerId, [event.clientX, event.clientY]);
      // Two fingers never pick, however still they are.
      moved = down.size === 1 ? 0 : Infinity;
      apart = 0;
    });
    on("pointermove", (event) => {
      const from = down.get(event.pointerId);
      if (event.pointerType === "mouse") {
        const box = canvas.getBoundingClientRect();
        lean.x = (event.clientX - box.left) / box.width - 0.5;
        lean.y = (event.clientY - box.top) / box.height - 0.5;
        if (!from) this.setHover(under(event));
      }
      if (from) {
        const dx = event.clientX - from[0];
        const dy = event.clientY - from[1];
        moved += Math.abs(dx) + Math.abs(dy);
        down.set(event.pointerId, [event.clientX, event.clientY]);
        if (moved > 4) this.own = true;
        if (down.size === 2) {
          const [a, b] = [...down.values()];
          const gap = Math.hypot(a[0] - b[0], a[1] - b[1]);
          if (apart) goal.far = clamp((goal.far * apart) / gap, ...FAR);
          apart = gap;
          this.pan(dx / 2, dy / 2);
        } else if (moved > 4) {
          if (event.shiftKey || event.buttons === 2) this.pan(dx, dy);
          else {
            goal.turn = clamp(goal.turn - dx * 0.005, -1.5, 1.5);
            goal.tilt = clamp(goal.tilt + dy * 0.004, 0.35, 1.3);
          }
        }
      }
      this.wake();
    });
    const up = (event: PointerEvent) => {
      const alone = down.size === 1;
      down.delete(event.pointerId);
      apart = 0;
      if (event.type !== "pointerup" || !alone || moved > 4 || event.button !== 0) return;
      const id = under(event);
      this.onPick(id === this.view.picked ? null : id);
    };
    on("pointerup", up);
    on("pointercancel", up);
    on("pointerleave", () => {
      lean.x = lean.y = 0;
      this.setHover(null);
      this.wake();
    });
    on("contextmenu", (event) => event.preventDefault());
    on(
      "wheel",
      (event) => {
        // Where the page goes on below the picture, the wheel is the page's.
        if (getComputedStyle(canvas).touchAction !== "none") return;
        event.preventDefault();
        this.zoom(Math.exp(event.deltaY * 0.0012));
      },
      { passive: false },
    );
    on("keydown", (event) => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const step = { ArrowLeft: [-0.12, 0], ArrowRight: [0.12, 0], ArrowUp: [0, 0.08], ArrowDown: [0, -0.08] }[event.key];
      if (step) {
        goal.turn = clamp(goal.turn + step[0], -1.5, 1.5);
        goal.tilt = clamp(goal.tilt + step[1], 0.35, 1.3);
        this.own = true;
        this.wake();
      } else if (event.key === "+" || event.key === "=") this.zoom(0.85);
      else if (event.key === "-") this.zoom(1 / 0.85);
      else return;
      event.preventDefault();
    });
  }

  private pan(dx: number, dy: number): void {
    const { now, goal } = this;
    const unit = this.unit(now.far);
    const right = -dx * unit;
    const near = (-dy * unit) / Math.sin(now.tilt);
    goal.x = clamp(goal.x + right * Math.cos(now.turn) + near * Math.sin(now.turn), -9, 9);
    goal.z = clamp(goal.z - right * Math.sin(now.turn) + near * Math.cos(now.turn), -8, 8);
  }

  /** Units per pixel at a distance. */
  private unit(far: number): number {
    return (2 * far * Math.tan((this.camera.fov * Math.PI) / 360)) / this.height;
  }

  /* ---------------------------------------------------------------------- camera */

  private resize(): void {
    const { clientWidth: width, clientHeight: height } = this.canvas;
    if (!width || !height || (width === this.width && height === this.height)) return;
    const first = this.width === 0;
    const narrow = width < NARROW;
    if (first || narrow !== this.narrow) Object.assign(this.goal, narrow ? HOME_NARROW : HOME);
    this.narrow = narrow;
    this.width = width;
    this.height = height;
    this.sharpness();
    this.camera.aspect = width / height;
    this.camera.updateProjectionMatrix();
    this.aim(true);
  }

  private sharpness(): void {
    // A 4K wall does not need four times the pixels of a laptop.
    const enough = Math.sqrt(5e6 / (this.width * this.height));
    this.renderer.setPixelRatio(this.level > 0 ? Math.min(1, enough) : Math.min(2, window.devicePixelRatio || 1, Math.max(1, enough)));
    this.renderer.setSize(this.width, this.height, false);
  }

  /** Room the page's own controls take from the picture. */
  private margins(): { left: number; right: number; top: number; bottom: number } {
    if (this.narrow) return { left: 14, right: 14, top: 12, bottom: 62 };
    const all = this.view.scope.step < 0 && this.view.scope.part === "all";
    return { left: 26, right: this.view.picked ? 346 : 26, top: all ? 48 : 92, bottom: all ? 100 : 140 };
  }

  private cornersOf({ body, floor }: Stand): Vector3[] {
    const { x, z } = body.group.position;
    return [-0.85, 0.85].flatMap((side) =>
      [-body.front, body.front].flatMap((depth) => [floor, floor + body.height].map((y) => new Vector3(x + side, y, z + depth))),
    );
  }

  /** Where points would stand on the screen, looking at x and z from a distance: left, right, top, bottom. */
  private boundsAt(points: Vector3[], x: number, z: number, far: number, camera: PerspectiveCamera): Box {
    const { goal, width, height } = this;
    const direction = new Vector3(Math.sin(goal.turn) * Math.cos(goal.tilt), Math.sin(goal.tilt), Math.cos(goal.turn) * Math.cos(goal.tilt));
    camera.position.set(x, 0, z).addScaledVector(direction, far);
    camera.lookAt(x, 0, z);
    camera.updateMatrixWorld();
    const spots = points.map((point) => point.clone().project(camera));
    const across = spots.map((spot) => ((spot.x + 1) / 2) * width);
    const down = spots.map((spot) => ((1 - spot.y) / 2) * height);
    return [Math.min(...across), Math.max(...across), Math.min(...down), Math.max(...down)];
  }

  /** What to add to x and z so that the picture moves by so many pixels. */
  private moveBy(aside: number, near: number, far: number): [number, number] {
    const { turn, tilt } = this.goal;
    const unit = this.unit(far);
    const [right, front] = [aside * unit, (near * unit) / Math.sin(tilt)];
    return [right * Math.cos(turn) + front * Math.sin(turn), -right * Math.sin(turn) + front * Math.cos(turn)];
  }

  /** Brings a component into sight, no further than needed and without coming nearer. */
  private nudge(id: string): void {
    const stand = this.stands.find(({ node }) => node.id === id);
    if (!stand || !this.width) return;
    const { goal, width, height } = this;
    const margin = this.margins();
    const points = this.cornersOf(stand);
    const camera = this.camera.clone();
    // Room for its name, whatever side that stands on.
    const [beside, below] = this.narrow ? [16, 16] : [70, 26];
    const over = (low: number, high: number, from: number, to: number) => (high > to ? high - to : low < from ? low - from : 0);
    for (let round = 0; round < 7; round++) {
      const [left, right, top, bottom] = this.boundsAt(points, goal.x, goal.z, goal.far, camera);
      const aside = over(left - beside, right + beside, margin.left, width - margin.right);
      const near = over(top - below, bottom + below, margin.top, height - margin.bottom);
      const [x, z] = this.moveBy(aside, near, goal.far);
      goal.x += x;
      goal.z += z;
    }
    this.wake();
  }

  /** Moves to where everything in scope is in the picture, as near as it fits. */
  private aim(at_once = false): void {
    if (!this.width) return;
    this.own = false;
    const ids = nodesInScope(this.view.scope);
    const points: Vector3[] = [];
    for (const stand of this.stands) if (ids.includes(stand.node.id)) points.push(...this.cornersOf(stand));
    if (ids.length === NODES.length)
      for (const { from, to, left } of PLATES)
        for (const x of [left - 14, MIN_W + 14]) for (const y of [from, to]) points.push(new Vector3(toX(x), levelOf(from) - (y === to ? 0.3 : 0), toZ(y)));

    const { goal, width, height } = this;
    const margin = this.margins();
    const camera = this.camera.clone();
    const centre = points.reduce((sum, point) => sum.add(point), new Vector3()).divideScalar(points.length);
    const tryAt = (far: number) => {
      let { x, z } = centre;
      let fits = false;
      // Looking elsewhere changes the perspective, so centring takes a few rounds.
      for (let round = 0; round < 7; round++) {
        const [left, right, top, bottom] = this.boundsAt(points, x, z, far, camera);
        fits = right - left < width - margin.left - margin.right && bottom - top < height - margin.top - margin.bottom;
        const [dx, dz] = this.moveBy((left + right) / 2 - (margin.left + width - margin.right) / 2, (top + bottom) / 2 - (margin.top + height - margin.bottom) / 2, far);
        x += dx;
        z += dz;
      }
      return { x, z, fits };
    };
    let [low, high] = [6, 130];
    let best = { ...tryAt(high), far: high };
    for (let i = 0; i < 16; i++) {
      const far = (low + high) / 2;
      const found = tryAt(far);
      if (found.fits) {
        high = far;
        best = { ...found, far };
      } else low = far;
    }
    goal.x = best.x;
    goal.z = best.z;
    goal.far = Math.max(best.far, ids.length < 4 ? 20 : 0);
    if (at_once) Object.assign(this.now, goal);
    this.shadowsDue = true;
    this.wake();
  }

  private relight(): void {
    this.lit = litOf(this.view.scope, this.hover ?? this.view.picked);
    this.named = 0;
    this.wake();
  }

  /* -------------------------------------------------------------------- one frame */

  private get frozen(): boolean {
    return this.still || this.worn;
  }

  /** Something changed: draw at the full rate for a while. */
  private wake(): void {
    this.touched = performance.now();
    if (this.frame || this.gone || !this.inView || !this.width) return;
    this.last = this.touched;
    this.frame = requestAnimationFrame(this.tick);
  }

  private readonly tick = (at: number): void => {
    this.frame = 0;
    if (this.drawn) this.keepPace(Math.max(0, at - this.last) / 1000);
    const calm = at - this.touched > 1500 && this.entry >= 1;
    // Left alone, 30 frames a second are plenty for a screen that is on all day.
    if (calm && !this.frozen && at - this.drawn < 30) {
      this.last = at;
      this.frame = requestAnimationFrame(this.tick);
      return;
    }
    const since = Math.max(0, at - (this.drawn || at)) / 1000;
    // Counted by the clock: on slow hardware the picture takes larger steps, not more time.
    const dt = clamp(since, 1 / 240, 0.25);
    this.last = at;
    this.drawn = at;
    const moving = this.draw(dt);
    if (this.inView && (!this.frozen || moving)) this.frame = requestAnimationFrame(this.tick);
  };

  /** Slow for a while: fewer pixels, then no new shadows, and at last a picture that only moves when asked to. */
  private keepPace(took: number): void {
    // One long gap is a tab that was away; two in a row are slow hardware.
    const away = took > 1 && !this.stuck;
    this.stuck = took > 1;
    if (this.frozen || away) return;
    this.pace = this.pace * 0.95 + took * 0.05;
    if (this.pace > 0.25) this.worn = true;
    if (this.time < 4 || this.worn) return;
    if (this.pace > 0.045 && this.level < 2) {
      this.level++;
      this.pace = 1 / 60;
      if (this.level === 1) this.sharpness();
      else {
        this.renderer.shadowMap.enabled = false;
        this.scene.traverse((object) => {
          if (object instanceof Mesh) for (const material of [object.material].flat()) material.needsUpdate = true;
        });
      }
    } else if (this.pace > 0.13) this.worn = true;
  }

  /** Whether anything is still on its way. */
  private draw(dt: number): boolean {
    const { now, goal, lit, camera, frozen } = this;
    if (!frozen) this.time += dt;
    this.entry = frozen ? 1 : Math.min(1, this.entry + dt / 2.6);
    const k = frozen ? 1 : 1 - Math.exp(-dt * 4.2);
    for (const key of VIEW_KEYS) now[key] += (goal[key] - now[key]) * k;
    const turn = now.turn + (frozen ? 0 : this.lean.x * 0.05);
    const tilt = clamp(now.tilt + (frozen ? 0 : this.lean.y * 0.03), 0.25, 1.35);
    const far = now.far * (1 + (1 - Math.min(1, this.entry * 1.4)) ** 3 * 0.35);
    camera.position.set(now.x + Math.sin(turn) * Math.cos(tilt) * far, Math.sin(tilt) * far, now.z + Math.cos(turn) * Math.cos(tilt) * far);
    camera.lookAt(now.x, 0, now.z);
    camera.updateMatrixWorld();

    let moving = VIEW_KEYS.some((key) => Math.abs(goal[key] - now[key]) > 0.001);
    for (const stand of this.stands) {
      const { node, body, floor } = stand;
      const on = lit.nodes.has(node.id);
      // They rise one stage after the other.
      const grown = clamp(this.entry * 2.2 - node.c * 0.17 - (floor < 0 ? 0.35 : 0), 0, 1);
      const up = 1 - (1 - grown) ** 3;
      const lift = node.id === this.hover ? 0.16 : node.id === this.view.picked ? 0.1 : 0;
      if (Math.abs(stand.lift - lift) > 0.001 || grown < 1) this.shadowsDue = true;
      if (Math.abs(stand.lift - lift) > 0.001 || Math.abs(stand.light - (on ? 1 : 0.2)) > 0.004) moving = true;
      stand.light += ((on ? 1 : 0.2) - stand.light) * k;
      stand.lift += (lift - stand.lift) * Math.min(1, k * 1.6);
      stand.dim(stand.light);
      body.group.position.y = floor + stand.lift - (1 - up) * 1.1;
      body.group.scale.setScalar(0.001 + up * 0.999);
      stand.shade.material.opacity = 0.75 * up;
      if (on && !frozen) for (const fan of body.fans) fan.rotation.y += dt * 4;
    }
    for (const wire of this.wires) {
      const want = lit.edges.has(wire.edge.id) ? 1 : 0;
      if (Math.abs(want - wire.lit) > 0.004) moving = true;
      wire.lit += (want - wire.lit) * k;
      const from = MAP.boxes[wire.edge.from];
      const column = MAP.cols.indexOf(from.x);
      paintWire(wire, frozen ? 2.2 : this.time + wire.length * 0.37, clamp(this.entry * 2.5 - 1 - column * 0.09, 0, 1) * 1.001);
    }
    this.moveLamp(dt);
    this.writeNames(moving, dt);
    if (this.shadowsDue) {
      this.renderer.shadowMap.needsUpdate = true;
      this.shadowsDue = this.entry < 1 || moving;
    }
    this.renderer.render(this.scene, camera);
    return moving;
  }

  /** Walks the main line from the devices to the cockpit, over whatever stands on the way. Standing still it is at the store. */
  private moveLamp(dt: number): void {
    const { bulb, halo, light, path, length } = this.lamp;
    const { frozen } = this;
    const way = frozen ? 0.36 : ((this.time * 1.25) % (length + 3)) / length;
    const point = path.getPointAt(clamp(way, 0, 1));
    let above = 0.22;
    for (const { body } of this.stands) {
      const { x, z } = body.group.position;
      if (Math.abs(point.x - x) < 0.95 && Math.abs(point.z - z) < body.front + 0.17) above = Math.max(above, body.height + 0.2);
    }
    this.lampHeight += (above - this.lampHeight) * (frozen ? 1 : Math.min(1, dt * 5));
    const { part, step } = this.view.scope;
    const on = part !== "ai" && part !== "demo" && step < 0 && way <= 1 && this.entry >= 1 && !(this.hover ?? this.view.picked);
    bulb.position.set(point.x, this.lampHeight, point.z);
    halo.position.copy(bulb.position);
    light.position.set(point.x, this.lampHeight + 0.35, point.z);
    halo.material.opacity += (Number(on) - halo.material.opacity) * (frozen ? 1 : 1 - Math.exp(-dt * 6));
    bulb.visible = halo.material.opacity > 0.4;
    light.intensity = halo.material.opacity * 3.6;
  }

  private writeNames(moving: boolean, dt: number): void {
    const glide = 1 - Math.exp(-dt * 10);
    const { width, height, narrow, lit } = this;
    const focus = this.hover ?? this.view.picked;
    const near = this.now.far < 33;
    const spot = new Vector3();
    const onScreen = (x: number, y: number, z: number): [number, number] => {
      spot.set(x, y, z).project(this.camera);
      return [((spot.x + 1) / 2) * width, ((1 - spot.y) / 2) * height];
    };
    for (const stand of this.stands) {
      const { node, body, floor } = stand;
      const on = lit.nodes.has(node.id);
      const [x, y] = onScreen(body.group.position.x, floor + 0.02, body.group.position.z + body.front);
      stand.at.set(x, y, 0);
      // On a phone there is room for the names around the chosen one; the rest carries its number in the list.
      const numbered = narrow && !(focus && on);
      const sub = !narrow && on && (near || node.id === focus) ? node.sub : "";
      const shown = `${numbered ? numberOf(node.id) : node.title}\n${sub}`;
      if (shown !== stand.shown) {
        stand.shown = shown;
        stand.name.firstChild!.nodeValue = numbered ? String(numberOf(node.id)) : node.title;
        stand.sub.textContent = sub;
        this.named = 0;
      }
      stand.name.toggleAttribute("data-key", node.id === focus);
      stand.name.toggleAttribute("data-number", numbered);
    }
    const time = performance.now();
    if (this.named === 0 || this.frozen || (moving && time - this.named > 140)) {
      this.named = time;
      const names = this.stands.map((stand): Name => {
        const { x, z } = stand.body.group.position;
        let [left, right, top, bottom] = [Infinity, -Infinity, Infinity, -Infinity];
        const half = stand.body.front > 1 ? 0.85 : 0.74;
        for (const dx of [-half, half])
          for (const dy of [0, stand.body.height])
            for (const dz of [0.04 - stand.body.front, stand.body.front - 0.04]) {
              const [sx, sy] = onScreen(x + dx, stand.floor + dy, z + dz);
              [left, right, top, bottom] = [Math.min(left, sx), Math.max(right, sx), Math.min(top, sy), Math.max(bottom, sy)];
            }
        const slackX = (right - left) * 0.07;
        const slackY = (bottom - top) * 0.07;
        const on = lit.nodes.has(stand.node.id);
        return {
          x: stand.at.x,
          y: stand.at.y,
          body: [left + slackX, right - slackX, top + slackY, bottom - slackY],
          width: stand.name.offsetWidth || 70,
          height: stand.name.offsetHeight || 19,
          first: (stand.node.id === focus ? 4 : 0) + (on ? 2 : 0) + (KEY.has(stand.node.id) ? 1 : 0),
          lit: on,
          was: stand.place,
        };
      });
      const lines = this.along.map(({ x, y, z }) => onScreen(x, y, z));
      placeNames(names, lines, width, narrow ? height - 2 : height - 106).forEach((spot, i) => {
        const stand = this.stands[i];
        stand.place = spot.place;
        stand.wanted = { x: spot.x - names[i].x, y: spot.y - names[i].y };
      });
    }
    for (const stand of this.stands) {
      const { at, name, wanted } = stand;
      if (!stand.offset || this.frozen) stand.offset = { ...wanted };
      else {
        stand.offset.x += (wanted.x - stand.offset.x) * glide;
        stand.offset.y += (wanted.y - stand.offset.y) * glide;
      }
      const on = lit.nodes.has(stand.node.id);
      const covered = !narrow && at.y > height - 100;
      name.style.opacity = this.entry * 2.2 - stand.node.c * 0.17 - (stand.floor < 0 ? 0.35 : 0) < 1 ? "0" : on ? "1" : narrow || covered ? "0" : "0.25";
      name.style.transform = `translate(${(at.x + stand.offset.x).toFixed(1)}px, ${(at.y + stand.offset.y).toFixed(1)}px)`;
      name.style.zIndex = stand.node.id === focus ? "3" : on ? "2" : "1";
    }
  }
}

/** Named before the others when room is short. */
const KEY = new Set(["devices", "collect", "storage", "analysis", "report", "spa", "llm", "cloud"]);

/** Paints a small texture. */
function drawn(width: number, height: number, paint: (ink: CanvasRenderingContext2D) => void): CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = width;
  canvas.height = height;
  paint(canvas.getContext("2d")!);
  const texture = new CanvasTexture(canvas);
  texture.colorSpace = SRGBColorSpace;
  return texture;
}

function dots(): CanvasTexture {
  const map = drawn(64, 64, (ink) => {
    ink.fillStyle = "#000";
    ink.fillRect(0, 0, 64, 64);
    ink.fillStyle = "#fff";
    ink.beginPath();
    ink.arc(32, 32, 3.4, 0, 7);
    ink.fill();
  });
  map.wrapS = map.wrapT = RepeatWrapping;
  map.anisotropy = 8;
  return map;
}

/** Where a body meets the plate. */
function contactShade(): CanvasTexture {
  return drawn(128, 128, (ink) => {
    const shade = ink.createRadialGradient(64, 64, 10, 64, 64, 64);
    shade.addColorStop(0, "rgba(0,0,0,.95)");
    shade.addColorStop(1, "rgba(0,0,0,0)");
    ink.fillStyle = shade;
    ink.fillRect(0, 0, 128, 128);
  });
}

/** What the metal reflects: a dark room with soft boxes, the big one above. */
function studio(renderer: WebGLRenderer): WebGLRenderTarget {
  const room = new Scene();
  room.background = new Color(0x050506);
  const box = (color: number, power: number, at: [number, number, number], size: [number, number, number]) => {
    const mesh = new Mesh(new BoxGeometry(...size), new MeshBasicMaterial({ color: new Color(color).multiplyScalar(power) }));
    mesh.position.set(...at);
    room.add(mesh);
  };
  box(0xffffff, 15, [-3, 9, -5], [7, 0.2, 2.4]);
  box(0xffffff, 5, [7, 6, 3], [0.2, 3, 6]);
  box(0xdfe6ff, 3.2, [-9, 3, 4], [0.2, 5, 3]);
  box(0xffffff, 2.4, [0, 8, 7], [10, 0.2, 1.2]);
  box(0xffffff, 0.5, [0, -6, 0], [20, 0.2, 20]);
  const generator = new PMREMGenerator(renderer);
  const target = generator.fromScene(room, 0.03);
  generator.dispose();
  room.traverse((object) => {
    if (object instanceof Mesh) {
      object.geometry.dispose();
      (object.material as MeshBasicMaterial).dispose();
    }
  });
  return target;
}

/** The names on the plates are drawn once, so their font has to be there first. */
export async function openScene(...args: ConstructorParameters<typeof ArchScene>): Promise<ArchScene> {
  const family = getComputedStyle(args[0]).fontFamily;
  const text = [...STAGES.map((stage) => stage.name), "本地 AI", "云端演示"].join("");
  await document.fonts.load(`500 104px ${family}`, text).catch(() => []);
  return new ArchScene(...args);
}

