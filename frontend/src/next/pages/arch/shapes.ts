/** LAN-257: one small machine per component. Built from boxes, discs and rings; no model files. */
import {
  BufferGeometry,
  Color,
  CylinderGeometry,
  DoubleSide,
  Group,
  Material,
  Mesh,
  MeshBasicMaterial,
  MeshStandardMaterial,
  PlaneGeometry,
  TorusGeometry,
} from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";

const ROUND = Math.PI * 2;

/** A set of its own per component, so that one can stand back while another is lit. */
export function materials() {
  const metal = (color: number, metalness: number, roughness: number) => new MeshStandardMaterial({ color, metalness, roughness });
  const flat = (color: number) => new MeshBasicMaterial({ color });
  return {
    dark: metal(0x343437, 0.62, 0.4),
    mid: metal(0x68686c, 0.72, 0.4),
    bright: metal(0xe6e6e8, 0.85, 0.3),
    drum: metal(0x808084, 0.6, 0.2),
    glass: metal(0x050505, 0.2, 0.3),
    light: flat(0xf4f4f3),
    grey: flat(0x5c5c5c),
    lamp: flat(0xff6a2b),
    pane: new MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.18, side: DoubleSide, depthWrite: false }),
  };
}
export type Paint = ReturnType<typeof materials>;

export interface Body {
  group: Group;
  height: number;
  /** Half its depth, to find the front edge. */
  front: number;
  fans: Group[];
}

export function roundedBox(width: number, height: number, depth: number, radius = 0.035): BufferGeometry {
  return new RoundedBoxGeometry(width, height, depth, 3, Math.min(radius, height / 2.01, width / 2.01, depth / 2.01));
}

interface Turn {
  rx?: number;
  ry?: number;
  rz?: number;
}

/** Tools to build with. Heights count from the foot of a part, not from its middle. */
class Bench {
  readonly group = new Group();
  readonly fans: Group[] = [];
  constructor(readonly m: Paint) {}

  put(geometry: BufferGeometry, material: Material, x = 0, y = 0, z = 0, { rx = 0, ry = 0, rz = 0 }: Turn = {}, shadow = true): Mesh {
    const mesh = new Mesh(geometry, material);
    mesh.position.set(x, y, z);
    mesh.rotation.set(rx, ry, rz);
    mesh.castShadow = shadow;
    mesh.receiveShadow = true;
    this.group.add(mesh);
    return mesh;
  }
  box(w: number, h: number, d: number, x: number, y: number, z: number, material: Material = this.m.dark, radius?: number, turn?: Turn): Mesh {
    return this.put(roundedBox(w, h, d, radius), material, x, y + h / 2, z, turn);
  }
  disc(radius: number, h: number, y: number, material: Material, x = 0): Mesh {
    return this.put(new CylinderGeometry(radius, radius, h, 64), material, x, y + h / 2, 0);
  }
  ring(radius: number, tube: number, material: Material, x: number, y: number, turn: Turn, arc = ROUND): Mesh {
    return this.put(new TorusGeometry(radius, tube, 16, 60, arc), material, x, y, 0, turn);
  }
  /** A small light on a front. */
  led(x: number, y: number, z: number, w = 0.03, h = 0.03, material: Material = this.m.light, turn?: Turn): Mesh {
    return this.put(new PlaneGeometry(w, h), material, x, y, z, turn, false);
  }
  /** A mark lying on a top. */
  mark(x: number, y: number, z: number, w: number, d: number, material: Material = this.m.light): Mesh {
    return this.put(new PlaneGeometry(w, d), material, x, y, z, { rx: -Math.PI / 2 }, false);
  }
  base(w = 1.4, d = 0.9): void {
    this.box(w, 0.07, d, 0, 0, 0, this.m.mid, 0.03);
    this.box(w - 0.1, 0.05, d - 0.1, 0, 0.07, 0, this.m.dark, 0.02);
  }
  /** A chip with its legs on all four sides. */
  chip(w: number, d: number, h: number): void {
    const { bright } = this.m;
    for (let i = 0; i < 9; i++)
      for (const side of [-1, 1]) this.box(0.035, 0.05, 0.12, ((i - 4) * w) / 9.5, 0.12, side * (d / 2 + 0.03), bright, 0.01);
    for (let i = 0; i < 5; i++)
      for (const side of [-1, 1]) this.box(0.12, 0.05, 0.035, side * (w / 2 + 0.03), 0.12, ((i - 2) * d) / 5.6, bright, 0.01);
    this.box(w, h, d, 0, 0.12, 0, this.m.dark, 0.03);
  }
  /** A display leaning back, with what is on it: x and y from -1 to 1, width, height, colour. */
  screen(w: number, h: number, content: [number, number, number, number, Material?][]): void {
    const lean = { rx: -0.2 };
    const middle = 0.14 + h / 2;
    this.put(roundedBox(w, h, 0.05, 0.03), this.m.dark, 0, middle, -0.12, lean);
    this.led(0, middle + 0.006, -0.092, w - 0.08, h - 0.08, this.m.glass, lean);
    for (const [x, y, width, height, material] of content)
      this.led((x * w) / 2, middle + ((y * h) / 2) * Math.cos(0.2) + 0.012, -0.082 - ((y * h) / 2) * Math.sin(0.2), width, height, material, lean);
    this.box(0.4 * (w / 1.24), 0.04, 0.3, 0, 0.12, 0.05, this.m.bright, 0.02);
  }
  gate(w: number, h: number): void {
    const { mid, bright, pane } = this.m;
    for (const side of [-1, 1]) this.box(0.15, h, 0.4, side * (w / 2), 0.12, 0, mid, 0.03);
    this.box(w + 0.24, 0.13, 0.44, 0, 0.12 + h - 0.03, 0, bright, 0.03);
    this.put(new PlaneGeometry(w - 0.18, h - 0.06), pane, 0, 0.12 + (h - 0.06) / 2, 0, {}, false);
  }
}

type Build = (b: Bench, m: Paint) => number;

const SHAPES: Record<string, Build> = {
  devices(b, m) {
    for (let unit = 0; unit < 4; unit++) {
      const y = 0.05 + unit * 0.17;
      b.box(1.46, 0.145, 0.86, 0, y, 0, unit % 2 ? m.mid : m.dark, 0.02);
      for (let i = 0; i < 14; i++) {
        b.led(-0.6 + i * 0.066, y + 0.095, 0.4325, 0.045, 0.03, (i * 5 + unit * 3) % 4 ? m.light : m.glass);
        b.led(-0.6 + i * 0.066, y + 0.05, 0.4325, 0.045, 0.03, (i * 3 + unit) % 3 ? m.light : m.glass);
      }
      for (let i = 0; i < 3; i++) b.led(0.45 + i * 0.09, y + 0.07, 0.4325, 0.055, 0.055, m.glass);
    }
    return 0.76;
  },
  inventory(b, m) {
    b.base(1.1, 0.86);
    for (let sheet = 0; sheet < 3; sheet++)
      b.box(0.86 - 0.02 * sheet, 0.045, 0.66, 0.03 * sheet, 0.12 + sheet * 0.05, -0.02 * sheet, sheet === 2 ? m.bright : m.mid, 0.015);
    for (let i = 0; i < 5; i++) {
      b.mark(-0.03, 0.268, -0.24 + i * 0.105, 0.44, 0.025, m.glass);
      b.mark(0.33, 0.268, -0.24 + i * 0.105, 0.08, 0.04, m.glass);
    }
    return 0.32;
  },
  /** A clock at half past two, when the batch starts. */
  scheduler(b, m) {
    b.base(1.2, 0.98);
    b.disc(0.42, 0.2, 0.12, m.mid);
    b.disc(0.37, 0.03, 0.31, m.dark);
    for (let i = 0; i < 12; i++) {
      const a = (i / 12) * ROUND;
      b.mark(Math.sin(a) * 0.31, 0.343, Math.cos(a) * 0.31, 0.03, 0.03);
    }
    const hand = (a: number, length: number, material: Material) =>
      b.box(0.035, 0.02, length, (Math.sin(a) * length) / 2, 0.345, (-Math.cos(a) * length) / 2, material, 0.008, { ry: -a });
    hand((2.5 / 12) * ROUND, 0.17, m.bright);
    hand(Math.PI, 0.27, m.light);
    return 0.38;
  },
  lock(b, m) {
    b.base(1, 0.86);
    b.box(0.5, 0.32, 0.3, 0, 0.12, 0.02, m.bright, 0.05);
    b.ring(0.16, 0.042, m.mid, 0, 0.44, {}, Math.PI);
    b.led(0, 0.3, 0.1715, 0.05, 0.1, m.glass);
    return 0.66;
  },
  ssh(b, m) {
    b.base();
    for (let i = 0; i < 4; i++) b.ring(0.27, 0.035, i === 1 ? m.bright : m.mid, -0.42 + i * 0.28, 0.42, { ry: Math.PI / 2 });
    b.put(new CylinderGeometry(0.035, 0.035, 1.36, 20), m.light, 0, 0.42, 0, { rz: Math.PI / 2 }, false);
    return 0.74;
  },
  collect(b, m) {
    b.base(1.56, 1.04);
    b.chip(1.12, 0.68, 0.2);
    b.box(0.72, 0.05, 0.42, 0, 0.32, 0, m.mid, 0.02);
    b.mark(0, 0.3725, 0, 0.56, 0.28, m.glass);
    for (let i = 0; i < 4; i++) b.mark(-0.2 + i * 0.13, 0.374, 0, 0.07, 0.16);
    return 0.42;
  },
  /** Three vendors, three plugs. */
  vendors(b, m) {
    b.base();
    [m.mid, m.dark, m.bright].forEach((material, i) => {
      const x = (i - 1) * 0.42;
      b.box(0.32, 0.3 + 0.07 * i, 0.56, x, 0.12, 0, material, 0.03);
      b.mark(x, 0.425 + 0.07 * i, 0.12, 0.16, 0.03, i === 2 ? m.glass : m.light);
      for (let k = 0; k < 3; k++) b.box(0.05, 0.04, 0.1, x - 0.09 + k * 0.09, 0.12, 0.31, m.bright, 0.01);
    });
    return 0.6;
  },
  profiles(b, m) {
    b.base(1.2, 0.86);
    for (let i = 0; i < 6; i++) b.put(roundedBox(0.8, 0.36, 0.03, 0.012), i === 5 ? m.bright : i % 2 ? m.mid : m.dark, 0, 0.29, -0.28 + i * 0.105, { rx: -0.22 });
    return 0.5;
  },
  parsers(b, m) {
    b.base();
    for (let i = 0; i < 9; i++)
      b.box(0.07, 0.16 + 0.24 * Math.abs(Math.sin(i * 1.05 + 0.6)), 0.6, -0.52 + i * 0.13, 0.12, 0, i % 3 === 1 ? m.bright : i % 2 ? m.mid : m.dark, 0.015);
    b.mark(0, 0.125, 0.38, 1.1, 0.02);
    return 0.5;
  },
  /** Four decks for the four folders, the nights on top. */
  storage(b, m) {
    const [w, d] = [1.6, 2.5];
    b.box(w + 0.1, 0.08, d + 0.1, 0, 0, 0, m.mid, 0.03);
    for (let deck = 0; deck < 4; deck++) {
      const y = 0.1 + deck * 0.24;
      const front = d / 2 - 0.03 * deck + 0.0015;
      b.box(w - 0.06 * deck, 0.2, d - 0.06 * deck, 0, y, 0, deck % 2 ? m.mid : m.dark, 0.035);
      b.led(-0.5 + 0.03 * deck, y + 0.1, front, 0.34, 0.022);
      for (let i = 0; i < 7; i++) b.led(0.06 + i * 0.09, y + 0.1, front, 0.045, 0.075, m.glass);
      for (let i = 0; i < 12; i++)
        b.led(w / 2 - 0.03 * deck + 0.0015, y + 0.1, -1.05 + i * 0.19, 0.1, 0.022, (i + deck) % 4 ? m.glass : m.light, { ry: Math.PI / 2 });
    }
    const top = 1.02;
    b.box(1, 0.06, 1.7, 0, top, 0, m.dark, 0.03);
    for (let i = 0; i < 4; i++)
      for (let j = 0; j < 8; j++) b.mark(-0.33 + i * 0.22, top + 0.0625, -0.7 + j * 0.2, 0.15, 0.13, (i * 3 + j * 5) % 7 < 3 ? m.light : m.glass);
    return 1;
  },
  analysis(b, m) {
    b.base();
    b.box(1.1, 0.12, 0.66, 0, 0.12, 0, m.dark, 0.02);
    for (let i = 0; i < 11; i++) b.box(0.035, 0.3, 0.6, -0.48 + i * 0.096, 0.24, 0, i === 5 ? m.bright : m.mid, 0.01);
    return 0.56;
  },
  /** The half sun of the report over its orange horizon. */
  report(b, m) {
    b.base();
    b.put(new CylinderGeometry(0.34, 0.34, 0.07, 64, 1, false, -Math.PI / 2, Math.PI), m.bright, 0, 0.18, -0.1, { rx: -Math.PI / 2 });
    b.box(1.05, 0.045, 0.09, 0, 0.13, 0.02, m.lamp, 0.02);
    b.box(0.62, 0.03, 0.06, 0, 0.12, 0.2, m.mid, 0.01);
    b.box(0.4, 0.03, 0.06, 0, 0.12, 0.32, m.mid, 0.01);
    return 0.58;
  },
  registration(b, m) {
    b.base();
    for (let i = 0; i < 5; i++)
      for (let j = 0; j < 4; j++)
        b.box(0.2, j === 0 ? 0.11 : 0.05 + ((i * 7 + j * 3) % 5) * 0.025, 0.15, -0.46 + i * 0.23, 0.12, -0.27 + j * 0.18, j === 0 ? m.bright : (i + j) % 2 ? m.mid : m.dark, 0.012);
    return 0.34;
  },
  index(b, m) {
    b.base(1.2, 0.96);
    for (let i = 0; i < 3; i++) {
      b.disc(0.4, 0.13, 0.12 + i * 0.16, i === 2 ? m.bright : m.mid);
      b.disc(0.375, 0.03, 0.25 + i * 0.16, m.dark);
    }
    return 0.6;
  },
  api(b, m) {
    b.base();
    b.box(1, 0.3, 0.6, 0, 0.12, 0, m.dark, 0.03);
    for (let i = 0; i < 6; i++) {
      b.box(0.1, 0.09, 0.12, -0.375 + i * 0.15, 0.22, 0.3, m.bright, 0.015);
      b.led(-0.375 + i * 0.15, 0.36, 0.3015, 0.04, 0.018);
    }
    b.mark(0, 0.4215, -0.05, 0.7, 0.02);
    b.mark(0, 0.4215, 0.05, 0.46, 0.02);
    return 0.44;
  },
  entry(b) {
    b.base(1.4, 0.96);
    b.gate(0.88, 0.62);
    return 0.86;
  },
  spa(b, m) {
    b.base(1.5, 0.96);
    b.screen(1.24, 0.72, [
      [-0.72, 0.62, 0.16, 0.1],
      [0, 0.62, 0.34, 0.03, m.grey],
      [-0.5, -0.1, 0.42, 0.34, m.grey],
      [0.32, 0.12, 0.52, 0.05],
      [0.32, -0.12, 0.36, 0.05, m.grey],
      [0.32, -0.36, 0.44, 0.05, m.grey],
      [-0.82, -0.62, 0.05, 0.05],
    ]);
    return 0.9;
  },
  /** A graphics card with two fans. */
  llm(b, m) {
    b.base(1.5, 1);
    b.box(1.3, 0.34, 0.74, 0, 0.12, 0, m.dark, 0.05);
    for (const x of [-0.33, 0.33]) {
      b.put(new CylinderGeometry(0.24, 0.24, 0.03, 56), m.glass, x, 0.47, 0);
      const fan = new Group();
      fan.position.set(x, 0.49, 0);
      for (let i = 0; i < 9; i++) {
        const a = (i / 9) * ROUND;
        const blade = new Mesh(roundedBox(0.05, 0.012, 0.2, 0.005), m.mid);
        blade.position.set(Math.sin(a) * 0.12, 0, Math.cos(a) * 0.12);
        blade.rotation.y = a + 0.5;
        fan.add(blade);
      }
      b.group.add(fan);
      b.fans.push(fan);
      b.ring(0.245, 0.014, m.bright, x, 0.475, { rx: Math.PI / 2 });
    }
    b.led(0, 0.2, 0.3715, 0.9, 0.02);
    return 0.54;
  },
  assist(b) {
    b.base(1.4, 0.98);
    b.chip(0.86, 0.56, 0.16);
    b.mark(0, 0.2825, 0, 0.36, 0.02);
    b.mark(0, 0.2825, 0.08, 0.22, 0.02);
    b.mark(0, 0.2825, -0.08, 0.28, 0.02);
    return 0.34;
  },
  queue(b, m) {
    b.base(1.2, 0.86);
    for (let i = 0; i < 4; i++) b.box(0.15, 0.2, 0.52, -0.36 + i * 0.24, 0.12, 0, i < 1 ? m.bright : m.mid, 0.02);
    return 0.36;
  },
  /** A question and its answer. */
  qa(b, m) {
    b.base(1.4, 0.98);
    b.box(0.84, 0.12, 0.46, -0.12, 0.12, -0.1, m.mid, 0.05);
    b.box(0.62, 0.12, 0.34, 0.22, 0.26, 0.16, m.bright, 0.05);
    for (let i = 0; i < 3; i++) b.mark(-0.35 + i * 0.13, 0.2425, -0.14, 0.05, 0.05);
    return 0.42;
  },
  briefing: (b, m) => pages(b, m, false),
  faultcard: (b, m) => pages(b, m, true),
  demo(b, m) {
    b.base(1.3, 0.94);
    b.disc(0.36, 0.34, 0.12, m.drum);
    for (let i = 0; i < 3; i++) b.ring(0.365, 0.014, m.bright, 0, 0.16 + i * 0.13, { rx: Math.PI / 2 });
    return 0.48;
  },
  gate(b) {
    b.base(1.3, 0.9);
    b.gate(0.72, 0.5);
    return 0.7;
  },
  cloud(b, m) {
    b.base();
    b.screen(1.04, 0.6, [
      [-0.7, 0.6, 0.14, 0.08],
      [-0.45, -0.1, 0.36, 0.28, m.grey],
      [0.34, 0.1, 0.42, 0.045],
      [0.34, -0.18, 0.3, 0.045, m.grey],
    ]);
    return 0.78;
  },
};

/** Two sheets; the one about faults opens with a mark. */
function pages(b: Bench, m: Paint, fault: boolean): number {
  b.base(1.3, 0.8);
  for (let i = 0; i < 2; i++) b.put(roundedBox(0.8, 0.035, 0.5, 0.012), i ? m.bright : m.mid, 0.05 * i, 0.17 + i * 0.07, -0.03 * i);
  for (let i = 0; i < 3; i++) {
    const first = fault && i === 0;
    b.mark(first ? -0.17 : -0.05, 0.2595, -0.16 + i * 0.11, first ? 0.1 : 0.44, first ? 0.06 : 0.028, m.glass);
  }
  return 0.3;
}

export function buildBody(id: string, paint: Paint): Body {
  const bench = new Bench(paint);
  const height = SHAPES[id](bench, paint);
  return { group: bench.group, height, front: id === "storage" ? 1.32 : 0.56, fans: bench.fans };
}

export const hasShape = (id: string): boolean => id in SHAPES;

/** How a material looks while its component stands in the dark. */
const SHADE = new Color(0x0a0a0a);
export function dimmer(paint: Paint): (light: number) => void {
  const own = Object.values(paint).map((material) => [material, material.color.clone()] as const);
  return (light) => {
    for (const [material, color] of own) {
      material.color.copy(color).lerp(SHADE, 1 - light);
      if (material instanceof MeshStandardMaterial) material.envMapIntensity = 0.25 + 0.75 * light;
    }
    paint.pane.opacity = 0.04 + 0.16 * light;
  };
}
