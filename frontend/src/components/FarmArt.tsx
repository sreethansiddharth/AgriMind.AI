// Small flat illustrations in the same storybook style as the landing-page farm scene (FarmHero).
// Inline SVG, a few hundred bytes each, so they cost almost nothing on slow rural connections.
// Farmers read pictures literally, so each one shows the real thing: sprouts, soil, a leaf, a barn.

type Art = { className?: string };

/** Crop Advisor: sun over rows of young plants. */
export function CropArt({ className = "" }: Art) {
  return (
    <svg viewBox="0 0 160 110" className={className} aria-hidden>
      <circle cx="122" cy="30" r="17" fill="#ffe27a" /><circle cx="122" cy="30" r="12" fill="#ffd34d" />
      {[0, 45, 90, 135, 180, 225, 270, 315].map((a) => <path key={a} d="M122 6 l2.5 7 h-5z" fill="#fff2b0" transform={`rotate(${a} 122 30)`} />)}
      <path d="M0 78 C 40 62 90 64 160 72 V110 H0Z" fill="#7cc062" />
      <path d="M0 92 C 50 82 110 86 160 90 V110 H0Z" fill="#5aa83d" />
      {[18, 48, 78, 108, 138].map((x, i) => (
        <g key={x} transform={`translate(${x} ${86 - (i % 2) * 4})`} className="scene-sway" style={{ animationDelay: `${-i * 0.5}s` }}>
          <path d="M0 0 V-16" stroke="#2f7a2a" strokeWidth="3" strokeLinecap="round" />
          <path d="M0 -10 C -10 -14 -13 -22 -6 -24 C -2 -20 -1 -15 0 -10Z" fill="#8fd16b" />
          <path d="M0 -14 C 10 -18 13 -26 6 -28 C 2 -24 1 -19 0 -14Z" fill="#6cbc50" />
        </g>
      ))}
    </svg>
  );
}

/** Soil Test: a slice of soil layers with a lab flask. */
export function SoilArt({ className = "" }: Art) {
  return (
    <svg viewBox="0 0 160 110" className={className} aria-hidden>
      <path d="M10 46 H118 V102 H10Z" fill="#9a6b3c" />
      <path d="M10 46 H118 V60 H10Z" fill="#6cbc50" />
      <path d="M10 60 H118 V76 H10Z" fill="#b8814a" />
      <path d="M10 76 H118 V102 H10Z" fill="#7a5233" />
      {[[30, 84], [62, 90], [90, 82], [48, 68], [100, 70]].map(([x, y]) => <ellipse key={`${x}${y}`} cx={x} cy={y} rx="5" ry="3" fill="#5c3d24" />)}
      {[26, 58, 92].map((x) => <path key={x} d={`M${x} 46 v-8 m0 0 c-5 -4 -7 -9 -3 -10 c2 3 3 6 3 10 c5 -4 7 -9 3 -10`} stroke="#2f7a2a" strokeWidth="2.5" fill="none" strokeLinecap="round" />)}
      <g transform="translate(128 26)">
        <path d="M-6 0 V22 L-18 50 Q-20 56 -14 56 H14 Q20 56 18 50 L6 22 V0Z" fill="#e0f2fe" stroke="#fff" strokeWidth="2" />
        <path d="M-13 40 H13 L18 50 Q20 56 14 56 H-14 Q-20 56 -18 50Z" fill="#38bdf8" />
        <circle cx="-3" cy="46" r="2.5" fill="#fff" opacity=".8" /><circle cx="5" cy="50" r="1.6" fill="#fff" opacity=".8" />
        <rect x="-9" y="-4" width="18" height="6" rx="2" fill="#fff" />
      </g>
    </svg>
  );
}

/** Plant Doctor: a leaf with a spot, looked at through a magnifying glass. */
export function DoctorArt({ className = "" }: Art) {
  return (
    <svg viewBox="0 0 160 110" className={className} aria-hidden>
      <g transform="translate(70 96) rotate(-25)">
        <path d="M0 0 C -30 -20 -34 -66 0 -92 C 34 -66 30 -20 0 0Z" fill="#6cbc50" />
        <path d="M0 -4 V-86" stroke="#3f8f2e" strokeWidth="3" />
        {[-24, -42, -60].map((y) => <path key={y} d={`M0 ${y} l-14 -10 M0 ${y} l14 -10`} stroke="#3f8f2e" strokeWidth="2" />)}
        <circle cx="10" cy="-48" r="7" fill="#c2410c" opacity=".85" /><circle cx="-11" cy="-30" r="4.5" fill="#c2410c" opacity=".75" />
      </g>
      <g transform="translate(112 42)">
        <circle r="22" fill="#fff" opacity=".35" stroke="#fff" strokeWidth="6" />
        <path d="M15 16 L34 36" stroke="#fff" strokeWidth="9" strokeLinecap="round" />
        <path d="M-9 -10 a13 13 0 0 1 12 -6" stroke="#fff" strokeWidth="3" fill="none" strokeLinecap="round" opacity=".9" />
      </g>
    </svg>
  );
}

/** Help & Experts: a little KVK building on a map with a location pin. */
export function HelpArt({ className = "" }: Art) {
  return (
    <svg viewBox="0 0 160 110" className={className} aria-hidden>
      <path d="M8 70 L60 54 L104 66 L152 52 V100 L104 112 L60 100 L8 110Z" fill="#ede9fe" opacity=".95" />
      <path d="M60 54 V100 M104 66 V112" stroke="#c4b5fd" strokeWidth="2" />
      <path d="M20 92 C 50 80 70 96 96 84 S 140 78 150 70" stroke="#a78bfa" strokeWidth="3" strokeDasharray="6 6" fill="none" />
      <g transform="translate(36 60)">
        <path d="M-16 14 V-4 L0 -16 L16 -4 V14Z" fill="#cf3a40" /><path d="M-20 -2 L0 -18 L20 -2" stroke="#8f3e6d" strokeWidth="5" fill="none" strokeLinejoin="round" />
        <rect x="-5" y="2" width="10" height="12" fill="#fff" />
      </g>
      <g transform="translate(118 50)">
        <path d="M0 26 C -14 8 -18 0 -18 -8 A18 18 0 0 1 18 -8 C 18 0 14 8 0 26Z" fill="#fff" />
        <circle cy="-8" r="7" fill="#7c3aed" />
      </g>
    </svg>
  );
}

/** Small round picture for a stat card. */
export function StatArt({ kind }: { kind: "farms" | "crops" | "cases" | "tasks" }) {
  return (
    <svg viewBox="0 0 48 48" className="h-12 w-12" aria-hidden>
      <circle cx="24" cy="24" r="24" fill={{ farms: "#fde68a", crops: "#d9f99d", cases: "#fecdd3", tasks: "#bae6fd" }[kind]} />
      {kind === "farms" && <g><path d="M10 34 V22 L24 12 L38 22 V34Z" fill="#cf3a40" /><path d="M7 23 L24 10 L41 23" stroke="#8f3e6d" strokeWidth="3.5" fill="none" strokeLinejoin="round" /><rect x="19" y="24" width="10" height="10" fill="#fff" /><path d="M19 24 L29 34 M29 24 L19 34" stroke="#cf3a40" strokeWidth="1.6" /></g>}
      {kind === "crops" && <g><path d="M8 36 H40" stroke="#7a5233" strokeWidth="4" strokeLinecap="round" />{[15, 24, 33].map((x, i) => <g key={x}><path d={`M${x} 35 V${24 - i % 2 * 4}`} stroke="#2f7a2a" strokeWidth="2.5" /><path d={`M${x} ${28 - i % 2 * 4} c-6 -2 -7 -7 -3 -8 c2 2 3 5 3 8 c6 -2 7 -7 3 -8`} fill="#5aa83d" /></g>)}</g>}
      {kind === "cases" && <g><path d="M24 38 C 12 30 10 16 24 8 C 38 16 36 30 24 38Z" fill="#6cbc50" /><path d="M24 36 V12" stroke="#3f8f2e" strokeWidth="2" /><circle cx="29" cy="20" r="3.5" fill="#be123c" /><rect x="30" y="28" width="12" height="12" rx="3" fill="#fff" /><path d="M36 31 v6 M33 34 h6" stroke="#e11d48" strokeWidth="2.4" strokeLinecap="round" /></g>}
      {kind === "tasks" && <g><rect x="13" y="10" width="22" height="28" rx="3" fill="#fff" /><rect x="19" y="7" width="10" height="6" rx="2" fill="#0284c7" /><path d="M17 20 l2 2 l4 -4 M17 28 l2 2 l4 -4" stroke="#16a34a" strokeWidth="2" fill="none" strokeLinecap="round" /><path d="M26 20 h6 M26 28 h6" stroke="#94a3b8" strokeWidth="2" strokeLinecap="round" /></g>}
    </svg>
  );
}

/** Friendly picture for an empty section. */
export function EmptyArt({ kind }: { kind: "sprout" | "clipboard" | "leaf" | "coins" }) {
  return (
    <svg viewBox="0 0 120 80" className="h-20 w-28" aria-hidden>
      <ellipse cx="60" cy="72" rx="44" ry="6" fill="#dcefdc" />
      {kind === "sprout" && <g><path d="M44 50 H76 L72 70 H48Z" fill="#cf6b3a" /><rect x="41" y="46" width="38" height="7" rx="3" fill="#e07b45" /><path d="M60 46 V30" stroke="#2f7a2a" strokeWidth="3" strokeLinecap="round" /><path d="M60 36 C 48 34 44 24 50 20 C 56 24 58 30 60 36Z" fill="#8fd16b" /><path d="M60 32 C 72 30 76 20 70 16 C 64 20 62 26 60 32Z" fill="#6cbc50" /></g>}
      {kind === "clipboard" && <g><rect x="42" y="14" width="36" height="52" rx="5" fill="#fff" stroke="#bae6fd" strokeWidth="2" /><rect x="52" y="9" width="16" height="9" rx="3" fill="#38bdf8" /><path d="M50 32 l3 3 l6 -6 M50 46 l3 3 l6 -6" stroke="#16a34a" strokeWidth="2.5" fill="none" strokeLinecap="round" /><path d="M64 32 h8 M64 46 h8" stroke="#cbd5e1" strokeWidth="2.5" strokeLinecap="round" /><circle cx="88" cy="22" r="9" fill="#ffd34d" /></g>}
      {kind === "leaf" && <g><path d="M60 68 C 36 54 34 26 60 10 C 86 26 84 54 60 68Z" fill="#6cbc50" /><path d="M60 64 V16" stroke="#3f8f2e" strokeWidth="2.5" />{[30, 42, 54].map((y) => <path key={y} d={`M60 ${y} l-10 -7 M60 ${y} l10 -7`} stroke="#3f8f2e" strokeWidth="2" />)}<path d="M84 24 l3 6 l6 1 l-5 4 l1 6 l-5 -3 l-5 3 l1 -6 l-5 -4 l6 -1z" fill="#ffd34d" /></g>}
      {kind === "coins" && <g>{[0, 1, 2].map((i) => <g key={i} transform={`translate(${46 + i * 6} ${58 - i * 9})`}><ellipse rx="16" ry="6" cy="6" fill="#d97706" /><ellipse rx="16" ry="6" fill="#fbbf24" /></g>)}<path d="M80 30 C 70 30 70 20 80 18 C 90 20 90 30 80 30Z" fill="#6cbc50" /><path d="M80 30 V44" stroke="#2f7a2a" strokeWidth="2.5" /></g>}
    </svg>
  );
}
