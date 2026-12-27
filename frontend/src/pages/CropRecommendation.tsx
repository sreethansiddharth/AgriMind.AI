import { useQuery } from "@tanstack/react-query";
import { Droplets, Flag } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useOnline } from "../lib/offline/status";
import { NeedsSignal } from "../components/SavedNote";
import { Badge, Button, Card, ErrorNotice, Input, Notice, PageHeader, Select, useAction } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { useKept } from "../lib/kept";
import { fmtDate, fmtINR } from "../lib/util";
import CropDetail from "../components/CropDetail";
import { GroundwaterPanel, WaterMethod, WaterNote, WaterSummary } from "../components/Groundwater";
import { useCountryOptions, withCurrent } from "../lib/world";
import { useDistricts, useLocator, usePlaceFinder, validCoords } from "../lib/geo";
import { LocationPicker } from "./Farms";

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const COMPONENT_LABEL: Record<string, string> = {
  rules: "Crop needs vs. climate",
  climate_model: "Grown in similar climates and nearby (trained model)",
  dataset_model: "Soil pH & season (dataset model)",
  local_history: "Grown in your district",
  nearby_history: "Grown near you",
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

/** "about 1" -> "1 year", "1.5" -> "1.5 years", "3–5" -> "3–5 years" (the sentence already says "about"). */
function harvestYears(v: string) {
  const n = v.replace(/^about\s+/i, "").trim();
  return `${n} ${n === "1" ? "year" : "years"}`;
}

export default function CropRecommendation() {
  const { data: me } = useMe();
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms") });
  const [farmId, setFarmId] = useKept("crop.farmId", "");
  const [lat, setLat] = useKept("crop.lat", "");
  const [lon, setLon] = useKept("crop.lon", "");
  const [soil, setSoil] = useKept("crop.soil", "");
  const [irrigation, setIrrigation] = useKept("crop.irrigation", "");
  const [country, setCountry] = useKept("crop.country", me?.profile.country ?? "IN");
  const opts = useCountryOptions(country);
  const [state, setState] = useKept("crop.state", me?.profile.state ?? "");
  const [district, setDistrict] = useKept("crop.district", me?.profile.district ?? "");
  const [rain, setRain] = useKept("crop.rain", "");
  const [includePerennials, setIncludePerennials] = useKept("crop.includePerennials", false);
  const [result, setResult] = useKept<any>("crop.result", null);
  const [flags, setFlags] = useKept<Record<string, any>>("crop.flags", {});
  const [showModel, setShowModel] = useState(false);
  const [open, setOpen] = useState<any>(null);
  const [rankByWater, setRankByWater] = useKept("crop.rankByWater", false);
  const [gwRefresh, setGwRefresh] = useKept("crop.gwRefresh", 0);
  const { busy, error, run } = useAction();
  // Where the coordinates came from: "user" (pin, device location, typed numbers, a saved farm) is never overwritten; "place" (found from the district) may be refreshed.
  const [coordsFrom, setCoordsFrom] = useKept<"none" | "place" | "user">("crop.coordsFrom", "none");
  const [loading, setLoading] = useKept("crop.loading", false, { temporary: true });  // still true if you leave while it is working and come back
  const [placeTouched, setPlaceTouched] = useState(false);
  const [coordsNote, setCoordsNote] = useKept<string | null>("crop.coordsNote", null);
  const districts = useDistricts(country, state);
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
    const query = { lat: lat || undefined, lon: lon || undefined, country: country || undefined, soil_type: soil || undefined, irrigation_type: irrigation || undefined, state: state || undefined,
                    district: district || undefined, farm_id: farmId || undefined, annual_rain_mm: rain || undefined, include_perennials: includePerennials ? "true" : undefined };
    setLoading(true);
    const r = await run(() => api("/crop-recommendations", { query }));
    setLoading(false);
    if (r) {
      setResult(r);
      setFlags({});
      // The agent's review comes after the list is already on screen; it only adds notes and never changes the list.
      api("/crop-recommendations/review", { query }).then((v: any) => setFlags(Object.fromEntries((v?.flags ?? []).map((f: any) => [f.code, f])))).catch(() => {});
      setGwRefresh(0);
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
  const online = useOnline();
  const submit = async (e: React.FormEvent) => { e.preventDefault(); if (!online) return; await go(); };  // needs a signal: never faked offline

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

  // Groundwater (India only): fetched after the crop list is on screen, so the advice is never held up by the well lookup.
  const waterCrops = result?.region === "india"
    ? (result.top ?? []).filter((c: any) => c.cycle_rain_mm != null).map((c: any) => `${c.code}:${c.score}:${c.cycle_rain_mm}`).join(",") : "";
  const water = useQuery({
    queryKey: ["water-plan", farmId, result?.location?.lat, result?.location?.lon, waterCrops, gwRefresh],
    enabled: !!waterCrops,
    retry: false,
    gcTime: 30 * 60_000,
    queryFn: () => api("/groundwater/water-plan", {
      toast: false,
      query: { crops: waterCrops, farm_id: farmId || undefined, lat: farmId ? undefined : result.location.lat, lon: farmId ? undefined : result.location.lon,
               state: result.location.state || undefined, district: result.location.district || undefined, irrigation_type: irrigation || undefined,
               refresh: gwRefresh ? "true" : undefined },
    }),
  });
  // What markets in the farmer's state paid lately (India only), fetched after the list so it never holds the advice up.
  const priceCodes = result?.region === "india" && result.location?.state
    ? [...(result.top ?? []), ...(result.fruits ?? [])].map((c: any) => c.code).join(",") : "";
  const prices = useQuery({
    queryKey: ["crop-prices", priceCodes, result?.location?.state, result?.location?.district],
    enabled: !!priceCodes,
    retry: false,
    queryFn: () => api("/market/crop-prices", { toast: false, query: { codes: priceCodes, state: result.location.state, district: result.location.district || undefined,
      lat: result.location.lat ?? undefined, lon: result.location.lon ?? undefined } }),
  });
  const priceOf = (code: string) => (prices.data ? prices.data.prices[code] ?? null : undefined);  // undefined: not known yet
  const plan: any = water.data;
  const order: string[] = plan?.top ? [...plan.top, ...plan.others].map((x: any) => x.code) : [];
  const crops: any[] = result?.top ?? [];
  const shown = rankByWater && plan
    ? [...crops].sort((a, b) => (order.indexOf(a.code) + 1 || 999) - (order.indexOf(b.code) + 1 || 999)) : crops;

  return (
    <div className="space-y-4">
      <PageHeader title="Crop Advisor" subtitle="Crops that suit your location, from long-term climate, soil estimates and typical crop needs — anywhere in the world. It also uses what farmers near you already grow." />
      <Card title="Your location">
        <form onSubmit={submit} className="space-y-4">
          {!!farms.data?.items.length && (
            <Select label="Use one of my farms" value={farmId} onChange={(e) => pickFarm(e.target.value)} placeholder="Choose a farm (uses its soil test too)"
              options={farms.data.items.map((f: any) => ({ value: f.id, label: f.name }))} />
          )}
          <LocationPicker lat={lat} lon={lon} locator={locator} onChange={(a, b) => { setLat(a); setLon(b); setFarmId(""); setCoordsFrom("user"); setCoordsNote(null); }} />
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Country" value={country} onChange={(e) => { setPlaceTouched(true); changeCountry(e.target.value); }}
              options={opts.countries} placeholder="Not sure" hint={opts.zoneName ? `Choices below are typical for: ${opts.zoneName}.` : undefined} />
            {opts.states
              ? <Select label={opts.isIndia ? "State" : "State / province / region"} value={state} onChange={(e) => { setPlaceTouched(true); setState(e.target.value); setDistrict(""); }} options={withCurrent(opts.states, state)} placeholder="Not sure" />
              : <Input label="State / province / region" value={state} onChange={(e) => { setPlaceTouched(true); setState(e.target.value); }} hint="Used to find your location on the map." />}
            <Input label={opts.isIndia ? "District" : "District / county"} value={district} list="advisor-district-options"
              onChange={(e) => { setPlaceTouched(true); setDistrict(e.target.value); }}
              hint={opts.isIndia ? "Pick from the list or type it. The advice uses what farmers in your district grow." : "Pick from the list or type it. Used to find your location on the map."} />
            {<datalist id="advisor-district-options">{(districts.data?.districts ?? []).map((d) => <option key={d} value={d} />)}</datalist>}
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
                <span className="font-medium text-gray-800">Include fruit &amp; tree crops that take 2 or more years to the first harvest (e.g. mango, citrus, coconut)</span>
              </label>
              <p className="mt-0.5 text-[11px] text-gray-500 pl-5">
                Leave unchecked (default) to see only crops that give a harvest within about a year and a half.
              </p>
            </div>
          </div>
          {(finder.busy || coordsNote || finder.note) && (
            <p className="text-xs text-gray-600">
              {finder.busy ? "Finding this place on the map…" : coordsNote ? <>Location found from the place you chose ({coordsNote}). Drop a pin or use your location for a more exact result.</> : finder.note}
            </p>
          )}
          <ErrorNotice error={error} />
          <NeedsSignal what="The Crop Advisor" />
          <Button type="submit" busy={busy || loading} disabled={(!valid && !hasPlace) || !online}>Recommend crops</Button>
          {!valid && !hasPlace && <p className="text-xs text-gray-500">Use your location or drop a coordinate, or choose a country and a state or district.</p>}
          {(busy || loading) && <p className="text-xs text-gray-500">Fetching climate and soil data for this location — this can take a few seconds the first time.</p>}
        </form>
      </Card>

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
          {result.region === "world" && <Notice tone="info" title="Outside India: fewer signals">The models trained on Indian district data are not applied here. Results use long-term climate, satellite soil estimates, what is grown near you and typical crop needs, so treat them as a first filter and check with your local extension service.</Notice>}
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

          {result.region === "india" && waterCrops && (
            water.isLoading ? (
              <Card title={<span className="flex items-center gap-2"><Droplets className="h-5 w-5 text-sky-500" />Groundwater at this place</span>}>
                <p className="animate-pulse text-sm text-gray-600">Our groundwater agent is reading the nearest government (CGWB) wells for this place. The first check for a new place can take up to a minute.</p>
              </Card>
            ) : water.error ? (
              <Notice tone="warn" title="Groundwater could not be checked right now">The crop advice below does not include groundwater. Please try again in a few minutes.</Notice>
            ) : plan && (
              <GroundwaterPanel gw={plan.groundwater} refreshing={water.isFetching} onRefresh={() => setGwRefresh(Date.now())} />
            )
          )}
          {result.region === "world" && <Notice tone="info" title="Groundwater">Groundwater readings (CGWB / India-WRIS) are available for places in India only.</Notice>}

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

          {result.nearby && (
            <Card title={`What farmers grow within about ${result.nearby.km} km of you`}>
              <ul className="space-y-1.5 text-sm">{result.nearby.top_crops.map((c: any) => (
                <li key={c.code} className="flex justify-between gap-3"><span>{c.name}</span><span className="text-gray-600">{(c.area_share * 100).toFixed(c.area_share < 0.1 ? 1 : 0)}% of harvested land</span></li>
              ))}</ul>
              <p className="mt-2 text-xs text-gray-500">Estimated from national and regional statistics ({result.nearby.source}, CC BY 4.0, {result.nearby.years}): a guide to your region, not a survey of your village.</p>
            </Card>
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
          {plan && crops.length > 0 && (
            <>
              <div className="flex flex-wrap items-center justify-between gap-3 pt-2">
                <h2 className="font-display text-2xl text-[#14304a]">{rankByWater ? "Best crops for your water" : "Recommended crops"}</h2>
                <label className="flex cursor-pointer select-none items-center gap-2 rounded-full bg-white px-3 py-1.5 text-sm font-semibold text-[#14304a] shadow-sm">
                  <input type="checkbox" checked={rankByWater} onChange={(e) => setRankByWater(e.target.checked)} className="rounded border-gray-300 text-sky-600 focus:ring-sky-500" />
                  <Droplets className="h-4 w-4 text-sky-500" />Rank by my water
                </label>
              </div>
              {rankByWater && <p className="-mt-2 text-sm text-gray-600">Crops whose water need cannot be met by rain and groundwater here move down the list.</p>}
              <WaterSummary plan={plan} />
            </>
          )}
          {prices.data && crops.length > 0 && <p className="text-xs text-gray-600">Market prices are what was paid recently, not what you will get at harvest, and they do not change the ranking. A higher price does not mean more profit: yields and costs differ. Source: <a className="underline" href={prices.data.source_url} target="_blank" rel="noreferrer">{prices.data.source}</a>.</p>}
          {shown.map((c: any, i: number) => <CropCard key={c.code} price={priceOf(c.code)} c={c} rank={i + 1} onOpen={() => setOpen(c)} water={plan?.budgets?.[c.code]} acres={plan?.area_acres ?? null} flag={flags[c.code]} />)}
          {result.fruits?.length > 0 && (
            <>
              <h2 className="pt-2 text-lg font-bold">Fruit and nut crops that could also do well here</h2>
              <p className="-mt-2 text-sm text-gray-600">Fruit trees are ranked among themselves, because a fruit crop is rarely planted on as much land as wheat. They take years to pay back, so check demand and your water supply first.</p>
              {result.fruits.map((c: any) => <CropCard key={c.code} price={priceOf(c.code)} c={c} onOpen={() => setOpen(c)} flag={flags[c.code]} />)}
            </>
          )}
          {plan && <WaterMethod plan={plan} />}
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

function PriceLine({ price }: { price: any }) {
  if (price === null) return <p className="mt-2 text-sm text-gray-500">No market price from your state in the last 7 days.</p>;
  return (
    <p className="mt-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-950">
      <span className="font-semibold">Market price: {fmtINR(price.modal_price)} per quintal</span> for {price.commodity} at {price.market} ({price.district}
      {price.distance_km != null && `, about ${Math.round(price.distance_km)} km`}) on {fmtDate(price.date)}.
      {price.state_markets > 1 && <> Middle price across {price.state_markets} markets in your state: {fmtINR(price.state_median)}.</>}
    </p>
  );
}

function CropCard({ c, rank, onOpen, water, acres = null, flag = null, price }: { c: any; rank?: number; onOpen: () => void; water?: any; acres?: number | null; flag?: any; price?: any }) {
  return (
    <Card title={`${rank ? `${rank}. ` : ""}${c.name}`}
      actions={<div className="flex flex-wrap justify-end gap-1">{c.category && <Badge tone="blue">{c.category}</Badge>}<Badge tone={c.evidence === "strong" ? "green" : c.evidence === "moderate" ? "blue" : c.evidence === "mixed" ? "amber" : "gray"}>{c.evidence === "mixed" ? "signals disagree" : `${c.evidence} evidence`}</Badge><Badge tone={c.score >= 70 ? "green" : "amber"}>{c.score}% match</Badge>{c.trusted_list === true && <Badge tone="green">on state crop list</Badge>}</div>}>
      {(c.sow_month || c.local_seasons?.length) && (
        <p className="text-sm">
          {c.sow_month && (c.perennial
            ? <>Plant around <strong>{c.sow_month}</strong>{c.years_to_harvest && <>; first real harvest after about <strong>{harvestYears(c.years_to_harvest)}</strong></>}. </>
            : <>Sow around <strong>{c.sow_month}</strong>{c.harvest_month && <>, harvest around <strong>{c.harvest_month}</strong></>}{c.cycle_months && ` (${c.cycle_months} months)`}. </>)}
          {c.local_seasons?.length > 0 && <>Grown locally in: {c.local_seasons.join(", ")}. </>}
          {c.needs_irrigation && <strong className="text-amber-700">Needs irrigation.</strong>}
        </p>
      )}
      {price !== undefined && <PriceLine price={price} />}
      <div className="mt-2 grid gap-1.5 text-xs">{Object.entries(c.components).map(([k, v]) => (
        <div key={k} className="grid grid-cols-[13rem_1fr_2.5rem] items-center gap-2"><span className="text-gray-600">{COMPONENT_LABEL[k] ?? k}</span><Bar value={v as number} /><span className="text-right">{v as number}</span></div>
      ))}</div>
      {flag && (
        <div className="mt-3 flex gap-2 rounded-lg bg-amber-50 p-2 text-sm text-amber-950">
          <Flag size={16} className="mt-0.5 shrink-0" />
          <p><span className="font-semibold">Worth a second look ({flag.kind}).</span> {flag.note} <span className="text-xs text-amber-800">Noted by the AgriMind agent; the ranking is unchanged.</span></p>
        </div>
      )}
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
      {water && <WaterNote w={water} acres={acres} />}
      <div className="mt-3"><Button type="button" onClick={onOpen}>Full details &amp; story from ploughing to harvest</Button>{c.variety_count > 0 && <span className="ml-2 text-xs text-gray-600">{c.variety_count} varieties listed</span>}</div>
    </Card>
  );
}
