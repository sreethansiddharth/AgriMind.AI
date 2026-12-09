import { useQuery, useQueryClient } from "@tanstack/react-query";
import { FlaskConical, Sparkles, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Textarea, useAction } from "../components/ui";
import { api } from "../lib/api";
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
const tone = (i: { parameter: string; rating: string }) =>
  ["low", "deficient", "strongly_acidic", "strongly_alkaline", "caution"].includes(i.rating) || (i.parameter.startsWith("Electrical") && i.rating === "high") ? "amber" : "green";

export default function SoilTest() {
  const qc = useQueryClient();
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms"), refetchOnMount: "always" });
  const [farmId, setFarmId] = useState("");
  const farmRow = (farms.data?.items ?? []).find((f: any) => f.id === farmId) ?? farms.data?.items?.[0];
  const farm = useQuery({ queryKey: ["farm", farmRow?.id], queryFn: () => api(`/farms/${farmRow.id}`), enabled: !!farmRow });
  const [fieldId, setFieldId] = useState("");
  const fields: any[] = farm.data?.fields ?? [];
  const field = fields.find((f) => f.id === fieldId) ?? fields[0];
  const tests = useQuery({ queryKey: ["soil", field?.id], queryFn: () => api("/soil-tests", { query: { field_id: field.id } }), enabled: !!field });
  const opts = useCountryOptions(farm.data?.country ?? farmRow?.country ?? "IN");
  const canEdit = !!farm.data?.permissions?.includes("soil.manage");
  const [f, setF] = useState<Record<string, string>>({ sample_date: today(), lab_name: "", source: "soil_health_card", soil_texture: "", notes: "" });
  const save = useAction();
  const del = useAction();
  const [saved, setSaved] = useState(false);
  const filled = ALL_KEYS.filter((k) => f[k] !== undefined && f[k] !== "").length;

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    setSaved(false);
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
      await api("/soil-tests", { body });
      setF({ sample_date: today(), lab_name: "", source: "soil_health_card", soil_texture: "", notes: "" });
      setSaved(true);
      qc.invalidateQueries({ queryKey: ["soil", fid] });
    });
  };

  return (
    <div className="space-y-4">
      <PageHeader title="Soil test" subtitle="Enter the results from your soil test. The Crop Advisor then uses your measured pH, salts and soil type instead of satellite guesses, so its advice fits your own soil." />
      {farms.isLoading ? <Spinner /> : !farms.data?.items.length ? (
        <Empty title="Add a farm first" icon={<FlaskConical className="h-10 w-10" />}>Soil tests are saved against a field on your farm. <Link to="/farms" className="font-semibold underline">Go to Farms</Link></Empty>
      ) : (
        <>
          {/* Previous SoilTest sections commented out below:
          <Card>
            <div className="grid gap-3 sm:grid-cols-2">
              <Select label="Farm" value={farmRow?.id ?? ""} onChange={(e) => { setFarmId(e.target.value); setFieldId(""); setSaved(false); }}
                options={farms.data.items.map((x: any) => ({ value: x.id, label: x.name }))} />
              {fields.length > 0 && <Select label="Field" value={field?.id ?? ""} onChange={(e) => { setFieldId(e.target.value); setSaved(false); }} options={fields.map((x: any) => ({ value: x.id, label: x.name }))} />}
            </div>
            {farm.data && fields.length === 0 && <p className="mt-3 text-sm text-gray-600">This farm has no fields yet. Your result will be saved under a field called “Whole farm”, which is created for you when you save.</p>}
          </Card>

          {farm.data && canEdit && (
            <Card title={`Add a soil test result${field ? ` for ${field.name}` : ""}`} actions={<Badge tone="blue">{filled} value{filled === 1 ? "" : "s"} entered</Badge>}>
              <form onSubmit={submit} className="space-y-5">
                <div className="grid gap-3 sm:grid-cols-3">
                  <Input label="Date the sample was taken" type="date" max={today()} value={f.sample_date} onChange={(e) => setF({ ...f, sample_date: e.target.value })} required />
                  <Input label="Laboratory (optional)" value={f.lab_name} onChange={(e) => setF({ ...f, lab_name: e.target.value })} />
                  <Select label="Where is this from?" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}
                    options={[{ value: "soil_health_card", label: "Soil Health Card" }, { value: "manual", label: "Lab report (typed in)" }]} />
                  <Select label="Soil type / texture (optional)" value={f.soil_texture} onChange={(e) => setF({ ...f, soil_texture: e.target.value })} options={opts.soils} placeholder="Not on the report"
                    hint="If your report names it, this is used instead of a guess." />
                </div>
                {GROUPS.map((g) => (
                  <fieldset key={g.title}>
                    <legend className="mb-2 text-sm font-semibold">{g.title}</legend>
                    {g.hint && <p className="-mt-1 mb-2 text-xs text-gray-500">{g.hint}</p>}
                    <div className="grid gap-3 sm:grid-cols-3">
                      {g.fields.map(([k, l, unit, hint]) => (
                        <Input key={k} label={`${l}${unit ? ` (${unit})` : ""}`} type="number" step="any" min="0" inputMode="decimal" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} hint={hint} />
                      ))}
                    </div>
                  </fieldset>
                ))}
                <Textarea label="Notes (optional)" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} rows={2} />
                <p className="text-xs text-gray-500">Leave out anything your report does not show. Only laboratory results belong here: photos cannot measure soil nutrients.</p>
                <ErrorNotice error={save.error} />
                {saved && (
                  <Notice tone="success" title="Saved">
                    The Crop Advisor will use this test for this farm. <Link to={`/crop-recommendation?farm=${farm.data.id}`} className="inline-flex items-center gap-1 font-semibold underline"><Sparkles className="h-4 w-4" />See crop advice using it</Link>
                  </Notice>
                )}
                <Button type="submit" busy={save.busy} disabled={filled === 0 && !f.soil_texture}>Save soil test</Button>
              </form>
            </Card>
          )}
          */}

          <Card>
            <div className="grid gap-3 sm:grid-cols-2">
              <Select label="Farm" value={farmRow?.id ?? ""} onChange={(e) => { setFarmId(e.target.value); setFieldId(""); setSaved(false); }}
                options={farms.data.items.map((x: any) => ({ value: x.id, label: x.name }))} />
              {fields.length > 0 && <Select label="Field" value={field?.id ?? ""} onChange={(e) => { setFieldId(e.target.value); setSaved(false); }} options={fields.map((x: any) => ({ value: x.id, label: x.name }))} />}
            </div>
            {farm.data && fields.length === 0 && <p className="mt-3 text-sm text-gray-600 dark:text-gray-400">This farm has no fields yet. Your result will be saved under a field called “Whole farm”, which is created for you when you save.</p>}
          </Card>

          {farm.data && canEdit && (
            <Card title={`Add a soil test result${field ? ` for ${field.name}` : ""}`} actions={<Badge tone="blue">{filled} value{filled === 1 ? "" : "s"} entered</Badge>}>
              <form onSubmit={submit} className="space-y-5">
                <div className="grid gap-3 sm:grid-cols-3">
                  <Input label="Date the sample was taken" type="date" max={today()} value={f.sample_date} onChange={(e) => setF({ ...f, sample_date: e.target.value })} required />
                  <Input label="Laboratory (optional)" value={f.lab_name} onChange={(e) => setF({ ...f, lab_name: e.target.value })} />
                  <Select label="Where is this from?" value={f.source} onChange={(e) => setF({ ...f, source: e.target.value })}
                    options={[{ value: "soil_health_card", label: "Soil Health Card" }, { value: "manual", label: "Lab report (typed in)" }]} />
                  <Select label="Soil type / texture (optional)" value={f.soil_texture} onChange={(e) => setF({ ...f, soil_texture: e.target.value })} options={opts.soils} placeholder="Not on the report"
                    hint="If your report names it, this is used instead of a guess." />
                </div>
                {GROUPS.map((g) => (
                  <fieldset key={g.title} className="border-t border-gray-100 dark:border-[#1a3324] pt-3">
                    <legend className="mb-2 text-sm font-semibold text-gray-900 dark:text-gray-100">{g.title}</legend>
                    {g.hint && <p className="-mt-1 mb-2 text-xs text-gray-500 dark:text-gray-400">{g.hint}</p>}
                    <div className="grid gap-3 sm:grid-cols-3">
                      {g.fields.map(([k, l, unit, hint]) => (
                        <Input key={k} label={`${l}${unit ? ` (${unit})` : ""}`} type="number" step="any" min="0" inputMode="decimal" value={f[k] ?? ""} onChange={(e) => setF({ ...f, [k]: e.target.value })} hint={hint} />
                      ))}
                    </div>
                  </fieldset>
                ))}
                <Textarea label="Notes (optional)" value={f.notes} onChange={(e) => setF({ ...f, notes: e.target.value })} rows={2} />
                <p className="text-xs text-gray-500 dark:text-gray-400">Leave out anything your report does not show. Only laboratory results belong here: photos cannot measure soil nutrients.</p>
                <ErrorNotice error={save.error} />
                {saved && (
                  <Notice tone="success" title="Saved">
                    The Crop Advisor will use this test for this farm. <Link to={`/crop-recommendation?farm=${farm.data.id}`} className="inline-flex items-center gap-1 font-semibold underline text-leaf-700 dark:text-emerald-400"><Sparkles className="h-4 w-4" />See crop advice using it</Link>
                  </Notice>
                )}
                <Button type="submit" busy={save.busy} disabled={filled === 0 && !f.soil_texture}>Save soil test</Button>
              </form>
            </Card>
          )}
          {farm.data && !canEdit && <Notice tone="info">You can view soil tests for this farm but not add them.</Notice>}

          {/* Previous field results section commented out below:
          {field && (
            <Card title={`Results for ${field.name}`}>
              <p className="mb-3 text-xs text-gray-500">{tests.data?.note} The Crop Advisor uses the newest test saved for the farm.</p>
              <ErrorNotice error={del.error} />
              {tests.isLoading ? <Spinner /> : !tests.data?.items.length ? (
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
                          <button type="button" aria-label="Delete this soil test" title="Delete this soil test" disabled={del.busy} className="rounded-full p-2 text-red-700 hover:bg-red-50 disabled:opacity-50"
                            onClick={() => {
                              if (!window.confirm(`Delete the soil test from ${fmtDate(t.sample_date)}? The Crop Advisor will stop using it.`)) return;
                              del.run(async () => { await api(`/soil-tests/${t.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["soil", field.id] }); });
                            }}><Trash2 className="h-4 w-4" /></button>
                        )}
                      </div>
                      {t.soil_texture && <p className="text-sm text-gray-700">Soil type: {label(t.soil_texture)}</p>}
                      <ul className="mt-2 space-y-1 text-sm">{t.interpretation.map((i: any) => (
                        <li key={i.parameter}><span className="font-medium">{i.parameter}: {i.value} {i.unit}</span> <Badge tone={tone(i)}>{label(i.rating)}</Badge> <span className="text-gray-600">— {i.meaning}</span></li>
                      ))}</ul>
                      {t.notes && <p className="mt-2 text-sm text-gray-700">Notes: {t.notes}</p>}
                      <p className="mt-2 text-xs text-gray-500">{t.interpretation_source}</p>
                    </div>
                  ))}
                </div>
              )}
            </Card>
          )}
          */}

          {field && (
            <Card title={`Results for ${field.name}`}>
              <p className="mb-3 text-xs text-gray-500 dark:text-gray-400">{tests.data?.note} The Crop Advisor uses the newest test saved for the farm.</p>
              <ErrorNotice error={del.error} />
              {tests.isLoading ? <Spinner /> : !tests.data?.items.length ? (
                <p className="text-sm text-gray-600 dark:text-gray-400">No soil tests yet for this field. Your nearest soil-testing lab or KVK can test a sample (see <Link to="/directory" className="underline text-leaf-700 dark:text-emerald-400">Help &amp; Experts</Link>).</p>
              ) : (
                <div className="space-y-4">
                  {Object.keys(tests.data.trend).length > 0 && (
                    <div className="rounded-lg bg-leaf-50 dark:bg-[#13251a] p-3 text-sm text-gray-900 dark:text-gray-100">
                      <p className="font-semibold text-leaf-950 dark:text-emerald-300">Change since the first test</p>
                      {Object.entries(tests.data.trend).map(([k, v]: any) => <p key={k}>{label(k)}: {v.from} → {v.to} ({v.change > 0 ? "+" : ""}{v.change})</p>)}
                    </div>
                  )}
                  {tests.data.items.map((t: any, idx: number) => (
                    <div key={t.id} className="rounded-lg border border-gray-100 dark:border-[#1a3324] dark:bg-[#13251a]/40 p-3">
                      <div className="flex items-start justify-between gap-2">
                        <p className="font-medium text-gray-900 dark:text-gray-100">{fmtDate(t.sample_date)}{t.lab_name ? ` · ${t.lab_name}` : ""} {idx === 0 && <Badge tone="green">Newest test</Badge>}</p>
                        {canEdit && (
                          <button type="button" aria-label="Delete this soil test" title="Delete this soil test" disabled={del.busy} className="rounded-full p-2 text-red-700 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950/40 disabled:opacity-50"
                            onClick={() => {
                              if (!window.confirm(`Delete the soil test from ${fmtDate(t.sample_date)}? The Crop Advisor will stop using it.`)) return;
                              del.run(async () => { await api(`/soil-tests/${t.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["soil", field.id] }); });
                            }}><Trash2 className="h-4 w-4" /></button>
                        )}
                      </div>
                      {t.soil_texture && <p className="text-sm text-gray-700 dark:text-gray-300">Soil type: {label(t.soil_texture)}</p>}
                      <ul className="mt-2 space-y-1 text-sm">{t.interpretation.map((i: any) => (
                        <li key={i.parameter}><span className="font-medium text-gray-900 dark:text-gray-100">{i.parameter}: {i.value} {i.unit}</span> <Badge tone={tone(i)}>{label(i.rating)}</Badge> <span className="text-gray-600 dark:text-gray-400">— {i.meaning}</span></li>
                      ))}</ul>
                      {t.notes && <p className="mt-2 text-sm text-gray-700 dark:text-gray-300">Notes: {t.notes}</p>}
                      <p className="mt-2 text-xs text-gray-500 dark:text-gray-400">{t.interpretation_source}</p>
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
