import { ArrowRight, Moon, Pause, Play, Sun, Sunrise, Sunset, Wind } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent, type ReactNode } from "react";
import { Link, useNavigate } from "react-router-dom";

/* ==========================================================================================
   Animated landing-page hero: an illustrated farm with a full day cycle
   (sunrise → day → sunset → moonlit night), drifting clouds, a plane towing a banner,
   birds, a spinning windmill, a working tractor, crops and trees moving in the wind,
   and fireflies and lit barn windows at night.

   Performance: the day cycle runs in one requestAnimationFrame loop that only sets a few
   attributes (sky colours, sun/moon position, one tint filter colour, star/glow opacity and
   parallax offsets). Everything else is plain CSS animation. React does not re-render per frame.
   ========================================================================================== */

const W = 1440;
const H = 820;
const HORIZON = 578;
const CYCLE_SECONDS = 64;

type Key = { t: number; top: string; mid: string; bot: string; tint: string; night: number };
// Sky + landscape colour keyframes over one day (t = 0..1). `tint` multiplies the landscape.
const KEYS: Key[] = [
  { t: 0.0, top: "#3b5a8f", mid: "#e9967a", bot: "#ffc98f", tint: "#ffd2b4", night: 0.35 },
  { t: 0.07, top: "#3d86d6", mid: "#86c3ec", bot: "#d2f0fc", tint: "#fff3e6", night: 0 },
  { t: 0.14, top: "#2b7fd6", mid: "#72baf0", bot: "#c4ebfd", tint: "#ffffff", night: 0 },
  { t: 0.4, top: "#2b7fd6", mid: "#72baf0", bot: "#c4ebfd", tint: "#ffffff", night: 0 },
  { t: 0.48, top: "#4a74b8", mid: "#f0a97c", bot: "#ffd38c", tint: "#ffe2c4", night: 0 },
  { t: 0.54, top: "#3c3f7c", mid: "#e5745e", bot: "#ffab6b", tint: "#f7ad8c", night: 0.1 },
  { t: 0.6, top: "#1b2454", mid: "#5a4a86", bot: "#b0677c", tint: "#8f86b6", night: 0.55 },
  { t: 0.68, top: "#0a1230", mid: "#14214d", bot: "#25396c", tint: "#5566a0", night: 1 },
  { t: 0.93, top: "#0a1230", mid: "#14214d", bot: "#25396c", tint: "#5566a0", night: 1 },
  { t: 1.0, top: "#3b5a8f", mid: "#e9967a", bot: "#ffc98f", tint: "#ffd2b4", night: 0.35 },
];

const PHASES = [
  { id: "sunrise", label: "Sunrise", at: 0.015, icon: <Sunrise className="h-4 w-4" /> },
  { id: "day", label: "Day", at: 0.16, icon: <Sun className="h-4 w-4" /> },
  { id: "sunset", label: "Sunset", at: 0.49, icon: <Sunset className="h-4 w-4" /> },
  { id: "night", label: "Night", at: 0.78, icon: <Moon className="h-4 w-4" /> },
] as const;
type PhaseId = (typeof PHASES)[number]["id"];

function phaseOf(t: number): PhaseId {
  if (t < 0.06 || t >= 0.97) return "sunrise";
  if (t < 0.45) return "day";
  if (t < 0.6) return "sunset";
  return "night";
}

const hex = (h: string) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16));
const mix = (a: string, b: string, k: number) => {
  const A = hex(a), B = hex(b);
  return `rgb(${A.map((v, i) => Math.round(v + (B[i] - v) * k)).join(",")})`;
};
const lerp = (a: number, b: number, k: number) => a + (b - a) * k;
const clamp01 = (v: number) => Math.min(1, Math.max(0, v));

function sample(t: number) {
  let i = 0;
  while (i < KEYS.length - 2 && t > KEYS[i + 1].t) i++;
  const a = KEYS[i], b = KEYS[i + 1];
  const k = clamp01((t - a.t) / (b.t - a.t || 1));
  const e = k * k * (3 - 2 * k); // smoothstep
  return { top: mix(a.top, b.top, e), mid: mix(a.mid, b.mid, e), bot: mix(a.bot, b.bot, e), tint: mix(a.tint, b.tint, e), night: lerp(a.night, b.night, e) };
}

/** Position on the sky arc for progress p (0 = rising on the left, 1 = setting on the right). */
type Arc = { base: number; amp: number; pow: number };
const ARCS: Record<"full" | "banner", Arc> = {
  full: { base: 615, amp: 545, pow: 1 },
  // A short banner only shows the middle band of the picture, so the sun and moon travel a lower, flatter path through it.
  banner: { base: 505, amp: 150, pow: 0.7 },
};
function arc(p: number, a: Arc = ARCS.full) {
  return { x: 720 - 650 * Math.cos(Math.PI * p), y: a.base - a.amp * Math.pow(Math.sin(Math.PI * p), a.pow) };
}

// Deterministic "random" so the stars and grass are the same on every render.
function rng(seed: number) {
  return () => {
    seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
    let r = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    r = (r + Math.imul(r ^ (r >>> 7), 61 | r)) ^ r;
    return ((r ^ (r >>> 14)) >>> 0) / 4294967296;
  };
}

const CSS = `
.fh .sway{transform-box:fill-box;transform-origin:50% 100%;animation:fh-sway 4.2s ease-in-out infinite}
.fh .crop{transform-box:fill-box;transform-origin:50% 100%;animation:fh-crop 3.2s ease-in-out infinite}
.fh .grass{transform-box:fill-box;transform-origin:50% 100%;animation:fh-crop 2.6s ease-in-out infinite}
.fh.gust .sway{animation:fh-sway-strong 1.1s ease-in-out infinite}
.fh.gust .crop,.fh.gust .grass{animation:fh-crop-strong .9s ease-in-out infinite}
.fh.gust .spin{animation-duration:1.2s}
@keyframes fh-sway{0%,100%{transform:rotate(-1.6deg)}50%{transform:rotate(1.8deg)}}
@keyframes fh-sway-strong{0%,100%{transform:rotate(0deg)}50%{transform:rotate(6deg)}}
@keyframes fh-crop{0%,100%{transform:skewX(-5deg)}50%{transform:skewX(6deg)}}
@keyframes fh-crop-strong{0%,100%{transform:skewX(2deg)}50%{transform:skewX(16deg)}}
.fh .cloud{animation:fh-cloud linear infinite}
@keyframes fh-cloud{from{transform:translateX(-340px)}to{transform:translateX(1780px)}}
.fh .plane{animation:fh-fly 30s linear infinite;animation-delay:-9s}
@keyframes fh-fly{0%{transform:translate(1700px,392px)}25%{transform:translate(1180px,372px)}50%{transform:translate(680px,396px)}75%{transform:translate(180px,370px)}100%{transform:translate(-700px,392px)}}
.fh .plane-body{transform-box:fill-box;transform-origin:center}
.fh .plane-body.roll{animation:fh-roll 1.1s ease-in-out}
@keyframes fh-roll{0%{transform:scaleY(1)}25%{transform:scaleY(-1) rotate(-6deg)}50%{transform:scaleY(1) rotate(0)}75%{transform:scaleY(-1) rotate(6deg)}100%{transform:scaleY(1)}}
.fh .prop{transform-box:fill-box;transform-origin:center;animation:fh-prop .12s linear infinite}
@keyframes fh-prop{0%,100%{transform:scaleY(1)}50%{transform:scaleY(.12)}}
.fh .banner{transform-box:fill-box;transform-origin:0% 50%;animation:fh-banner 1.3s ease-in-out infinite}
@keyframes fh-banner{0%,100%{transform:skewY(-3deg)}50%{transform:skewY(3deg)}}
.fh .birds{animation:fh-birds 38s linear infinite;animation-delay:-12s}
@keyframes fh-birds{from{transform:translate(-220px,330px)}to{transform:translate(1700px,250px)}}
.fh .wing{transform-box:fill-box;transform-origin:50% 100%;animation:fh-flap .5s ease-in-out infinite}
@keyframes fh-flap{0%,100%{transform:scaleY(1)}50%{transform:scaleY(-.6)}}
.fh .spin{transform-box:fill-box;transform-origin:center;animation:fh-spin 7s linear infinite}
@keyframes fh-spin{to{transform:rotate(360deg)}}
.fh .tractor{animation:fh-drive 22s ease-in-out infinite}
.fh .turn{transform-box:fill-box;transform-origin:center;animation:fh-turn 22s ease-in-out infinite}
@keyframes fh-drive{0%{transform:translateX(0)}46%,50%{transform:translateX(250px)}96%,100%{transform:translateX(0)}}
@keyframes fh-turn{0%,46%{transform:scaleX(1)}50%,96%{transform:scaleX(-1)}100%{transform:scaleX(1)}}
.fh .wheel{transform-box:fill-box;transform-origin:center;animation:fh-spin 1.6s linear infinite}
.fh .bob{animation:fh-bob .5s ease-in-out infinite}
@keyframes fh-bob{0%,100%{transform:translateY(0)}50%{transform:translateY(-1.5px)}}
.fh .puff{transform-box:fill-box;transform-origin:center;animation:fh-puff 2.4s ease-out infinite}
@keyframes fh-puff{0%{transform:translate(0,0) scale(.4);opacity:.75}100%{transform:translate(-14px,-46px) scale(1.6);opacity:0}}
.fh .shimmer{animation:fh-shimmer 3s ease-in-out infinite}
@keyframes fh-shimmer{0%,100%{opacity:.15}50%{opacity:.7}}
.fh .star{animation:fh-twinkle 3s ease-in-out infinite}
@keyframes fh-twinkle{0%,100%{opacity:.25}50%{opacity:1}}
.fh .shoot{animation:fh-shoot 11s linear infinite}
@keyframes fh-shoot{0%,86%{transform:translate(0,0);opacity:0}88%{opacity:1}95%{transform:translate(-300px,150px);opacity:0}100%{opacity:0}}
.fh .ff{animation:fh-ff 4.5s ease-in-out infinite}
@keyframes fh-ff{0%,100%{transform:translate(0,0);opacity:.2}50%{transform:translate(8px,-14px);opacity:1}}
.fh .bfly{animation:fh-bfly 16s ease-in-out infinite}
@keyframes fh-bfly{0%{transform:translate(150px,700px)}25%{transform:translate(320px,640px)}50%{transform:translate(260px,560px)}75%{transform:translate(90px,620px)}100%{transform:translate(150px,700px)}}
.fh .bw{transform-box:fill-box;transform-origin:100% 50%;animation:fh-bw .22s ease-in-out infinite}
.fh .bw2{transform-box:fill-box;transform-origin:0% 50%;animation:fh-bw .22s ease-in-out infinite}
@keyframes fh-bw{0%,100%{transform:scaleX(1)}50%{transform:scaleX(.25)}}
.fh .leaf-fly{transform-box:fill-box;transform-origin:center;animation:fh-leaf 2.6s ease-out forwards}
@keyframes fh-leaf{0%{transform:translate(0,0) rotate(0);opacity:0}10%{opacity:1}100%{transform:translate(1500px,-260px) rotate(900deg);opacity:0}}
.fh .honk{transform-box:fill-box;transform-origin:50% 100%;animation:fh-honk 1.4s ease-out forwards}
@keyframes fh-honk{0%{transform:scale(.4);opacity:0}15%{transform:scale(1.08);opacity:1}25%{transform:scale(1)}80%{opacity:1}100%{opacity:0;transform:translateY(-10px)}}
.fh .hero-in{animation:fh-in .9s cubic-bezier(.2,.9,.3,1) both}
@keyframes fh-in{from{opacity:0;transform:translateY(18px)}to{opacity:1;transform:none}}
`;

/* ---------------------------------------------------------------- small drawings */

function Cloud({ y, s, dur, delay }: { y: number; s: number; dur: number; delay: number }) {
  return (
    <g transform={`translate(0 ${y})`}>
      <g className="cloud" style={{ animationDuration: `${dur}s`, animationDelay: `${delay}s` }}>
       <g transform={`scale(${s})`}>
        <ellipse cx="0" cy="8" rx="86" ry="20" fill="#e3eef7" />
        <ellipse cx="0" cy="0" rx="84" ry="24" fill="#fff" />
        <circle cx="-38" cy="-12" r="28" fill="#fff" />
        <circle cx="6" cy="-28" r="38" fill="#fff" />
        <circle cx="48" cy="-10" r="26" fill="#fff" />
       </g>
      </g>
    </g>
  );
}

function Tree({ x, y, s = 1, tone = 0, delay = 0 }: { x: number; y: number; s?: number; tone?: number; delay?: number }) {
  const greens = [["#3f8f3a", "#5fb04b", "#7cc55a"], ["#2f7a3a", "#4c9c45", "#6cb954"], ["#4b9a3c", "#6cb84a", "#93d062"]][tone % 3];
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`}>
      <g className="sway" style={{ animationDelay: `${delay}s` }}>
        <rect x="-4" y="-34" width="8" height="34" rx="2" fill="#7a5233" />
        <circle cx="0" cy="-52" r="26" fill={greens[0]} />
        <circle cx="-16" cy="-44" r="18" fill={greens[1]} />
        <circle cx="14" cy="-60" r="18" fill={greens[1]} />
        <circle cx="-6" cy="-66" r="12" fill={greens[2]} />
      </g>
    </g>
  );
}

function Poplar({ x, y, s = 1, delay = 0 }: { x: number; y: number; s?: number; delay?: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`}>
      <g className="sway" style={{ animationDelay: `${delay}s` }}>
        <rect x="-3" y="-20" width="6" height="20" fill="#6d4a2e" />
        <ellipse cx="0" cy="-58" rx="15" ry="44" fill="#3d8a3f" />
        <ellipse cx="4" cy="-62" rx="8" ry="34" fill="#5aa94b" />
      </g>
    </g>
  );
}

function Tractor({ onHonk, honking }: { onHonk: () => void; honking: boolean }) {
  return (
    <g transform="translate(150 606)" style={{ cursor: "pointer" }} onClick={(e) => { e.stopPropagation(); onHonk(); }}>
      <title>Tractor (click to honk)</title>
      <g className="tractor">
       <g className="turn">
        <g className="bob">
          {/* exhaust puffs */}
          <circle className="puff" cx="82" cy="8" r="6" fill="#e8e8e8" />
          <circle className="puff" cx="82" cy="8" r="6" fill="#efefef" style={{ animationDelay: "-.8s" }} />
          <circle className="puff" cx="82" cy="8" r="6" fill="#f5f5f5" style={{ animationDelay: "-1.6s" }} />
          {/* body */}
          <rect x="44" y="30" width="62" height="26" rx="6" fill="#f2b632" />
          <rect x="44" y="30" width="62" height="7" rx="3" fill="#ffd25e" />
          <rect x="96" y="38" width="12" height="10" rx="2" fill="#2f3b45" />
          <rect x="79" y="10" width="5" height="22" rx="2" fill="#4a4a4a" />
          {/* cabin */}
          <path d="M12 56 L14 6 Q15 0 22 0 L50 0 Q56 0 56 6 L56 56 Z" fill="#e03b3b" />
          <path d="M20 8 L48 8 L48 32 L18 32 Z" fill="#bfe6f7" />
          <path d="M22 10 L30 10 L22 26 Z" fill="#fff" opacity=".6" />
          <rect x="8" y="50" width="100" height="8" rx="4" fill="#c22f2f" />
        </g>
        {/* wheels */}
        <g transform="translate(30 58)">
          <g className="wheel">
            <circle r="25" fill="#2b2b2b" />
            <circle r="19" fill="#3a3a3a" />
            <circle r="11" fill="#f2b632" />
            {[0, 60, 120].map((a) => <rect key={a} x="-1.6" y="-19" width="3.2" height="38" fill="#2b2b2b" transform={`rotate(${a})`} />)}
            <circle r="4" fill="#7a5c14" />
          </g>
        </g>
        <g transform="translate(92 67)">
          <g className="wheel">
            <circle r="15" fill="#2b2b2b" />
            <circle r="7" fill="#f2b632" />
            {[0, 90].map((a) => <rect key={a} x="-1.4" y="-11" width="2.8" height="22" fill="#2b2b2b" transform={`rotate(${a})`} />)}
          </g>
        </g>
       </g>
      {honking && (
        <g className="honk" transform="translate(40 -30)">
          <rect x="-8" y="-26" width="74" height="30" rx="15" fill="#fff" stroke="#2b7331" strokeWidth="2" />
          <path d="M18 4 L26 4 L20 14 Z" fill="#fff" stroke="#2b7331" strokeWidth="2" strokeLinejoin="round" />
          <rect x="17" y="1" width="11" height="5" fill="#fff" />
          <text x="29" y="-6" textAnchor="middle" fontSize="16" fontWeight="800" fill="#245b29" fontFamily="Inter, sans-serif">Beep!</text>
        </g>
      )}
      </g>
    </g>
  );
}

function Plane({ rolling, onRoll }: { rolling: boolean; onRoll: () => void }) {
  return (
    <g className="plane">
      <g style={{ cursor: "pointer" }} onClick={(e) => { e.stopPropagation(); onRoll(); }}>
        <title>Crop-spraying plane (click for a barrel roll)</title>
        {/* banner trailing behind (plane flies right to left) */}
        <path d="M96 4 C 120 0 132 8 150 4" stroke="#7b6a52" strokeWidth="1.6" fill="none" />
        <g transform="translate(150 -14)">
          <g className="banner">
            <path d="M0 0 H178 L168 16 L178 32 H0 Z" fill="#fff" stroke="#e7dccb" strokeWidth="1.5" />
            <text x="86" y="22" textAnchor="middle" fontSize="15" fontWeight="800" fill="#2b7331" fontFamily="Inter, sans-serif">AgriMind AI 🌱</text>
          </g>
        </g>
        <g className={`plane-body ${rolling ? "roll" : ""}`}>
          {/* tail */}
          <path d="M78 -6 L98 -26 L104 -26 L96 2 Z" fill="#e8483f" />
          <path d="M80 4 L104 0 L104 8 L84 10 Z" fill="#f4a020" />
          {/* fuselage */}
          <path d="M6 0 C 6 -12 22 -16 40 -14 L92 -6 C 100 -4 100 8 92 10 L40 14 C 20 16 6 12 6 0 Z" fill="#ffc531" />
          <path d="M20 -10 L86 -4" stroke="#ffe08a" strokeWidth="4" strokeLinecap="round" />
          <path d="M30 -12 C 34 -22 50 -24 56 -14 Z" fill="#9fd8f2" stroke="#e3a21a" strokeWidth="1.5" />
          {/* wings */}
          <path d="M34 -2 L64 -2 L58 24 L40 24 Z" fill="#f4a020" />
          <path d="M30 -16 L68 -16 L66 -10 L32 -10 Z" fill="#e8483f" />
          <circle cx="47" cy="26" r="5" fill="#333" />
          {/* nose + propeller */}
          <circle cx="6" cy="0" r="6" fill="#e8483f" />
          <ellipse className="prop" cx="1" cy="0" rx="2.5" ry="18" fill="#555" opacity=".75" />
        </g>
      </g>
    </g>
  );
}

function Birds() {
  const bird = (x: number, y: number, s: number, d: number) => (
    <g key={`${x}-${y}`} transform={`translate(${x} ${y}) scale(${s})`}>
      <g className="wing" style={{ animationDelay: `${d}s` }}>
        <path d="M-10 0 Q -5 -6 0 0 Q 5 -6 10 0" stroke="#28323c" strokeWidth="2.2" fill="none" strokeLinecap="round" />
      </g>
    </g>
  );
  return <g className="birds">{[bird(0, 0, 1, 0), bird(26, -12, 0.8, -0.2), bird(22, 14, 0.75, -0.1), bird(52, -4, 0.65, -0.3), bird(48, 22, 0.6, -0.15)]}</g>;
}

function Barn() {
  return (
    <g>
      {/* side shed */}
      <rect x="40" y="512" width="80" height="90" fill="#b72f37" />
      <path d="M30 518 L70 488 L122 488 L122 518 Z" fill="#7d3762" />
      <rect x="58" y="538" width="26" height="22" fill="#f6e7b0" stroke="#fff" strokeWidth="3" />
      {/* barn body */}
      <rect x="112" y="468" width="206" height="134" fill="#cf3a40" />
      {Array.from({ length: 9 }, (_, i) => <rect key={i} x={118 + i * 22} y="470" width="2" height="132" fill="#b32f36" />)}
      {/* gambrel roof */}
      <path d="M96 476 L140 420 L215 394 L290 420 L334 476 Z" fill="#8f3e6d" />
      <path d="M140 420 L215 394 L290 420 L282 428 L215 405 L148 428 Z" fill="#a9548a" />
      <path d="M96 476 L140 420 M290 420 L334 476" stroke="#fff" strokeWidth="5" strokeLinecap="round" />
      {/* loft window */}
      <rect x="192" y="432" width="46" height="32" fill="#f6e7b0" stroke="#fff" strokeWidth="4" />
      <path d="M215 432 V464" stroke="#fff" strokeWidth="3" />
      {/* big doors */}
      <rect x="168" y="512" width="94" height="90" fill="#a92a31" stroke="#fff" strokeWidth="5" />
      <path d="M168 512 L215 557 L262 512 M168 602 L215 557 L262 602 M215 512 V602" stroke="#fff" strokeWidth="4" />
      <rect x="112" y="466" width="206" height="7" fill="#fff" opacity=".9" />
      {/* silo */}
      <rect x="326" y="440" width="46" height="162" fill="#d9dde2" />
      {Array.from({ length: 7 }, (_, i) => <rect key={i} x="326" y={458 + i * 21} width="46" height="3" fill="#b9c0c8" />)}
      <path d="M326 440 Q 349 404 372 440 Z" fill="#8f3e6d" />
      {/* fence */}
      {Array.from({ length: 11 }, (_, i) => <rect key={i} x={20 + i * 34} y="616" width="6" height="34" rx="2" fill="#f4eee2" />)}
      <rect x="14" y="624" width="364" height="5" rx="2" fill="#f4eee2" />
      <rect x="14" y="638" width="364" height="5" rx="2" fill="#f4eee2" />
      {/* hay bales */}
      {[[400, 640], [436, 646], [418, 624]].map(([x, y]) => (
        <g key={`${x}-${y}`} transform={`translate(${x} ${y})`}>
          <ellipse cx="0" cy="0" rx="20" ry="16" fill="#e9b93f" />
          <ellipse cx="-6" cy="0" rx="11" ry="12" fill="#f5cf5c" />
          <path d="M-12 -4 Q -6 -9 0 -3 Q -6 4 -12 -1" stroke="#d29c27" strokeWidth="1.5" fill="none" />
        </g>
      ))}
    </g>
  );
}

function Windmill() {
  return (
    <g transform="translate(1292 560)">
      <path d="M-9 4 L9 4 L5 -64 L-5 -64 Z" fill="#f1f3f5" />
      <path d="M-9 4 L9 4 L7 -20 L-7 -20 Z" fill="#dfe3e8" />
      <g transform="translate(0 -66)">
        <g className="spin">
          {[0, 90, 180, 270].map((a) => (
            <g key={a} transform={`rotate(${a})`}>
              <path d="M-3 0 L-6 -46 L6 -46 L3 0 Z" fill="#fff" stroke="#cfd6dd" strokeWidth="1" />
              <path d="M0 -10 L0 -44" stroke="#cfd6dd" strokeWidth="1" />
            </g>
          ))}
          <circle r="5" fill="#8f3e6d" />
        </g>
      </g>
    </g>
  );
}

function CornStalk({ x, s, delay }: { x: number; s: number; delay: number }) {
  return (
    <g transform={`translate(${x} ${H + 10}) scale(${s})`}>
      <g className="sway" style={{ animationDelay: `${delay}s` }}>
        <path d="M0 0 C -4 -120 4 -240 0 -330" stroke="#4f9a3a" strokeWidth="9" fill="none" strokeLinecap="round" />
        <path d="M0 -60 C -60 -90 -90 -80 -120 -40 C -80 -70 -40 -70 0 -50 Z" fill="#5eae45" />
        <path d="M0 -130 C 60 -170 100 -160 130 -120 C 90 -145 50 -140 0 -118 Z" fill="#4f9a3a" />
        <path d="M0 -200 C -50 -240 -80 -240 -110 -210 C -70 -225 -35 -220 0 -190 Z" fill="#6cbc50" />
        <path d="M0 -260 C 40 -300 70 -300 96 -280 C 66 -288 34 -280 0 -250 Z" fill="#5eae45" />
        {/* cob */}
        <g transform="translate(6 -168) rotate(18)">
          <ellipse rx="12" ry="34" fill="#f4c542" />
          {Array.from({ length: 6 }, (_, i) => <path key={i} d={`M-10 ${-26 + i * 10} H10`} stroke="#e0a92a" strokeWidth="1.5" />)}
          <path d="M-12 10 C -18 -20 -8 -40 0 -36 C -2 -20 -4 -4 -12 10 Z" fill="#7cc55a" />
        </g>
        <path d="M0 -330 l-8 -22 M0 -330 l8 -24 M0 -330 l0 -28" stroke="#d9b24a" strokeWidth="3" strokeLinecap="round" />
      </g>
    </g>
  );
}

function BigLeaf({ x, y, r, s, fill, vein, delay }: { x: number; y: number; r: number; s: number; fill: string; vein: string; delay: number }) {
  return (
    <g transform={`translate(${x} ${y}) rotate(${r}) scale(${s})`}>
      <g className="sway" style={{ animationDelay: `${delay}s` }}>
        <path d="M0 0 C -40 -40 -40 -120 0 -170 C 40 -120 40 -40 0 0 Z" fill={fill} />
        <path d="M0 -4 C 2 -60 2 -110 0 -160" stroke={vein} strokeWidth="3" fill="none" />
        {[-40, -70, -100, -128].map((v) => <path key={v} d={`M0 ${v} l-16 -14 M0 ${v} l16 -14`} stroke={vein} strokeWidth="2" />)}
      </g>
    </g>
  );
}

function Pumpkin({ x, y, s }: { x: number; y: number; s: number }) {
  return (
    <g transform={`translate(${x} ${y}) scale(${s})`}>
      <ellipse cx="-16" cy="0" rx="20" ry="26" fill="#e77a1f" />
      <ellipse cx="16" cy="0" rx="20" ry="26" fill="#e77a1f" />
      <ellipse cx="0" cy="0" rx="20" ry="28" fill="#f28c28" />
      <path d="M0 -26 C 2 -34 6 -38 12 -40" stroke="#4f7a2a" strokeWidth="5" fill="none" strokeLinecap="round" />
      <path d="M8 -30 C 24 -44 36 -34 30 -26 C 22 -32 16 -30 8 -30 Z" fill="#5eae45" />
    </g>
  );
}

function Butterfly() {
  return (
    <g className="bfly">
      <g transform="scale(1.1)">
        <path className="bw" d="M0 0 C -18 -22 -34 -14 -26 2 C -34 14 -16 22 0 6 Z" fill="#f59e42" stroke="#9a4b14" strokeWidth="1.5" />
        <path className="bw2" d="M0 0 C 18 -22 34 -14 26 2 C 34 14 16 22 0 6 Z" fill="#f7b55e" stroke="#9a4b14" strokeWidth="1.5" />
        <ellipse cx="0" cy="3" rx="2.4" ry="9" fill="#3b2a1a" />
      </g>
    </g>
  );
}

/* ---------------------------------------------------------------- the hero */

/**
 * The animated farm scene. `variant="full"` fills a tall area (landing page, sign-in pages);
 * `variant="banner"` is for a short wide strip (the dashboard greeting). Children are drawn on top.
 * `controls`: "full" = labelled time buttons + breeze button, "compact" = small icon pill, "none" = hidden.
 */
/** Where in the scene's day the real clock is (so the picture matches "Good morning" / "Good evening"). */
export function sceneTimeNow(d = new Date()): number {
  const h = d.getHours() + d.getMinutes() / 60;
  if (h >= 5 && h < 7) return 0.03;                          // sunrise
  if (h >= 7 && h < 17) return 0.1 + ((h - 7) / 10) * 0.32;  // day: sun moves across the sky
  if (h >= 17 && h < 19) return 0.49;                         // sunset
  return 0.78;                                                // night
}

export function FarmScene({ variant = "full", className = "", controls = "full", startAt, children }: {
  variant?: "full" | "banner"; className?: string; controls?: "full" | "compact" | "none"; startAt?: number; children?: ReactNode;
}) {
  const [playing, setPlaying] = useState(true);
  const [phase, setPhase] = useState<PhaseId>("sunrise");
  const [gust, setGust] = useState(0); // increments to replay the flying leaves
  const [rolling, setRolling] = useState(false);
  const [honking, setHonking] = useState(false);

  const root = useRef<HTMLElement>(null);
  const stops = useRef<(SVGStopElement | null)[]>([]);
  const sun = useRef<SVGGElement>(null);
  const moon = useRef<SVGGElement>(null);
  const stars = useRef<SVGGElement>(null);
  const tint = useRef<SVGFEFloodElement>(null);
  const glow = useRef<SVGGElement>(null);
  const layers = useRef<{ el: SVGGElement | null; f: number }[]>([]);
  const state = useRef({ t: 0.09, target: null as number | null, playing: true, px: 0, py: 0, tx: 0, ty: 0 });

  const layer = (f: number) => (el: SVGGElement | null) => { layers.current = [...layers.current.filter((l) => l.el !== el && l.el?.isConnected), { el, f }]; };

  // Day-cycle + parallax loop.
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (reduce) { state.current.t = 0.25; state.current.playing = false; setPlaying(false); }
    // ?time=sunrise|day|sunset|night opens the scene at that time of day.
    if (startAt !== undefined) state.current.t = startAt;
    const wanted = PHASES.find((p) => p.id === new URLSearchParams(window.location.search).get("time"));
    if (wanted) state.current.t = wanted.at === 0.015 ? 0.03 : wanted.at;
    let raf = 0;
    let last = performance.now();
    let lastPhase = "";

    const paint = () => {
      const s = state.current;
      const c = sample(s.t);
      stops.current[0]?.setAttribute("stop-color", c.top);
      stops.current[1]?.setAttribute("stop-color", c.mid);
      stops.current[2]?.setAttribute("stop-color", c.bot);
      tint.current?.setAttribute("flood-color", c.tint);
      stars.current?.setAttribute("opacity", c.night.toFixed(3));
      glow.current?.setAttribute("opacity", clamp01((c.night - 0.25) / 0.6).toFixed(3));

      const sp = s.t <= 0.56 ? s.t / 0.56 : -1;
      if (sun.current) {
        if (sp >= 0) { const p = arc(sp, ARCS[variant]); sun.current.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`); sun.current.setAttribute("opacity", "1"); }
        else sun.current.setAttribute("opacity", "0");
      }
      const mp = s.t >= 0.57 && s.t <= 0.99 ? (s.t - 0.57) / 0.42 : -1;
      if (moon.current) {
        if (mp >= 0) { const p = arc(mp, ARCS[variant]); moon.current.setAttribute("transform", `translate(${p.x.toFixed(1)} ${p.y.toFixed(1)})`); moon.current.setAttribute("opacity", "1"); }
        else moon.current.setAttribute("opacity", "0");
      }
      for (const l of layers.current) l.el?.setAttribute("transform", `translate(${(-s.px * l.f * 26).toFixed(2)} ${(-s.py * l.f * 8).toFixed(2)})`);

      const ph = phaseOf(s.t);
      if (ph !== lastPhase) { lastPhase = ph; setPhase(ph); }
    };

    const frame = (now: number) => {
      const s = state.current;
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      if (s.target !== null) {
        const dist = (s.target - s.t + 1) % 1;
        const step = reduce ? dist : Math.min(dist, Math.max(0.0035, dist * 4 * dt));
        s.t = (s.t + step) % 1;
        if (dist - step < 0.0005) s.target = null;
      } else if (s.playing) {
        s.t = (s.t + dt / CYCLE_SECONDS) % 1;
      }
      s.px += (s.tx - s.px) * Math.min(1, dt * 4);
      s.py += (s.ty - s.py) * Math.min(1, dt * 4);
      paint();
      raf = requestAnimationFrame(frame);
    };
    paint(); // first paint straight away, so the sky is right before the first animation frame
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, []);

  const jump = (at: number) => { state.current.target = at; };
  const togglePlay = () => { state.current.playing = !state.current.playing; setPlaying(state.current.playing); };
  const blow = () => { setGust((g) => g + 1); };
  useEffect(() => {
    if (!gust) return;
    root.current?.classList.add("gust");
    const t = window.setTimeout(() => root.current?.classList.remove("gust"), 2600);
    return () => window.clearTimeout(t);
  }, [gust]);

  const onMove = (e: React.PointerEvent) => {
    const r = root.current?.getBoundingClientRect();
    if (!r) return;
    state.current.tx = ((e.clientX - r.left) / r.width - 0.5) * 2;
    state.current.ty = ((e.clientY - r.top) / r.height - 0.5) * 2;
  };

  /* ---------- generated content (stable between renders) ---------- */
  const starList = useMemo(() => {
    const r = rng(7);
    return Array.from({ length: 90 }, () => ({ x: r() * W, y: r() * 470, rad: 0.6 + r() * 1.5, d: -r() * 3 }));
  }, []);

  const field = useMemo(() => {
    const N = 16, TOP = 592;
    const rows = [];
    const plants: { x: number; y: number; s: number; wheat: boolean; d: number }[] = [];
    for (let i = 0; i < N; i++) {
      const tl = 704 + (i * 560) / N, tr = 704 + ((i + 1) * 560) / N;
      const bl = 560 + (i * 1500) / N, br = 560 + ((i + 1) * 1500) / N;
      const wheat = i >= 9;
      rows.push({ d: `M${tl} ${TOP} L${tr} ${TOP} L${br} ${H + 20} L${bl} ${H + 20} Z`, fill: wheat ? (i % 2 ? "#dcb54a" : "#e9c95f") : i % 2 ? "#58a73c" : "#6dbd49" });
      const ct = (tl + tr) / 2, cb = (bl + br) / 2;
      for (let j = 1; j <= 8; j++) {
        const s = Math.pow(j / 8, 1.7);
        const x = lerp(ct, cb, s), y = lerp(TOP, H + 6, s);
        if (x > W + 60) continue;
        plants.push({ x, y, s: 0.35 + s * 1.5, wheat, d: -((x / W) * 2.4 + (y / H) * 0.6) });
      }
    }
    return { rows, plants, TOP };
  }, []);

  const grass = useMemo(() => {
    const r = rng(42);
    return Array.from({ length: 16 }, () => ({ x: r() * 470, y: 680 + r() * 130, s: 0.7 + r() * 0.8, d: -r() * 3 }));
  }, []);

  const fireflies = useMemo(() => {
    const r = rng(99);
    return Array.from({ length: 22 }, () => ({ x: 380 + r() * 1000, y: 600 + r() * 180, d: -r() * 4.5 }));
  }, []);

  return (
    <section
      ref={root}
      className={`fh relative isolate flex w-full select-none flex-col overflow-hidden ${className}`}
      onPointerMove={onMove}
      onClick={blow}
    >
      <style>{CSS}</style>

      <svg className="absolute inset-0 h-full w-full" aria-hidden="true"
        viewBox={variant === "banner" ? `0 285 ${W} 450` : `0 0 ${W} ${H}`}
        preserveAspectRatio={variant === "banner" ? "xMidYMid slice" : "xMidYMax slice"}>
        <defs>
          <linearGradient id="fh-sky" x1="0" y1="0" x2="0" y2="1">
            <stop ref={(el) => { stops.current[0] = el; }} offset="0" stopColor="#3b5a8f" />
            <stop ref={(el) => { stops.current[1] = el; }} offset="0.55" stopColor="#e9967a" />
            <stop ref={(el) => { stops.current[2] = el; }} offset="0.75" stopColor="#ffc98f" />
          </linearGradient>
          <radialGradient id="fh-sunglow">
            <stop offset="0" stopColor="#fff6c8" stopOpacity=".95" />
            <stop offset=".35" stopColor="#ffe27a" stopOpacity=".45" />
            <stop offset="1" stopColor="#ffd25e" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="fh-moonglow">
            <stop offset="0" stopColor="#f6f3e0" stopOpacity=".5" />
            <stop offset="1" stopColor="#f6f3e0" stopOpacity="0" />
          </radialGradient>
          <radialGradient id="fh-lamp">
            <stop offset="0" stopColor="#ffd56b" stopOpacity=".9" />
            <stop offset="1" stopColor="#ffd56b" stopOpacity="0" />
          </radialGradient>
          <linearGradient id="fh-shoot" x1="0" y1="0" x2="1" y2="0">
            <stop offset="0" stopColor="#fff" stopOpacity="1" />
            <stop offset="1" stopColor="#fff" stopOpacity="0" />
          </linearGradient>
          <mask id="fh-crescent">
            <circle r="34" fill="#fff" />
            <circle cx="14" cy="-9" r="30" fill="#000" />
          </mask>
          {/* Time-of-day tint: multiplies everything in the landscape by one colour (white = no change). */}
          <filter id="fh-tint" filterUnits="userSpaceOnUse" x="-120" y="0" width={W + 240} height={H + 40} colorInterpolationFilters="sRGB">
            <feFlood ref={tint} floodColor="#ffd2b4" result="f" />
            <feComposite in="f" in2="SourceAlpha" operator="in" result="fa" />
            <feBlend in="SourceGraphic" in2="fa" mode="multiply" />
          </filter>
        </defs>

        {/* ---------- sky ---------- */}
        <rect x="-50" y="-50" width={W + 100} height={H + 100} fill="url(#fh-sky)" />
        <g ref={stars} opacity="0">
          {starList.map((s, i) => <circle key={i} className="star" cx={s.x} cy={s.y} r={s.rad} fill="#fff" style={{ animationDelay: `${s.d}s` }} />)}
          <g className="shoot"><path d="M1180 90 L1290 70" stroke="url(#fh-shoot)" strokeWidth="2.5" strokeLinecap="round" /></g>
        </g>
        <g ref={sun} opacity="0">
          <circle r="170" fill="url(#fh-sunglow)" />
          <g className="spin" style={{ animationDuration: "60s" }}>
            {Array.from({ length: 12 }, (_, i) => <path key={i} d="M-4 -64 L0 -88 L4 -64 Z" fill="#ffe27a" opacity=".8" transform={`rotate(${i * 30})`} />)}
          </g>
          <circle r="50" fill="#ffd84d" />
          <circle r="42" fill="#ffe57a" />
        </g>
        <g ref={moon} opacity="0">
          <circle r="120" fill="url(#fh-moonglow)" />
          <g mask="url(#fh-crescent)">
            <circle r="34" fill="#f6f3e0" />
            <circle cx="-12" cy="8" r="5" fill="#e4dfc4" />
            <circle cx="-4" cy="-14" r="3.5" fill="#e4dfc4" />
          </g>
        </g>

        {/* ---------- landscape (tinted by time of day) ---------- */}
        <g filter="url(#fh-tint)">
          <g ref={layer(0.12)}>
            <Cloud y={120} s={1} dur={80} delay={-10} />
            <Cloud y={190} s={0.7} dur={62} delay={-40} />
            <Cloud y={268} s={1.15} dur={96} delay={-70} />
            <Cloud y={330} s={0.8} dur={70} delay={-25} />
            <Cloud y={160} s={0.6} dur={54} delay={-48} />
            <Cloud y={400} s={0.9} dur={88} delay={-5} />
          </g>
          <g ref={layer(0.2)}><Birds /></g>
          <g ref={layer(0.22)}><Plane rolling={rolling} onRoll={() => { if (!rolling) { setRolling(true); window.setTimeout(() => setRolling(false), 1150); } }} /></g>

          <g ref={layer(0.18)}>
            <path d="M-60 610 L-60 505 L90 470 L170 492 L260 440 L340 478 L420 455 L520 500 L610 462 L700 488 L790 430 L880 470 L960 448 L1060 492 L1140 455 L1230 476 L1320 438 L1500 480 L1500 610 Z" fill="#94b9d3" />
            {[[260, 440], [790, 430], [1320, 438]].map(([x, y]) => <path key={x} d={`M${x - 18} ${y + 12} L${x} ${y} L${x + 20} ${y + 13} L${x + 9} ${y + 17} L${x} ${y + 11} L${x - 9} ${y + 18} Z`} fill="#fff" opacity=".9" />)}
          </g>
          <g ref={layer(0.26)}>
            <path d="M-60 610 L-60 530 L120 500 L220 528 L330 490 L460 535 L560 505 L660 532 L760 498 L870 530 L980 495 L1100 528 L1210 500 L1330 525 L1500 505 L1500 610 Z" fill="#6f9fbf" />
          </g>
          <g ref={layer(0.36)}>
            <path d="M-60 620 C 200 540 380 545 560 580 C 760 545 980 540 1180 565 C 1300 546 1380 545 1500 552 L1500 640 L-60 640 Z" fill="#8cc66f" />
            <path d="M600 600 C 760 560 900 562 1040 590 L1040 640 L600 640 Z" fill="#7cbb60" />
            <Windmill />
            <Poplar x={1225} y={566} s={0.8} delay={-1} />
            <Poplar x={1250} y={562} s={0.65} delay={-2} />
            <Tree x={1360} y={556} s={0.6} tone={1} delay={-0.5} />
          </g>

          <g ref={layer(0.5)}>
            <rect x="-60" y={HORIZON} width={W + 120} height={H - HORIZON + 40} fill="#86c95e" />
            <path d="M940 584 C 1060 576 1160 590 1290 582 C 1360 578 1420 584 1500 582 L1500 596 C 1420 600 1350 596 1290 598 C 1170 606 1060 592 940 596 Z" fill="#6cc0e8" />
            <path className="shimmer" d="M990 589 H1040 M1110 590 H1150 M1230 588 H1270 M1340 589 H1390" stroke="#fff" strokeWidth="2" strokeLinecap="round" />
            {[[430, 584, 0.55, 0], [462, 586, 0.7, 1], [496, 584, 0.5, 2], [600, 585, 0.6, 0], [628, 586, 0.48, 1], [880, 585, 0.55, 2], [910, 586, 0.7, 0], [944, 584, 0.5, 1]].map(([x, y, s, tone], i) => (
              <Tree key={i} x={x} y={y} s={s} tone={tone} delay={-i * 0.6} />
            ))}
          </g>

          <g ref={layer(0.62)}>
            {/* crop field in perspective */}
            {field.rows.map((r, i) => <path key={i} d={r.d} fill={r.fill} />)}
            {field.plants.map((p, i) => (
              <g key={i} transform={`translate(${p.x.toFixed(1)} ${p.y.toFixed(1)}) scale(${p.s.toFixed(2)})`}>
                <g className="crop" style={{ animationDelay: `${p.d.toFixed(2)}s` }}>
                  {p.wheat ? (
                    <>
                      <path d="M-5 0 L-7 -18 M0 0 L0 -22 M5 0 L7 -18" stroke="#b98d2c" strokeWidth="1.6" />
                      <ellipse cx="-7" cy="-20" rx="2.2" ry="4.5" fill="#f3d36d" />
                      <ellipse cx="0" cy="-25" rx="2.4" ry="5" fill="#f7dc7a" />
                      <ellipse cx="7" cy="-20" rx="2.2" ry="4.5" fill="#f3d36d" />
                    </>
                  ) : (
                    <>
                      <ellipse cx="-6" cy="-6" rx="7" ry="5" fill="#3f8f2e" />
                      <ellipse cx="6" cy="-6" rx="7" ry="5" fill="#3f8f2e" />
                      <ellipse cx="0" cy="-11" rx="6" ry="7" fill="#58ad3e" />
                    </>
                  )}
                </g>
              </g>
            ))}
            {/* dirt road to the horizon */}
            <path d={`M290 ${H + 20} C 420 720 600 640 686 ${field.TOP} L706 ${field.TOP} C 650 648 580 730 540 ${H + 20} Z`} fill="#ead6a6" />
            <path d={`M415 ${H + 20} C 520 730 640 650 696 ${field.TOP}`} stroke="#f6e8c6" strokeWidth="3" strokeDasharray="14 18" fill="none" />
            {/* meadow grass on the left */}
            {grass.map((g, i) => (
              <g key={i} transform={`translate(${g.x.toFixed(0)} ${g.y.toFixed(0)}) scale(${g.s.toFixed(2)})`}>
                <g className="grass" style={{ animationDelay: `${g.d.toFixed(2)}s` }}>
                  <path d="M-8 0 Q -10 -16 -14 -22 M0 0 Q 0 -18 2 -26 M8 0 Q 10 -14 15 -20" stroke="#5aa83d" strokeWidth="3" fill="none" strokeLinecap="round" />
                </g>
              </g>
            ))}
          </g>

          <g ref={layer(0.7)}>
            <Barn />
            <Tree x={30} y={604} s={1.15} tone={0} delay={-0.4} />
            <Tree x={478} y={612} s={1.2} tone={2} delay={-1.6} />
            <Tree x={520} y={600} s={0.85} tone={1} delay={-2.4} />
          </g>

          <g ref={layer(0.76)}>
            <Tractor honking={honking} onHonk={() => { if (!honking) { setHonking(true); window.setTimeout(() => setHonking(false), 1400); } }} />
          </g>

          <g ref={layer(1)}>
            <BigLeaf x={40} y={H + 20} r={-28} s={1.2} fill="#3f8f2e" vein="#2f6f22" delay={-0.3} />
            <BigLeaf x={110} y={H + 30} r={12} s={1} fill="#58ad3e" vein="#3f8f2e" delay={-1.2} />
            <BigLeaf x={-10} y={H + 10} r={-60} s={0.9} fill="#6cbc50" vein="#4f9a3a" delay={-2} />
            <g transform={`translate(220 ${H - 4})`}>
              {[[-20, 0, "#ff7a9c"], [8, -10, "#ffd34d"], [30, 2, "#b38cff"]].map(([x, y, c]) => (
                <g key={String(c)} transform={`translate(${x} ${y})`}>
                  <g className="sway" style={{ animationDelay: `${Number(x) / 40}s` }}>
                    <path d="M0 0 V-30" stroke="#4f9a3a" strokeWidth="3" />
                    {[0, 72, 144, 216, 288].map((a) => <ellipse key={a} cx="0" cy="-38" rx="4" ry="7" fill={String(c)} transform={`rotate(${a} 0 -32)`} />)}
                    <circle cx="0" cy="-32" r="3.5" fill="#ffe08a" />
                  </g>
                </g>
              ))}
            </g>
            <Pumpkin x={1040} y={H - 14} s={1.15} />
            <Pumpkin x={1118} y={H - 4} s={0.9} />
            <CornStalk x={1300} s={1.1} delay={-0.2} />
            <CornStalk x={1372} s={1.25} delay={-1.4} />
            <CornStalk x={1440} s={1.05} delay={-2.2} />
            <BigLeaf x={1240} y={H + 30} r={30} s={1.1} fill="#4f9a3a" vein="#367a28" delay={-0.8} />
            <Butterfly />
            {gust > 0 && (
              <g key={gust}>
                {[[60, 520], [-40, 600], [120, 660], [-80, 460], [20, 720], [-120, 560], [80, 420]].map(([x, y], i) => (
                  <g key={i} transform={`translate(${x} ${y})`}>
                    <path className="leaf-fly" style={{ animationDelay: `${i * 0.12}s` }} d="M0 0 C 6 -10 18 -10 22 0 C 18 10 6 10 0 0 Z" fill={["#6cbc50", "#e9b93f", "#58ad3e", "#f28c28"][i % 4]} />
                  </g>
                ))}
              </g>
            )}
          </g>
        </g>

        {/* ---------- night lights (not tinted) ---------- */}
        <g ref={glow} opacity="0">
          <g ref={layer(0.7)}>
            <circle cx="215" cy="448" r="60" fill="url(#fh-lamp)" />
            <rect x="194" y="434" width="42" height="28" fill="#ffd56b" />
            <circle cx="71" cy="549" r="40" fill="url(#fh-lamp)" />
            <rect x="60" y="540" width="22" height="18" fill="#ffd56b" />
          </g>
          <g ref={layer(0.62)}>
            {fireflies.map((f, i) => (
              <g key={i} transform={`translate(${f.x.toFixed(0)} ${f.y.toFixed(0)})`}>
                <g className="ff" style={{ animationDelay: `${f.d.toFixed(2)}s` }}>
                  <circle r="7" fill="url(#fh-lamp)" />
                  <circle r="1.8" fill="#fff6b0" />
                </g>
              </g>
            ))}
          </g>
        </g>
      </svg>

      {/* soft fade so the hero blends into the page below */}
      {variant === "full" && <div className="pointer-events-none absolute inset-x-0 bottom-0 h-10 bg-gradient-to-b from-transparent to-black/5" />}

      {/* ---------- content on top of the scene ---------- */}
      {/* The layer itself ignores the pointer, so the plane, tractor and scene stay clickable; its children are interactive. */}
      <div className="pointer-events-none relative z-10 flex flex-1 flex-col [&>*]:pointer-events-auto">
        {children}

        {/* time-of-day controls */}
        {controls === "compact" && (
          <div className="absolute bottom-3 right-3 flex items-center gap-0.5 rounded-full bg-black/15 p-0.5 text-white ring-1 ring-white/30 backdrop-blur-md" onClick={(e) => e.stopPropagation()}>
            {PHASES.map((p) => (
              <button key={p.id} type="button" onClick={() => jump(p.at)} aria-pressed={phase === p.id} aria-label={p.label} title={p.label}
                className={`inline-flex h-7 w-7 items-center justify-center rounded-full transition ${phase === p.id ? "bg-white text-[#14304a] shadow" : "hover:bg-white/20"}`}>
                {p.icon}
              </button>
            ))}
            <button type="button" onClick={togglePlay} aria-label={playing ? "Pause the day cycle" : "Play the day cycle"} title={playing ? "Pause" : "Play"}
              className="inline-flex h-7 w-7 items-center justify-center rounded-full transition hover:bg-white/20">
              {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
            </button>
          </div>
        )}
        {controls === "full" && (
        <div className="mt-auto flex flex-wrap items-center justify-between gap-3 px-4 pb-5 sm:px-6" onClick={(e) => e.stopPropagation()}>
          <div className="flex items-center gap-1 rounded-full bg-white/25 p-1 text-white shadow-lg ring-1 ring-white/40 backdrop-blur-md">
            {PHASES.map((p) => (
              <button key={p.id} type="button" onClick={() => jump(p.at)} aria-pressed={phase === p.id}
                className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1.5 text-xs font-semibold transition ${phase === p.id ? "bg-white text-[#14304a] shadow" : "hover:bg-white/20"}`}>
                {p.icon}<span className="hidden sm:inline">{p.label}</span>
              </button>
            ))}
            <button type="button" onClick={togglePlay} aria-label={playing ? "Pause the day cycle" : "Play the day cycle"}
              className="ml-0.5 inline-flex h-8 w-8 items-center justify-center rounded-full transition hover:bg-white/20">
              {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4" />}
            </button>
          </div>
          <button type="button" onClick={blow}
            className="hidden items-center gap-1.5 rounded-full bg-white/25 px-3 py-1.5 text-xs font-semibold text-white shadow-lg ring-1 ring-white/40 backdrop-blur-md transition hover:bg-white/35 sm:inline-flex">
            <Wind className="h-4 w-4" />Send a breeze · try clicking the plane or tractor
          </button>
        </div>
        )}
      </div>
    </section>
  );
}

/** Landing-page hero: the full farm scene with the headline and email sign-up on top. */
export default function FarmHero({ nav }: { nav?: ReactNode }) {
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const submit = (e: FormEvent) => {
    e.preventDefault();
    navigate(email.trim() ? `/register?email=${encodeURIComponent(email.trim())}` : "/register");
  };
  return (
    <FarmScene className="h-[100svh] min-h-[640px] max-h-[1000px]">
      {nav}
      <div className="mx-auto mt-[7vh] flex w-full max-w-3xl flex-col items-center px-4 text-center sm:mt-[9vh]" onClick={(e) => e.stopPropagation()}>
        <span className="hero-in inline-flex items-center gap-2 rounded-full bg-[#14304a]/70 px-4 py-1.5 text-[11px] font-bold uppercase tracking-[0.14em] text-white shadow-lg ring-1 ring-white/20 backdrop-blur">
          AI crop advice · farms in 196 countries
        </span>
        <h1 className="hero-in mt-5 font-display text-[2.6rem] leading-[1.05] text-white drop-shadow-[0_4px_18px_rgba(10,30,60,.35)] sm:text-7xl" style={{ animationDelay: ".08s" }}>
          Grow smarter with AgriMind.
        </h1>
        <p className="hero-in mt-4 max-w-xl text-base font-semibold text-white [text-shadow:0_1px_2px_rgba(10,30,60,.55),0_2px_14px_rgba(10,30,60,.45)] sm:text-lg" style={{ animationDelay: ".16s" }}>
          Honest crop advice, plant checks by photo, soil insights and local weather, with real experts when the AI is unsure.
        </p>
        <form onSubmit={submit} className="hero-in mt-7 flex w-full max-w-md items-center gap-2 rounded-full bg-white p-1.5 pl-5 shadow-2xl shadow-[#14304a]/25 ring-1 ring-black/5" style={{ animationDelay: ".24s" }}>
          <span aria-hidden className="text-lg">✉️</span>
          <input
            type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="Your email address" aria-label="Your email address"
            className="min-w-0 flex-1 border-0 bg-transparent px-1 py-2 text-[15px] text-gray-900 placeholder:text-gray-400 focus:outline-none focus:ring-0"
          />
          <button type="submit" className="inline-flex shrink-0 items-center gap-1.5 rounded-full bg-gradient-to-b from-[#ff7a45] to-[#ef5a24] px-5 py-2.5 text-sm font-bold text-white shadow-md shadow-orange-900/25 transition hover:brightness-105 active:scale-[.98]">
            Get started <ArrowRight className="h-4 w-4" />
          </button>
        </form>
      </div>
    </FarmScene>
  );
}

/** Transparent navigation bar that sits on top of the hero scene. */
export function HeroNav() {
  return (
    <header className="mx-auto flex w-full max-w-6xl items-center justify-between px-4 py-4 sm:px-6" onClick={(e) => e.stopPropagation()}>
      <Link to="/" className="flex items-center gap-2 text-white drop-shadow">
        <img src="/icon.svg" alt="" className="h-10 w-10 rounded-xl bg-white/90 p-1 shadow-md" />
        <span className="leading-tight">
          <span className="block text-lg font-extrabold tracking-tight">AgriMind AI</span>
          <span className="block text-[10px] font-semibold uppercase tracking-[0.18em] text-white/80">Smarter farming</span>
        </span>
      </Link>
      <nav className="hidden items-center gap-7 text-sm font-semibold text-white/95 drop-shadow md:flex">
        <a href="#features" className="transition hover:text-white hover:underline underline-offset-4">Why AgriMind?</a>
        <a href="#features" className="transition hover:text-white hover:underline underline-offset-4">Crop Advisor</a>
        <a href="#features" className="transition hover:text-white hover:underline underline-offset-4">Plant Doctor</a>
        <a href="#start" className="transition hover:text-white hover:underline underline-offset-4">Get help</a>
        <Link to="/register?as=expert" className="transition hover:text-white hover:underline underline-offset-4">For experts</Link>
      </nav>
      <div className="flex items-center gap-2">
        <Link to="/login" className="hidden rounded-full px-4 py-2 text-sm sm:inline-block font-semibold text-white drop-shadow transition hover:bg-white/15">Sign in</Link>
        <Link to="/register" className="rounded-full bg-[#14304a] px-5 py-2 text-sm font-bold text-white shadow-lg ring-1 ring-white/20 transition hover:bg-[#1c3f5f]">Sign up</Link>
      </div>
    </header>
  );
}
