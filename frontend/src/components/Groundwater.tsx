// Groundwater pieces for the Crop Advisor: the water at the farm (CGWB wells via the Gemini groundwater agent) and each crop's water budget.
import { ArrowDown, ArrowUp, Bot, CheckCircle2, Droplets, ExternalLink, Layers, RefreshCw, TriangleAlert } from "lucide-react";
import { Badge, Button, Card, Notice } from "./ui";

const LITRES = new Intl.NumberFormat("en-IN");
const CATEGORY_TONE: Record<string, { bg: string; text: string; note: string }> = {
  safe: { bg: "bg-leaf-100", text: "text-leaf-800", note: "Less than 70% of the yearly recharge is pumped out here." },
  semi_critical: { bg: "bg-amber-100", text: "text-amber-800", note: "70–90% of the yearly recharge is already pumped out." },
  critical: { bg: "bg-orange-100", text: "text-orange-800", note: "90–100% of the yearly recharge is already pumped out." },
  over_exploited: { bg: "bg-red-100", text: "text-red-800", note: "More water is pumped out than the rain puts back: new demand deepens the problem." },
  saline: { bg: "bg-violet-100", text: "text-violet-800", note: "The groundwater is salty and unfit for most crops." },
};
export const VERDICT = {
  rain_only: { label: "Rain is enough", tone: "green" as const },
  groundwater_ok: { label: "Rain + groundwater", tone: "blue" as const },
  needs_extra: { label: "Needs extra water", tone: "amber" as const },
};

function ago(iso?: string | null) {
  if (!iso) return "never";
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (mins < 2) return "just now";
  if (mins < 60) return `${mins} minutes ago`;
  const h = Math.round(mins / 60);
  if (h < 36) return `${h} hour${h === 1 ? "" : "s"} ago`;
  return `${Math.round(h / 24)} days ago`;
}
const day = (iso?: string | null) => (iso ? new Date(iso).toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric" }) : "–");
export const litres = (n: number) => (n >= 100000 ? `${(n / 100000).toFixed(n >= 1000000 ? 0 : 1)} lakh litres` : `${LITRES.format(n)} litres`);

/** Cross-section of the ground with a well: the blue water table sits at the measured depth. */
function WellGauge({ depth }: { depth: number | null }) {
  const scale = Math.max(30, Math.ceil(((depth ?? 10) * 1.35) / 10) * 10);
  const top = 46, bottom = 230;
  const y = depth == null ? null : top + ((bottom - top) * depth) / scale;
  return (
    <svg viewBox="0 0 220 240" className="h-56 w-auto shrink-0" role="img" aria-label={depth == null ? "No reading" : `Water ${depth} metres below ground`}>
      <defs>
        <linearGradient id="gw-sky" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#8cc8f0" /><stop offset="1" stopColor="#cfe9fa" /></linearGradient>
        <linearGradient id="gw-water" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#38bdf8" /><stop offset="1" stopColor="#1d4ed8" /></linearGradient>
        <pattern id="gw-soil" width="14" height="14" patternUnits="userSpaceOnUse"><rect width="14" height="14" fill="#b8814a" /><circle cx="4" cy="5" r="1.4" fill="#9a6b3c" /><circle cx="11" cy="11" r="1" fill="#9a6b3c" /></pattern>
      </defs>
      <rect x="0" y="0" width="220" height={top} rx="18" fill="url(#gw-sky)" />
      <circle cx="184" cy="20" r="10" fill="#ffd84d" />
      <rect x="0" y={top} width="220" height={bottom - top + 10} fill="url(#gw-soil)" />
      {y != null && <rect x="0" y={y} width="220" height={bottom + 10 - y} fill="url(#gw-water)" opacity=".85" />}
      {y != null && <path d={`M0 ${y} q 14 -5 28 0 t 28 0 t 28 0 t 28 0 t 28 0 t 28 0 t 28 0 t 28 0`} stroke="#e0f2fe" strokeWidth="2.5" fill="none" className="scene-bob" />}
      <path d={`M0 ${top} C 50 ${top - 8} 120 ${top - 6} 220 ${top - 2} V ${top + 8} H 0 Z`} fill="#6cb84a" />
      {/* the well */}
      <rect x="92" y={top - 14} width="20" height={bottom - top + 14} fill="#e5e7eb" stroke="#94a3b8" strokeWidth="2" />
      <rect x="86" y={top - 20} width="32" height="8" rx="2" fill="#cf3a40" />
      {y != null && <rect x="95" y={y} width="14" height={bottom - y} fill="#38bdf8" />}
      {/* depth ruler */}
      {Array.from({ length: 4 }, (_, i) => {
        const m = (scale / 3) * i, ty = top + ((bottom - top) * m) / scale;
        return <g key={i}><path d={`M150 ${ty} h10`} stroke="#fff" strokeWidth="2" /><text x="164" y={ty + 4} fontSize="11" fill="#fff" fontWeight="600">{Math.round(m)} m</text></g>;
      })}
      {y != null && (
        <g>
          <path d={`M40 ${top + 4} V ${y - 4}`} stroke="#14304a" strokeWidth="2" strokeDasharray="4 3" />
          <path d={`M35 ${y - 9} L40 ${y - 2} L45 ${y - 9}`} stroke="#14304a" strokeWidth="2" fill="none" />
        </g>
      )}
    </svg>
  );
}

export function WaterBar({ w }: { w: any }) {
  const total = Math.max(w.need_mm, w.usable_rain_mm + w.from_groundwater_mm + w.extra_mm, 1);
  const pct = (v: number) => `${(v / total) * 100}%`;
  return (
    <div>
      <div className="relative flex h-5 w-full overflow-hidden rounded-full bg-gray-100">
        <div className="h-full bg-sky-400" style={{ width: pct(w.usable_rain_mm) }} title={`Usable rain ${w.usable_rain_mm} mm`} />
        <div className="h-full bg-teal-500" style={{ width: pct(w.from_groundwater_mm) }} title={`From groundwater ${w.from_groundwater_mm} mm`} />
        <div className="h-full bg-[repeating-linear-gradient(45deg,#fbbf24_0_6px,#f59e0b_6px_12px)]" style={{ width: pct(w.extra_mm) }} title={`Extra needed ${w.extra_mm} mm`} />
      </div>
      <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-gray-600">
        <span><i className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-sky-400 align-middle" />Rain {w.usable_rain_mm} mm</span>
        {w.from_groundwater_mm > 0 && <span><i className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-teal-500 align-middle" />Groundwater {w.from_groundwater_mm} mm</span>}
        {w.extra_mm > 0 && <span><i className="mr-1 inline-block h-2.5 w-2.5 rounded-full bg-amber-400 align-middle" />Extra {w.extra_mm} mm</span>}
        <span className="font-semibold text-[#14304a]">Crop needs {w.need_mm} mm</span>
      </div>
    </div>
  );
}

function AgentStep({ s }: { s: any }) {
  if (s.step === "wris") return <li>Checked India-WRIS for <strong>{s.district}, {s.state}</strong>: {s.wells ? `${s.wells} wells` : "no data under that name"}</li>;
  if (s.step === "agent_note") return <li>Gemini: {s.detail}</li>;
  if (s.step === "status_search") return <li>Searched the web for the block's CGWB status ({s.sources} source{s.sources === 1 ? "" : "s"}){s.detail ? `: ${s.detail}` : ""}</li>;
  if (s.step === "wris_error") return <li className="text-amber-800">India-WRIS did not answer: {s.detail}</li>;
  if (s.step === "agent_error") return <li className="text-amber-800">Gemini was not available ({s.detail}); used the district name directly.</li>;
  if (s.step === "list_wells") return <li>Listed the wells near the farm{s.filters && Object.keys(s.filters).length ? ` (${Object.entries(s.filters).map(([k, v]) => `${k.replace("_", " ")}: ${v}`).join(", ")})` : ""}: {s.detail}</li>;
  if (s.step === "estimate") return <li>Worked out an estimate, {s.detail}</li>;
  if (s.step === "analyst_verdict") return <li>Chose {s.detail}</li>;
  if (s.step === "analyst_rejected" || s.step === "explanation_dropped") return <li className="text-amber-800">{s.detail}</li>;
  if (s.step === "analyst_error") return <li className="text-amber-800">The analyst agent could not run ({s.detail}); the standard estimate is shown.</li>;
  if (s.step === "alert_held") return <li>{s.detail}</li>;
  return null;
}

export function GroundwaterPanel({ gw, onRefresh, refreshing }: { gw: any; onRefresh: () => void; refreshing: boolean }) {
  const cat = gw.category ? CATEGORY_TONE[gw.category] : null;
  const falling = gw.change_1y_m != null && gw.change_1y_m > 0.2, rising = gw.change_1y_m != null && gw.change_1y_m < -0.2;
  return (
    <Card title={<span className="flex items-center gap-2"><Droplets className="h-5 w-5 text-sky-500" />Groundwater at this place</span>}
      actions={<Button variant="ghost" onClick={onRefresh} busy={refreshing}><RefreshCw className="mr-1 inline h-4 w-4" />Check for new readings</Button>}>
      <div className="flex flex-col gap-5 sm:flex-row sm:items-center">
        <WellGauge depth={gw.depth_m} />
        <div className="min-w-0 flex-1 space-y-3">
          {gw.depth_m != null ? (
            <div>
              <p className="text-sm text-gray-600">Water is about</p>
              <p className="font-display text-5xl leading-none text-[#14304a]">{gw.depth_m} m <span className="text-2xl">below ground</span></p>
              {gw.range_m && gw.basis !== "district_report" && gw.range_m[1] > gw.range_m[0] && (
                <p className="mt-1 text-sm font-medium text-[#14304a]">Likely between {gw.range_m[0]} and {gw.range_m[1]} m here</p>
              )}
              <p className="mt-1 text-sm text-gray-600">
                {gw.basis === "nearby_wells" && <>From {gw.wells_used.length} CGWB well{gw.wells_used.length === 1 ? "" : "s"} within 30 km, read on {day(gw.measured_at)}.</>}
                {gw.basis === "far_well" && <>From the nearest CGWB well, {gw.nearest_km} km away (read {day(gw.measured_at)}): treat it as a rough guide.</>}
                {gw.basis === "district_report" && <>No well nearby has a recent reading, so this is the middle of the district's reported range ({gw.range_m?.[0]}–{gw.range_m?.[1]} m{gw.period ? `, ${gw.period}` : ""}).</>}
              </p>
            </div>
          ) : (
            <Notice tone="warn" title="No recent groundwater reading near this place">
              {gw.error ?? "India-WRIS has no recent CGWB well reading within 80 km. The plan below uses rain only for the groundwater part."}
            </Notice>
          )}
          <div className="flex flex-wrap gap-2">
            {gw.depth_m != null && (gw.decided_by === "agent"
              ? <span className="inline-flex items-center rounded-full bg-[#14304a] px-2.5 py-0.5 text-xs font-medium text-white" title={`Gemini chose which wells to trust; the figures are worked out by AgriMind's code from CGWB readings${gw.agent_checked_at ? ` (checked ${ago(gw.agent_checked_at)})` : ""}.`}><Bot className="mr-1 h-3.5 w-3.5" />Checked by AgriMind agent</span>
              : <span title="The agent was unavailable or has not looked at the latest readings yet; this is the standard estimate from the nearest wells."><Badge tone="gray">Standard method</Badge></span>)}
            {gw.confidence && <Badge tone={gw.confidence === "good" ? "green" : gw.confidence === "fair" ? "blue" : "amber"}>{gw.confidence} confidence</Badge>}
            {falling && <span className="inline-flex items-center rounded-full bg-red-100 px-2.5 py-0.5 text-xs font-medium text-red-800"><ArrowDown className="mr-1 h-3.5 w-3.5" />Fell {gw.change_1y_m} m in a year</span>}
            {rising && <span className="inline-flex items-center rounded-full bg-leaf-100 px-2.5 py-0.5 text-xs font-medium text-leaf-800"><ArrowUp className="mr-1 h-3.5 w-3.5" />Rose {Math.abs(gw.change_1y_m)} m in a year</span>}
            {gw.change_1y_m != null && !falling && !rising && <Badge tone="gray">Steady over the year</Badge>}
            {gw.previous_depth_m != null && <Badge tone="gray">Before the last update: {gw.previous_depth_m} m</Badge>}
          </div>
          {gw.aquifers?.length > 1 && (
            <div className="rounded-2xl border border-sky-200 bg-white p-3 text-sm">
              <p className="font-semibold text-[#14304a]"><Layers className="mr-1 inline h-4 w-4 text-sky-600" />Nearby wells tap different water layers, and they read very differently: your own well's depth decides which applies</p>
              <ul className="mt-1 space-y-0.5 text-gray-700">{gw.aquifers.map((a: any, i: number) => (
                <li key={a.aquifer}><strong>{i === 0 ? "Shallower" : "Deeper"} ({a.aquifer})</strong>: {a.n === 1 ? `1 well reads ${a.read_m[0]} m` : `${a.n} wells read ${a.read_m[0]}–${a.read_m[1]} m`} below ground (nearest {a.nearest_km} km)</li>
              ))}</ul>
            </div>
          )}
          {(gw.agent_explanation || gw.aquifer_note) && (
            <div className="rounded-2xl bg-sky-50 p-3 text-sm text-[#14304a]">
              {gw.agent_explanation && <p><Bot className="mr-1 inline h-4 w-4 text-sky-600" />{gw.agent_explanation}</p>}
              {gw.aquifer_note && <p className={gw.agent_explanation ? "mt-1 text-gray-700" : "text-gray-700"}><Layers className="mr-1 inline h-4 w-4 text-sky-600" />{gw.aquifer_note}</p>}
            </div>
          )}
          {cat ? (
            <div className={`rounded-2xl ${cat.bg} p-3`}>
              <p className={`font-semibold ${cat.text}`}>
                {gw.block ? `${gw.block} ${gw.category_level ?? "block"}` : "This area"}: {gw.category_label}{gw.stage_pct != null && ` · ${gw.stage_pct}% of recharge used`}
                {gw.assessment_year && <span className="font-normal"> (CGWB assessment {gw.assessment_year})</span>}
              </p>
              <p className={`text-sm ${cat.text}`}>{cat.note}</p>
              {gw.category_sources?.length > 0 && (
                <p className="mt-1 flex flex-wrap gap-x-3 text-xs">{gw.category_sources.slice(0, 4).map((s: any) => (
                  <a key={s.url} href={s.url} target="_blank" rel="noreferrer" className={`inline-flex items-center gap-0.5 underline ${cat.text}`}>{s.title || "source"}<ExternalLink className="h-3 w-3" /></a>
                ))}</p>
              )}
            </div>
          ) : (
            <p className="text-xs text-gray-500">The block's official status (Safe / Semi-critical / Critical / Over-exploited) could not be confirmed with a source{gw.agent_available ? "" : " because no Gemini key is set"}, so the groundwater allowance below uses the depth alone.</p>
          )}
          <p className="text-xs text-gray-500">
            Checked {ago(gw.checked_at)} · the agent looks for new readings every {Math.round(gw.refresh_minutes / 60)} hours and tells you when the level moves 0.5 m or more · {gw.source}
          </p>
        </div>
      </div>
      {gw.wells_used?.length > 0 && (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full min-w-[520px] text-sm">
            <thead><tr className="text-left text-xs uppercase tracking-wide text-gray-500"><th className="py-1">Well</th><th>Distance</th><th>Water depth</th><th>A year earlier</th><th>Read on</th></tr></thead>
            <tbody>{gw.wells_used.map((w: any) => (
              <tr key={w.code} className="border-t border-gray-100">
                <td className="py-1.5 font-medium text-[#14304a]">{w.name}<span className="ml-1 text-xs font-normal text-gray-500">{[w.well_type, w.aquifer, w.mode].filter(Boolean).join(" · ")}</span></td>
                <td>{w.distance_km} km</td><td>{w.depth_m} m</td><td>{w.depth_year_ago_m != null ? `${w.depth_year_ago_m} m` : "–"}</td><td>{day(w.measured_at)}</td>
              </tr>
            ))}</tbody>
          </table>
          {gw.excluded_wells?.length > 0 && (
            <div className="mt-2 text-xs text-gray-600">
              <p className="font-semibold text-gray-700">Wells the agent left out</p>
              <ul className="mt-0.5 list-disc pl-5">{gw.excluded_wells.map((e: any) => <li key={e.code}>{e.name ?? e.code}{e.why ? `: ${e.why}` : ""}</li>)}</ul>
            </div>
          )}
        </div>
      )}
      {gw.agent_log?.length > 0 && (
        <details className="mt-3 rounded-2xl bg-[#14304a]/5 p-3 text-sm">
          <summary className="cursor-pointer font-semibold text-[#14304a]"><Bot className="mr-1 inline h-4 w-4" />What the groundwater agent did{gw.agent && gw.agent !== "direct" ? ` (Google ${gw.agent})` : ""}</summary>
          <ul className="mt-2 list-disc space-y-1 pl-5 text-gray-700">{gw.agent_log.map((s: any, i: number) => <AgentStep key={i} s={s} />)}</ul>
          <p className="mt-2 text-xs text-gray-500">Every number comes from India-WRIS well records and AgriMind's own calculation. Gemini chooses which district names to query and which wells to trust, and finds the block's official status with its web sources; anything it writes that quotes a figure the readings don't support is not shown.</p>
        </details>
      )}
    </Card>
  );
}

/** One crop's water verdict: the bar, and a sentence saying whether rain and groundwater are enough or how much extra it needs. */
export function WaterNote({ w, acres }: { w: any; acres: number | null }) {
  const v = VERDICT[w.verdict as keyof typeof VERDICT];
  return (
    <div className="mt-3 rounded-2xl border border-sky-100 bg-sky-50/50 p-3">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <span className="flex items-center gap-1 text-sm font-semibold text-[#14304a]"><Droplets className="h-4 w-4 text-sky-500" />Water for this crop</span>
        <Badge tone={v.tone}>{v.label}</Badge>
      </div>
      <WaterBar w={w} />
      <div className="mt-2 text-sm">
        {w.verdict === "rain_only" && <p className="flex gap-2 text-leaf-800"><CheckCircle2 className="h-5 w-5 shrink-0" />The season's rain (about {w.season_rain_mm} mm) covers its need in a normal year. No groundwater or extra water needed.</p>}
        {w.verdict === "groundwater_ok" && (
          <p className="flex gap-2 text-sky-900"><CheckCircle2 className="h-5 w-5 shrink-0" />
            <span>Rain falls {w.irrigation_gap_mm} mm short; the groundwater here can cover it (about {litres(w.from_groundwater_litres_per_acre)} per acre
              {acres && w.from_groundwater_litres_farm ? <>, {litres(w.from_groundwater_litres_farm)} for your {acres} acres</> : null}). No other water source needed.</span></p>
        )}
        {w.verdict === "needs_extra" && (
          <p className="flex gap-2 text-amber-900"><TriangleAlert className="h-5 w-5 shrink-0" />
            <span>Rain falls {w.irrigation_gap_mm} mm short{w.from_groundwater_mm > 0 ? <> and groundwater can sustainably give only {w.from_groundwater_mm} mm</> : <> and no groundwater draw is sustainable here</>}.
              It needs <strong>{w.extra_mm} mm more</strong> from another source (canal, tank, farm pond): about <strong>{litres(w.extra_litres_per_acre)} per acre</strong>
              {acres && w.extra_litres_farm ? <>, <strong>{litres(w.extra_litres_farm)}</strong> for your {acres} acres</> : null} over the season.</span></p>
        )}
      </div>
      {w.allowance_how?.length > 0 && <p className="mt-1 text-xs text-gray-500">Groundwater allowance {w.groundwater_allowance_mm ?? 0} mm: {w.allowance_how.join("; ")}.</p>}
    </div>
  );
}

/** The two boxes: crops that grow on rain + groundwater, and crops that need another water source (with how much). */
export function WaterSummary({ plan }: { plan: any }) {
  return (
    <div className="grid gap-4 md:grid-cols-2">
      <div className="rounded-[28px] border-2 border-white bg-gradient-to-br from-leaf-50 to-sky-50 p-4 shadow-sm">
        <p className="font-display text-xl text-[#14304a]">Can grow with rain + groundwater</p>
        {plan.summary.without_extra.length
          ? <ul className="mt-2 space-y-1 text-sm">{plan.summary.without_extra.map((n: string) => <li key={n} className="flex items-center gap-2"><CheckCircle2 className="h-4 w-4 text-leaf-600" />{n}</li>)}</ul>
          : <p className="mt-2 text-sm text-gray-600">None of these crops can be fully watered from rain and groundwater here.</p>}
      </div>
      <div className="rounded-[28px] border-2 border-white bg-gradient-to-br from-amber-50 to-orange-50 p-4 shadow-sm">
        <p className="font-display text-xl text-[#14304a]">Need an extra water source</p>
        {plan.summary.needs_extra.length
          ? <ul className="mt-2 space-y-1 text-sm">{plan.summary.needs_extra.map((x: any) => (
              <li key={x.name} className="flex items-center gap-2"><TriangleAlert className="h-4 w-4 text-amber-600" />{x.name}: <strong>{x.extra_mm} mm</strong> extra ≈ {litres(Math.round(x.extra_mm * 4046.86 / 1000) * 1000)} per acre</li>
            ))}</ul>
          : <p className="mt-2 text-sm text-gray-600">All of these crops can be grown with the rain and groundwater available here.</p>}
      </div>
    </div>
  );
}

export function WaterMethod({ plan }: { plan: any }) {
  return (
    <details className="rounded-2xl bg-white/80 p-3 text-sm">
      <summary className="cursor-pointer font-semibold text-[#14304a]">How the water numbers are worked out</summary>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-gray-700">{Object.values(plan.method).map((m: any) => <li key={m}>{m}</li>)}</ul>
      {plan.notes.map((n: string) => <p key={n} className="mt-2 text-xs text-gray-600">{n}</p>)}
    </details>
  );
}
