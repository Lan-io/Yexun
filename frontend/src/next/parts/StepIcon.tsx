import { memo, type ReactNode } from "react";
import type { StepKey } from "../lib/arch";

/**
 * The seven steps of a night as small bodies on a plate, seen from the same side and shaded the same way
 * as the components on the map (pages/arch/shapes.ts). Drawn from their measures, so all share one view.
 * Faces are `a` (top), `b` (front) and `c` (side); `on` is what is lit on a body. Colours are in parts.css.
 */
type Spot = readonly [x: number, y: number, z: number];
const at = ([x, y, z]: Spot): string => `${(24 + (x - y) * 0.87).toFixed(1)} ${(13 + (x + y) * 0.5 - z).toFixed(1)}`;
const face = (kind: string, ...spots: Spot[]): ReactNode => <path className={kind} d={`M${spots.map(at).join("L")}z`} />;

function Box({ x, y, z = 2, w, d, h }: { x: number; y: number; z?: number; w: number; d: number; h: number }) {
  const [r, f, t] = [x + w, y + d, z + h];
  return (
    <>
      {face("b", [x, f, z], [r, f, z], [r, f, t], [x, f, t])}
      {face("c", [r, f, z], [r, y, z], [r, y, t], [r, f, t])}
      {face("a", [x, y, t], [r, y, t], [r, f, t], [x, f, t])}
    </>
  );
}

/** Something lit on the front of a body. */
const Lit = ({ x, y, z, w, h }: { x: number; y: number; z: number; w: number; h: number }) => face("on", [x, y, z], [x + w, y, z], [x + w, y, z + h], [x, y, z + h]);

const device = (z: number, ports: number[]) => (
  <g key={z}>
    <Box x={2.5} y={4} z={z} w={15} d={12} h={3.6} />
    {ports.map((port) => (
      <Lit key={port} x={3.7 + port * 2.7} y={16} z={z + 1.1} w={1.7} h={1.5} />
    ))}
  </g>
);

/** Upright from corner to corner of the plate, so it faces the viewer. `out`: towards the viewer. */
const facing = (side: number, z: number, out: number): Spot => [10 + side + out, 10 - side + out, z];
const sun = (out: number): Spot[] => Array.from({ length: 19 }, (_, i) => facing(5.4 * Math.cos((Math.PI * i) / 18), 4.6 + 9.4 * Math.sin((Math.PI * i) / 18), out));
const bar = (side: number, z: number, high: number, out: number): Spot[] => [facing(-side, z, out), facing(side, z, out), facing(side, z + high, out), facing(-side, z + high, out)];
/** Back to front, or a tile behind would cover the one before it. */
const TILES = [0, 1, 2, 3, 4, 5, 6, 7, 8].map((i) => [i % 3, Math.floor(i / 3)]).sort((a, b) => a[0] + a[1] - b[0] - b[1]);
const HIGH = [5, 2.5, 4, 2, 6.5, 2.5, 3.5, 2, 4.5];

const BODY: Record<StepKey, ReactNode> = {
  basic: device(2, [0, 1, 2, 3, 4]),
  standard: [device(2, [0, 1, 2, 3, 4]), device(6.4, [0, 2, 3]), device(10.8, [0, 1, 3, 4])],
  report: (
    <>
      {face("c", ...sun(-1.6))}
      {face("a", ...sun(0))}
      {face("on", ...bar(7.4, 3.6, 1.7, 1))}
      {face("b", ...bar(4.6, 3.6, 1.1, 3.6))}
    </>
  ),
  registry: TILES.map(([i, j]) => <Box key={`${i}${j}`} x={2.6 + i * 5.2} y={2.6 + j * 5.2} w={4.4} d={4.4} h={HIGH[i + j * 3]} />),
  serve: (
    <>
      <Box x={8} y={8.5} w={4} d={4} h={2.5} />
      <Box x={1.5} y={9.6} z={4.5} w={17} d={1.6} h={11} />
      <Lit x={3.4} y={11.2} z={12} w={7} h={1.3} />
      <Lit x={3.4} y={11.2} z={6.5} w={4.6} h={3.8} />
      <Lit x={9.6} y={11.2} z={9} w={6.8} h={1.3} />
      <Lit x={9.6} y={11.2} z={6.5} w={4.6} h={1.3} />
    </>
  ),
  assist: (
    <>
      {[4.6, 8, 11.4, 14.2].map((i) => (
        <g key={i}>
          <Box x={i - 0.6} y={15.4} w={1.4} d={2.2} h={1} />
          <Box x={15.4} y={i - 0.6} w={2.2} d={1.4} h={1} />
        </g>
      ))}
      <Box x={3.4} y={3.4} w={12.4} d={12.4} h={4} />
      {face("deep", [6, 6, 6], [13.2, 6, 6], [13.2, 13.2, 6], [6, 13.2, 6])}
      {face("on", [8, 8, 6], [11.2, 8, 6], [11.2, 11.2, 6], [8, 11.2, 6])}
    </>
  ),
  demo: [2, 6.6, 11.2].map((z) => {
    // A circle of 7.4 in this view.
    const [rx, ry, y] = [9.1, 5.2, 23 - z];
    return (
      <g key={z}>
        <path className="b" d={`M${24 - rx} ${y - 3.6}v3.6a${rx} ${ry} 0 0 0 ${rx * 2} 0v-3.6z`} />
        <ellipse className="a" cx="24" cy={y - 3.6} rx={rx} ry={ry} />
      </g>
    );
  }),
};

export const StepIcon = memo(function StepIcon({ step }: { step: StepKey }) {
  return (
    <svg className="step-icon" viewBox="4 0 40 36" aria-hidden="true">
      <g className="plate">
        <Box x={0} y={0} z={0} w={20} d={20} h={2} />
      </g>
      {BODY[step]}
    </svg>
  );
});
