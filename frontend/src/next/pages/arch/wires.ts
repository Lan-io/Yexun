/** LAN-257: a line between two components: a tube on the plate, and the light that runs along it. */
import {
  AdditiveBlending,
  Color,
  CurvePath,
  LineCurve3,
  Mesh,
  QuadraticBezierCurve3,
  ShaderMaterial,
  TubeGeometry,
  Vector3,
} from "three";
import { cornersOf, PATROL } from "../../lib/arch";
import type { ArchEdge } from "../../../lib/archmap";

/** Radius of a corner. */
const BEND = 0.17;

const VERTEX = `
varying vec2 vUv;
varying vec3 vN;
void main() {
  vUv = uv;
  vN = normalize(normalMatrix * normal);
  gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
}`;

/* A bright piece every 5.4 units, sharp in front and fading behind. ``uHalo`` draws the soft light around it. */
const FRAGMENT = `
uniform float uTime, uLength, uLit, uGrown, uDashed, uHalo, uBoth;
varying vec2 vUv;
varying vec3 vN;
float pulse(float s) {
  float k = fract(s / 5.4);
  float a = clamp((k - 0.5) / 0.44, 0.0, 1.0);
  return a * a * a * (1.0 - smoothstep(0.94, 1.0, k));
}
void main() {
  float s = vUv.x * uLength;
  if (vUv.x > uGrown) discard;
  if (uDashed > 0.5 && fract(s * 4.0) > 0.55) discard;
  float p = pulse(s - uTime * 1.7);
  p = max(p, uBoth * pulse(uLength - s - uTime * 1.7 + 2.4));
  if (uHalo > 0.5) {
    float edge = pow(abs(vN.z), 4.0);
    gl_FragColor = vec4(vec3(edge * p * p * uLit * 0.5 * (1.0 - uDashed * 0.7)), 1.0);
  } else {
    vec3 rest = mix(vec3(0.07), vec3(0.25), uLit);
    gl_FragColor = vec4(mix(rest, vec3(1.05), p * uLit), 1.0);
  }
  #include <colorspace_fragment>
}`;

function curveThrough(corners: Vector3[]): CurvePath<Vector3> {
  const path = new CurvePath<Vector3>();
  let from = corners[0];
  for (let i = 1; i < corners.length - 1; i++) {
    const corner = corners[i];
    const back = from.clone().sub(corner);
    const on = corners[i + 1].clone().sub(corner);
    const radius = Math.min(BEND, back.length() * 0.48, on.length() * 0.48);
    const start = corner.clone().add(back.setLength(radius));
    const end = corner.clone().add(on.setLength(radius));
    path.add(new LineCurve3(from, start));
    path.add(new QuadraticBezierCurve3(start, corner, end));
    from = end;
  }
  path.add(new LineCurve3(from, corners[corners.length - 1]));
  return path;
}

export interface Wire {
  edge: ArchEdge;
  curve: CurvePath<Vector3>;
  tube: Mesh<TubeGeometry, ShaderMaterial>;
  halo: Mesh<TubeGeometry, ShaderMaterial>;
  length: number;
  /** 0 in the dark, 1 in the light; moves towards the wanted value. */
  lit: number;
}

export function buildWire(edge: ArchEdge): Wire {
  const curve = curveThrough(cornersOf(edge.id).map((p) => new Vector3(...p)));
  const length = curve.getLength();
  const make = (radius: number, sides: number, halo: boolean) => {
    const material = new ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uLength: { value: length },
        uLit: { value: 1 },
        uGrown: { value: 1 },
        uDashed: { value: edge.kind === "lookup" || edge.kind === "mirror" ? 1 : 0 },
        uHalo: { value: halo ? 1 : 0 },
        uBoth: { value: edge.both ? 1 : 0 },
      },
      vertexShader: VERTEX,
      fragmentShader: FRAGMENT,
      ...(halo ? { transparent: true, blending: AdditiveBlending, depthWrite: false } : {}),
    });
    const mesh = new Mesh(new TubeGeometry(curve, Math.ceil(length * 14), radius, sides), material);
    mesh.renderOrder = halo ? 2 : 1;
    return mesh;
  };
  return { edge, curve, length, lit: 1, tube: make(edge.main ? 0.034 : 0.022, 10, false), halo: make(edge.main ? 0.2 : 0.14, 14, true) };
}

export function paintWire(wire: Wire, time: number, grown: number): void {
  for (const { material } of [wire.tube, wire.halo]) {
    material.uniforms.uTime.value = time;
    material.uniforms.uLit.value = wire.lit;
    material.uniforms.uGrown.value = grown;
  }
  wire.halo.visible = wire.lit > 0.02;
}

/** The points of the lamp's round, along the main line. */
export function patrolPoints(wires: Wire[]): Vector3[] {
  const points = PATROL.flatMap(([id, backwards]) => {
    const wire = wires.find(({ edge }) => edge.id === id);
    if (!wire) throw new Error(`no such line: ${id}`);
    const along = wire.curve.getSpacedPoints(26);
    return backwards ? along.reverse() : along;
  });
  return points.filter((point, i) => i === 0 || point.distanceTo(points[i - 1]) > 0.02);
}

export const LAMP = new Color(0xff6a2b);
