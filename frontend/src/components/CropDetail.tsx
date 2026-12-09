import { useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { api } from "../lib/api";
import { Badge, ErrorNotice, Notice, Spinner } from "./ui";
import CropStory, { Guide } from "./CropStory";

type Tab = "story" | "plan" | "varieties" | "overview";
const COMPONENT_LABEL: Record<string, string> = {
  rules: "Crop needs vs. climate", climate_model: "Grown in similar climates and nearby (trained model)", dataset_model: "Soil pH & season (dataset model)",
  local_history: "Grown in your district", state_history: "Grown in your state (recent years)", country_history: "Grown in your country (FAOSTAT)", prevalence: "How widely grown worldwide",
};

export default function CropDetail({ crop, country, soil, onClose }: { crop: any; country?: string; soil?: string; onClose: () => void }) {
  const [tab, setTab] = useState<Tab>("story");
  const q = useQuery<Guide & { overview: any; note: string }>({
    queryKey: ["crop-guide", crop.code, crop.sow_month, crop.cycle_months, crop.cycle_rain_mm, crop.needs_irrigation, country, soil],
    queryFn: () => api(`/reference/crop-guides/${crop.code}`, {
      query: { sow_month: crop.sow_month || undefined, cycle_months: crop.cycle_months || undefined, cycle_rain_mm: crop.cycle_rain_mm ?? undefined, avg_temp_c: crop.avg_temp_c ?? undefined,
               needs_irrigation: crop.needs_irrigation ?? undefined, soil: soil || undefined, country: country || undefined },
    }),
    staleTime: 600000,
  });

  const vq = useQuery<{ varieties: any[]; note: string }>({ queryKey: ["crop-varieties", crop.code], queryFn: () => api(`/reference/crop-varieties/${crop.code}`), staleTime: 600000 });

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    document.addEventListener("keydown", onKey);
    const prev = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => { document.removeEventListener("keydown", onKey); document.body.style.overflow = prev; };
  }, [onClose]);

  const g = q.data;
  const ov = g?.overview;
  return createPortal(
    <div className="fixed inset-0 z-[1000] flex items-center justify-center bg-black/50 p-2 sm:p-4" onClick={onClose} role="dialog" aria-modal="true" aria-label={`${crop.name} details`}>
      <div className="max-h-[92vh] w-full max-w-3xl overflow-y-auto overscroll-contain rounded-2xl bg-white p-4 shadow-xl sm:p-5" onClick={(e) => e.stopPropagation()}>
        <div className="flex items-start gap-2">
          <div className="min-w-0 flex-1">
            <h2 className="text-xl font-bold">{crop.name}</h2>
            <div className="mt-1 flex flex-wrap gap-1">
              {crop.category && <Badge tone="blue">{crop.category}</Badge>}
              <Badge tone={crop.score >= 70 ? "green" : "amber"}>{crop.score}% match here</Badge>
              {crop.perennial && <Badge tone="gray">tree / perennial</Badge>}
            </div>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="rounded-full p-2 hover:bg-gray-100"><X className="h-5 w-5" /></button>
        </div>

        {crop.regional && (
          <div className="mt-3 rounded-lg bg-sky-50 p-3 text-sm text-sky-950">
            <p className="font-semibold">In your area</p>
            <ul className="mt-1 list-disc space-y-1 pl-5">
              {crop.regional.district && <li>{crop.regional.district.name} district ({crop.regional.district.years}): {(crop.regional.district.area_share * 100).toFixed(1)}% of cropped land{crop.regional.district.yield_t_ha ? `, average yield ${crop.regional.district.yield_t_ha} t/ha` : ""}{crop.regional.district.seasons?.length ? `; grown in ${crop.regional.district.seasons.join(", ")}` : ""}. Compare your plan with these local figures.</li>}
              {crop.regional.state && <li>{crop.regional.state.name} ({crop.regional.state.years}): {(crop.regional.state.area_share * 100).toFixed(1)}% of cropped land{crop.regional.state.yield_t_ha ? `, average yield ${crop.regional.state.yield_t_ha} t/ha` : ""}.</li>}
              {crop.regional.country && <li>{crop.regional.country.name} ({crop.regional.country.years}): {(crop.regional.country.area_share * 100).toFixed(1)}% of harvested area{crop.regional.country.yield_t_ha ? `, average yield ${crop.regional.country.yield_t_ha} t/ha` : ""}.</li>}
            </ul>
          </div>
        )}

        <div className="mt-3 flex gap-1 border-b" role="tablist">
          {([["story", "Story"], ["plan", "Step-by-step plan"], ["varieties", "Varieties"], ["overview", "Overview"]] as [Tab, string][]).map(([k, t]) => (
            <button key={k} type="button" role="tab" aria-selected={tab === k} onClick={() => setTab(k)}
              className={`min-h-[40px] rounded-t-lg px-3 text-sm font-medium ${tab === k ? "border-b-2 border-leaf-600 text-leaf-800" : "text-gray-500 hover:text-gray-800"}`}>{t}</button>
          ))}
        </div>

        <div className="mt-3">
          {q.isLoading && <Spinner label="Preparing the guide…" />}
          {q.error && <ErrorNotice error={q.error} />}
          {g && tab === "story" && (
            <>
              <p className="mb-2 text-sm text-gray-600">Follow Asha and Kiran from preparing the land to harvest and storage. The timing and water figures come from your location.</p>
              <CropStory key={g.code + (crop.sow_month ?? "")} guide={g} />
            </>
          )}
          {g && tab === "plan" && (
            <ol className="space-y-3">
              {g.stages.map((st, i) => (
                <li key={st.key} className="rounded-lg border border-gray-100 p-3">
                  <p className="font-semibold">{i + 1}. {st.title} {st.when && <span className="font-normal text-gray-500">· {st.when}</span>}</p>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-gray-700">{st.steps.map((t) => <li key={t}>{t}</li>)}</ul>
                  <p className="mt-2 text-xs font-semibold text-amber-800">Watch out</p>
                  <ul className="list-disc pl-5 text-xs text-amber-900">{st.watch.map((t) => <li key={t}>{t}</li>)}</ul>
                </li>
              ))}
            </ol>
          )}
          {tab === "varieties" && (
            <div className="space-y-3">
              {vq.isLoading && <Spinner label="Loading varieties…" />}
              {vq.data && vq.data.varieties.length === 0 && <Notice tone="info">We do not have a reviewed variety list for this crop yet. Ask your local KVK or state agriculture university which varieties they recommend.</Notice>}
              {vq.data?.varieties.map((v: any) => (
                <div key={v.name} className="rounded-lg border border-gray-100 p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2"><p className="font-semibold">{v.name}</p>
                    <Badge tone={v.checked === "web" ? "green" : "gray"}>{v.checked === "web" ? "checked against source" : "approximate — confirm locally"}</Badge></div>
                  <dl className="mt-2 grid gap-2 sm:grid-cols-3">
                    <Fact k="Duration" v={`${v.duration_days} days`} /><Fact k="Yield (trial)" v={`${v.yield_t_ha} t/ha`} /><Fact k="Released by" v={v.released_by} />
                  </dl>
                  <p className="mt-2"><span className="text-gray-500">Suited to:</span> {v.suited_to}</p>
                  <p className="text-gray-700">{v.notes}</p>
                  <a href={v.source} target="_blank" rel="noreferrer" className="mt-1 inline-block text-xs underline">Source</a>
                </div>
              ))}
              {vq.data && vq.data.varieties.length > 0 && <Notice tone="info">{vq.data.note}</Notice>}
            </div>
          )}
          {g && tab === "overview" && ov && (
            <div className="space-y-3 text-sm">
              <dl className="grid gap-2 sm:grid-cols-2">
                {crop.sow_month && <Fact k={g.perennial ? "Best planting time here" : "Sow around"} v={`${crop.sow_month}${!g.perennial && crop.harvest_month ? `, harvest around ${crop.harvest_month}` : ""}`} />}
                {ov.cycle_months && <Fact k="Time to harvest" v={`about ${ov.cycle_months} months`} />}
                {ov.years_to_first_harvest && <Fact k="First real harvest" v={`${ov.years_to_first_harvest} years after planting`} />}
                <Fact k="Comfortable temperature" v={`${ov.temperature_c.comfortable[0]}–${ov.temperature_c.comfortable[1]}°C (survives ${ov.temperature_c.workable[0]}–${ov.temperature_c.workable[1]}°C)`} />
                <Fact k="Water needed" v={`${ov.water_mm_per_cycle[0]}–${ov.water_mm_per_cycle[1]} mm (${ov.water_need})`} />
                {crop.cycle_rain_mm != null && <Fact k="Rain expected at your location" v={`about ${crop.cycle_rain_mm} mm${crop.needs_irrigation ? " — irrigation needed" : ""}`} />}
                <Fact k="Suits soils" v={ov.soils.join(", ")} />
                <Fact k="How it is planted" v={ov.planting_method} />
                <Fact k="Ready to harvest when" v={ov.ready_when} />
              </dl>
              <div>
                <p className="font-semibold">Why it was suggested</p>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-gray-700">{crop.reasons.map((r: string) => <li key={r}>{r}</li>)}</ul>
                {crop.soil_factor != null && crop.soil_factor < 1 && <p className="mt-2 text-xs text-amber-800">Your soil test lowered this crop's match to {Math.round(crop.soil_factor * 100)}% of what climate alone suggests.</p>}
              </div>
              <div className="grid gap-1.5 text-xs">{Object.entries(crop.components ?? {}).map(([k, v]) => (
                <div key={k} className="grid grid-cols-[12rem_1fr_2.5rem] items-center gap-2"><span className="text-gray-600">{COMPONENT_LABEL[k] ?? k}</span>
                  <div className="h-2 rounded bg-gray-100"><div className="h-2 rounded bg-leaf-500" style={{ width: `${Math.max(2, v as number)}%` }} /></div><span className="text-right">{v as number}</span></div>
              ))}</div>
            </div>
          )}
          {g && <div className="mt-4"><Notice tone="info">{g.note}</Notice></div>}
        </div>
      </div>
    </div>,
    document.body,
  );
}

function Fact({ k, v }: { k: string; v: string }) {
  return <div className="rounded-lg bg-gray-50 p-2"><dt className="text-xs text-gray-500">{k}</dt><dd className="font-medium text-gray-800">{v}</dd></div>;
}
