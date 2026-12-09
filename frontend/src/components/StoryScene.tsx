import type { CSSProperties, ReactNode } from "react";
import type { Guide, Stage } from "./CropStory";

// ---- what the plants look like ----
const FRUIT: Record<string, string> = {
  tomato: "#e53935", apple: "#d32f2f", citrus: "#fb8c00", banana: "#fdd835", mango: "#ffb300", grape: "#6a1b9a", cherry: "#b71c1c", strawberry: "#e53935",
  peach: "#ff8a65", pear: "#c0ca33", plum: "#7b1fa2", apricot: "#ffa726", almond: "#8d6e63", papaya: "#ff9800", guava: "#aed581", pineapple: "#fbc02d",
  pomegranate: "#c62828", kiwi: "#8d6e63", fig: "#6d4c8c", blueberry: "#3949ab", coffee: "#d32f2f", cocoa: "#ef6c00", coconut: "#7cb342", olive: "#556b2f",
  avocado: "#33691e", date_palm: "#a1662f", eggplant: "#5e35b1", pepper: "#e53935", cucumber: "#43a047", pumpkin: "#fb8c00", watermelon: "#2e7d32",
  cotton: "#ffffff", soybean: "#9ccc65", groundnut: "#c8a165", potato: "#d7b98e", carrot: "#fb8c00", sweet_potato: "#e08a5b", cassava: "#c8a165",
  onion: "#d9a5b3", garlic: "#f5f0e6", turmeric: "#f9a825", sunflower: "#fdd835", tea: "#7cb342", oil_palm: "#e65100", cabbage: "#a5d6a7", lettuce: "#9ccc65",
};
type Kind = "cereal" | "bush" | "tree" | "root" | "cane";
const KIND_BY_CATEGORY: Record<string, Kind> = {
  cereal: "cereal", legume: "bush", oilseed: "bush", "fibre / sugar": "bush", "root / tuber": "root", vegetable: "bush", fruit: "bush", "nut / fruit tree": "tree", plantation: "tree",
};
function kindOf(code: string, category: string, perennial: boolean): Kind {
  if (["sugarcane", "bajra", "jowar", "maize"].includes(code)) return "cane";
  if (["banana", "papaya", "coconut", "oil_palm", "date_palm"].includes(code)) return "tree";
  if (perennial && category === "fruit" && !["strawberry", "pineapple", "blueberry"].includes(code)) return "tree";
  return KIND_BY_CATEGORY[category] ?? "bush";
}

const GROW = { transition: "transform 1.4s cubic-bezier(.3,1.25,.5,1)" } as const;

function LeafShape({ a, l, w, c, x = 0, y = 0 }: { a: number; l: number; w: number; c: string; x?: number; y?: number }) {
  return (
    <g transform={`translate(${x} ${y}) rotate(${a})`}>
      <path d={`M0 0 C${w} ${-l * 0.25} ${w * 0.85} ${-l * 0.8} 0 ${-l} C${-w * 0.85} ${-l * 0.8} ${-w} ${-l * 0.25} 0 0Z`} fill={c} />
      <path d={`M0 0 C${w} ${-l * 0.25} ${w * 0.85} ${-l * 0.8} 0 ${-l} L0 0Z`} fill="#000" opacity={0.13} />
      <path d={`M0 0 V${-l * 0.9}`} stroke="#ffffff45" strokeWidth={0.7} />
    </g>
  );
}

/** A round fruit with a soft highlight and a shaded edge. */
function Ball({ x, y, r, c }: { x: number; y: number; r: number; c: string }) {
  return <g><circle cx={x} cy={y} r={r} fill={c} /><circle cx={x} cy={y} r={r} fill="url(#cs-ball)" /></g>;
}

function SproutShape() {
  return (
    <g>
      <path d="M0 0 Q1.5 -5 0 -10" stroke="#7cb342" strokeWidth={1.6} fill="none" strokeLinecap="round" />
      <LeafShape a={-58} l={8} w={3.2} c="#8bc34a" y={-10} /><LeafShape a={58} l={8} w={3.2} c="#9ccc65" y={-10} />
    </g>
  );
}

function BushShape({ color, ripe, flower }: { color: string; ripe: boolean; flower: boolean }) {
  const leaves: [number, number, number, number, number, string][] = [
    [-72, 17, 6.5, -2, -8, "#2e7d32"], [70, 17, 6.5, 2, -10, "#388e3c"], [-100, 14, 5.5, -12, -23, "#43a047"], [100, 14, 5.5, 12, -30, "#43a047"],
    [-48, 18, 7, -12, -23, "#388e3c"], [50, 18, 7, 12, -30, "#2e7d32"], [-25, 16, 6.5, 0, -34, "#43a047"], [25, 16, 6.5, 0, -35, "#4caf50"], [0, 15, 6, 0, -38, "#66bb6a"],
  ];
  return (
    <g>
      <path d="M0 0 C-1 -12 2 -22 0 -37" stroke="#4e7d2c" strokeWidth={2.6} fill="none" strokeLinecap="round" />
      <path d="M0 -14 Q-8 -18 -13 -24 M0 -20 Q8 -24 13 -31" stroke="#4e7d2c" strokeWidth={1.6} fill="none" strokeLinecap="round" />
      {leaves.map(([a, l, w, x, y, c], i) => <LeafShape key={i} a={a} l={l} w={w} x={x} y={y} c={c} />)}
      {flower && [[8, -44], [-11, -33], [14, -24]].map(([fx, fy], i) => <g key={i}>{[0, 72, 144, 216, 288].map((r) => <ellipse key={r} cx={fx} cy={fy - 2.4} rx={1.3} ry={2.2} fill="#fff59d" transform={`rotate(${r} ${fx} ${fy})`} />)}<circle cx={fx} cy={fy} r={1.3} fill="#f9a825" /></g>)}
      {ripe && <><Ball x={-9} y={-14} r={4.8} c={color} /><Ball x={9} y={-21} r={5.2} c={color} /><Ball x={-5} y={-28} r={4.4} c={color} /><Ball x={12} y={-9} r={4.2} c={color} /><Ball x={-14} y={-24} r={3.8} c={color} /></>}
    </g>
  );
}

function CerealShape({ golden, heads, cane }: { golden: boolean; heads: boolean; cane: boolean }) {
  const H = cane ? 80 : 54;
  const stem = golden ? "#c9a13b" : "#5d9a36";
  const blade = golden ? "#d6b548" : "#4caf50";
  const blade2 = golden ? "#c39a34" : "#388e3c";
  const grain = golden ? "#e6b93c" : "#a9cc5c";
  const stalks = cane ? [[-6, -5], [0, 1], [6, 6]] : [[-8, -8], [-4, -3], [0, 1], [4, 5], [8, 9]];
  const bw = cane ? 3.4 : 2;
  return (
    <g>
      {stalks.map(([dx, lean], i) => {
        const tx = dx + lean, ty = -H * (0.86 + (i % 2) * 0.12);
        const mx = dx + lean * 0.3, my = ty * 0.5;
        return (
          <g key={i}>
            <path d={`M${dx} 0 Q${mx} ${my} ${tx} ${ty}`} stroke={stem} strokeWidth={cane ? 2.8 : 1.6} fill="none" strokeLinecap="round" />
            {[0.3, 0.52, 0.72].map((t, j) => {
              const dir = (i + j) % 2 ? 1 : -1, bx = dx + lean * t * 0.6, by = ty * t, L = (cane ? 26 : 17) * (1 - t * 0.35);
              return <path key={j} d={`M${bx} ${by} Q${bx + dir * L * 0.55} ${by - L * 0.55} ${bx + dir * L} ${by + L * 0.1} Q${bx + dir * L * 0.5} ${by - L * 0.3 + bw} ${bx} ${by + bw}Z`} fill={j % 2 ? blade : blade2} />;
            })}
            {heads && (cane
              ? <g><ellipse cx={mx + 3} cy={my - 6} rx={3.6} ry={9} fill={golden ? "#f0c040" : "#9ccc65"} transform={`rotate(18 ${mx + 3} ${my - 6})`} /><path d={`M${tx} ${ty} l-4 -9 M${tx} ${ty} l0 -11 M${tx} ${ty} l4 -9`} stroke={grain} strokeWidth={1.5} strokeLinecap="round" /></g>
              : <g transform={`translate(${tx} ${ty}) rotate(${lean * 1.6})`}>{[0, 1, 2, 3, 4].map((n) => <g key={n}><ellipse cx={-1.7} cy={-2 - n * 2.7} rx={1.6} ry={2.6} fill={grain} transform={`rotate(-24 -1.7 ${-2 - n * 2.7})`} /><ellipse cx={1.7} cy={-3.2 - n * 2.7} rx={1.6} ry={2.6} fill={grain} transform={`rotate(24 1.7 ${-3.2 - n * 2.7})`} /></g>)}<path d="M0 -15 v-6 M-2 -13 l-2 -6 M2 -13 l2 -6" stroke={grain} strokeWidth={0.6} /></g>)}
          </g>
        );
      })}
    </g>
  );
}

function RootShape({ color, ripe }: { color: string; ripe: boolean }) {
  return (
    <g>
      <ellipse cx={0} cy={0} rx={13} ry={3.6} fill="#5b3920" />
      {[-62, -40, -18, 0, 20, 42, 64].map((a, i) => <LeafShape key={a} a={a} l={20 + (i % 3) * 5} w={4.6} c={["#388e3c", "#43a047", "#4caf50"][i % 3]} />)}
      {ripe && <g><ellipse cx={0} cy={-1} rx={7} ry={4.4} fill={color} /><ellipse cx={0} cy={-1} rx={7} ry={4.4} fill="url(#cs-ball)" /></g>}
    </g>
  );
}

export function TreeShape({ color = "#e53935", ripe = false }: { color?: string; ripe?: boolean }) {
  return (
    <g>
      <path d="M-5 0 C-3 -16 -5 -30 -2.5 -46 L2.5 -46 C5 -30 3.5 -16 6 0Z" fill="#7a5a3c" />
      <path d="M1 0 C2 -16 0.5 -30 1.5 -46 L2.5 -46 C5 -30 3.5 -16 6 0Z" fill="#000" opacity={0.22} />
      <path d="M0 -34 Q-10 -42 -16 -52 M0 -38 Q9 -46 15 -54" stroke="#7a5a3c" strokeWidth={2.6} fill="none" strokeLinecap="round" />
      {[[0, -58, 24], [-18, -50, 16], [18, -50, 16], [-8, -70, 15], [10, -70, 15]].map(([cx, cy, r], i) => <circle key={i} cx={cx} cy={cy} r={r} fill="#2a6332" />)}
      {[[-4, -62, 20], [-20, -54, 12], [14, -57, 14], [4, -74, 12]].map(([cx, cy, r], i) => <circle key={i} cx={cx} cy={cy} r={r} fill="#3d8b40" />)}
      {[[-10, -68, 10], [-22, -58, 7], [6, -77, 7], [12, -63, 7], [-2, -56, 6]].map(([cx, cy, r], i) => <circle key={i} cx={cx} cy={cy} r={r} fill="#5cab52" opacity={0.85} />)}
      {ripe && [[-12, -56], [8, -64], [16, -48], [-20, -46], [0, -46], [-4, -74], [22, -58]].map(([fx, fy], i) => <Ball key={i} x={fx} y={fy} r={3.9} c={color} />)}
    </g>
  );
}

function Plant({ x, y, s, g, kind, color, ripe, v = 0 }: { x: number; y: number; s: number; g: number; kind: Kind; color: string; ripe: boolean; v?: number }) {
  const jit = ((v * 37) % 11) / 11; // stable per-plant variation so the rows are not identical copies
  const flip = v % 2 ? -1 : 1;
  const size = s * (0.9 + jit * 0.22);
  const tiny = g < 0.15 && kind !== "tree";
  const k = tiny ? 1 : 0.3 + 0.7 * Math.min(1, g);
  const spread = tiny ? 5 : kind === "tree" ? 30 : kind === "cereal" || kind === "cane" ? 12 : 16;
  return (
    <g transform={`translate(${x} ${y})`}>
      <ellipse cx={5 * size * k} cy={1} rx={spread * size * k} ry={Math.max(1.4, spread * 0.24 * size * k)} fill="#000" opacity={0.2} />
      <g style={{ transform: `scale(${flip * size * k}, ${size * k})`, ...GROW }}>
        {tiny ? <SproutShape />
          : kind === "tree" ? <TreeShape color={color} ripe={ripe} />
          : kind === "cereal" || kind === "cane" ? <CerealShape golden={ripe} heads={g > 0.55} cane={kind === "cane"} />
          : kind === "root" ? <RootShape color={color} ripe={ripe} />
          : <BushShape color={color} ripe={ripe} flower={!ripe && g > 0.55} />}
      </g>
    </g>
  );
}

// ---------------------------------------------------------------- characters
type Pose = "idle" | "hoe" | "sow" | "pick" | "umbrella" | "lens" | "carry";
type Look = { skin: string; shirt: string; pants: string; scarf?: string; hair: "bun" | "short"; hat: "straw" | "cap" | "none"; stache?: boolean };
const ASHA: Look = { skin: "#b97a4b", shirt: "#2e8b3a", pants: "#3b4a6b", scarf: "#f2b705", hair: "bun", hat: "straw" };
const KIRAN: Look = { skin: "#a8683d", shirt: "#1e6fd0", pants: "#5a4632", hair: "short", hat: "cap", stache: true };
const BUYER: Look = { skin: "#c58b5a", shirt: "#8e44ad", pants: "#37474f", scarf: "#ffffff", hair: "bun", hat: "none" };

function Arm({ side, cls, style, look, children }: { side: 1 | -1; cls?: string; style?: CSSProperties; look: Look; children?: ReactNode }) {
  return (
    <g transform={`translate(${side * 14} -74)`}>
      <g className={cls} style={style}>
        <rect x={-4} y={-3} width={8} height={17} rx={4} fill={look.shirt} />
        <rect x={-3} y={11} width={6} height={19} rx={3} fill={look.skin} />
        <circle cx={0} cy={31} r={4.6} fill={look.skin} />
        {children}
      </g>
    </g>
  );
}

function Person({ x, y = 372, s = 1, name, look, speaking, pose = "idle", flip = false, walk = false, anim, umbrella = "#e53935", cargo = "#e53935", label = true }: {
  x: number; y?: number; s?: number; name: string; look: Look; speaking: boolean; pose?: Pose; flip?: boolean; walk?: false | "loop" | "once";
  anim?: string; umbrella?: string; cargo?: string; label?: boolean;
}) {
  const nearCls = pose === "hoe" ? "cs-arm-hoe" : pose === "sow" ? "cs-arm-scatter" : pose === "pick" ? "cs-arm-reach" : pose === "lens" ? "cs-arm-lens" : pose === "idle" ? (speaking ? "cs-arm-gesture" : "cs-arm-idle") : undefined;
  const nearStyle: CSSProperties | undefined = pose === "umbrella" ? { transform: "rotate(-40deg)" } : pose === "carry" ? { transform: "rotate(-75deg)" } : undefined;
  const farCls = pose === "hoe" ? "cs-arm-hoe" : pose === "idle" || pose === "lens" || pose === "pick" ? "cs-arm-idle2" : undefined;
  const farStyle: CSSProperties | undefined = pose === "carry" ? { transform: "rotate(-75deg)" } : pose === "sow" ? { transform: "rotate(8deg)" } : pose === "umbrella" ? { transform: "rotate(4deg)" } : undefined;
  const legA = walk ? `cs-leg-a${walk === "once" ? " cs-once" : ""}` : "";
  const legB = walk ? `cs-leg-b${walk === "once" ? " cs-once" : ""}` : "";
  const hair = "#1d1411";
  return (
    <g style={{ transform: `translate(${x}px, ${y}px) scale(${flip ? -s : s}, ${s})`, transition: "transform 1.6s ease-in-out" }}>
      <g className={anim}>
        <ellipse cx={12} cy={3} rx={30} ry={5.5} fill="#000" opacity={0.3} filter="url(#cs-soft)" />
        <g transform="translate(-5 -36)"><g className={legA}><rect x={-4.5} y={0} width={9} height={31} rx={4} fill={look.pants} /><rect x={-4.5} y={0} width={9} height={31} rx={4} fill="#000" opacity={0.18} /><rect x={-6.5} y={29} width={13} height={7} rx={3} fill="#3e2723" /></g></g>
        <g transform="translate(5 -36)"><g className={legB}><rect x={-4.5} y={0} width={9} height={31} rx={4} fill={look.pants} /><rect x={-6.5} y={29} width={13} height={7} rx={3} fill="#3e2723" /></g></g>
        <g className={pose === "hoe" ? "cs-lean" : "cs-breath"}>
          {look.hair === "bun" && <path d="M9 -92 Q19 -74 10 -52" stroke={hair} strokeWidth={5} strokeLinecap="round" fill="none" />}
          <Arm side={-1} cls={farCls} style={farStyle} look={look} />
          <path d="M-14 -34 L-13 -72 Q-13 -80 -5 -80 L5 -80 Q13 -80 13 -72 L14 -34 Z" fill={look.shirt} />
          <path d="M-14 -34 L-13 -72 Q-13 -80 -5 -80 L5 -80 Q13 -80 13 -72 L14 -34 Z" fill="url(#cs-shade)" />
          <rect x={-14} y={-43} width={28} height={5} fill="#00000026" />
          <path d="M-13 -62 L13 -62" stroke="#ffffff22" strokeWidth={2} />
          {look.scarf && <path d="M-12 -77 Q0 -64 12 -77 L9 -81 Q0 -72 -9 -81Z" fill={look.scarf} />}
          <rect x={-3} y={-84} width={6} height={7} fill={look.skin} />
          {look.hair === "bun" && <ellipse cx={0} cy={-95} rx={13.5} ry={13} fill={hair} />}
          <circle cx={-12.3} cy={-92} r={2.6} fill={look.skin} /><circle cx={12.3} cy={-92} r={2.6} fill={look.skin} />
          <circle cx={0} cy={-92} r={12.5} fill={look.skin} /><circle cx={0} cy={-92} r={12.5} fill="url(#cs-ball)" opacity={0.4} />
          <path d={look.hair === "bun" ? "M-12.5 -95 Q0 -113 12.5 -95 Q0 -101 -12.5 -95Z" : "M-12.5 -96 Q0 -110 12.5 -96 Q8 -100 0 -99 Q-8 -100 -12.5 -96Z"} fill={hair} />
          {look.hair === "bun" && look.hat !== "straw" && <circle cx={0} cy={-109} r={5} fill={hair} />}
          <g className="cs-blink"><ellipse cx={-4.6} cy={-93} rx={2.7} ry={3.1} fill="#fff" /><ellipse cx={4.6} cy={-93} rx={2.7} ry={3.1} fill="#fff" /><circle cx={-4.2} cy={-92.6} r={1.6} fill="#2b1b10" /><circle cx={5} cy={-92.6} r={1.6} fill="#2b1b10" /></g>
          <path d="M-8 -98 Q-4.6 -100 -1.5 -98.4 M1.5 -98.4 Q4.6 -100 8 -98" stroke={hair} strokeWidth={1.3} fill="none" strokeLinecap="round" />
          <path d="M0 -92 q-1.6 4 0.6 4.6" stroke="#00000040" strokeWidth={1.2} fill="none" strokeLinecap="round" />
          <circle cx={-8} cy={-87} r={2.4} fill="#ff8a8044" /><circle cx={8} cy={-87} r={2.4} fill="#ff8a8044" />
          {look.stache && <path d="M-5.5 -87.8 Q0 -90.8 5.5 -87.8 Q0 -86.2 -5.5 -87.8Z" fill={hair} />}
          {speaking
            ? <ellipse cx={0} cy={-84} rx={3.4} ry={2.8} fill="#6a2424" className="cs-mouth" />
            : <path d="M-4 -84.5 Q0 -81 4 -84.5" stroke="#6a2424" strokeWidth={1.4} fill="none" strokeLinecap="round" />}
          {look.hat === "straw" && (
            <g><ellipse cx={0} cy={-101} rx={25} ry={5.5} fill="#e3bf5e" stroke="#b8932f" strokeWidth={1} /><path d="M-12.5 -102 Q0 -122 12.5 -102Z" fill="#ecc96b" stroke="#b8932f" strokeWidth={1} /><rect x={-12} y={-106} width={24} height={4} fill="#c0392b" /></g>
          )}
          {look.hat === "cap" && <g><path d="M-13 -99 Q0 -118 13 -99Z" fill="#1e5bb8" /><ellipse cx={8} cy={-98.5} rx={11} ry={2.6} fill="#154a99" /></g>}
          {pose === "sow" && (
            <g>
              <path d="M-10 -76 L-25 -50" stroke="#8d6e3b" strokeWidth={3} />
              <path d="M-30 -52 Q-36 -36 -29 -26 L-11 -26 Q-6 -38 -12 -52Z" fill="#cfae6c" stroke="#8d6e3b" strokeWidth={1.2} />
              <path d="M-30 -52 Q-21 -45 -12 -52" stroke="#8d6e3b" strokeWidth={1.5} fill="none" />
              {[-26, -21, -16].map((cx, i) => <circle key={i} cx={cx} cy={-50} r={1.8} fill="#f2c36b" />)}
            </g>
          )}
          {pose === "umbrella" && (
            <g>
              <line x1={34} y1={-50} x2={34} y2={-126} stroke="#5d4037" strokeWidth={2.6} strokeLinecap="round" />
              <path d="M-16 -124 Q34 -178 84 -124 Q72 -132 59 -124 Q46.5 -132 34 -124 Q21.5 -132 9 -124 Q-3.5 -132 -16 -124Z" fill={umbrella} stroke="#00000030" strokeWidth={1} />
              <path d="M34 -124 L34 -156 M34 -124 L8 -145 M34 -124 L60 -145" stroke="#ffffff55" strokeWidth={1.6} />
            </g>
          )}
          {pose === "carry" && (
            <g transform="translate(14 -68)">
              <rect width={36} height={24} rx={2.5} fill="#a1662f" stroke="#6d4c41" strokeWidth={1.2} />
              <path d="M0 8 H36 M0 16 H36" stroke="#6d4c41" strokeWidth={1.2} />
              {[6, 15, 24, 31].map((cx, i) => <circle key={i} cx={cx} cy={-1 - (i % 2) * 3} r={5.2} fill={cargo} stroke="#00000022" />)}
            </g>
          )}
          <Arm side={1} cls={nearCls} style={nearStyle} look={look}>
            {pose === "hoe" && <g><rect x={-1.6} y={-24} width={3.2} height={92} rx={1.6} fill="#8d6e63" /><path d="M-3 64 L17 59 L19 68 L-3 73Z" fill="#90a4ae" stroke="#546e7a" strokeWidth={1} /></g>}
            {pose === "lens" && <g><line x1={0} y1={32} x2={0} y2={46} stroke="#5d4037" strokeWidth={3.4} strokeLinecap="round" /><circle cx={0} cy={57} r={11.5} fill="#bfe9ff77" stroke="#455a64" strokeWidth={3} /><path d="M-6 52 Q-3 48 1 49" stroke="#fff" strokeWidth={2} fill="none" strokeLinecap="round" /></g>}
          </Arm>
        </g>
        {label && (
          <g transform={flip ? "scale(-1 1)" : undefined}>
            <rect x={-26} y={9} width={52} height={15} rx={7.5} fill="#00000055" />
            <text x={0} y={20.5} textAnchor="middle" fontSize={10.5} fontWeight={600} fill="#fff">{name}</text>
          </g>
        )}
      </g>
    </g>
  );
}

function Dog({ x, y = 378, flip = false }: { x: number; y?: number; flip?: boolean }) {
  return (
    <g style={{ transform: `translate(${x}px, ${y}px) scale(${flip ? -1 : 1}, 1)`, transition: "transform 1.6s ease-in-out" }}>
      <ellipse cx={0} cy={0} rx={19} ry={3.5} fill="#00000028" />
      <g className="cs-breath">
        <g transform="translate(-14 -17)"><g className="cs-wag"><path d="M0 0 Q-10 -4 -11 -14" stroke="#b5763a" strokeWidth={4.5} strokeLinecap="round" fill="none" /></g></g>
        <rect x={-12} y={-12} width={5} height={12} rx={2} fill="#a8682f" /><rect x={7} y={-12} width={5} height={12} rx={2} fill="#a8682f" />
        <ellipse cx={0} cy={-16} rx={16} ry={8.5} fill="#c68a4a" />
        <ellipse cx={3} cy={-12} rx={9} ry={4} fill="#e8c99a" />
        <circle cx={16} cy={-24} r={7.5} fill="#c68a4a" />
        <ellipse cx={21} cy={-22} rx={5} ry={3.6} fill="#e8c99a" /><circle cx={25} cy={-23} r={1.7} fill="#2b1b10" />
        <path d="M11 -30 Q7 -24 10 -19 Q14 -22 15 -29Z" fill="#8f5a26" />
        <circle cx={17} cy={-26} r={1.5} fill="#2b1b10" />
        <path d="M23 -19 Q22 -15 19 -16" stroke="#e57373" strokeWidth={2} fill="none" strokeLinecap="round" />
      </g>
    </g>
  );
}

// ---------------------------------------------------------------- scenery
const SKY: Record<string, [string, string]> = {
  plough: ["#9fd4ff", "#fff1cf"], sow: ["#8ccfff", "#eaf7ff"], water: ["#8497a6", "#c3cfd8"], weed: ["#79c6ff", "#e4f5ff"], protect: ["#74c0ff", "#e1f3ff"],
  grow: ["#6fb8ff", "#e8f6ff"], harvest: ["#ffc46b", "#fff0cf"], market: ["#ff9566", "#ffdcae"],
};
export const GROWTH: Record<string, number> = { plough: 0, sow: 0.06, water: 0.28, weed: 0.42, protect: 0.58, grow: 0.8, harvest: 1, market: 0 };

function Cloud({ y, scale, dur, delay, fill }: { y: number; scale: number; dur: number; delay: number; fill: string }) {
  return (
    <g transform={`translate(0 ${y}) scale(${scale})`}>
      <g className="cs-cloud" style={{ animationDuration: `${dur}s`, animationDelay: `${-delay}s` }}>
        <ellipse cx={0} cy={0} rx={46} ry={15} fill={fill} /><ellipse cx={-22} cy={-8} rx={24} ry={16} fill={fill} /><ellipse cx={14} cy={-14} rx={28} ry={20} fill={fill} /><ellipse cx={38} cy={-4} rx={20} ry={13} fill={fill} />
      </g>
    </g>
  );
}

function Bird({ y, delay, dur }: { y: number; delay: number; dur: number }) {
  return (
    <g transform={`translate(0 ${y})`}>
      <g className="cs-bird" style={{ animationDuration: `${dur}s`, animationDelay: `${-delay}s` }}>
        <g className="cs-flap"><path d="M0 0 Q6 -7 12 0 Q18 -7 24 0" stroke="#37474f" strokeWidth={2} fill="none" strokeLinecap="round" /></g>
      </g>
    </g>
  );
}

function Butterfly({ x, y, color, delay = 0 }: { x: number; y: number; color: string; delay?: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <g className="cs-flutter" style={{ animationDelay: `${-delay}s` }}>
        <g className="cs-flap-x"><ellipse cx={-5} cy={-2} rx={5.5} ry={4} fill={color} /><ellipse cx={5} cy={-2} rx={5.5} ry={4} fill={color} /><ellipse cx={-4} cy={3} rx={3.6} ry={3} fill={color} opacity={0.8} /><ellipse cx={4} cy={3} rx={3.6} ry={3} fill={color} opacity={0.8} /></g>
        <rect x={-0.8} y={-5} width={1.6} height={11} rx={0.8} fill="#3e2723" />
      </g>
    </g>
  );
}

function Bee({ x, y, delay = 0 }: { x: number; y: number; delay?: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <g className="cs-flutter cs-fast" style={{ animationDelay: `${-delay}s` }}>
        <ellipse cx={0} cy={0} rx={5.5} ry={3.7} fill="#fbc02d" /><path d="M-1.5 -3.4 V3.4 M2 -3.2 V3.2" stroke="#37474f" strokeWidth={1.5} />
        <ellipse cx={-1} cy={-5} rx={3.2} ry={2} fill="#ffffffcc" className="cs-flap-x" />
      </g>
    </g>
  );
}

function Tractor({ speaking }: { speaking: boolean }) {
  return (
    <g className="cs-tractor">
      {/* plough behind the tractor */}
      <g>
        <path d="M-96 -12 L-62 -22 L-40 -16 L-40 -8 L-70 -2 L-100 4Z" fill="#78909c" stroke="#455a64" strokeWidth={1.5} />
        <path d="M-100 4 L-88 -14 L-80 -2Z" fill="#b0bec5" /><path d="M-82 6 L-70 -12 L-62 0Z" fill="#b0bec5" />
        <rect x={-64} y={-34} width={26} height={6} rx={2} fill="#546e7a" />
        <g className="cs-dust"><circle cx={-102} cy={-4} r={7} fill="#c8a982" /><circle cx={-112} cy={-12} r={5} fill="#d8bf9a" /></g>
      </g>
      {/* big rear wheel */}
      <g transform="translate(-30 -26)"><g className="cs-wheel"><circle r={26} fill="#263238" />{Array.from({ length: 12 }).map((_, i) => <rect key={i} x={-3} y={-29} width={6} height={7} rx={1.5} fill="#37474f" transform={`rotate(${i * 30})`} />)}<circle r={14} fill="#e53935" /><circle r={4} fill="#b71c1c" /><path d="M0 -14 V14 M-14 0 H14" stroke="#b71c1c" strokeWidth={2} /></g></g>
      {/* body */}
      <path d="M-30 -62 L-6 -62 L-4 -54 L66 -54 Q74 -54 74 -46 L74 -32 L-12 -32 L-12 -44 L-30 -44Z" fill="#e53935" stroke="#b71c1c" strokeWidth={1.5} />
      <rect x={42} y={-52} width={24} height={14} rx={2} fill="#ef5350" /><path d="M46 -48 H62 M46 -44 H62" stroke="#b71c1c" strokeWidth={1.4} />
      <circle cx={72} cy={-42} r={4} fill="#fff59d" stroke="#f9a825" />
      <rect x={52} y={-82} width={5} height={30} rx={2} fill="#455a64" />
      <g className="cs-smoke"><circle cx={54.5} cy={-86} r={5} fill="#cfd8dc" /></g><g className="cs-smoke" style={{ animationDelay: "-0.8s" }}><circle cx={54.5} cy={-86} r={5} fill="#cfd8dc" /></g><g className="cs-smoke" style={{ animationDelay: "-1.6s" }}><circle cx={54.5} cy={-86} r={5} fill="#cfd8dc" /></g>
      {/* cab and driver (Asha) */}
      <path d="M-30 -62 L-26 -108 L18 -108 L22 -62Z" fill="#ffffff30" stroke="#455a64" strokeWidth={2} />
      <path d="M-28 -108 H20" stroke="#455a64" strokeWidth={4} strokeLinecap="round" />
      <g transform="translate(-4 -62)">
        <rect x={-12} y={-24} width={24} height={26} rx={9} fill="#2e8b3a" />
        <rect x={-5} y={-28} width={10} height={6} fill="#b97a4b" />
        <circle cx={0} cy={-38} r={11.5} fill="#b97a4b" />
        <path d="M-11.5 -40 Q0 -57 11.5 -40 Q0 -45 -11.5 -40Z" fill="#1d1411" />
        <ellipse cx={0} cy={-47} rx={22} ry={5} fill="#e3bf5e" stroke="#b8932f" /><path d="M-11 -48 Q0 -66 11 -48Z" fill="#ecc96b" stroke="#b8932f" />
        <circle cx={-4} cy={-39} r={1.5} fill="#2b1b10" /><circle cx={4} cy={-39} r={1.5} fill="#2b1b10" />
        {speaking ? <ellipse cx={0} cy={-32} rx={3} ry={2.5} fill="#6a2424" className="cs-mouth" /> : <path d="M-3.5 -33 Q0 -30 3.5 -33" stroke="#6a2424" strokeWidth={1.3} fill="none" />}
        <path d="M8 -12 L26 -22" stroke="#2e8b3a" strokeWidth={6} strokeLinecap="round" /><circle cx={27} cy={-22.5} r={3.6} fill="#b97a4b" />
      </g>
      <circle cx={30} cy={-34} r={11} fill="none" stroke="#263238" strokeWidth={4} />
      <line x1={24} y1={-34} x2={36} y2={-34} stroke="#263238" strokeWidth={2.4} />
      {/* front wheel */}
      <g transform="translate(58 -15)"><g className="cs-wheel"><circle r={15} fill="#263238" />{Array.from({ length: 10 }).map((_, i) => <rect key={i} x={-2.5} y={-18} width={5} height={5} rx={1.2} fill="#37474f" transform={`rotate(${i * 36})`} />)}<circle r={7} fill="#fdd835" /><circle r={2.4} fill="#f9a825" /></g></g>
    </g>
  );
}

function Scarecrow({ x, y }: { x: number; y: number }) {
  return (
    <g transform={`translate(${x} ${y})`}>
      <rect x={-2.5} y={-60} width={5} height={64} fill="#8d6e63" />
      <g className="cs-sway2"><path d="M-30 -42 L30 -42" stroke="#8d6e63" strokeWidth={5} strokeLinecap="round" /><path d="M-28 -42 l-6 10 M-24 -42 l-3 9 M28 -42 l6 10 M24 -42 l3 9" stroke="#d7b86a" strokeWidth={2} strokeLinecap="round" /></g>
      <path d="M-13 -50 L13 -50 L16 -14 L-16 -14Z" fill="#c0392b" stroke="#8e2a1f" /><path d="M-9 -38 h6 v6 h-6z M4 -28 h6 v6 h-6z" fill="#f4d03f" />
      <circle cx={0} cy={-64} r={11} fill="#e6cf9a" stroke="#b79a5b" /><circle cx={-4} cy={-66} r={1.8} fill="#222" /><circle cx={4} cy={-66} r={1.8} fill="#222" /><path d="M-4 -60 Q0 -57 4 -60" stroke="#222" strokeWidth={1.4} fill="none" />
      <ellipse cx={0} cy={-73} rx={19} ry={4.5} fill="#7b5a2e" /><path d="M-9 -74 Q0 -90 9 -74Z" fill="#8d6a3a" />
    </g>
  );
}

function Magnified() {
  return (
    <g transform="translate(398 150)">
      <circle r={50} fill="#e6f4d7" stroke="#455a64" strokeWidth={5} />
      <clipPath id="cs-zoom"><circle r={46} /></clipPath>
      <g clipPath="url(#cs-zoom)">
        <path d="M-60 40 Q-10 -50 60 -10 L60 60 L-60 60Z" fill="#43a047" /><path d="M-60 40 Q-10 -50 60 -10" stroke="#2e7d32" strokeWidth={3} fill="none" /><path d="M-40 34 Q0 0 50 -2" stroke="#2e7d32" strokeWidth={2} fill="none" />
        <g className="cs-bug">
          <ellipse cx={0} cy={-2} rx={17} ry={14} fill="#d32f2f" /><path d="M0 -16 V12" stroke="#222" strokeWidth={2} /><circle cx={-7} cy={-6} r={3} fill="#222" /><circle cx={7} cy={-6} r={3} fill="#222" /><circle cx={-6} cy={5} r={2.6} fill="#222" /><circle cx={6} cy={5} r={2.6} fill="#222" />
          <circle cx={0} cy={-18} r={6} fill="#222" /><path d="M-3 -23 l-4 -6 M3 -23 l4 -6" stroke="#222" strokeWidth={1.6} />
        </g>
      </g>
      <path d="M32 36 L52 58" stroke="#455a64" strokeWidth={6} strokeLinecap="round" />
      <text y={-58} textAnchor="middle" fontSize={11} fontWeight={700} fill="#37474f">Looking closely</text>
    </g>
  );
}

export function Scene({ stage, guide, g, ripe, speaker }: { stage: Stage; guide: Guide; g: number; ripe: boolean; speaker: "asha" | "kiran" | null }) {
  const kind = kindOf(guide.code, guide.category, guide.perennial);
  const color = kind === "cereal" || kind === "cane" ? "#e2b33d" : FRUIT[guide.code] ?? "#e57373"; // grain crops are carried and sold as golden grain
  const sc = stage.scene;
  const sky = SKY[sc] ?? SKY.grow;
  const isTree = kind === "tree";
  const rainy = sc === "water";
  const harvested = sc === "market";
  const showPlants = sc !== "plough" && !harvested;
  const grid: [number, number, number][] = [];
  if (!isTree) for (let r = 0; r < 3; r++) for (let c = 0; c < 9; c++) grid.push([66 + c * 82 + (r % 2) * 41, 296 + r * 34, 0.8 + r * 0.22]);
  const treeX = [130, 300, 470, 640];
  const sunX = harvested ? 650 : sc === "harvest" ? 610 : 120 + Math.max(0, ["plough", "sow", "water", "weed", "protect", "grow"].indexOf(sc)) * 92;
  const sunY = harvested ? 170 : sc === "harvest" ? 88 : 64 + (sc === "grow" ? 8 : 0);
  const cloud = rainy ? "#7f8e99" : "#ffffff";
  const sa = speaker === "asha", sk = speaker === "kiran";
  const ashaX = sc === "plough" ? -150 : sc === "sow" ? 40 : sc === "water" ? 210 : sc === "weed" ? 170 : sc === "protect" ? 220 : sc === "grow" ? 230 : sc === "harvest" ? 230 : 430;
  const kiranX = sc === "plough" ? 700 : sc === "sow" ? 710 : sc === "water" ? 600 : sc === "weed" ? 560 : sc === "protect" ? 560 : sc === "grow" ? 590 : sc === "harvest" ? 470 : 670;
  const dogX = kiranX + (sc === "harvest" ? 70 : -52);
  const ashaPose: Pose = sc === "sow" ? "sow" : sc === "water" ? "umbrella" : sc === "weed" ? "hoe" : sc === "harvest" ? "pick" : "idle";
  const kiranPose: Pose = sc === "water" ? "umbrella" : sc === "protect" ? "lens" : sc === "harvest" ? "carry" : "idle";

  return (
    <svg viewBox="0 0 800 400" className="h-auto w-full rounded-xl" role="img" aria-label={`${guide.name}: ${stage.title}`}>
      <defs>
        <linearGradient id="cs-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor={sky[0]} /><stop offset="1" stopColor={sky[1]} /></linearGradient>
        <linearGradient id="cs-soil" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8b5e3c" /><stop offset="1" stopColor="#58391f" /></linearGradient>
        <linearGradient id="cs-dry" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#b08a5e" /><stop offset="1" stopColor="#8a6641" /></linearGradient>
        <radialGradient id="cs-glow"><stop offset="0" stopColor="#fff7c2" stopOpacity="0.95" /><stop offset="0.45" stopColor="#ffe27a" stopOpacity="0.35" /><stop offset="1" stopColor="#ffe27a" stopOpacity="0" /></radialGradient>
        <linearGradient id="cs-hill1" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#b6dc9a" /><stop offset="1" stopColor="#98c97b" /></linearGradient>
        <linearGradient id="cs-hill2" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8cc152" /><stop offset="1" stopColor="#6fa83c" /></linearGradient>
        <pattern id="cs-clods" width="30" height="18" patternUnits="userSpaceOnUse"><rect width="30" height="18" fill="#4a2d1b" /><ellipse cx="7" cy="5" rx="6" ry="3.4" fill="#6e4829" /><ellipse cx="21" cy="12" rx="7" ry="3.6" fill="#5b3920" /><ellipse cx="25" cy="3" rx="3.5" ry="2" fill="#7a5232" /><ellipse cx="4" cy="14" rx="3.5" ry="2" fill="#7a5232" /></pattern>
        <radialGradient id="cs-vig" cx="0.5" cy="0.5" r="0.75"><stop offset="0.6" stopColor="#000" stopOpacity="0" /><stop offset="1" stopColor="#000" stopOpacity="0.22" /></radialGradient>
        <radialGradient id="cs-ball" cx="0.34" cy="0.3" r="0.8"><stop offset="0" stopColor="#fff" stopOpacity="0.6" /><stop offset="0.4" stopColor="#fff" stopOpacity="0" /><stop offset="1" stopColor="#000" stopOpacity="0.34" /></radialGradient>
        <linearGradient id="cs-shade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#fff" stopOpacity="0.2" /><stop offset="0.45" stopColor="#fff" stopOpacity="0" /><stop offset="1" stopColor="#000" stopOpacity="0.3" /></linearGradient>
        <linearGradient id="cs-mtn" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8ea6c8" /><stop offset="1" stopColor="#cfdcea" /></linearGradient>
        <linearGradient id="cs-haze" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fff" stopOpacity="0" /><stop offset="1" stopColor="#fff" stopOpacity="0.42" /></linearGradient>
        <linearGradient id="cs-ray" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fff6c8" stopOpacity="0.3" /><stop offset="1" stopColor="#fff6c8" stopOpacity="0" /></linearGradient>
        <linearGradient id="cs-depth" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#f4dcc0" stopOpacity="0.28" /><stop offset="0.35" stopColor="#000" stopOpacity="0" /><stop offset="1" stopColor="#000" stopOpacity="0.3" /></linearGradient>
        <filter id="cs-soft" x="-30%" y="-80%" width="160%" height="260%"><feGaussianBlur stdDeviation="2.4" /></filter>
        <filter id="cs-soft1" x="-20%" y="-20%" width="140%" height="140%"><feGaussianBlur stdDeviation="1.3" /></filter>
        <filter id="cs-grain" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="0.75 0.4" numOctaves="2" seed="4" result="n" /><feColorMatrix in="n" values="0 0 0 0 0.1  0 0 0 0 0.05  0 0 0 0 0.02  0 0 0 -2.2 1.35" result="c" /><feComposite in="c" in2="SourceGraphic" operator="in" /></filter>
        <filter id="cs-grain-g" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="0.5 0.9" numOctaves="2" seed="9" result="n" /><feColorMatrix in="n" values="0 0 0 0 0.1  0 0 0 0 0.3  0 0 0 0 0.05  0 0 0 -2.2 1.3" result="c" /><feComposite in="c" in2="SourceGraphic" operator="in" /></filter>
      </defs>

      {/* sky, sun, clouds, birds */}
      <rect width="800" height="400" fill="url(#cs-sky)" />
      <g style={{ transform: `translate(${sunX}px, ${sunY}px)`, transition: "transform 2s ease" }}>
        <circle r={70} fill="url(#cs-glow)" opacity={rainy ? 0.15 : 1} />
        <circle r={27} fill={rainy ? "#d5dde2" : "#ffd54f"} />
        {!rainy && <g className="cs-rays">{Array.from({ length: 12 }).map((_, i) => <rect key={i} x={-2} y={-44} width={4} height={10} rx={2} fill="#ffd54f" opacity={0.75} transform={`rotate(${i * 30})`} />)}</g>}
      </g>
      <Cloud y={52} scale={1} dur={95} delay={20} fill={cloud} /><Cloud y={96} scale={0.75} dur={130} delay={70} fill={cloud} /><Cloud y={34} scale={1.2} dur={160} delay={110} fill={cloud} />
      {rainy && <><Cloud y={70} scale={1.5} dur={150} delay={40} fill={cloud} /><Cloud y={46} scale={1.3} dur={120} delay={0} fill="#6d7c88" /></>}
      {!rainy && <><Bird y={110} delay={5} dur={26} /><Bird y={140} delay={14} dur={34} /></>}

      {/* far scenery */}
      <path d="M0 200 Q60 150 120 172 Q190 108 270 168 Q330 138 400 176 Q480 118 560 165 Q640 98 720 160 Q770 138 800 150 V262 H0Z" fill="url(#cs-mtn)" opacity={0.85} />
      <path d="M0 214 Q100 168 200 200 Q300 158 420 205 Q540 163 660 200 Q740 173 800 190 V262 H0Z" fill="#9fbba6" opacity={0.75} />
      <path d="M0 215 Q120 160 260 205 T520 200 T800 185 V262 H0Z" fill="url(#cs-hill1)" />
      {[40, 96, 150, 330, 372, 560, 610, 700, 752].map((x, i) => <g key={x} transform={`translate(${x} ${212 + (i % 3) * 3}) scale(${0.36 + (i % 2) * 0.09})`}><TreeShape /></g>)}
      <rect y={130} width={800} height={140} fill="url(#cs-haze)" />
      <path d="M0 240 Q200 200 420 236 T800 226 V270 H0Z" fill="url(#cs-hill2)" />
      <path d="M0 240 Q200 200 420 236 T800 226 V270 H0Z" filter="url(#cs-grain-g)" opacity={0.45} />
      <path d="M290 246 L372 238 L446 248 L352 260Z" fill="#e7d552" opacity={0.6} /><path d="M300 248 L436 247 M318 253 L420 252" stroke="#c9b53a" strokeWidth={1} opacity={0.6} />
      <path d="M640 258 L716 250 L792 246 L800 264 L690 266Z" fill="#5d9838" opacity={0.6} /><path d="M655 260 L790 250 M672 263 L796 256" stroke="#4a7f2c" strokeWidth={1} opacity={0.7} />
      {/* farmhouse */}
      <g transform="translate(70 218)">
        <rect x={0} y={0} width={56} height={30} fill="#f3e5c8" stroke="#c9b48a" /><path d="M-6 2 L28 -22 L62 2Z" fill="#c0563b" stroke="#8e3b27" /><rect x={22} y={10} width={13} height={20} fill="#8d5a3b" /><rect x={5} y={8} width={11} height={9} fill="#9ad4ff" stroke="#8d5a3b" /><rect x={40} y={8} width={11} height={9} fill="#9ad4ff" stroke="#8d5a3b" />
        <rect x={64} y={8} width={36} height={22} fill="#b34a3a" stroke="#8e3b27" /><path d="M60 10 L82 -6 L104 10Z" fill="#8e3b27" /><rect x={74} y={16} width={16} height={14} fill="#6d3328" /><path d="M74 16 L90 30 M90 16 L74 30" stroke="#d7b98e" />
        <rect x={34} y={-34} width={4} height={14} fill="#8d6e63" /><g className="cs-smoke2"><circle cx={36} cy={-36} r={5} fill="#ffffffaa" /></g>
      </g>
      {/* windmill */}
      <g transform="translate(722 216)"><path d="M-9 30 L-4 -22 H4 L9 30Z" fill="#eceff1" stroke="#b0bec5" /><g transform="translate(0 -22)"><g className="cs-windmill">{[0, 90, 180, 270].map((a) => <g key={a} transform={`rotate(${a})`}><rect x={-2} y={-34} width={4} height={34} fill="#cfd8dc" /><path d="M2 -33 H14 V-12 H2Z" fill="#fafafa" stroke="#b0bec5" /></g>)}<circle r={4} fill="#546e7a" /></g></g></g>
      {/* trees in the near distance */}
      {[[250, 254, 0.95], [545, 250, 1.05]].map(([x, y, k]) => <g key={x} transform={`translate(${x} ${y})`}><ellipse cx={10} cy={1} rx={30 * k} ry={5} fill="#000" opacity={0.2} /><g transform={`scale(${k})`}><g className="cs-sway" style={{ animationDuration: "6s" }}><TreeShape /></g></g></g>)}
      {/* fence */}
      <g stroke="#a1795a" strokeLinecap="round"><path d="M0 266 H800 M0 275 H800" strokeWidth={3} />{Array.from({ length: 21 }).map((_, i) => <path key={i} d={`M${i * 40 + 6} 262 V282`} strokeWidth={5} />)}</g>

      {/* soil */}
      <rect y="280" width="800" height="120" fill={sc === "plough" ? "url(#cs-dry)" : "url(#cs-soil)"} />
      <rect y="280" width="800" height="120" filter="url(#cs-grain)" opacity={0.6} />
      {sc === "plough"
        ? <g stroke="#7b9b3a" strokeWidth={2} strokeLinecap="round">{Array.from({ length: 34 }).map((_, i) => <path key={i} d={`M${20 + i * 23} ${296 + (i * 37) % 80} l-3 -9 M${20 + i * 23} ${296 + (i * 37) % 80} l2 -11 M${20 + i * 23} ${296 + (i * 37) % 80} l6 -8`} />)}</g>
        : [292, 326, 360, 392].map((y) => <g key={y}><path d={`M0 ${y + 10} Q400 ${y + 4} 800 ${y + 10}`} stroke="#3b2414" strokeWidth={4} opacity={0.4} fill="none" /><path d={`M0 ${y + 3} Q400 ${y - 3} 800 ${y + 3}`} stroke="#b88a60" strokeWidth={2.4} opacity={0.35} fill="none" /></g>)}
      {sc === "plough" && <g className="cs-turned"><rect y="280" width="800" height="120" fill="url(#cs-clods)" /><path d="M0 281 H800" stroke="#2e1b0f" strokeWidth={3} opacity={0.5} /></g>}
      {rainy && <rect y="280" width="800" height="120" fill="#24150b" opacity={0.28} />}
      {rainy && <g>
        <path d="M0 309 Q400 303 800 309" stroke="#4fa9e8" strokeWidth={6} fill="none" opacity={0.85} /><path d="M0 309 Q400 303 800 309" stroke="#bfe6ff" strokeWidth={2} strokeDasharray="14 12" fill="none" className="cs-flow" />
        {[[150, 346], [330, 372], [520, 350], [690, 380], [90, 380]].map(([x, y], i) => <g key={i}><ellipse cx={x} cy={y} rx={28} ry={6} fill="#8ec9f0" opacity={0.7} /><ellipse cx={x} cy={y} rx={10} ry={2.5} fill="none" stroke="#fff" strokeWidth={1.6} className="cs-ripple" style={{ animationDelay: `${i * 0.35}s` }} /></g>)}
      </g>}

      <rect y="280" width="800" height="120" fill="url(#cs-depth)" pointerEvents="none" />

      {/* crop */}
      {showPlants && !isTree && grid.map(([x, y, s], i) => <g key={i} className="cs-sway" style={{ animationDelay: `${-(i % 6) * 0.7}s` }}><Plant x={x} y={y} s={s} g={g} kind={kind} color={color} ripe={ripe} v={i} /></g>)}
      {showPlants && isTree && treeX.map((x, i) => <g key={i} className="cs-sway" style={{ animationDelay: `${-i * 0.9}s` }}><Plant x={x} y={318} s={1.4} g={Math.max(g, 0.2)} kind={kind} color={color} ripe={ripe} v={i} /></g>)}
      {sc === "protect" && <Scarecrow x={420} y={330} />}

      {/* ---------- what each stage looks like ---------- */}
      {sc === "plough" && <g transform="translate(0 338)"><Tractor speaking={sa} /></g>}
      {sc === "plough" && [0, 1, 2].map((i) => <Bird key={i} y={230 + i * 14} delay={i * 2} dur={9} />)}
      {sc === "sow" && <>
        <Butterfly x={420} y={250} color="#ff9ecb" delay={2} /><Butterfly x={120} y={230} color="#ffd54f" delay={6} />
        {isTree && <g className="cs-pop"><rect x="395" y="290" width="3" height="26" fill="#8d6e63" /><circle cx="396" cy="288" r="9" fill="#66bb6a" /></g>}
      </>}
      {sc === "weed" && <>
        {[110, 330, 470, 700].map((x, i) => <path key={x} d={`M${x} 316 l-4 -16 M${x} 316 l2 -20 M${x} 316 l7 -15`} stroke="#8bc34a" strokeWidth={3} strokeLinecap="round" className="cs-weed" style={{ animationDelay: `${i * 0.9}s` }} />)}
        {[0, 1, 2, 3].map((i) => <g key={i} transform="translate(256 364)"><g className="cs-toss" style={{ "--dx": `${140 + i * 8}px`, "--dy": "-14px", animationDelay: `${i * 0.7}s` } as CSSProperties}><path d="M0 0 l-4 -14 M0 0 l2 -17 M0 0 l7 -13" stroke="#7cb342" strokeWidth={3.4} strokeLinecap="round" /><ellipse cx={1} cy={1} rx={5} ry={3} fill="#8d6e63" /></g></g>)}
        <g transform="translate(410 374)">
          <ellipse cx={0} cy={2} rx={34} ry={4} fill="#00000030" />
          <path d="M14 -16 L54 -30 M14 -10 L54 -24" stroke="#8d6e63" strokeWidth={4} strokeLinecap="round" /><path d="M-30 -40 L30 -40 L20 -12 L-20 -12Z" fill="#43a047" stroke="#2e7d32" strokeWidth={1.5} />
          <g className="cs-heap"><circle cx={-12} cy={-42} r={9} fill="#7cb342" /><circle cx={2} cy={-46} r={11} fill="#8bc34a" /><circle cx={15} cy={-42} r={8} fill="#689f38" /></g>
          <circle cx={-22} cy={-8} r={9} fill="#263238" /><circle cx={-22} cy={-8} r={3} fill="#90a4ae" />
        </g>
      </>}
      {sc === "protect" && <>
        <Magnified />
        <g className="cs-fly"><g className="cs-flap-x"><ellipse cx={-3} cy={-3} rx={4} ry={2.4} fill="#ffffffcc" /></g><ellipse cx={0} cy={0} rx={6} ry={4} fill="#d32f2f" /><circle cx={-5} cy={-1} r={2} fill="#222" /></g>
        <Bee x={150} y={250} delay={3} /><Butterfly x={620} y={235} color="#ffffff" delay={8} />
      </>}
      {sc === "grow" && <>
        <Butterfly x={240} y={255} color="#ff9ecb" delay={0} /><Butterfly x={520} y={240} color="#ffd54f" delay={5} /><Butterfly x={660} y={270} color="#b39ddb" delay={9} /><Bee x={120} y={262} delay={2} /><Bee x={400} y={270} delay={7} />
      </>}
      {sc === "harvest" && <>
        <g transform="translate(300 374)">
          <ellipse cx={0} cy={2} rx={28} ry={4} fill="#00000030" />
          <path d="M-26 -26 Q-24 -2 -16 0 L16 0 Q24 -2 26 -26Z" fill="#c8a165" stroke="#8d6e3b" strokeWidth={1.5} /><path d="M-24 -18 H24 M-22 -10 H22" stroke="#8d6e3b" strokeWidth={1.2} />
          {[-14, -2, 10, 20].map((cx, i) => <circle key={i} cx={cx} cy={-28 - (i % 2) * 5} r={8} fill={color} stroke="#00000022" />)}
          <path d="M-26 -26 Q0 -66 26 -26" stroke="#8d6e3b" strokeWidth={3} fill="none" />
        </g>
        {[0, 1, 2].map((i) => <g key={i} transform="translate(272 306)"><g className="cs-pick" style={{ "--dx": "28px", "--dy": "54px", animationDelay: `${i * 0.8}s` } as CSSProperties}><circle r={7} fill={color} stroke="#00000022" /></g></g>)}
        {/* cart with crates */}
        <g transform="translate(640 382)">
          <ellipse cx={20} cy={0} rx={70} ry={5} fill="#00000030" />
          <path d="M-52 -40 H82 V-14 H-52Z" fill="#a1662f" stroke="#6d4c41" strokeWidth={2} /><path d="M-52 -27 H82" stroke="#6d4c41" strokeWidth={1.5} /><path d="M-52 -14 L-86 -30" stroke="#8d6e63" strokeWidth={5} strokeLinecap="round" />
          <circle cx={10} cy={-14} r={22} fill="#5d4037" stroke="#3e2723" strokeWidth={3} /><circle cx={10} cy={-14} r={5} fill="#d7b98e" />{[0, 45, 90, 135].map((a) => <line key={a} x1={10} y1={-14} x2={10 + 20 * Math.cos((a * Math.PI) / 180)} y2={-14 + 20 * Math.sin((a * Math.PI) / 180)} stroke="#8d6e63" strokeWidth={2.5} />)}
          {[-34, 0, 34].map((x, i) => <g key={x} transform={`translate(${x} -40)`}><rect x={-15} y={-18} width={30} height={18} rx={2} fill="#c88a4a" stroke="#6d4c41" strokeWidth={1.2} /><path d="M-15 -9 H15" stroke="#6d4c41" /><circle cx={-7} cy={-20} r={6} fill={color} /><circle cx={6} cy={-21} r={6.5} fill={color} />{i === 1 && <circle cx={0} cy={-28} r={6} fill={color} />}</g>)}
        </g>
      </>}
      {harvested && <>
        <g>
          {/* stall */}
          <rect x={298} y={196} width={6} height={150} fill="#8d6e63" /><rect x={536} y={196} width={6} height={150} fill="#8d6e63" />
          <path d="M280 196 H560 L548 158 H292Z" fill="#fff" stroke="#c62828" strokeWidth={1.5} />
          {Array.from({ length: 8 }).map((_, i) => <path key={i} d={`M${292 + i * 32} 158 H${292 + (i + 1) * 32} L${280 + (i + 1) * 35} 196 H${280 + i * 35}Z`} fill={i % 2 ? "#fff" : "#e53935"} />)}
          {Array.from({ length: 8 }).map((_, i) => <path key={i} d={`M${280 + i * 35} 196 q17.5 14 35 0Z`} fill={i % 2 ? "#fff" : "#e53935"} stroke="#c62828" strokeWidth={0.8} />)}
          <path d="M20 120 Q400 156 780 120" stroke="#6d4c41" strokeWidth={2} fill="none" />{Array.from({ length: 13 }).map((_, i) => <path key={i} d={`M${40 + i * 58} ${126 + Math.sin(i * 0.52) * 11 + 6} l10 0 l-5 14Z`} fill={["#e53935", "#fdd835", "#43a047", "#1e88e5"][i % 4]} />)}
        </g>
      </>}

      {/* characters */}
      <Dog x={dogX} flip={sc !== "harvest"} />
      <Person x={ashaX} y={harvested ? 338 : 372} s={harvested ? 0.95 : 1} name="Asha" look={ASHA} speaking={sa} pose={ashaPose} walk={sc === "sow" ? "loop" : false} umbrella="#e53935" anim={sc === "sow" ? "cs-walk-x" : undefined} />
      {sc === "sow" && <g style={{ transform: "translate(40px, 372px)" }}><g className="cs-walk-x">{[0, 1, 2, 3, 4].map((i) => <circle key={i} cx={36 + (i % 3) * 3} cy={-44} r={2.6} fill="#f2c36b" className="cs-seed" style={{ animationDelay: `${i * 0.22}s` }} />)}</g></g>}
      <Person x={kiranX} name="Kiran" look={KIRAN} speaking={sk} pose={kiranPose} flip={sc !== "harvest"} umbrella="#1e88e5" cargo={color} />
      {harvested && <Person x={250} name="Buyer" look={BUYER} speaking={false} walk="once" anim="cs-walkin" />}
      {harvested && <>
        {/* counter in front of Asha */}
        <rect x={296} y={330} width={248} height={58} rx={3} fill="#a1662f" stroke="#6d4c41" strokeWidth={2} /><rect x={290} y={324} width={260} height={10} rx={3} fill="#c88a4a" stroke="#6d4c41" strokeWidth={1.5} /><path d="M300 350 H540 M300 368 H540" stroke="#8d5a33" strokeWidth={1.4} />
        {[338, 392, 446, 500].map((x, i) => <g key={x}><path d={`M${x - 22} 324 L${x - 18} 304 H${x + 18} L${x + 22} 324Z`} fill="#c88a4a" stroke="#6d4c41" /><circle cx={x - 9} cy={303} r={7.5} fill={color} stroke="#00000022" /><circle cx={x + 7} cy={302} r={8} fill={color} stroke="#00000022" />{i % 2 === 0 && <circle cx={x - 1} cy={294} r={7} fill={color} />}</g>)}
        <g transform="translate(404 300)"><path d="M0 0 v-10 M-18 -10 h36" stroke="#455a64" strokeWidth={2.4} /><path d="M-18 -10 l-6 12 h12z M18 -10 l-6 12 h12z" fill="#90a4ae" /></g>
        <g transform="translate(560 318)"><rect x={-4} y={-4} width={64} height={26} rx={3} fill="#8d6e63" stroke="#5d4037" transform="rotate(-3)" /><text x={28} y={14} textAnchor="middle" fontSize={11} fontWeight={800} fill="#fff9c4" transform="rotate(-3)">FRESH</text></g>
        {[0, 1, 2, 3].map((i) => <circle key={i} cx={440 + i * 7} cy={292} r={6} fill="#ffd54f" stroke="#f9a825" className="cs-coin" style={{ animationDelay: `${i * 0.45}s` }} />)}
      </>}

      {/* rain in front of everything */}
      {rainy && <g>{Array.from({ length: 46 }).map((_, i) => <line key={i} x1={20 + i * 17} y1={90 + (i % 5) * 18} x2={14 + i * 17} y2={106 + (i % 5) * 18} stroke="#4fc3f7" strokeWidth={2.2} strokeLinecap="round" className="cs-rain" style={{ animationDelay: `${(i % 9) * 0.12}s` }} />)}</g>}
      {/* light and air */}
      {!rainy && <g style={{ transform: `translate(${sunX}px, ${sunY}px)`, transition: "transform 2s ease" }} pointerEvents="none"><g className="cs-godrays">{[[-270, -180], [-120, -40], [40, 120], [200, 300], [380, 490]].map(([a, b], i) => <path key={i} d={`M0 0 L${a} 430 L${b} 430Z`} fill="url(#cs-ray)" />)}</g></g>}
      {!rainy && Array.from({ length: 16 }).map((_, i) => <circle key={i} cx={30 + i * 49} cy={205 + ((i * 53) % 150)} r={1.1 + (i % 3) * 0.5} fill="#fffbe0" className="cs-mote" style={{ animationDelay: `${-i * 0.9}s`, animationDuration: `${7 + (i % 4) * 2}s` }} />)}
      {harvested && [301, 539].map((x) => <g key={x}><circle cx={x} cy={206} r={30} fill="url(#cs-glow)" className="cs-flicker" /><rect x={x - 5} y={199} width={10} height={14} rx={3} fill="#ffe082" stroke="#8d6e63" strokeWidth={1.2} /><path d={`M${x - 4} 199 q4 -7 8 0`} stroke="#5d4037" strokeWidth={1.4} fill="none" /></g>)}
      {(sc === "harvest" || harvested) && <rect width="800" height="400" fill={harvested ? "#ff6a2a" : "#ffae42"} opacity={harvested ? 0.14 : 0.09} style={{ mixBlendMode: "multiply" }} pointerEvents="none" />}
      {rainy && <g pointerEvents="none">
        <rect width="800" height="400" fill="#2f3f55" opacity={0.2} style={{ mixBlendMode: "multiply" }} />
        <rect y={196} width={800} height={90} fill="url(#cs-haze)" opacity={0.75} />
        {Array.from({ length: 16 }).map((_, i) => <g key={i} transform={`translate(${40 + i * 48 + (i % 3) * 9} ${300 + ((i * 41) % 92)})`}><path d="M-3 0 l-2 -4 M3 0 l2 -4 M0 0 v-5" stroke="#d6efff" strokeWidth={1.1} strokeLinecap="round" fill="none" className="cs-splash" style={{ animationDelay: `${(i % 7) * 0.09}s` }} /></g>)}
        <rect width="800" height="400" fill="#fff" className="cs-flash" opacity={0} />
      </g>}
      <g filter="url(#cs-soft1)" pointerEvents="none">{[[-6, 1], [20, 0.8], [44, 0.55], [762, 0.65], [784, 0.95], [806, 1.1]].map(([x, k], i) => <g key={i} transform={`translate(${x} 406) scale(${k})`}><g className="cs-sway" style={{ animationDelay: `${-i * 0.6}s` }}><path d="M0 0 Q-8 -30 -16 -52 Q-2 -30 4 0Z M4 0 Q6 -36 16 -60 Q12 -30 10 0Z M-4 0 Q-18 -18 -30 -28 Q-12 -14 0 0Z" fill="#2f6b2a" /></g></g>)}</g>
      <rect width="800" height="400" fill="url(#cs-vig)" pointerEvents="none" />
    </svg>
  );
}

export const STORY_CSS = `
  @keyframes cs-cloud { from { transform: translateX(-260px) } to { transform: translateX(1060px) } }
  @keyframes cs-bird { from { transform: translate(-40px, 0) } to { transform: translate(860px, -34px) } }
  @keyframes cs-flap { 0%,100% { transform: scaleY(1) } 50% { transform: scaleY(-0.6) } }
  @keyframes cs-flapx { 0%,100% { transform: scaleX(1) } 50% { transform: scaleX(0.25) } }
  @keyframes cs-flutter { 0% { transform: translate(0,0) } 25% { transform: translate(70px,-34px) } 50% { transform: translate(140px,8px) } 75% { transform: translate(70px,-14px) } 100% { transform: translate(0,0) } }
  @keyframes cs-spin { to { transform: rotate(360deg) } }
  @keyframes cs-drive { from { transform: translateX(110px) } to { transform: translateX(980px) } }
  @keyframes cs-turned { 0% { transform: scaleX(.0125) } 92%,100% { transform: scaleX(1) } }
  @keyframes cs-smoke { 0% { transform: translate(0,0) scale(.5); opacity: .9 } 100% { transform: translate(-26px,-34px) scale(1.7); opacity: 0 } }
  @keyframes cs-dust { 0%,100% { transform: translate(0,0); opacity: .9 } 50% { transform: translate(-8px,-8px); opacity: .5 } }
  @keyframes cs-legA { 0%,100% { transform: rotate(0) } 25% { transform: rotate(24deg) } 75% { transform: rotate(-24deg) } }
  @keyframes cs-legB { 0%,100% { transform: rotate(0) } 25% { transform: rotate(-24deg) } 75% { transform: rotate(24deg) } }
  @keyframes cs-walkx { 0% { transform: translateX(0); opacity: 0 } 6% { opacity: 1 } 94% { opacity: 1 } 100% { transform: translateX(470px); opacity: 0 } }
  @keyframes cs-walkin { from { transform: translateX(-340px) } to { transform: translateX(0) } }
  @keyframes cs-hoe { 0%,100% { transform: rotate(-125deg) } 45% { transform: rotate(-125deg) } 65% { transform: rotate(-28deg) } 80% { transform: rotate(-34deg) } }
  @keyframes cs-lean { 0%,40% { transform: rotate(0) } 65%,80% { transform: rotate(9deg) } 100% { transform: rotate(0) } }
  @keyframes cs-scatter { 0%,100% { transform: rotate(-82deg) } 50% { transform: rotate(-26deg) } }
  @keyframes cs-reach { 0%,100% { transform: rotate(-150deg) } 55% { transform: rotate(-38deg) } }
  @keyframes cs-lensbob { 0%,100% { transform: rotate(-86deg) } 50% { transform: rotate(-70deg) } }
  @keyframes cs-gesture { 0%,100% { transform: rotate(-8deg) } 30% { transform: rotate(-62deg) } 60% { transform: rotate(-30deg) } }
  @keyframes cs-sway1 { 0%,100% { transform: rotate(2deg) } 50% { transform: rotate(-3deg) } }
  @keyframes cs-sway { 0%,100% { transform: rotate(-1.6deg) } 50% { transform: rotate(1.8deg) } }
  @keyframes cs-breath { 0%,100% { transform: translateY(0) } 50% { transform: translateY(-1.6px) } }
  @keyframes cs-blink { 0%,93%,100% { transform: scaleY(1) } 96% { transform: scaleY(.1) } }
  @keyframes cs-mouth { 0%,100% { transform: scaleY(.45) } 50% { transform: scaleY(1.15) } }
  @keyframes cs-wag { 0%,100% { transform: rotate(-18deg) } 50% { transform: rotate(26deg) } }
  @keyframes cs-fall { from { transform: translateY(-4px); opacity: 1 } to { transform: translateY(40px); opacity: 0 } }
  @keyframes cs-rain { from { transform: translateY(0); opacity: .9 } to { transform: translateY(200px); opacity: 0 } }
  @keyframes cs-ripple { from { transform: scale(.3); opacity: 1 } to { transform: scale(2.6); opacity: 0 } }
  @keyframes cs-flow { to { stroke-dashoffset: -26 } }
  @keyframes cs-weed { 0%,55% { opacity: 1; transform: translateY(0) } 100% { opacity: 0; transform: translateY(-18px) } }
  @keyframes cs-toss { 0%,30% { transform: translate(0,0) rotate(0); opacity: 0 } 36% { opacity: 1 } 60% { transform: translate(calc(var(--dx) * .5), -58px) rotate(160deg); opacity: 1 } 90% { transform: translate(var(--dx), var(--dy)) rotate(320deg); opacity: 1 } 100% { transform: translate(var(--dx), var(--dy)) rotate(340deg); opacity: 0 } }
  @keyframes cs-heap { 0%,10% { transform: scale(.4) } 100% { transform: scale(1) } }
  @keyframes cs-fly { 0% { transform: translate(250px,262px) } 50% { transform: translate(560px,226px) } 100% { transform: translate(250px,262px) } }
  @keyframes cs-bug { 0%,100% { transform: translate(-8px,2px) rotate(-8deg) } 50% { transform: translate(8px,-4px) rotate(8deg) } }
  @keyframes cs-pick { 0% { transform: translate(0,0); opacity: 0 } 10% { opacity: 1 } 45% { transform: translate(8px,-22px) } 100% { transform: translate(var(--dx), var(--dy)); opacity: 1 } }
  @keyframes cs-coin { 0% { transform: translateY(0); opacity: 1 } 100% { transform: translateY(-44px); opacity: 0 } }
  @keyframes cs-pop { from { transform: scale(0); transform-origin: 396px 316px } to { transform: scale(1); transform-origin: 396px 316px } }
  .cs-cloud { animation: cs-cloud 100s linear infinite }
  .cs-bird { animation: cs-bird 26s linear infinite }
  .cs-flap { animation: cs-flap .5s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 100% }
  .cs-flap-x { animation: cs-flapx .16s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 50% }
  .cs-flutter { animation: cs-flutter 9s ease-in-out infinite }
  .cs-fast { animation-duration: 4s }
  .cs-rays, .cs-windmill, .cs-wheel { animation: cs-spin 1.4s linear infinite; transform-box: fill-box; transform-origin: center }
  .cs-rays { animation-duration: 40s }
  .cs-windmill { animation-duration: 9s }
  .cs-tractor { animation: cs-drive 8s linear infinite }
  .cs-turned { animation: cs-turned 8s linear infinite; transform-origin: 0 0 }
  .cs-smoke, .cs-smoke2 { animation: cs-smoke 2.4s ease-out infinite }
  .cs-smoke2 { animation-duration: 5s }
  .cs-dust { animation: cs-dust .8s ease-in-out infinite }
  .cs-leg-a { animation: cs-legA .55s linear infinite; transform-origin: 0 0 }
  .cs-leg-b { animation: cs-legB .55s linear infinite; transform-origin: 0 0 }
  .cs-once { animation-iteration-count: 6 }
  .cs-walk-x { animation: cs-walkx 9s linear infinite }
  .cs-walkin { animation: cs-walkin 3.3s ease-out both }
  .cs-arm-hoe { animation: cs-hoe 1.8s ease-in-out infinite; transform-origin: 0 0 }
  .cs-lean { animation: cs-lean 1.8s ease-in-out infinite; transform-origin: 0 -36px }
  .cs-arm-scatter { animation: cs-scatter 1s ease-in-out infinite; transform-origin: 0 0 }
  .cs-arm-reach { animation: cs-reach 1.6s ease-in-out infinite; transform-origin: 0 0 }
  .cs-arm-lens { animation: cs-lensbob 2s ease-in-out infinite; transform-origin: 0 0 }
  .cs-arm-gesture { animation: cs-gesture 1.5s ease-in-out infinite; transform-origin: 0 0 }
  .cs-arm-idle { animation: cs-sway1 3.2s ease-in-out infinite; transform-origin: 0 0 }
  .cs-arm-idle2 { animation: cs-sway1 3.6s ease-in-out infinite reverse; transform-origin: 0 0 }
  .cs-sway { animation: cs-sway 4.4s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 100% }
  .cs-sway2 { animation: cs-sway1 2.6s ease-in-out infinite; transform-origin: 0 -42px }
  .cs-breath { animation: cs-breath 2.6s ease-in-out infinite }
  .cs-blink { animation: cs-blink 4.2s infinite; transform-box: fill-box; transform-origin: 50% 50% }
  .cs-mouth { animation: cs-mouth .3s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 50% }
  .cs-wag { animation: cs-wag .35s ease-in-out infinite; transform-origin: 0 0 }
  .cs-seed { animation: cs-fall 1.1s ease-in infinite }
  .cs-rain { animation: cs-rain 1s linear infinite }
  .cs-ripple { animation: cs-ripple 1.3s ease-out infinite; transform-box: fill-box; transform-origin: center }
  .cs-flow { animation: cs-flow 1s linear infinite }
  .cs-weed { animation: cs-weed 5.5s ease-in infinite }
  .cs-toss { animation: cs-toss 2.8s ease-in-out infinite }
  .cs-heap { animation: cs-heap 5.6s ease-out infinite; transform-box: fill-box; transform-origin: 50% 100% }
  .cs-fly { animation: cs-fly 6s ease-in-out infinite }
  .cs-bug { animation: cs-bug 2.2s ease-in-out infinite }
  .cs-pick { animation: cs-pick 2.4s ease-in infinite }
  .cs-coin { animation: cs-coin 1.8s ease-out infinite }
  .cs-pop { animation: cs-pop 1.2s ease-out both }
  @keyframes cs-mote { 0% { transform: translate(0,0); opacity: 0 } 20% { opacity: .9 } 80% { opacity: .6 } 100% { transform: translate(44px,-72px); opacity: 0 } }
  @keyframes cs-splash { 0% { transform: scale(.2); opacity: 1 } 100% { transform: scale(1.5); opacity: 0 } }
  @keyframes cs-flash { 0%,91%,94.5%,100% { opacity: 0 } 92% { opacity: .32 } 93% { opacity: .05 } 93.6% { opacity: .22 } }
  @keyframes cs-godrays { 0%,100% { opacity: .5 } 50% { opacity: 1 } }
  @keyframes cs-flicker { 0%,100% { opacity: .8 } 40% { opacity: 1 } 65% { opacity: .65 } }
  .cs-mote { animation: cs-mote 9s linear infinite }
  .cs-splash { animation: cs-splash .65s ease-out infinite; transform-box: fill-box; transform-origin: 50% 100% }
  .cs-flash { animation: cs-flash 11s linear infinite }
  .cs-godrays { animation: cs-godrays 7s ease-in-out infinite }
  .cs-flicker { animation: cs-flicker 1.7s ease-in-out infinite }
  @media (prefers-reduced-motion: reduce) { [class*="cs-"] { animation: none !important } }
`;
