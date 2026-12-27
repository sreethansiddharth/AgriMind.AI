import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Sparkles, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useKept } from "../lib/kept";
import { Link } from "react-router-dom";
// import SoilCardReader, { type CardResult } from "../components/SoilCardReader";  // photo reader commented out, see below
import { QueuedNote, SavedNote } from "../components/SavedNote";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Textarea, useAction } from "../components/ui";
import { api } from "../lib/api";
import { submitOrQueue } from "../lib/offline/queue";
import { useOnline } from "../lib/offline/status";
import { confirmToast } from "../lib/toast";
import { fmtDate, label, today } from "../lib/util";
import { useCountryOptions } from "../lib/world";

// [key, label, unit, hint]. Units follow the Indian Soil Health Card; ppm = mg/kg.
const GROUPS: { title: string; hint?: string; fields: [string, string, string, string][] }[] = [
  { title: "Main readings", fields: [
    ["ph", "pH", "", "Most soils are 5.5 – 8.5. Below 6.5 acidic, above 7.5 alkaline."],
    ["ec_ds_m", "Salts (EC)", "dS/m", "Below 1 is normal; above 3 harms most crops."],
    ["organic_carbon_pct", "Organic carbon", "%", "Below 0.5 is low."],
  ] },
  { title: "Main nutrients", hint: "Available nutrients as reported on a Soil Health Card.", fields: [
    ["nitrogen_kg_ha", "Nitrogen (N)", "kg/ha", "Below 280 is low."],
    ["phosphorus_kg_ha", "Phosphorus (P)", "kg/ha", "Below 10 is low."],
    ["potassium_kg_ha", "Potassium (K)", "kg/ha", "Below 108 is low."],
  ] },
  { title: "Secondary and trace nutrients", fields: [
    ["sulphur_ppm", "Sulphur (S)", "ppm", "Below 10 is low."],
    ["zinc_ppm", "Zinc (Zn)", "ppm", "Below 0.6 is low."],
    ["iron_ppm", "Iron (Fe)", "ppm", "Below 4.5 is low."],
    ["manganese_ppm", "Manganese (Mn)", "ppm", "Below 2 is low."],
    ["copper_ppm", "Copper (Cu)", "ppm", "Below 0.2 is low."],
    ["boron_ppm", "Boron (B)", "ppm", "Below 0.5 is low."],
  ] },
];
const ALL_KEYS = GROUPS.flatMap((g) => g.fields.map((f) => f[0]));
type Mark = { reason?: string; typed?: string; dropped?: boolean; kept?: boolean };
const FROM_PHOTO = "From photo, check";
const markText = (m?: Mark) => m ? `${m.dropped ? (m.kept ? `Not read from the photo; your typed value is kept: ${m.reason}` : `Not filled in, please type it: ${m.reason}`) : m.reason ? `${FROM_PHOTO}: ${m.reason}` : FROM_PHOTO}${m.typed ? ` (you had typed ${m.typed})` : ""}` : "";
const tone = (i: { parameter: string; rating: string }) =>
  ["low", "deficient", "strongly_acidic", "strongly_alkaline", "caution"].includes(i.rating) || (i.parameter.startsWith("Electrical") && i.rating === "high") ? "amber" : "green";

const MARK_CLS = "!border-sky-500 !bg-sky-50";
const FLAG_CLS = "!border-amber-500 !bg-amber-50";
function MarkNote({ m }: { m: Mark }) {
  return <span className={`mb-1 block font-semibold ${m.reason ? "text-amber-800" : "text-sky-800"}`}>{markText(m)}</span>;
}

export default function SoilTest() {
  const qc = useQueryClient();
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms"), refetchOnMount: "always" });
  const [farmId, setFarmId] = useKept("soil.farmId", "");
  const farmRow = (farms.data?.items ?? []).find((f: any) => f.id === farmId) ?? farms.data?.items?.[0];
  const farm = useQuery({ queryKey: ["farm", farmRow?.id], queryFn: () => api(`/farms/${farmRow.id}`), enabled: !!farmRow });
  const [fieldId, setFieldId] = useKept("soil.fieldId", "");
  const fields: any[] = farm.data?.fields ?? [];
  const field = fields.find((f) => f.id === fieldId) ?? fields[0];
  const tests = useQuery({ queryKey: ["soil", field?.id], queryFn: () => api("/soil-tests", { query: { field_id: field.id } }), enabled: !!field });
  const opts = useCountryOptions(farm.data?.country ?? farmRow?.country ?? "IN");
  const canEdit = !!farm.data?.permissions?.includes("soil.manage");
  const [f, setF] = useKept<Record<string, string>>("soil.f", { sample_date: today(), lab_name: "", source: "soil_health_card", soil_texture: "", notes: "" });
  const save = useAction();
  const del = useAction();
  const [saved, setSaved] = useState(false);
  const [queued, setQueued] = useState(false);
  const online = useOnline();
  // Boxes filled from a card photo, until the farmer edits them: key -> why it needs a second look, or what was typed before.
  const [marks, setMarks] = useKept<Record<string, Mark>>("soil.marks", {});
  const filled = ALL_KEYS.filter((k) => f[k] !== undefined && f[k] !== "").length;
  // The newest form and marks, for a photo read that finishes later. `touched` holds boxes the farmer changed since the read began: they win.
  const fRef = useRef(f); fRef.current = f;
  const marksRef = useRef(marks); marksRef.current = marks;
  const touched = useRef<Set<string>>(new Set());
  const [, setEpoch] = useState(0);  // [epoch, setEpoch] when the photo reader is back  // moves on when a running read must be thrown away (Save, another field)
  const setBox = (k: string, v: string) => {
    touched.current.add(k);
    setF({ ...fRef.current, [k]: v });
    if (marksRef.current[k]) { const { [k]: _gone, ...rest } = marksRef.current; setMarks(rest); }
  };
  /* Used only by the photo reader, which is commented out below.
  const fromCard = (r: CardResult): { filled: number; typing: number } => {
    const cur = fRef.current, cm = marksRef.current, skip = touched.current;
    const next: Record<string, string> = { ...cur };
    // `source` is left alone: it already starts as Soil Health Card, and a farmer who changed it meant to.
    const nm: Record<string, Mark> = {};
    ALL_KEYS.forEach((k) => {
      if (skip.has(k)) return;
      const had = cur[k] !== undefined && cur[k] !== "" ? cur[k] : undefined;
      const typedBefore = had !== undefined && (!cm[k] || cm[k].kept) ? had : undefined;  // only what the farmer typed, never an earlier photo value
      if (r.values[k] !== undefined) {
        next[k] = String(r.values[k]);
        nm[k] = { reason: r.flags[k], typed: typedBefore !== undefined && Number(typedBefore) !== r.values[k] ? typedBefore : undefined };
      } else if (r.flags[k] && !(cm[k] && !cm[k].dropped)) {
        nm[k] = { reason: r.flags[k], dropped: true, kept: typedBefore !== undefined };
      }
    });
    if (!skip.has("sample_date") && r.sample_date && /^\d{4}-\d{2}-\d{2}$/.test(r.sample_date) && r.sample_date <= today()) {
      nm.sample_date = { typed: cur.sample_date && cur.sample_date !== today() && !cm.sample_date && cur.sample_date !== r.sample_date ? cur.sample_date : undefined };
      next.sample_date = r.sample_date;
    }
    if (!skip.has("lab_name") && r.lab_name) {
      nm.lab_name = { typed: cur.lab_name && !cm.lab_name && cur.lab_name !== r.lab_name ? cur.lab_name : undefined };
      next.lab_name = r.lab_name;
    }
    if (!skip.has("soil_texture") && r.soil_texture && opts.soils.some((o: any) => (typeof o === "string" ? o : o.value) === r.soil_texture)) {
      const name = (code: string) => { const o = opts.soils.find((x: any) => (typeof x === "string" ? x : x.value) === code); return o ? (typeof o === "string" ? o : o.label) : code; };
      nm.soil_texture = { typed: cur.soil_texture && !cm.soil_texture && cur.soil_texture !== r.soil_texture ? name(cur.soil_texture) : undefined };
      next.soil_texture = r.soil_texture;
    }
    setF(next);
    setMarks({ ...cm, ...nm });
    setSaved(false);
    const marked = ALL_KEYS.filter((k) => nm[k]);
    return { filled: marked.filter((k) => !nm[k].dropped).length, typing: marked.filter((k) => nm[k].dropped && !nm[k].kept).length };
  };
  */
  // Another farm: what came from the photo goes with its marks, so no unmarked photo value stays. Typed values stay.
  const dropPhotoValues = () => {
    const cm = marksRef.current;
    const next: Record<string, string> = { ...fRef.current };
    Object.entries(cm).forEach(([k, m]) => {
      if (m.dropped) return;
      if (k === "sample_date") next[k] = today();
      else next[k] = "";
    });
    setF(next);
    setMarks({});
    touched.current = new Set();
  };
  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(false); setQueued(false);
    save.run(async () => {
      let fid: string = field?.id;
      if (!fid) {
        // Results are stored per field; a farm with none gets one covering the whole farm so the farmer never has to set that up first.
        const nf = await api(`/farms/${farm.data.id}/fields`, { body: { name: "Whole farm" } });
        fid = nf.id;
        setFieldId(fid);
        await qc.invalidateQueries({ queryKey: ["farm", farmRow.id] });
      }
      const body: Record<string, unknown> = { field_id: fid, sample_date: f.sample_date, lab_name: f.lab_name || null, source: f.source, soil_texture: f.soil_texture || null, notes: f.notes || null };
      ALL_KEYS.forEach((k) => { if (f[k] !== undefined && f[k] !== "") body[k] = Number(f[k]); });
      const out = await submitOrQueue("soil_test", { body }, `Soil test, ${fmtDate(f.sample_date)}`, (key) => api("/soil-tests", { body, idempotencyKey: key }));
      setF({ sample_date: today(), lab_name: "", source: "soil_health_card", soil_texture: "", notes: "" });
      setMarks({});
      setEpoch((n) => n + 1);  // a read still running would fill the form we just cleared
      if (out.queued) setQueued(true);   // kept on the phone: never called "Saved"
      else { setSaved(true); qc.invalidateQueries({ queryKey: ["soil", fid] }); }
    });
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Soil test" subtitle="Enter the results from your soil test. The Crop Advisor then uses your measured pH, salts and soil type instead of satellite guesses, so its advice fits your own soil." />
      <SavedNote query={tests.data ? tests : farms} />
      {farms.isLoading ? <Spinner /> : farms.error && !farms.data ? <ErrorNotice error={farms.error} /> : !farms.data?.items.length ? (
        <Empty title="Add a farm first" icon={<FlaskConical className="h-10 w-10" />}>Soil tests are saved against a field on your farm. <Link to="/farms" className="font-semibold underline">Go to Farms</Link></Empty>
      ) : (
        <>
          <Card>
            <div className="grid gap-3 sm:grid-cols-2">
              <Select label="Farm" value={farmRow?.id ?? ""} onChange={(e) => { dropPhotoValues(); setFarmId(e.target.value); setFieldId(""); setSaved(false); }}
                options={farms.data.items.map((x: any) => ({ value: x.id, label: x.name }))} />
              {fields.length > 0 && <Select label="Field" value={field?.id ?? ""} onChange={(e) => { setFieldId(e.target.value); setSaved(false); }} options={fields.map((x: any) => ({ value: x.id, label: x.name }))} />}
            </div>
            {farm.data && fields.length === 0 && <p className="mt-3 text-sm text-gray-600">This farm has no fields yet. Your result will be saved under a field called “Whole farm”, which is created for you when you save.</p>}
          </Card>

          {farm.data && canEdit && (
            <Card title={`Add a soil test result${field ? ` for ${field.name}` : ""}`} actions={<Badge tone="blue">{filled} value{filled === 1 ? "" : "s"} entered</Badge>}>
              <form onSubmit={submit} className="space-y-5">
                {/* Reading a soil card from a photo is commented out for now: its accuracy on real cards was never measured (see README).
                    {farmRow && <SoilCardReader farmId={farmRow.id} resetKey={epoch} onStart={() => { touched.current = new Set(); }} onRead={fromCard} />} */}
                <div className="grid gap-3 sm:grid-cols-3">
                  <Input label="Date the sample was taken" type="date" max={today()} value={f.sample_date} onChange={(e) => setBox("sample_date", e.target.value)} required hint={marks.sample_date ? <MarkNote m={marks.sample_date} /> : undefined} className={marks.sample_date ? MARK_CLS : undefined} />
                  <Input label="Laboratory (optional)" value={f.lab_name} onChange={(e) => setBox("lab_name", e.target.value)} hint={marks.lab_name ? <MarkNote m={marks.lab_name} /> : undefined} className={marks.lab_name ? MARK_CLS : undefined} />
                  <Select label="Where is this from?" value={f.source} onChange={(e) => setBox("source", e.target.value)}
                    options={[{ value: "soil_health_card", label: "Soil Health Card" }, { value: "manual", label: "Lab report (typed in)" }]} />
                  <Select label="Soil type / texture (optional)" value={f.soil_texture} onChange={(e) => setBox("soil_texture", e.target.value)} options={opts.soils} placeholder="Not on the report"
                    hint={<>{marks.soil_texture && <MarkNote m={marks.soil_texture} />}If your report names it, this is used instead of a guess.</>} className={marks.soil_texture ? MARK_CLS : undefined} />
                </div>
                {GROUPS.map((g) => (
                  <fieldset key={g.title}>
                    <legend className="mb-2 text-sm font-semibold">{g.title}</legend>
                    {g.hint && <p className="-mt-1 mb-2 text-xs text-gray-500">{g.hint}</p>}
                    <div className="grid gap-3 sm:grid-cols-3">
                      {g.fields.map(([k, l, unit, hint]) => (
                        <Input key={k} label={`${l}${unit ? ` (${unit})` : ""}`} type="number" step="any" min="0" inputMode="decimal" value={f[k] ?? ""} onChange={(e) => setBox(k, e.target.value)}
                          hint={<>{marks[k] && <MarkNote m={marks[k]} />}{hint}</>} aria-invalid={marks[k]?.dropped && !marks[k].kept ? true : undefined} className={marks[k] ? (marks[k].reason ? FLAG_CLS : MARK_CLS) : undefined} />
                      ))}
                    </div>
                  </fieldset>
                ))}
                <Textarea label="Notes (optional)" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} rows={2} />
                <p className="text-xs text-gray-500">Leave out anything your report does not show. Only laboratory results belong here: photos cannot measure soil nutrients.</p>
                <ErrorNotice error={save.error} />
                <QueuedNote show={queued} />
                {saved && (
                  <Notice tone="success" title="Saved">
                    The Crop Advisor will use this test for this farm. <Link to={`/crop-recommendation?farm=${farm.data.id}`} className="inline-flex items-center gap-1 font-semibold underline"><Sparkles className="h-4 w-4" />See crop advice using it</Link>
                  </Notice>
                )}
                <Button type="submit" busy={save.busy} disabled={filled === 0 && !f.soil_texture}>Save soil test</Button>
              </form>
            </Card>
          )}
          {farm.data && !canEdit && <Notice tone="info">You can view soil tests for this farm but not add them.</Notice>}

          {field && (
            <Card title={`Results for ${field.name}`}>
              <p className="mb-3 text-xs text-gray-500">{tests.data?.note} The Crop Advisor uses the newest test saved for the farm.</p>
              <ErrorNotice error={del.error} />
              {tests.isLoading ? <Spinner /> : tests.error && !tests.data ? <ErrorNotice error={tests.error} /> : !tests.data?.items.length ? (
                <p className="text-sm text-gray-600">No soil tests yet for this field. Your nearest soil-testing lab or KVK can test a sample (see <Link to="/directory" className="underline">Help &amp; Experts</Link>).</p>
              ) : (
                <div className="space-y-4">
                  {Object.keys(tests.data.trend).length > 0 && (
                    <div className="rounded-lg bg-leaf-50 p-3 text-sm"><p className="font-semibold">Change since the first test</p>
                      {Object.entries(tests.data.trend).map(([k, v]: any) => <p key={k}>{label(k)}: {v.from} → {v.to} ({v.change > 0 ? "+" : ""}{v.change})</p>)}</div>
                  )}
                  {tests.data.items.map((t: any, idx: number) => (
                    <div key={t.id} className="rounded-lg border border-gray-100 p-3">
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-medium">{fmtDate(t.sample_date)}{t.lab_name ? ` · ${t.lab_name}` : ""} {idx === 0 && <Badge tone="green">Newest test</Badge>}</p>
                        {canEdit && (
                          <button type="button" aria-label="Delete this soil test" title={online ? "Delete this soil test" : "Needs a signal"} disabled={del.busy || !online} className="rounded-full p-2 text-red-700 hover:bg-red-50 disabled:opacity-50"
                            onClick={async () => {
                              if (!(await confirmToast({ title: `Delete the soil test from ${fmtDate(t.sample_date)}?`, description: "The Crop Advisor will stop using it.", confirmLabel: "Delete", danger: true }))) return;
                              del.run(async () => { await api(`/soil-tests/${t.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["soil", field.id] }); });
                            }}><Trash2 className="h-4 w-4" /></button>
                        )}
                      </div>
                      {t.soil_texture && <p className="text-sm text-gray-700">Soil type: {label(t.soil_texture)}</p>}
                      <ul className="mt-2 space-y-1 text-sm">{t.interpretation.map((i: any) => (
                        <li key={i.parameter}><span className="font-medium">{i.parameter}: {i.value} {i.unit}</span> <Badge tone={tone(i)}>{label(i.rating)}</Badge> <span className="text-gray-600">— {i.meaning}</span></li>
                      ))}</ul>
                      {t.notes && <p className="mt-2 text-sm text-gray-700">Notes: <span translate="no">{t.notes}</span></p>}
                      <p className="mt-2 text-xs text-gray-500">{t.interpretation_source}</p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}
        </>
      )}
    </div>
  );
}
