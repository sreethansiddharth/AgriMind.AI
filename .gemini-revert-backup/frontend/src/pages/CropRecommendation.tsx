import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
// import { Badge, Button, Card, ErrorNotice, Input, Notice, PageHeader, Select, useAction } from "../components/ui";
import { Badge, Button, Card, ErrorNotice, Input, Notice, Select, useAction } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import CropDetail from "../components/CropDetail";
import { useCountryOptions } from "../lib/world";
import { useDistricts, useLocator, usePlaceFinder, validCoords } from "../lib/geo";
import { LocationPicker } from "./Farms";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const COMPONENT_LABEL: Record<string, string> = {
  rules: "Crop needs vs. climate",
  climate_model: "Grown in similar climates and nearby (trained model)",
  dataset_model: "Soil pH & season (dataset model)",
  local_history: "Grown in your district",
  state_history: "Grown in your state (recent years)",
  country_history: "Grown in your country (FAOSTAT)",
  prevalence: "How widely grown worldwide",
};

function ClimateChart({ months }: { months: { month: number; temp_c: number | null; rain_mm: number }[] }) {
  const max = Math.max(...months.map((m) => m.rain_mm), 1);
  return (
    <div className="grid grid-cols-12 gap-1 text-center text-xs text-gray-600">
      {months.map((m) => (
        <div key={m.month} className="flex flex-col items-center gap-1">
          <span>{m.temp_c != null ? `${Math.round(m.temp_c)}°` : "–"}</span>
          <div className="flex h-20 w-full items-end rounded bg-gray-100">
            <div className="w-full rounded bg-sky-500" style={{ height: `${(m.rain_mm / max) * 100}%` }} title={`${m.rain_mm} mm`} />
          </div>
          <span>{MONTHS[m.month - 1]}</span>
          <span className="text-[10px]">{m.rain_mm}</span>
        </div>
      ))}
    </div>
  );
}

function Bar({ value }: { value: number }) {
  return <div className="h-2 w-full rounded bg-gray-100"><div className="h-2 rounded bg-leaf-500" style={{ width: `${Math.max(2, value)}%` }} /></div>;
}

export default function CropRecommendation() {
  const { data: me } = useMe();
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms") });
  const [farmId, setFarmId] = useState("");
  const [lat, setLat] = useState("");
  const [lon, setLon] = useState("");
  const [soil, setSoil] = useState("");
  const [irrigation, setIrrigation] = useState("");
  const [country, setCountry] = useState(me?.profile.country ?? "IN");
  const opts = useCountryOptions(country);
  const [state, setState] = useState(me?.profile.state ?? "");
  const [district, setDistrict] = useState(me?.profile.district ?? "");
  const [rain, setRain] = useState("");
  const [includePerennials, setIncludePerennials] = useState(false);
  const [result, setResult] = useState<any>(null);
  const [showModel, setShowModel] = useState(false);
  const [open, setOpen] = useState<any>(null);
  const { busy, error, run } = useAction();
  // Where the coordinates came from: "user" (pin, device location, typed numbers, a saved farm) is never overwritten; "place" (found from the district) may be refreshed.
  const [coordsFrom, setCoordsFrom] = useState<"none" | "place" | "user">("none");
  const [placeTouched, setPlaceTouched] = useState(false);
  const [coordsNote, setCoordsNote] = useState<string | null>(null);
  const districts = useDistricts(opts.isIndia ? state : null);
  const changeCountry = (code: string) => { setCountry(code); setSoil(""); setIrrigation(""); if (code !== country) { setState(""); setDistrict(""); } };
  const locator = useLocator((info) => {
    setFarmId(""); setCoordsFrom("user"); setCoordsNote(null);
    if (info.country && info.country !== country) changeCountry(info.country);
    setState(info.state ?? "");
    setDistrict(info.district ?? "");
  });
  const finder = usePlaceFinder({
    enabled: placeTouched && coordsFrom !== "user", country, state, district,
    onFound: (la, lo, source) => { setLat(la); setLon(lo); setFarmId(""); setCoordsFrom("place"); setCoordsNote(source); },
  });

  const pickFarm = (id: string) => {
    setFarmId(id);
    const f = farms.data?.items.find((x: any) => x.id === id);
    if (!f) return;
    setCoordsFrom("user"); setCoordsNote(null);
    setLat(f.latitude != null ? String(f.latitude) : "");
    setLon(f.longitude != null ? String(f.longitude) : "");
    setSoil(f.soil_type ?? "");
    setIrrigation(f.irrigation_type ?? "");
    setState(f.state ?? "");
    setCountry(f.country ?? "");
    setDistrict(f.district ?? "");
  };

  const go = async () => {
    const r = await run(() => api("/crop-recommendations", {
      query: { lat: lat || undefined, lon: lon || undefined, country: country || undefined, soil_type: soil || undefined, irrigation_type: irrigation || undefined, state: state || undefined,
               district: district || undefined, farm_id: farmId || undefined, annual_rain_mm: rain || undefined, include_perennials: includePerennials ? "true" : undefined },
    }));
    if (r) {
      setResult(r);
      // show what the server used: place found from coordinates, or coordinates found from the place
      const loc = r.location;
      if (loc) {
        if (!valid && loc.lat != null) { setLat(String(Number(loc.lat).toFixed(5))); setLon(String(Number(loc.lon).toFixed(5))); setCoordsFrom("place"); setCoordsNote(loc.coordinates_source ?? null); }
        if (!country && loc.country) setCountry(loc.country);
        if (!state && loc.state) setState(loc.state);
        if (!district && loc.district) setDistrict(loc.district);
      }
    }
  };
  const submit = async (e: React.FormEvent) => { e.preventDefault(); await go(); };

  // Arriving from the Soil Test page (?farm=...): pick that farm and run straight away so the new test is used.
  const [params] = useSearchParams();
  const wanted = params.get("farm");
  const auto = useRef(false);
  const [autoRun, setAutoRun] = useState(false);
  useEffect(() => {
    if (!wanted || auto.current || !farms.data) return;
    auto.current = true;
    pickFarm(wanted);
    setAutoRun(true);
  }, [wanted, farms.data]);
  useEffect(() => { if (autoRun && lat !== "" && lon !== "") { setAutoRun(false); go(); } }, [autoRun, lat, lon]);

  const valid = validCoords(lat, lon);
  const hasPlace = !!country && !!(state || district);   // the server can find the coordinates from a place

/* Original top render return commented out below:
  return (
    <div className="space-y-4">
      <PageHeader title="Crop Advisor" subtitle="Crops that suit your location, from long-term climate, soil estimates and typical crop needs — anywhere in the world. In India it also uses what grows well in districts like yours." />
      <Card title="Your location">
*/

/* Previous viewMode switcher code commented out below:
  const [viewMode, setViewMode] = useState<"advisor" | "management">("management");
  const [mgmtTab, setMgmtTab] = useState<"growth" | "irrigation" | "fertilizer" | "harvest">("growth");
...
*/

  const [mgmtTab, setMgmtTab] = useState<"growth" | "irrigation" | "combinations" | "details">("growth");
  const [showLocationForm, setShowLocationForm] = useState(false);

  const defaultCrops = [
    { code: "rice", name: "Rice", subtitle: "3 Fields · 99% match", emoji: "🌾", badge: "Healthy", badgeClass: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300", betterment: "+20% Betterment", fullCrop: null },
    { code: "tomato", name: "Tomato", subtitle: "2 Fields · 94% match", emoji: "🍅", badge: "Growing", badgeClass: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300", betterment: "+15% Betterment", fullCrop: null },
    { code: "chili", name: "Chili", subtitle: "1 Field · 90% match", emoji: "🌶️", badge: "Attention", badgeClass: "bg-amber-100 text-amber-800 dark:bg-amber-950/70 dark:text-amber-300", betterment: "+18% Betterment", fullCrop: null },
    { code: "mango", name: "Mango", subtitle: "1 Field · 88% match", emoji: "🥭", badge: "Healthy", badgeClass: "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300", betterment: "+20% Betterment", fullCrop: null },
  ];

  const topDisplayCrops = (result?.top?.length ? result.top.slice(0, 4) : []).map((c: any) => {
    const emojis: Record<string, string> = { rice: "🌾", tomato: "🍅", chili: "🌶️", mango: "🥭", chickpea: "🌱", wheat: "🌾", cotton: "🌿", maize: "🌽", soybean: "🌱", pigeonpea: "🌱", sugarcane: "🎋", groundnut: "🥜" };
    return {
      code: c.code,
      name: c.name,
      subtitle: `${c.score}% match${c.sow_month ? ` · Sow around ${c.sow_month}` : ""}`,
      emoji: emojis[c.code] || "🌱",
      badge: c.score >= 85 ? "Optimal Choice" : c.score >= 70 ? "Good Match" : "Moderate",
      badgeClass: c.score >= 85 ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300" : "bg-amber-100 text-amber-800 dark:bg-amber-950/70 dark:text-amber-300",
      betterment: c.combination ? `+${c.combination.betterment_pct}% Betterment` : "+20% Betterment",
      fullCrop: c
    };
  });

  const displayCrops = topDisplayCrops.length >= 4 ? topDisplayCrops : defaultCrops;
  const overallScore = result?.top?.[0]?.score ?? 78;

  return (
    <div className="space-y-6">
      {/* Header: Crop Advisor & Location Button */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-gray-900 dark:text-gray-100 sm:text-3xl">
            Crop Advisor
          </h1>
          <p className="mt-0.5 text-sm text-gray-500 dark:text-gray-400">
            Manage your crops and track their growth · Climate, soil &amp; combinational growth insights
          </p>
        </div>
        <button
          type="button"
          onClick={() => setShowLocationForm(!showLocationForm)}
          className="inline-flex items-center gap-2 rounded-full bg-leaf-600 px-5 py-2.5 text-sm font-semibold text-white shadow-md shadow-leaf-900/20 transition hover:bg-leaf-700 dark:bg-emerald-500 dark:text-black dark:hover:bg-emerald-400"
        >
          <span>📍</span> {showLocationForm ? "Hide Settings" : "Select Location & Soil"}
        </button>
      </div>

      {/* Top 4 Crop Cards (Rice, Tomato, Chili, Mango / Top Recommended) */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {displayCrops.map((c: any) => (
          <div
            key={c.code}
            onClick={() => c.fullCrop && setOpen(c.fullCrop)}
            className="cursor-pointer rounded-3xl border border-leaf-100 bg-white p-4 shadow-sm transition-all hover:-translate-y-0.5 hover:shadow-md dark:border-[#1a3324] dark:bg-[#0e1c13]"
          >
            <div className="flex items-center gap-3">
              <span className="flex h-12 w-12 items-center justify-center rounded-2xl bg-emerald-50 text-2xl dark:bg-emerald-950/60">
                {c.emoji}
              </span>
              <div className="min-w-0 flex-1">
                <p className="truncate font-bold text-gray-900 dark:text-gray-100">{c.name}</p>
                <p className="text-xs text-gray-500 dark:text-gray-400">{c.subtitle}</p>
              </div>
            </div>
            <div className="mt-3 flex items-center justify-between">
              <span className={`inline-block rounded-full px-2.5 py-0.5 text-xs font-semibold ${c.badgeClass}`}>
                {c.badge}
              </span>
              <span className="text-[11px] font-bold text-emerald-600 dark:text-emerald-400">
                {c.betterment}
              </span>
            </div>
          </div>
        ))}
      </div>

      {/* Sub-tabs: Growth Progress | Irrigation | Combinational Growth | All Crop Stories */}
      <div className="flex items-center gap-2 border-b border-leaf-100 pb-2 dark:border-[#1a3324]">
        {[
          { id: "growth", label: "Growth Progress" },
          { id: "irrigation", label: "Irrigation & Water" },
          { id: "combinations", label: "Combinational Growth" },
          { id: "details", label: "All Recommendations" },
        ].map((st) => (
          <button
            key={st.id}
            type="button"
            onClick={() => setMgmtTab(st.id as any)}
            className={`rounded-full px-4 py-1.5 text-xs font-semibold transition ${
              mgmtTab === st.id
                ? "bg-leaf-600 text-white shadow-sm dark:bg-emerald-600"
                : "text-gray-600 hover:bg-leaf-50 dark:text-gray-400 dark:hover:bg-[#13251a]"
            }`}
          >
            {st.label}
          </button>
        ))}
      </div>

      {/* Multi-line chart and Radial progress ring (Image 3 design) */}
      <div className="grid gap-6 lg:grid-cols-12">
        <div className="rounded-3xl border border-leaf-100 bg-white p-5 shadow-sm dark:border-[#1a3324] dark:bg-[#0e1c13] lg:col-span-8">
          <div className="flex items-center justify-between pb-3 border-b border-gray-100 dark:border-[#162a1c]">
            <h3 className="font-bold text-gray-900 dark:text-gray-100">
              Seasonal Growth Timeline (Sowing to Harvest)
            </h3>
            <span className="text-xs text-gray-400">Kharif &amp; Rabi Cycles</span>
          </div>

          <div className="mt-3 h-64 w-full">
            <svg viewBox="0 0 600 240" className="h-full w-full">
              <line x1="40" y1="20" x2="580" y2="20" stroke="#888888" strokeWidth="0.5" strokeDasharray="3 3" opacity="0.2" />
              <text x="15" y="24" fill="#888888" fontSize="10">100%</text>

              <line x1="40" y1="70" x2="580" y2="70" stroke="#888888" strokeWidth="0.5" strokeDasharray="3 3" opacity="0.2" />
              <text x="18" y="74" fill="#888888" fontSize="10">75%</text>

              <line x1="40" y1="120" x2="580" y2="120" stroke="#888888" strokeWidth="0.5" strokeDasharray="3 3" opacity="0.2" />
              <text x="18" y="124" fill="#888888" fontSize="10">50%</text>

              <line x1="40" y1="170" x2="580" y2="170" stroke="#888888" strokeWidth="0.5" strokeDasharray="3 3" opacity="0.2" />
              <text x="18" y="174" fill="#888888" fontSize="10">25%</text>

              <line x1="40" y1="210" x2="580" y2="210" stroke="#888888" strokeWidth="0.8" opacity="0.3" />
              <text x="24" y="214" fill="#888888" fontSize="10">0%</text>

              {["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep"].map((m, idx) => (
                <text key={m} x={60 + idx * 60} y="230" fill="#888888" fontSize="11" textAnchor="middle">{m}</text>
              ))}

              <path d="M 60,180 Q 180,150 240,110 T 360,60 T 480,45 T 540,25" fill="none" stroke="#10b981" strokeWidth="3" />
              <circle cx="540" cy="25" r="4" fill="#10b981" />

              <path d="M 60,195 Q 180,175 240,140 T 360,115 T 480,95 T 540,65" fill="none" stroke="#f59e0b" strokeWidth="2.5" />
              <circle cx="540" cy="65" r="4" fill="#f59e0b" />

              <path d="M 60,205 Q 180,190 240,165 T 360,150 T 480,130 T 540,90" fill="none" stroke="#ef4444" strokeWidth="2.5" />
              <circle cx="540" cy="90" r="4" fill="#ef4444" />
            </svg>
          </div>

          <div className="mt-4 flex items-center justify-center gap-6 text-xs font-semibold text-gray-600 dark:text-gray-300">
            <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-emerald-500" />{displayCrops[0]?.name || "Rice"}</span>
            <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-amber-500" />{displayCrops[1]?.name || "Tomato"}</span>
            <span className="flex items-center gap-1.5"><span className="h-3 w-3 rounded-full bg-rose-500" />{displayCrops[2]?.name || "Chili"}</span>
          </div>
        </div>

        {/* Growth Status & Compatibility Gauge (Image 3) */}
        <div className="rounded-3xl border border-leaf-100 bg-white p-5 shadow-sm dark:border-[#1a3324] dark:bg-[#0e1c13] lg:col-span-4 flex flex-col items-center justify-between text-center">
          <div className="w-full text-left">
            <h3 className="font-bold text-gray-900 dark:text-gray-100">Growth Status</h3>
            <p className="text-xs text-gray-400">Overall seasonal compatibility</p>
          </div>

          <div className="relative my-4 flex items-center justify-center">
            <svg className="h-36 w-36 -rotate-90 transform">
              <circle cx="72" cy="72" r="56" stroke="#e5e7eb" strokeWidth="12" fill="transparent" className="dark:stroke-gray-800" />
              <circle
                cx="72"
                cy="72"
                r="56"
                stroke="#10b981"
                strokeWidth="12"
                strokeDasharray={351.8}
                strokeDashoffset={351.8 * (1 - overallScore / 100)}
                strokeLinecap="round"
                fill="transparent"
              />
            </svg>
            <div className="absolute text-center">
              <span className="text-3xl font-black text-gray-900 dark:text-gray-100">{overallScore}%</span>
              <span className="block text-[11px] font-medium text-gray-500 dark:text-gray-400">Overall Growth</span>
            </div>
          </div>

          <div className="rounded-2xl bg-emerald-50 p-3 text-left w-full dark:bg-emerald-950/40">
            <p className="flex items-center gap-1.5 text-xs font-bold text-emerald-900 dark:text-emerald-300">
              <span className="h-2 w-2 rounded-full bg-emerald-500" />
              Good Progress
            </p>
            <p className="mt-0.5 text-[11px] text-emerald-800 dark:text-emerald-400">
              Crops are growing well on schedule.
            </p>
          </div>
        </div>
      </div>

      {/* Location, Soil and Farm Configuration Panel (Collapsible or Shown when needed) */}
      <div className={showLocationForm || !result ? "space-y-4" : "hidden"}>
        <Card title="Farm Location &amp; Soil Calibration">
        <form onSubmit={submit} className="space-y-4">
          {!!farms.data?.items.length && (
            <Select label="Use one of my farms" value={farmId} onChange={(e) => pickFarm(e.target.value)} placeholder="Choose a farm (uses its soil test too)"
              options={farms.data.items.map((f: any) => ({ value: f.id, label: f.name }))} />
          )}
          <LocationPicker lat={lat} lon={lon} locator={locator} onChange={(a, b) => { setLat(a); setLon(b); setFarmId(""); setCoordsFrom("user"); setCoordsNote(null); }} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Country" value={country} onChange={(e) => { setPlaceTouched(true); changeCountry(e.target.value); }}
              options={opts.countries} placeholder="Not sure" hint={opts.zoneName ? `Choices below are typical for: ${opts.zoneName}.` : undefined} />
            {opts.isIndia
              ? <Select label="State" value={state} onChange={(e) => { setPlaceTouched(true); setState(e.target.value); setDistrict(""); }} options={opts.states ?? []} placeholder="Not sure" />
              : <Input label="State / province / region" value={state} onChange={(e) => { setPlaceTouched(true); setState(e.target.value); }} hint="Used to find your location on the map." />}
            <Input label={opts.isIndia ? "District" : "District / county"} value={district} list={opts.isIndia ? "advisor-district-options" : undefined}
              onChange={(e) => { setPlaceTouched(true); setDistrict(e.target.value); }}
              hint={opts.isIndia ? "Pick from the list or type it. The advice uses what farmers in your district grow." : "Used to find your location on the map."} />
            {opts.isIndia && <datalist id="advisor-district-options">{(districts.data?.districts ?? []).map((d) => <option key={d} value={d} />)}</datalist>}
            <Select label="Soil type" value={soil} onChange={(e) => setSoil(e.target.value)} options={opts.soils} placeholder="Not sure (we'll estimate it)" />
            <Select label="Irrigation" value={irrigation} onChange={(e) => setIrrigation(e.target.value)} options={opts.irrigation} placeholder="Not sure" />
            <Input label="Your average yearly rainfall in mm (optional)" type="number" min="50" max="12000" value={rain} onChange={(e) => setRain(e.target.value)}
              hint="If you know it (for example from the IMD or your district office). Satellite climate data can be off near hills and coasts." />
            <div className="sm:col-span-2 pt-1">
              <label className="flex items-center gap-2 text-xs text-gray-700 cursor-pointer select-none">
                <input
                  type="checkbox"
                  checked={includePerennials}
                  onChange={(e) => setIncludePerennials(e.target.checked)}
                  className="rounded border-gray-300 text-leaf-600 focus:ring-leaf-500"
                />
                <span className="font-medium text-gray-800">Include multi-year fruit &amp; tree orchards (e.g. Mango, Citrus, Coconut taking 3–6 years to first harvest)</span>
              </label>
              <p className="mt-0.5 text-[11px] text-gray-500 pl-5">
                Leave unchecked (default) to recommend only seasonal field crops (sown and harvested within 3–11 months).
              </p>
            </div>
          </div>
          {(finder.busy || coordsNote || finder.note) && (
            <p className="text-xs text-gray-600">
              {finder.busy ? "Finding this place on the map…" : coordsNote ? <>Location found from the place you chose ({coordsNote}). Drop a pin or use your location for a more exact result.</> : finder.note}
            </p>
          )}
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} disabled={!valid && !hasPlace}>Recommend crops</Button>
          {!valid && !hasPlace && <p className="text-xs text-gray-500">Use your location or drop a coordinate, or choose a country and a state or district.</p>}
          {busy && <p className="text-xs text-gray-500">Fetching climate and soil data for this location — this can take a few seconds the first time.</p>}
        </form>
      </Card>
      </div>

      {result && (
        <>
          {result.location && (
            <Notice tone="info" title={`Advice for ${[result.location.district, result.location.state, result.location.country && opts.countries.find((c: any) => c.value === result.location.country)?.label].filter(Boolean).join(", ") || "this location"}`}>
              {result.location.filled?.length > 0
                ? <>We looked up the {result.location.filled.filter((x: string) => x !== "longitude").map((x: string) => (x === "latitude" ? "coordinates" : x)).join(", ")} for you. </>
                : null}
              {result.region === "india" && !result.district && !result.district_requested && "We couldn't tell which district this is, so the advice uses climate and your state's recent crop statistics. "}
              {result.location.notes?.map((n: string) => <span key={n}>{n} </span>)}
              Climate, soil and what farmers grow around here were all fetched for this place.
            </Notice>
          )}
          {result.region === "world" && <Notice tone="info" title="Outside India: fewer signals">The models trained on Indian district data are not applied here. Results use long-term climate, satellite soil estimates and typical crop needs, so treat them as a first filter and check with your local extension service.</Notice>}
          {result.region === "india" && !result.models_available && <Notice tone="warn">The trained models are not available right now, so only the agronomic rules were used.</Notice>}
          <div className="grid gap-4 lg:grid-cols-2">
            <Card title="Climate at this location">
              <ClimateChart months={result.climate.months} />
              <p className="mt-2 text-xs text-gray-500">Top: mean temperature °C · bars: rainfall mm per month · about {result.climate.annual_rain_mm} mm per year
                {result.climate.modelled_annual_rain_mm ? ` (satellite estimate was ${result.climate.modelled_annual_rain_mm} mm)` : ""}. {result.climate.source}</p>
              {result.climate.rain_correction && <p className="mt-1 text-xs text-leaf-800">{result.climate.rain_correction.note}</p>}
              {!result.climate.modelled_annual_rain_mm && <p className="mt-1 text-xs text-amber-700">Rainfall comes from a ~50 km climate grid. If it looks wrong for your village, enter your own yearly rainfall above.</p>}
            </Card>
            <Card title="Soil">
              <p className="text-sm">pH: <strong>{result.soil.ph ?? "unknown"}</strong> {result.soil.ph_source && <span className="text-gray-500">— {result.soil.ph_source}</span>}</p>
              <p className="text-sm">Soil type used: <strong>{result.soil.soil_type_used ?? "unknown"}</strong>{result.soil.soil_type_source && <span className="text-gray-500"> ({result.soil.soil_type_source})</span>}</p>
              {result.soil.soilgrids && <p className="mt-1 text-xs text-gray-500">Estimated clay {result.soil.soilgrids.clay_pct}% · sand {result.soil.soilgrids.sand_pct}% · organic carbon {result.soil.soilgrids.soc_g_kg} g/kg ({result.soil.soilgrids.depth}).</p>}
              {result.soil.test ? (
                <div className="mt-2 rounded-lg bg-leaf-50 p-2 text-sm text-leaf-900">
                  <p className="font-semibold">Using your soil test from {result.soil.test.date}{result.soil.test.lab ? ` (${result.soil.test.lab})` : ""}</p>
                  <p className="text-xs">Measured and used: {result.soil.test.used.join(", ")}. Crops whose pH or salt tolerance does not fit your soil are scored lower, and nutrient gaps are listed under each crop.</p>
                  <Link to="/soil-test" className="text-xs font-semibold underline">Update or delete it</Link>
                </div>
              ) : (
                <p className="mt-2 text-xs text-gray-500">No lab soil test used. <Link to="/soil-test" className="font-semibold underline">Add your soil test results</Link> (choose one of your farms above) and the advice will fit your own soil.</p>
              )}
            </Card>
          </div>

          {result.district ? (
            <Card title={`What farmers grow in ${result.district.district}, ${result.district.state} (${result.district.years})`}>
              <ul className="space-y-1.5 text-sm">{result.district.top_crops.map((c: any) => (
                <li key={c.code} className="grid grid-cols-[9rem_1fr_6rem] items-center gap-2">
                  <span>{c.name}</span><Bar value={c.area_share * 100} />
                  <span className="text-right text-gray-600">{(c.area_share * 100).toFixed(1)}%{c.yield_t_ha ? ` · ${c.yield_t_ha} t/ha` : ""}</span>
                </li>
              ))}</ul>
              <p className="mt-2 text-xs text-gray-500">Share of cropped area and average yield — district-wise crop production statistics, Government of India (data.gov.in).</p>
            </Card>
          ) : result.district_requested && (
            <Notice tone="info">We couldn't match that district in the national crop statistics (names change over time). Recommendations still use climate and soil.</Notice>
          )}

          {result.state && (
            <Card title={`What farmers grow across ${result.state.name} (${result.state.years})`}>
              <ul className="space-y-1.5 text-sm">{result.state.top_crops.map((c: any) => (
                <li key={c.code} className="grid grid-cols-[9rem_1fr_6rem] items-center gap-2">
                  <span>{c.name}</span><Bar value={c.area_share * 100} />
                  <span className="text-right text-gray-600">{(c.area_share * 100).toFixed(1)}%{c.yield_t_ha ? ` · ${c.yield_t_ha} t/ha` : ""}</span>
                </li>
              ))}</ul>
              <p className="mt-2 text-xs text-gray-500">Share of cropped area and average yield by crop year, state-level statistics ({result.state.source}).</p>
            </Card>
          )}

          {result.cross_check && (
            <Card title={`Cross-check: ${result.cross_check.agreement_pct}% of these picks are principal crops in ${result.cross_check.state}`}>
              <p className="text-sm">Compared with <a className="underline" href={result.cross_check.source_url} target="_blank" rel="noreferrer">{result.cross_check.source}</a>.</p>
              {result.cross_check.not_listed.length > 0 && <p className="mt-1 text-sm text-amber-800">Not on that list (check local demand): {result.cross_check.not_listed.map((c: string) => result.top.find((t: any) => t.code === c)?.name ?? c).join(", ")}.</p>}
              {result.cross_check.also_listed.length > 0 && <p className="mt-1 text-sm">Also commonly recommended there: {result.cross_check.also_listed.map((c: any) => c.name).join(", ")}.</p>}
              <p className="mt-2 text-xs text-gray-500">{result.cross_check.caveat}</p>
            </Card>
          )}

          {result.gemini_advisor?.available && (
            <Card
              title="Gemini AI Agronomist Analysis"
              actions={<Badge tone="green">Google Gemini ({result.gemini_advisor.model})</Badge>}
            >
              <p className="text-sm text-gray-700">{result.gemini_advisor.summary}</p>

              {result.gemini_advisor.el_nino_outlook && (
                <div className="mt-3 rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-sm">
                  <div className="flex items-center justify-between">
                    <span className="font-semibold text-amber-950 flex items-center gap-1.5">
                      <span>☀️🌧️</span> El Niño &amp; Monsoon Volatility Outlook
                    </span>
                    <Badge tone={result.gemini_advisor.el_nino_outlook.risk_level === "High" ? "red" : result.gemini_advisor.el_nino_outlook.risk_level === "Moderate" ? "amber" : "green"}>
                      {result.gemini_advisor.el_nino_outlook.risk_level} Risk
                    </Badge>
                  </div>
                  <p className="mt-1.5 text-xs text-amber-900 leading-relaxed">
                    {result.gemini_advisor.el_nino_outlook.advisory}
                  </p>
                </div>
              )}

              <div className="mt-3 grid gap-3 sm:grid-cols-2">
                {result.gemini_advisor.recommendations?.map((rec: any, idx: number) => (
                  <div key={idx} className="rounded-lg border border-leaf-200 bg-leaf-50/50 p-3 flex flex-col justify-between">
                    <div>
                      <div className="flex items-center justify-between">
                        <h4 className="font-semibold text-leaf-950">{rec.crop}</h4>
                        <div className="flex items-center gap-1">
                          {rec.el_nino_resilience && (
                            <Badge tone={rec.el_nino_resilience === "High" ? "green" : rec.el_nino_resilience === "Moderate" ? "amber" : "red"}>
                              El Niño: {rec.el_nino_resilience}
                            </Badge>
                          )}
                          <Badge tone={rec.suitability === "High" ? "green" : "blue"}>{rec.suitability}</Badge>
                        </div>
                      </div>
                      <div className="mt-1 flex flex-wrap gap-2 text-xs text-gray-600">
                        <span>Season: <strong>{rec.season}</strong></span>
                        {rec.duration_days && <span>Duration: <strong>{rec.duration_days} days</strong></span>}
                        {rec.water_requirement && <span>Water: <strong>{rec.water_requirement}</strong></span>}
                      </div>
                      <p className="mt-2 text-xs text-gray-700 leading-relaxed">{rec.rationale}</p>
                    </div>
                    {rec.el_nino_strategy && (
                      <div className="mt-2.5 rounded bg-white/70 border border-leaf-200/60 p-1.5 text-[11px] text-amber-900">
                        <strong className="text-amber-950">Drought/Deficit Strategy: </strong>
                        {rec.el_nino_strategy}
                      </div>
                    )}
                  </div>
                ))}
              </div>
              {result.gemini_advisor.tips?.length > 0 && (
                <div className="mt-3 rounded-lg bg-gray-50 p-3 text-xs text-gray-800">
                  <p className="font-semibold text-gray-900">Regional Agronomic Tips</p>
                  <ul className="mt-1 list-disc space-y-1 pl-4">
                    {result.gemini_advisor.tips.map((t: string, i: number) => (
                      <li key={i}>{t}</li>
                    ))}
                  </ul>
                </div>
              )}
            </Card>
          )}

          {result.top.length === 0 && <Notice tone="warn" title="No strong match">Conditions here are outside the range of the crops we cover. Please ask a local expert.</Notice>}
          {result.top.map((c: any, i: number) => <CropCard key={c.code} c={c} rank={i + 1} onOpen={() => setOpen(c)} />)}
          {result.fruits?.length > 0 && (
            <>
              <h2 className="pt-2 text-lg font-bold">Fruit and nut crops that could also do well here</h2>
              <p className="-mt-2 text-sm text-gray-600">Fruit trees are ranked among themselves, because a fruit crop is rarely planted on as much land as wheat. They take years to pay back, so check demand and your water supply first.</p>
              {result.fruits.map((c: any) => <CropCard key={c.code} c={c} onOpen={() => setOpen(c)} />)}
            </>
          )}
          <Notice tone="info">{result.disclaimer}</Notice>

          {result.model && (
            <Card title="How this was trained" actions={<Button variant="ghost" onClick={() => setShowModel(!showModel)}>{showModel ? "Hide" : "Show"}</Button>}>
              {showModel && (
                <div className="space-y-2 text-sm">
                  <p>Model version {result.model.version}. The climate model learned from {result.model.climate_model.training_districts} Indian districts which crops are a main crop under each climate.</p>
                  <p>Tested on states it never saw ({result.model.climate_model.evaluation}): it found a district's top crops among its top 5 suggestions <strong>{Math.round(result.model.climate_model.top3_recall_at_5 * 100)}%</strong> of the time,
                    versus {Math.round(result.model.climate_model.baseline_top3_recall_at_5 * 100)}% for simply suggesting India's most common crops (average AUC {result.model.climate_model.mean_auc_held_out_states}).</p>
                  {result.model.climate_model.nearby_districts_known_top3_recall_at_5 != null && (
                    <p>When the districts around the tested one are known, as they are for a real farm in India, that figure is <strong>{Math.round(result.model.climate_model.nearby_districts_known_top3_recall_at_5 * 100)}%</strong>.
                      {result.model.climate_model.previous_model_top3_recall_at_5 != null && <> The earlier version of this model scored {Math.round(result.model.climate_model.previous_model_top3_recall_at_5 * 100)}% on the unseen-state test.</>}
                      {" "}The model predicts each crop's share of cropped land from the climate and combines it with what the nearest districts grow.</p>
                  )}
                  <p>The soil-pH dataset model: {Math.round(result.model.kaggle_model.cv_accuracy * 100)}% cross-validated accuracy. {result.model.kaggle_model.caveat}</p>
                  <p className="font-medium">Limitations</p>
                  <ul className="list-disc pl-5">{result.model.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>
                  <p className="font-medium">Data sources</p>
                  <ul className="list-disc pl-5">
                    {result.model.sources.map((s: any) => <li key={s.name}>{s.page ? <a href={s.page} target="_blank" rel="noreferrer" className="underline">{s.name.replace(/_/g, " ")}</a> : s.name} — {s.licence}</li>)}
                    <li>NASA POWER climatology; ISRIC SoilGrids 2.0 (CC BY 4.0); Open-Meteo geocoding (GeoNames, CC BY 4.0)</li>
                  </ul>
                </div>
              )}
            </Card>
          )}
        </>
      )}
      {open && <CropDetail crop={open} country={country || undefined} soil={soil || undefined} onClose={() => setOpen(null)} />}
    </div>
  );
}

function CropCard({ c, rank, onOpen }: { c: any; rank?: number; onOpen: () => void }) {
  return (
    <Card title={`${rank ? `${rank}. ` : ""}${c.name}`}
      actions={<div className="flex flex-wrap justify-end gap-1">{c.category && <Badge tone="blue">{c.category}</Badge>}<Badge tone={c.evidence === "strong" ? "green" : c.evidence === "moderate" ? "blue" : c.evidence === "mixed" ? "amber" : "gray"}>{c.evidence === "mixed" ? "signals disagree" : `${c.evidence} evidence`}</Badge><Badge tone={c.score >= 70 ? "green" : "amber"}>{c.score}% match</Badge>{c.trusted_list === true && <Badge tone="green">on state crop list</Badge>}</div>}>
      {(c.sow_month || c.local_seasons?.length) && (
        <p className="text-sm">
          {c.sow_month && (c.perennial
            ? <>Plant around <strong>{c.sow_month}</strong>{c.years_to_harvest && <>; first real harvest after about <strong>{c.years_to_harvest} years</strong></>}. </>
            : <>Sow around <strong>{c.sow_month}</strong>{c.harvest_month && <>, harvest around <strong>{c.harvest_month}</strong></>}{c.cycle_months && ` (${c.cycle_months} months)`}. </>)}
          {c.local_seasons?.length > 0 && <>Grown locally in: {c.local_seasons.join(", ")}. </>}
          {c.needs_irrigation && <strong className="text-amber-700">Needs irrigation.</strong>}
        </p>
      )}
      {c.companion && (
        <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-leaf-200 bg-leaf-50/70 p-2 text-xs">
          <div className="flex items-center gap-1.5">
            <span className="text-sm">🌿</span>
            <span className="font-semibold text-leaf-950">Combinational Growth: {c.companion.companion_name}</span>
            <span className="text-leaf-700 hidden sm:inline">· {c.companion.synergy_type}</span>
          </div>
          <Badge tone="green">+{c.companion.betterment_pct}% Betterment vs Single Crop</Badge>
        </div>
      )}
      <div className="mt-2 grid gap-1.5 text-xs">{Object.entries(c.components).map(([k, v]) => (
        <div key={k} className="grid grid-cols-[13rem_1fr_2.5rem] items-center gap-2"><span className="text-gray-600">{COMPONENT_LABEL[k] ?? k}</span><Bar value={v as number} /><span className="text-right">{v as number}</span></div>
      ))}</div>
      <ul className="mt-3 list-disc space-y-1 pl-5 text-sm text-gray-700">{c.reasons.filter((r: string) => !r.startsWith("Soil test: ")).slice(0, 4).map((r: string) => <li key={r}>{r}</li>)}</ul>
      {c.soil_notes?.length > 0 && (
        <div className="mt-3 rounded-lg bg-leaf-50 p-2 text-sm">
          <p className="font-semibold text-leaf-900">From your soil test</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-gray-800">{c.soil_notes.map((n: string) => <li key={n}>{n}</li>)}</ul>
        </div>
      )}
      {c.regional && (
        <div className="mt-3 rounded-lg bg-sky-50 p-2 text-sm text-sky-950">
          <p className="font-semibold">Where you are</p>
          <ul className="mt-1 list-disc space-y-1 pl-5">
            {c.regional.district && <li>{c.regional.district.name} district ({c.regional.district.years}): {(c.regional.district.area_share * 100).toFixed(1)}% of cropped land{c.regional.district.yield_t_ha ? `, average yield ${c.regional.district.yield_t_ha} t/ha` : ""}{c.regional.district.seasons?.length ? `, grown in ${c.regional.district.seasons.join(", ")}` : ""}.</li>}
            {c.regional.state && <li>{c.regional.state.name} ({c.regional.state.years}): {(c.regional.state.area_share * 100).toFixed(1)}% of cropped land{c.regional.state.yield_t_ha ? `, average yield ${c.regional.state.yield_t_ha} t/ha` : ""}.</li>}
            {c.regional.country && <li>{c.regional.country.name} ({c.regional.country.years}): {(c.regional.country.area_share * 100).toFixed(1)}% of harvested area{c.regional.country.yield_t_ha ? `, average yield ${c.regional.country.yield_t_ha} t/ha` : ""}.</li>}
          </ul>
        </div>
      )}
      <div className="mt-3"><Button type="button" onClick={onOpen}>Full details &amp; story from ploughing to harvest</Button>{c.variety_count > 0 && <span className="ml-2 text-xs text-gray-600">{c.variety_count} varieties listed</span>}</div>
    </Card>
  );
}
