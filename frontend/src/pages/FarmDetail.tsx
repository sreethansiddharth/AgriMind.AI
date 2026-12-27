import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CloudRain, Droplets, Plus, RefreshCw, Thermometer, Wind } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import Calendar from "../components/Calendar";
import FarmLandCard from "../components/FarmLandCard";
import { QueuedNote, SavedNote, WriteHint } from "../components/SavedNote";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Tabs, Textarea, statusTone, useAction } from "../components/ui";
import { api } from "../lib/api";
import { submitOrQueue } from "../lib/offline/queue";
import { useOnline } from "../lib/offline/status";
import { confirmToast } from "../lib/toast";
import { useMe } from "../lib/auth";
import { localToday } from "../lib/calendar";
import { useI18n } from "../lib/i18n";
import { fmtDate, fmtMoney, label, today } from "../lib/util";
import { useCountryOptions } from "../lib/world";
import { FarmForm, UNITS, UpgradeAwareError } from "./Farms";

type Tab = "overview" | "weather" | "water" | "tasks" | "money" | "timeline" | "people" | "settings";

export default function FarmDetail() {
  const { farmId } = useParams();
  const [params, setParams] = useSearchParams();
  const { t } = useI18n();
  const q = useQuery({ queryKey: ["farm", farmId], queryFn: () => api(`/farms/${farmId}`) });
  if (q.isLoading) return <Spinner />;
  if (q.error && !q.data) return <ErrorNotice error={q.error} />;   // a failed refresh keeps showing what is there
  const farm = q.data;
  const can = (p: string) => farm.permissions.includes(p);
  const tabs: { id: Tab; label: string }[] = [
    { id: "overview", label: `${t("fields")} & ${t("crops")}` },
    { id: "weather", label: t("weather") },
    { id: "water", label: `${t("irrigation")} & ${t("soil")}` },
    { id: "tasks", label: t("calendar") },
    ...(can("finance.read") ? [{ id: "money" as Tab, label: t("finance") }] : []),
    { id: "timeline", label: t("timeline") },
    { id: "people", label: t("members") },
    ...(can("farm.update") ? [{ id: "settings" as Tab, label: "Settings" }] : []),
  ];
  const tab = (params.get("tab") as Tab) || "overview";
  return (
    <>
      <SavedNote query={q} />
      <PageHeader title={farm.name} subtitle={<>{[farm.village, farm.district, farm.state].filter(Boolean).join(", ")}{farm.total_area ? ` · ${farm.total_area} ${farm.area_unit}` : ""}{farm.my_role ? <> · <Badge>{farm.my_role}</Badge></> : null}{farm.organisation ? <> · Shared with {farm.organisation.name}</> : null}</>}
        actions={can("case.create") && <Link to={`/cases/new?farm=${farm.id}`}><Button>{t("new_case")}</Button></Link>} />
      <FarmLandCard farm={farm} />
      <Tabs tabs={tabs} value={tab} onChange={(id) => setParams({ tab: id })} />
      {tab === "overview" && <Overview farm={farm} />}
      {tab === "weather" && <WeatherTab farm={farm} />}
      {tab === "water" && <WaterTab farm={farm} />}
      {tab === "tasks" && <Calendar farm={farm} />}
      {tab === "money" && <MoneyTab farm={farm} />}
      {tab === "timeline" && <TimelineTab farm={farm} />}
      {tab === "people" && <PeopleTab farm={farm} />}
      {tab === "settings" && <SettingsTab farm={farm} />}
    </>
  );
}

function useCrops() {
  return useQuery({ queryKey: ["crops"], queryFn: () => api("/crops"), staleTime: 24 * 60 * 60_000 });
}

function Overview({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const can = (p: string) => farm.permissions.includes(p);
  const [addingField, setAddingField] = useState(false);
  const [cycleFor, setCycleFor] = useState<string | null>(null);
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["farm", farm.id] });
    qc.invalidateQueries({ queryKey: ["tasks", farm.id] });  // adding or changing a crop adds, moves or cancels calendar jobs
  };
  return (
    <div className="space-y-4">
      <WriteHint />
      {can("field.manage") && !addingField && <Button variant="secondary" needsSignal onClick={() => setAddingField(true)}><Plus className="h-4 w-4" />Add field</Button>}
      {addingField && <Card title="New field"><FieldForm farm={farm} onDone={() => { setAddingField(false); refresh(); }} /></Card>}
      {farm.fields.length === 0 && !addingField && <Empty title="No fields yet">Split your farm into fields (plots) so each crop can be tracked separately.</Empty>}
      {farm.fields.map((f: any) => {
        const cycles = farm.crop_cycles.filter((c: any) => c.field_id === f.id);
        return (
          <Card key={f.id} title={<>{f.name} <span className="text-sm font-normal text-gray-500">{f.area ? `${f.area} ${f.area_unit}` : ""}</span></>}
            actions={can("crop.manage") && <Button variant="ghost" needsSignal onClick={() => setCycleFor(f.id)}><Plus className="h-4 w-4" />Add crop</Button>}>
            <p className="mb-2 text-sm text-gray-600">Irrigation: {label(f.irrigation_method)} · Soil: {label(f.soil_type ?? farm.soil_type)}</p>
            {cycleFor === f.id && <div className="mb-4 rounded-lg border border-leaf-100 p-3"><CycleForm farm={farm} fieldId={f.id} onDone={() => { setCycleFor(null); refresh(); }} /></div>}
            {cycles.length === 0 ? <p className="text-sm text-gray-500">No crops recorded.</p> : (
              <ul className="divide-y">{cycles.map((c: any) => <CycleRow key={c.id} farm={farm} cycle={c} onChange={refresh} />)}</ul>
            )}
          </Card>
        );
      })}
    </div>
  );
}

function FieldForm({ farm, onDone }: { farm: any; onDone: () => void }) {
  const [f, setF] = useState({ name: "", area: "", area_unit: farm.area_unit, irrigation_method: farm.irrigation_type ?? "", soil_type: farm.soil_type ?? "", notes: "" });
  const { busy, error, run } = useAction();
  const opts = useCountryOptions(farm.country);
  const set = (k: string, v: string) => setF((s) => ({ ...s, [k]: v }));
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => {
      await api(`/farms/${farm.id}/fields`, { body: { ...f, area: f.area ? Number(f.area) : null, irrigation_method: f.irrigation_method || null, soil_type: f.soil_type || null, notes: f.notes || null } });
      onDone();
    }); }}>
      <Input label="Field name" required value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. North plot" />
      <div className="grid grid-cols-2 gap-3">
        <Input label="Area" type="number" step="0.01" min="0" value={f.area} onChange={(e) => set("area", e.target.value)} />
        <Select label="Unit" value={f.area_unit} onChange={(e) => set("area_unit", e.target.value)} options={UNITS} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Irrigation method" value={f.irrigation_method} onChange={(e) => set("irrigation_method", e.target.value)} options={opts.irrigation} placeholder="Not sure" />
        <Select label="Soil type" value={f.soil_type} onChange={(e) => set("soil_type", e.target.value)} options={opts.soils} placeholder="Not sure" />
      </div>
      <Textarea label="Notes" value={f.notes} onChange={(e) => set("notes", e.target.value)} />
      <UpgradeAwareError error={error} />
      <div className="flex gap-2"><Button type="submit" needsSignal busy={busy}>Save field</Button><Button type="button" variant="ghost" onClick={onDone}>Cancel</Button></div>
    </form>
  );
}

function CycleForm({ farm, fieldId, onDone }: { farm: any; fieldId: string; onDone: () => void }) {
  const crops = useCrops();
  const [f, setF] = useState({ crop_code: "", variety: "", season: "", sowing_date: "", status: "active" });
  const { busy, error, run } = useAction();
  const set = (k: string, v: string) => setF((s) => ({ ...s, [k]: v }));
  return (
    <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => {
      await api(`/farms/${farm.id}/crop-cycles`, { body: { field_id: fieldId, ...f, season: f.season || null, sowing_date: f.sowing_date || null, variety: f.variety || null } });
      onDone();
    }); }}>
      <SavedNote query={crops} />
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Crop" required value={f.crop_code} onChange={(e) => set("crop_code", e.target.value)} placeholder="Choose crop"
          options={(crops.data?.items ?? []).map((c: any) => ({ value: c.code, label: c.local_names?.hi ? `${c.name} (${c.local_names.hi})` : c.name }))} />
        <Input label="Variety" value={f.variety} onChange={(e) => set("variety", e.target.value)} />
        <Select label="Season" value={f.season} onChange={(e) => set("season", e.target.value)} placeholder="—" options={["kharif", "rabi", "zaid", "perennial"].map((s) => ({ value: s, label: label(s) }))} />
        <Input label="Sowing / transplanting date" type="date" max={f.status === "active" ? localToday() : undefined} value={f.sowing_date} onChange={(e) => set("sowing_date", e.target.value)} />
        <Select label="Status" value={f.status} onChange={(e) => set("status", e.target.value)} options={[{ value: "active", label: "Growing now" }, { value: "planned", label: "Planned" }]} />
      </div>
      <ErrorNotice error={error} />
      <div className="flex gap-2"><Button type="submit" needsSignal busy={busy}>Save crop</Button><Button type="button" variant="ghost" onClick={onDone}>Cancel</Button></div>
    </form>
  );
}

function CycleRow({ farm, cycle, onChange }: { farm: any; cycle: any; onChange: () => void }) {
  const [editing, setEditing] = useState<"harvest" | "sowing" | null>(null);
  const [sown, setSown] = useState("");
  const [h, setH] = useState({ harvest_date: localToday(), yield_quantity: "", yield_unit: "quintal" });
  const { busy, error, run } = useAction();
  const canChange = farm.permissions.includes("crop.manage") && (cycle.status === "planned" || cycle.status === "active");
  const patch = (body: object) => run(async () => {
    try {
      await api(`/farms/${farm.id}/crop-cycles/${cycle.id}`, { method: "PATCH", body });
      setEditing(null);
    } finally {
      onChange();  // after a failure too: the crop may have changed, or the server saved it and the reply was lost
    }
  });
  const markSown = () => {
    const now = localToday();
    // keep a sowing date that has arrived; a missing or future one means it was sown today
    patch(cycle.sowing_date && cycle.sowing_date <= now ? { status: "active" } : { status: "active", sowing_date: now });
  };
  const abandon = async () => {
    const ok = await confirmToast({ title: `Abandon ${cycle.crop_name}?`, description: "Its unfinished suggested jobs will be removed from the calendar.", confirmLabel: "Abandon crop", danger: true });
    if (ok) patch({ status: "abandoned" });
  };
  return (
    <li className="py-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <p className="font-medium">{cycle.crop_name}{cycle.variety ? ` · ${cycle.variety}` : ""} <Badge tone={statusTone(cycle.status)}>{label(cycle.status)}</Badge></p>
          <p className="text-sm text-gray-600">
            {cycle.sowing_date ? `Sown ${fmtDate(cycle.sowing_date)}` : "Sowing date not set"}
            {cycle.age_days != null && cycle.status === "active" ? ` · ${cycle.age_days} days · ${label(cycle.stage)}` : ""}
            {cycle.harvest_date ? ` · Harvested ${fmtDate(cycle.harvest_date)}` : ""}
            {cycle.yield_quantity != null ? ` · ${cycle.yield_quantity} ${cycle.yield_unit}` : ""}
          </p>
        </div>
        {canChange && !editing && (
          <div className="flex flex-wrap gap-1">
            {cycle.status === "planned" && <Button variant="ghost" needsSignal busy={busy} aria-label={`Mark ${cycle.crop_name} as sown`} onClick={markSown}>Mark as sown</Button>}
            {cycle.status === "active" && <Button variant="ghost" needsSignal onClick={() => setEditing("harvest")}>Record harvest</Button>}
            <Button variant="ghost" needsSignal aria-label={`Change sowing date of ${cycle.crop_name}`} onClick={() => { setSown(cycle.sowing_date ?? ""); setEditing("sowing"); }}>Change sowing date</Button>
            <Button variant="ghost" needsSignal busy={busy} aria-label={`Abandon crop ${cycle.crop_name}`} onClick={abandon}>Abandon crop</Button>
          </div>
        )}
      </div>
      {!editing && <ErrorNotice error={error} />}
      {editing === "sowing" && (
        <form className="mt-2 flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); patch({ sowing_date: sown }); }}>
          <div className="w-52"><Input label="Sowing / transplanting date" type="date" required max={cycle.status === "active" ? localToday() : undefined} value={sown} onChange={(e) => setSown(e.target.value)} /></div>
          <Button type="submit" busy={busy}>Save date</Button>
          <Button type="button" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button>
          <div className="w-full"><ErrorNotice error={error} /></div>
        </form>
      )}
      {editing === "harvest" && (
        <form className="mt-2 grid gap-2 sm:grid-cols-4" onSubmit={(e) => { e.preventDefault();
          patch({ status: "harvested", harvest_date: h.harvest_date, yield_quantity: h.yield_quantity ? Number(h.yield_quantity) : null, yield_unit: h.yield_quantity ? h.yield_unit : null });
        }}>
          <Input label="Harvest date" type="date" max={localToday()} value={h.harvest_date} onChange={(e) => setH({ ...h, harvest_date: e.target.value })} />
          <Input label="Yield" type="number" min="0" step="0.01" value={h.yield_quantity} onChange={(e) => setH({ ...h, yield_quantity: e.target.value })} />
          <Select label="Unit" value={h.yield_unit} onChange={(e) => setH({ ...h, yield_unit: e.target.value })} options={["kg", "quintal", "tonne"]} />
          <div className="flex items-end gap-2"><Button type="submit" busy={busy}>Save</Button><Button type="button" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button></div>
          <div className="sm:col-span-4"><ErrorNotice error={error} /></div>
        </form>
      )}
    </li>
  );
}

function WeatherTab({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const online = useOnline();
  const q = useQuery({ queryKey: ["weather", farm.id], queryFn: () => api(`/weather/farms/${farm.id}`), staleTime: 5 * 60_000 });
  const [refreshing, setRefreshing] = useState(false);
  const refresh = async () => {
    setRefreshing(true);
    try { qc.setQueryData(["weather", farm.id], await api(`/weather/farms/${farm.id}`, { query: { refresh: true } })); } finally { setRefreshing(false); }
  };
  if (q.isLoading) return <Spinner label="Getting weather…" />;
  if (q.error && !q.data) return <ErrorNotice error={q.error} />;
  const w = q.data;
  if (!w.available) {
    return <><SavedNote query={q} /><Notice tone="info" title="Weather not available">{w.message}{w.reason === "missing_location" && farm.permissions.includes("farm.update") && <> <Link to={`/farms/${farm.id}?tab=settings`} className="font-semibold underline">Add location</Link></>}</Notice></>;
  }
  const days = w.days as any[];
  const ack = async (id: string) => { await api(`/weather/alerts/${id}/acknowledge`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["weather", farm.id] }); };
  return (
    <div className="space-y-4">
      <SavedNote query={q} />
      {w.stale && <Notice tone="warn">Showing saved weather from {fmtDate(w.fetched_at, true)} — the weather service is not responding.</Notice>}
      {w.alerts.map((a: any) => (
        <Notice key={a.id} tone={a.severity === "warning" ? "error" : "warn"} title={a.title}>
          <p>{a.message}</p>
          <p className="mt-1 text-xs">Source: {a.source}</p>
          {!a.acknowledged_at ? <button className="mt-2 text-sm font-semibold underline disabled:opacity-50" disabled={!online} title={online ? undefined : "Needs a signal"} onClick={() => ack(a.id)}>Mark as seen</button> : <p className="mt-1 text-xs">Seen {fmtDate(a.acknowledged_at, true)}</p>}
        </Notice>
      ))}
      {w.current?.temperature_2m != null && (
        <Card title={<span className="flex items-center justify-between gap-2">Now
          <button type="button" onClick={refresh} disabled={refreshing || !online} title={online ? undefined : "Needs a signal"} className="flex items-center gap-1 rounded-lg border px-2 py-1 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-50"><RefreshCw className={`h-3.5 w-3.5 ${refreshing ? "animate-spin" : ""}`} />Refresh</button></span>}>
          <div className="flex flex-wrap gap-6 text-sm">
            <span className="flex items-center gap-1"><Thermometer className="h-4 w-4" />{w.current.temperature_2m}°C</span>
            <span className="flex items-center gap-1"><Droplets className="h-4 w-4" />{w.current.relative_humidity_2m}% humidity</span>
            <span className="flex items-center gap-1"><Wind className="h-4 w-4" />{w.current.wind_speed_10m} km/h</span>
            <span className="flex items-center gap-1"><CloudRain className="h-4 w-4" />{w.current.precipitation} mm</span>
          </div>
          {w.current_station ? (
            <p className="mt-2 text-xs text-gray-500">
              Measured at {w.current_station.name} airport weather station, {w.current_station.distance_km} km from your farm, at {fmtDate(w.current_station.observed_at, true)}.
              Temperature and wind are rounded by the station, and conditions at your field can differ slightly, especially wind and humidity.
            </p>
          ) : (
            <p className="mt-2 text-xs text-gray-500">
              No weather station within 60 km, so this is a computer-model estimate for {w.current.time ? String(w.current.time).replace("T", " ") : "now"} ({w.timezone ?? "local time"})
              {w.grid_point?.elevation_m != null && <> for a point about {Math.round(w.grid_point.elevation_m)} m above sea level near your farm</>}.
              A phone app or nearby station can differ by a few degrees and in whether a shower reached your field.
            </p>
          )}
          {!w.current_station && w.current_spread?.relative_humidity_2m && (
            <p className="mt-1 text-xs text-gray-500">
              These figures are the middle value of {w.current_spread.relative_humidity_2m[2]} weather models, which disagree with each other: temperature {w.current_spread.temperature_2m[0]}–{w.current_spread.temperature_2m[1]}°C,
              humidity {w.current_spread.relative_humidity_2m[0]}–{w.current_spread.relative_humidity_2m[1]}%, wind {w.current_spread.wind_speed_10m[0]}–{w.current_spread.wind_speed_10m[1]} km/h.
            </p>
          )}
        </Card>
      )}
      {w.crop_context?.length > 0 && <Card title="What this means for your crops"><ul className="list-disc space-y-1 pl-5 text-sm">{w.crop_context.map((c: string, i: number) => <li key={i}>{c}</li>)}</ul></Card>}
      <Card title="Past 7 days and next 7 days">
        <div className="overflow-x-auto">
          <table className="min-w-full text-sm">
            <thead><tr className="text-left text-gray-500"><th className="py-1 pr-3">Date</th><th className="pr-3">Type</th><th className="pr-3">Max/Min °C</th><th className="pr-3">Rain mm</th><th className="pr-3">Rain chance</th><th className="pr-3">Wind km/h</th><th>Crop water use (ET₀) mm</th></tr></thead>
            <tbody>{days.map((d) => (
              <tr key={d.date} className={`border-t ${d.kind === "forecast" ? "" : "text-gray-500"}`}>
                <td className="py-1.5 pr-3 whitespace-nowrap">{fmtDate(d.date)}</td>
                <td className="pr-3"><Badge tone={d.kind === "forecast" ? "blue" : "gray"}>{d.kind === "forecast" ? "Forecast" : "Observed"}</Badge></td>
                <td className="pr-3">{d.temperature_2m_max ?? "—"} / {d.temperature_2m_min ?? "—"}</td>
                <td className="pr-3">{d.precipitation_sum ?? "—"}</td>
                <td className="pr-3">{d.precipitation_probability_max != null ? `${d.precipitation_probability_max}%` : "—"}</td>
                <td className="pr-3">{d.wind_speed_10m_max ?? "—"}</td>
                <td>{d.et0_fao_evapotranspiration ?? "—"}</td>
              </tr>
            ))}</tbody>
          </table>
        </div>
        {w.forecast_blend && <p className="mt-3 rounded-lg bg-leaf-50 p-2 text-xs text-gray-700">{w.forecast_blend.note}</p>}
        <p className="mt-3 text-xs text-gray-500">{w.source.attribution}. {w.source.note} Updated {fmtDate(w.fetched_at, true)}.</p>
      </Card>
    </div>
  );
}

function WaterTab({ farm }: { farm: any }) {
  const [fieldId, setFieldId] = useState<string>(farm.fields[0]?.id ?? "");
  if (!farm.fields.length) return <Empty title="Add a field first">Irrigation and soil information is kept per field.</Empty>;
  return (
    <div className="space-y-4">
      <Select label="Field" value={fieldId} onChange={(e) => setFieldId(e.target.value)} options={farm.fields.map((f: any) => ({ value: f.id, label: f.name }))} />
      {fieldId && <IrrigationPanel key={`i-${fieldId}`} farm={farm} fieldId={fieldId} />}
      {fieldId && <SoilPanel key={`s-${fieldId}`} farm={farm} fieldId={fieldId} />}
    </div>
  );
}

function IrrigationPanel({ farm, fieldId }: { farm: any; fieldId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["irrigation", fieldId], queryFn: () => api(`/irrigation/fields/${fieldId}`) });
  const advise = useAction();
  const rec = useAction();
  const [r, setR] = useState({ irrigated_on: today(), amount_mm: "", duration_minutes: "", notes: "" });
  const [queued, setQueued] = useState(false);
  const refresh = () => qc.invalidateQueries({ queryKey: ["irrigation", fieldId] });
  const latest = q.data?.latest;
  const decisionText: Record<string, string> = { irrigate: "Irrigation likely needed", hold: "No irrigation needed yet", insufficient_data: "More information needed", not_applicable: "Not applicable" };
  return (
    <Card title="Irrigation advice" actions={<Button variant="secondary" needsSignal busy={advise.busy} onClick={() => advise.run(async () => { await api(`/irrigation/fields/${fieldId}/recommendation`, { method: "POST" }); refresh(); })}>Check now</Button>}>
      <SavedNote query={q} />
      <UpgradeAwareError error={advise.error} />
      {q.isLoading ? <Spinner /> : q.error && !q.data ? <ErrorNotice error={q.error} /> : latest ? (
        <div className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone={statusTone(latest.decision)}>{decisionText[latest.decision]}</Badge>
            <Badge tone={latest.confidence === "high" ? "green" : latest.confidence === "medium" ? "amber" : "gray"}>Confidence: {latest.confidence}</Badge>
            {latest.amount_mm != null && <Badge tone="blue">About {latest.amount_mm} mm</Badge>}
          </div>
          <ul className="list-disc space-y-1 pl-5 text-sm text-gray-800">{latest.explanation.map((e: string, i: number) => <li key={i}>{e}</li>)}</ul>
          {latest.missing_inputs.length > 0 && <p className="text-sm text-amber-800">Missing: {latest.missing_inputs.map(label).join(", ")}</p>}
          <p className="text-xs text-gray-500">Method {latest.method_version} · {fmtDate(latest.generated_at, true)}</p>
        </div>
      ) : <p className="text-sm text-gray-600">Press “Check now” to get advice using the crop stage and local weather.</p>}

      {farm.permissions.includes("irrigation.manage") && (
        <form className="mt-5 grid gap-2 border-t pt-4 sm:grid-cols-5" onSubmit={(e) => { e.preventDefault(); rec.run(async () => {
          const body = { irrigated_on: r.irrigated_on, amount_mm: r.amount_mm ? Number(r.amount_mm) : null, duration_minutes: r.duration_minutes ? Number(r.duration_minutes) : null, notes: r.notes || null, recommendation_id: latest?.id ?? null };
          const out = await submitOrQueue("irrigation", { fieldId, body }, `Irrigation record, ${fmtDate(r.irrigated_on)}`,
            (key) => api(`/irrigation/fields/${fieldId}/records`, { body, idempotencyKey: key }));
          setR({ irrigated_on: today(), amount_mm: "", duration_minutes: "", notes: "" });
          setQueued(out.queued);
          if (!out.queued) refresh();
        }); }}>
          <p className="text-sm font-semibold sm:col-span-5">Record an irrigation (improves future advice)</p>
          <Input label="Date" type="date" max={today()} value={r.irrigated_on} onChange={(e) => { setQueued(false); setR({ ...r, irrigated_on: e.target.value }); }} />
          <Input label="Amount (mm)" type="number" min="0" value={r.amount_mm} onChange={(e) => setR({ ...r, amount_mm: e.target.value })} />
          <Input label="Duration (min)" type="number" min="0" value={r.duration_minutes} onChange={(e) => setR({ ...r, duration_minutes: e.target.value })} />
          <Input label="Notes" value={r.notes} onChange={(e) => setR({ ...r, notes: e.target.value })} />
          <div className="flex items-end"><Button type="submit" busy={rec.busy}>Save</Button></div>
          <div className="sm:col-span-5"><ErrorNotice error={rec.error} /><QueuedNote show={queued} /></div>
        </form>
      )}
      {q.data?.records?.length > 0 && (
        <ul className="mt-3 divide-y text-sm">{q.data.records.map((x: any) => <li key={x.id} className="py-1.5">{fmtDate(x.irrigated_on)} — {x.amount_mm != null ? `${x.amount_mm} mm` : x.duration_minutes != null ? `${x.duration_minutes} min` : "amount not recorded"} {x.method ? `(${x.method})` : ""}</li>)}</ul>
      )}
    </Card>
  );
}

const SOIL_FIELDS: [string, string][] = [["ph", "pH"], ["ec_ds_m", "EC (dS/m)"], ["organic_carbon_pct", "Organic carbon (%)"], ["nitrogen_kg_ha", "Nitrogen N (kg/ha)"],
  ["phosphorus_kg_ha", "Phosphorus P (kg/ha)"], ["potassium_kg_ha", "Potassium K (kg/ha)"], ["sulphur_ppm", "Sulphur (ppm)"], ["zinc_ppm", "Zinc (ppm)"], ["iron_ppm", "Iron (ppm)"], ["boron_ppm", "Boron (ppm)"]];

const soilTone = (i: { parameter: string; rating: string }) =>
  ["low", "deficient", "strongly_acidic", "strongly_alkaline", "caution"].includes(i.rating) || (i.parameter.startsWith("Electrical") && i.rating === "high")
    ? "amber" : "green";

function SoilPanel({ farm, fieldId }: { farm: any; fieldId: string }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["soil", fieldId], queryFn: () => api("/soil-tests", { query: { field_id: fieldId } }) });
  const [adding, setAdding] = useState(false);
  const [queued, setQueued] = useState(false);
  const [f, setF] = useState<Record<string, string>>({ sample_date: today(), lab_name: "", source: "soil_health_card" });
  const { busy, error, run } = useAction();
  return (
    <Card title="Soil tests" actions={farm.permissions.includes("soil.manage") && !adding && <Button variant="secondary" onClick={() => setAdding(true)}><Plus className="h-4 w-4" />Add result</Button>}>
      <SavedNote query={q} />
      <p className="mb-3 text-xs text-gray-500">{q.data?.note}</p>
      <QueuedNote show={queued} />
      {adding && (
        <form className="mb-4 space-y-3 rounded-lg border border-leaf-100 p-3" onSubmit={(e) => { e.preventDefault(); run(async () => {
          const body: Record<string, unknown> = { field_id: fieldId, sample_date: f.sample_date, lab_name: f.lab_name || null, source: f.source };
          SOIL_FIELDS.forEach(([k]) => { if (f[k]) body[k] = Number(f[k]); });
          const out = await submitOrQueue("soil_test", { body }, `Soil test, ${fmtDate(f.sample_date)}`, (key) => api("/soil-tests", { body, idempotencyKey: key }));
          setAdding(false); setQueued(out.queued);
          setF({ sample_date: today(), lab_name: "", source: "soil_health_card" });
          if (!out.queued) qc.invalidateQueries({ queryKey: ["soil", fieldId] });
        }); }}>
          <div className="grid gap-3 sm:grid-cols-3">
            <Input label="Sample date" type="date" max={today()} value={f.sample_date} onChange={(e) => setF({ ...f, sample_date: e.target.value })} required />
            <Input label="Laboratory" value={f.lab_name} onChange={(e) => setF({ ...f, lab_name: e.target.value })} />
            <Select label="Source" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })} options={[{ value: "soil_health_card", label: "Soil Health Card" }, { value: "manual", label: "Lab report (typed)" }]} />
            {SOIL_FIELDS.map(([k, l]) => <Input key={k} label={l} type="number" step="any" min="0" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} />)}
          </div>
          <ErrorNotice error={error} />
          <div className="flex gap-2"><Button type="submit" busy={busy}>Save</Button><Button type="button" variant="ghost" onClick={() => setAdding(false)}>Cancel</Button></div>
        </form>
      )}
      {q.isLoading ? <Spinner /> : q.error && !q.data ? <ErrorNotice error={q.error} /> : q.data.items.length === 0 ? <p className="text-sm text-gray-600">No soil tests yet. Your nearest soil-testing lab or KVK can test a sample (see Help & Experts).</p> : (
        <div className="space-y-4">
          {Object.keys(q.data.trend).length > 0 && (
            <div className="rounded-lg bg-leaf-50 p-3 text-sm"><p className="font-semibold">Change since first test</p>
              {Object.entries(q.data.trend).map(([k, v]: any) => <p key={k}>{label(k)}: {v.from} → {v.to} ({v.change > 0 ? "+" : ""}{v.change})</p>)}</div>
          )}
          {q.data.items.map((t: any) => (
            <div key={t.id} className="rounded-lg border border-gray-100 p-3">
              <p className="font-medium">{fmtDate(t.sample_date)} {t.lab_name ? `· ${t.lab_name}` : ""}</p>
              <ul className="mt-2 space-y-1 text-sm">{t.interpretation.map((i: any) => (
                <li key={i.parameter}><span className="font-medium">{i.parameter}: {i.value} {i.unit}</span> <Badge tone={soilTone(i)}>{label(i.rating)}</Badge> <span className="text-gray-600">— {i.meaning}</span></li>
              ))}</ul>
              <p className="mt-2 text-xs text-gray-500">{t.interpretation_source}</p>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

function MoneyTab({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["finance", farm.id], queryFn: () => api(`/farms/${farm.id}/finance`) });
  const [f, setF] = useState({ kind: "expense", category: "seeds", amount: "", record_date: today(), crop_cycle_id: "", description: "" });
  const [queued, setQueued] = useState(false);
  const { busy, error, run } = useAction();
  if (q.isLoading) return <Spinner />;
  if (q.error && !q.data) return <ErrorNotice error={q.error} />;
  const d = q.data;
  const cats = d.categories[f.kind];
  const money = (n: number, currency = d.currency ?? "INR") => fmtMoney(n, currency);
  return (
    <div className="space-y-4">
      <SavedNote query={q} />
      <div className="grid grid-cols-3 gap-3 text-center">
        <Card><p className="text-xs text-gray-500">Income</p><p className="text-lg font-bold text-leaf-700">{money(d.summary.income)}</p></Card>
        <Card><p className="text-xs text-gray-500">Expenses</p><p className="text-lg font-bold text-red-700">{money(d.summary.expense)}</p></Card>
        <Card><p className="text-xs text-gray-500">Gross margin</p><p className="text-lg font-bold">{money(d.summary.gross_margin)}</p></Card>
      </div>
      <p className="text-xs text-gray-500">{d.summary.basis}{d.other_currency_records > 0 && ` ${d.other_currency_records} record(s) saved in another currency are listed below but not added to these totals.`}</p>
      {farm.permissions.includes("finance.manage") && (
        <Card title="Add a record">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run(async () => {
            const body = { ...f, amount: Number(f.amount), crop_cycle_id: f.crop_cycle_id || null, description: f.description || null };
            const out = await submitOrQueue("finance", { farmId: farm.id, body }, `${f.kind === "income" ? "Income" : "Expense"} of ${money(Number(f.amount))}, ${fmtDate(f.record_date)}`,
              (key) => api(`/farms/${farm.id}/finance`, { body, idempotencyKey: key }));
            setF({ ...f, amount: "", description: "" }); setQueued(out.queued);
            if (!out.queued) qc.invalidateQueries({ queryKey: ["finance", farm.id] });
          }); }}>
            <Select label="Type" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value, category: d.categories[e.target.value][0] })} options={[{ value: "expense", label: "Expense" }, { value: "income", label: "Income" }]} />
            <Select label="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} options={cats.map((c: string) => ({ value: c, label: label(c) }))} />
            <Input label={`Amount (${d.currency === "INR" || !d.currency ? "₹" : d.currency})`} type="number" min="0.01" step="0.01" required value={f.amount} onChange={(e) => setF({ ...f, amount: e.target.value })} />
            <Input label="Date" type="date" value={f.record_date} onChange={(e) => setF({ ...f, record_date: e.target.value })} />
            <Select label="Crop" value={f.crop_cycle_id} onChange={(e) => setF({ ...f, crop_cycle_id: e.target.value })} placeholder="Not linked"
              options={farm.crop_cycles.map((c: any) => ({ value: c.id, label: `${c.crop_name} (${c.sowing_date ?? c.status})` }))} />
            <Input label="Note" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} />
            <div className="sm:col-span-3"><UpgradeAwareError error={error} /><QueuedNote show={queued} /></div>
            <div><Button type="submit" busy={busy}>Save</Button></div>
          </form>
        </Card>
      )}
      <Card title="Records">
        {d.items.length === 0 ? <p className="text-sm text-gray-600">No records yet.</p> : (
          <ul className="divide-y text-sm">{d.items.map((r: any) => (
            <li key={r.id} className="flex justify-between py-2"><span>{fmtDate(r.record_date)} · {label(r.category)}{r.description ? ` — ${r.description}` : ""}</span>
              <span className={r.kind === "income" ? "font-semibold text-leaf-700" : "font-semibold text-red-700"}>{r.kind === "income" ? "+" : "−"}{money(r.amount, r.currency)}</span></li>
          ))}</ul>
        )}
      </Card>
    </div>
  );
}

function TimelineTab({ farm }: { farm: any }) {
  const q = useQuery({ queryKey: ["timeline", farm.id], queryFn: () => api(`/farms/${farm.id}/timeline`) });
  if (q.isLoading) return <Spinner />;
  if (q.error && !q.data) return <ErrorNotice error={q.error} />;
  if (!q.data.items.length) return <><SavedNote query={q} /><Empty title="Nothing recorded yet">Planting, irrigation, plant cases, expert advice and harvests will appear here.</Empty></>;
  return (
    <Card>
      <SavedNote query={q} />
      <ol className="relative ml-2 border-l border-leaf-200">
        {q.data.items.map((e: any) => (
          <li key={e.id} className="mb-4 ml-4">
            <span className="absolute -left-1.5 mt-1.5 h-3 w-3 rounded-full bg-leaf-500" />
            <p className="text-xs text-gray-500">{fmtDate(e.occurred_at, true)} · {label(e.kind)}</p>
            <p className="font-medium">{e.ref_type === "disease_case" ? <Link className="hover:underline" to={`/cases/${e.ref_id}`}>{e.title}</Link> : e.title}</p>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function PeopleTab({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["members", farm.id], queryFn: () => api(`/farms/${farm.id}/members`) });
  const [f, setF] = useState({ email: "", role: "worker" });
  const [msg, setMsg] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  const canManage = farm.permissions.includes("farm.members");
  const remove = async (id: string) => { await api(`/farms/${farm.id}/members/${id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["members", farm.id] }); };
  return (
    <div className="space-y-4">
      <SavedNote query={q} />
      {canManage && (
        <Card title="Add a person">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run(async () => {
            const r = await api(`/farms/${farm.id}/members`, { body: f }); setMsg(r.message); setF({ email: "", role: "worker" }); qc.invalidateQueries({ queryKey: ["members", farm.id] });
          }); }}>
            <Input label="Their AgriMind email" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
            <Select label="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} options={[
              { value: "manager", label: "Manager — runs the farm, sees money" }, { value: "worker", label: "Worker — tasks and field work only" }, { value: "viewer", label: "Viewer — read only" }]} />
            <div className="flex items-end"><Button type="submit" needsSignal busy={busy}>Add</Button></div>
            <div className="sm:col-span-3">{msg && <Notice tone="success">{msg}</Notice>}<UpgradeAwareError error={error} /></div>
          </form>
        </Card>
      )}
      <Card title="People with access">
        {q.isLoading ? <Spinner /> : q.error && !q.data ? <ErrorNotice error={q.error} /> : (
          <ul className="divide-y">{q.data.items.map((m: any) => (
            <li key={m.id} className="flex items-center justify-between py-2"><div translate="no"><p className="font-medium">{m.display_name}</p><p className="text-xs text-gray-500">{m.email}</p></div>
              <div className="flex items-center gap-2"><Badge>{m.role}</Badge>{canManage && m.role !== "owner" && <Button variant="ghost" needsSignal onClick={() => remove(m.id)}>Remove</Button>}</div></li>
          ))}</ul>
        )}
      </Card>
    </div>
  );
}

function SettingsTab({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const isOwner = farm.permissions.includes("farm.delete");
  const link = useAction();
  const del = useAction();
  const [org, setOrg] = useState(farm.organisation_id ?? "");
  const activeOrgs = (me?.organisations ?? []).filter((o) => o.status === "active");
  return (
    <div className="space-y-4">
      <WriteHint />
      <Card title="Farm details"><FarmForm initial={farm} onSaved={() => qc.invalidateQueries({ queryKey: ["farm", farm.id] })} submitLabel="Save changes" /></Card>
      {isOwner && (
        <Card title="Share with an organisation (FPO / cooperative)">
          <p className="mb-3 text-sm text-gray-600">Organisation staff will be able to see this farm, its crops and plant cases to support you. They cannot see your money records unless they are organisation admins. You can stop sharing at any time.</p>
          <div className="flex flex-wrap items-end gap-2">
            <div className="min-w-[240px] flex-1"><Select label="Organisation" value={org} onChange={(e) => setOrg(e.target.value)} placeholder="Not shared" options={activeOrgs.map((o) => ({ value: o.id, label: o.name }))} /></div>
            <Button needsSignal busy={link.busy} onClick={() => link.run(async () => { await api(`/farms/${farm.id}/organisation`, { body: { organisation_id: org || null } }); qc.invalidateQueries({ queryKey: ["farm", farm.id] }); })}>Save</Button>
          </div>
          <ErrorNotice error={link.error} />
        </Card>
      )}
      {isOwner && (
        <Card title="Delete farm">
          <p className="mb-3 text-sm text-gray-600">The farm will be hidden from everyone. Contact support within 30 days to restore it.</p>
          <ErrorNotice error={del.error} />
          <Button variant="danger" needsSignal busy={del.busy} onClick={async () => (await confirmToast({ title: `Delete ${farm.name}?`, description: "The farm will be hidden from everyone. Contact support within 30 days to restore it.", confirmLabel: "Delete farm", danger: true })) && del.run(async () => { await api(`/farms/${farm.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["farms"] }); nav("/farms"); })}>Delete farm</Button>
        </Card>
      )}
    </div>
  );
}
