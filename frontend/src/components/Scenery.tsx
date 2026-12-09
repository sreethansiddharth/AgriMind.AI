// Small illustrated pieces that carry the farm-scene look (FarmHero) through the rest of the app.

/** Fixed page backdrop: soft sky fading to meadow, slow clouds, and rolling hills along the bottom. */
export function AppBackdrop() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 -z-10 overflow-hidden">
      <div className="absolute inset-0 bg-gradient-to-b from-[#8cc8f0] via-[#cfe9fa] to-[#eef8e6]" />
      <div className="absolute -right-32 -top-32 h-[460px] w-[460px] rounded-full bg-[radial-gradient(circle,rgba(255,226,122,.55),transparent_62%)]" />
      {[
        { top: "7%", scale: 1, dur: 140, delay: -20, op: 0.9 },
        { top: "19%", scale: 0.65, dur: 110, delay: -75, op: 0.75 },
        { top: "32%", scale: 0.8, dur: 170, delay: -120, op: 0.6 },
      ].map((c, i) => (
        <div key={i} className="scene-cloud absolute left-0" style={{ top: c.top, opacity: c.op, animationDuration: `${c.dur}s`, animationDelay: `${c.delay}s` }}>
          <svg width={220 * c.scale} height={80 * c.scale} viewBox="0 0 220 80">
            <ellipse cx="110" cy="58" rx="104" ry="20" fill="#fff" />
            <circle cx="70" cy="44" r="30" fill="#fff" />
            <circle cx="118" cy="32" r="34" fill="#fff" />
            <circle cx="160" cy="46" r="24" fill="#fff" />
          </svg>
        </div>
      ))}
      <svg className="absolute inset-x-0 bottom-0 h-[220px] w-full" viewBox="0 0 1440 220" preserveAspectRatio="none">
        <path d="M0 120 L120 92 L230 110 L340 80 L470 112 L600 86 L740 108 L880 78 L1010 104 L1140 84 L1280 106 L1440 88 V220 H0 Z" fill="#9cc3dd" opacity=".6" />
        <path d="M0 130 C 220 70 420 90 640 125 C 860 160 1080 80 1260 100 C 1350 110 1400 118 1440 114 V220 H0 Z" fill="#a6d98b" />
        <path d="M0 165 C 260 125 520 145 760 170 C 1000 195 1220 140 1440 155 V220 H0 Z" fill="#86c95e" />
        <path d="M0 195 C 300 178 640 188 960 198 C 1180 205 1320 192 1440 196 V220 H0 Z" fill="#6cb84a" />
      </svg>
      {/* a little tree line along the hills */}
      <svg className="absolute bottom-[86px] left-[6%] h-14 w-40 opacity-90" viewBox="0 0 160 56">
        {[[20, 1], [44, .8], [70, 1.1], [128, .9]].map(([x, s]) => (
          <g key={x} transform={`translate(${x} 54) scale(${s})`}><rect x="-2" y="-14" width="4" height="14" fill="#7a5233" /><circle cy="-24" r="13" fill="#4c9c45" /><circle cx="-6" cy="-20" r="8" fill="#6cb954" /></g>
        ))}
      </svg>
      <svg className="absolute bottom-[98px] right-[8%] h-12 w-28 opacity-90" viewBox="0 0 112 48">
        {[[18, .9], [50, 1.1], [86, .8]].map(([x, s]) => (
          <g key={x} transform={`translate(${x} 46) scale(${s})`}><rect x="-2" y="-12" width="4" height="12" fill="#7a5233" /><ellipse cy="-26" rx="9" ry="18" fill="#3d8a3f" /></g>
        ))}
      </svg>
    </div>
  );
}

/** Little farm vignette for the foot of the sidebar: sun, hills, barn and two swaying trees. */
export function SidebarScene() {
  return (
    <svg viewBox="0 0 240 92" className="block h-auto w-full" aria-hidden>
      <defs>
        <linearGradient id="sb-sky" x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#bfe3f8" />
          <stop offset="1" stopColor="#eaf6fd" />
        </linearGradient>
      </defs>
      <rect width="240" height="92" fill="url(#sb-sky)" />
      <g className="scene-spin" style={{ transformOrigin: "196px 24px" }}>
        {Array.from({ length: 8 }, (_, i) => <path key={i} d="M196 6 L198 12 L194 12 Z" fill="#ffd84d" transform={`rotate(${i * 45} 196 24)`} />)}
      </g>
      <circle cx="196" cy="24" r="10" fill="#ffd84d" />
      <g className="scene-cloud-sm"><ellipse cx="60" cy="22" rx="20" ry="6" fill="#fff" /><circle cx="54" cy="18" r="7" fill="#fff" /><circle cx="64" cy="16" r="8" fill="#fff" /></g>
      <path d="M0 62 C 40 44 90 46 130 58 C 170 48 210 44 240 52 V92 H0 Z" fill="#9fd18a" />
      <path d="M0 74 C 60 62 120 66 170 74 C 200 70 222 68 240 70 V92 H0 Z" fill="#7cc062" />
      {/* barn */}
      <rect x="34" y="50" width="30" height="22" fill="#cf3a40" />
      <path d="M30 52 L49 38 L68 52 Z" fill="#8f3e6d" />
      <rect x="44" y="60" width="10" height="12" fill="#a92a31" stroke="#fff" strokeWidth="1.2" />
      {/* trees */}
      <g transform="translate(86 70)"><g className="scene-sway"><rect x="-1.5" y="-10" width="3" height="10" fill="#7a5233" /><circle cy="-16" r="9" fill="#4c9c45" /><circle cx="-5" cy="-13" r="6" fill="#6cb954" /></g></g>
      <g transform="translate(104 72)"><g className="scene-sway" style={{ animationDelay: "-1.3s" }}><rect x="-1.2" y="-8" width="2.4" height="8" fill="#7a5233" /><circle cy="-13" r="7" fill="#3f8f3a" /><circle cx="4" cy="-11" r="5" fill="#5fb04b" /></g></g>
      {/* crop rows */}
      {Array.from({ length: 7 }, (_, i) => <path key={i} d={`M${150 + i * 13} 92 L${172 + i * 6} 72`} stroke="#5aa83d" strokeWidth="3" strokeLinecap="round" opacity=".8" />)}
    </svg>
  );
}

const WAVES: Record<string, { back: string; front: string }> = {
  green: { back: "#c9e8b4", front: "#8fd16b" },
  lime: { back: "#e4f5b8", front: "#bfe36e" },
  rose: { back: "#fdd5dc", front: "#f9a8b8" },
  blue: { back: "#cfe7fb", front: "#93c9f2" },
  amber: { back: "#fde9b8", front: "#f9cf6a" },
  violet: { back: "#e5dbfd", front: "#c4b0fa" },
};

/** Soft rolling-hill wave for the bottom of a card, in the card's colour. */
export function HillWave({ tone = "green", className = "" }: { tone?: string; className?: string }) {
  const c = WAVES[tone] ?? WAVES.green;
  return (
    <svg viewBox="0 0 300 60" preserveAspectRatio="none" className={`pointer-events-none absolute inset-x-0 bottom-0 h-14 w-full ${className}`} aria-hidden>
      <path d="M0 34 C 60 14 120 18 180 32 C 230 44 270 30 300 24 V60 H0 Z" fill={c.back} />
      <path d="M0 46 C 70 34 140 40 200 48 C 240 53 275 44 300 42 V60 H0 Z" fill={c.front} />
    </svg>
  );
}
