import { useQueryClient } from "@tanstack/react-query";
import { Box, ChevronDown, ChevronUp, Download, PenLine } from "lucide-react";
import { lazy, Suspense, useMemo, useState } from "react";
import { api } from "../lib/api";

type Pt = [number, number];
/** Outer rings of a Polygon / MultiPolygon as [lat, lon] lists (kept here so this card does not load the 3D map library up front). */
function piecesFromGeoJson(g: any): Pt[][] {
  const polys: number[][][][] = g?.type === "MultiPolygon" ? g.coordinates : g?.type === "Polygon" ? [g.coordinates] : [];
  return (polys ?? []).map((p) => p?.[0]).filter((r) => Array.isArray(r) && r.length >= 4).map((r) => r.slice(0, -1).map((c) => [c[1], c[0]] as Pt));
}
import { polygonAreaM2 } from "./FarmMap";
import { Button, Spinner } from "./ui";

// The 3D map (MapLibre GL) is large, so it is only downloaded when this card is on screen.
const Farm3DPreview = lazy(() => import("./Farm3DMap").then((m) => ({ default: m.Farm3DPreview })));
const Farm3DMap = lazy(() => import("./Farm3DMap"));

const PER: Record<string, number> = { acre: 4046.856, hectare: 10000, guntha: 101.17 };
const OPEN_KEY = "agrimind:farm-3d-open";

/** The farm's land on a 3D satellite view, at the top of the farm page, with an "Edit land" button that saves straight to the farm. */
export default function FarmLandCard({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const [open, setOpen] = useState(() => localStorage.getItem(OPEN_KEY) !== "0");
  const [editing, setEditing] = useState(false);
  const [saving, setSaving] = useState(false);
  const canEdit = farm.permissions?.includes("farm.update");
  const pieces = useMemo(() => piecesFromGeoJson(farm.boundary_geojson), [farm.boundary_geojson]);
  const m2 = pieces.reduce((s, p) => s + polygonAreaM2(p), 0);
  const unit = farm.area_unit === "bigha" ? "acre" : farm.area_unit || "acre";
  const hasPin = farm.latitude != null && farm.longitude != null;
  const toggle = () => { setOpen((o) => { localStorage.setItem(OPEN_KEY, o ? "0" : "1"); return !o; }); };

  const save = async (geojson: any | null, area: number) => {
    setEditing(false);
    setSaving(true);
    try {
      const body: Record<string, unknown> = { boundary_geojson: geojson };
      if (area > 0) { body.total_area = Number((area / (PER[unit] ?? PER.acre)).toFixed(2)); body.area_unit = unit; }
      if (!hasPin && geojson) {
        const all = piecesFromGeoJson(geojson).flat();
        body.latitude = Number((all.reduce((s, p) => s + p[0], 0) / all.length).toFixed(5));
        body.longitude = Number((all.reduce((s, p) => s + p[1], 0) / all.length).toFixed(5));
      }
      await api(`/farms/${farm.id}`, { method: "PATCH", body, toast: { title: "Land updated", description: area > 0 ? `Total area is now ${(area / (PER[unit] ?? PER.acre)).toFixed(2)} ${unit}${unit === "acre" ? "s" : ""}.` : undefined } });
      await qc.invalidateQueries({ queryKey: ["farm", farm.id] });
      qc.invalidateQueries({ queryKey: ["farms"] });
    } finally { setSaving(false); }
  };

  // For buyers or certifiers who ask exactly where a crop was grown.
  const download = async () => {
    const data = await api(`/farms/${farm.id}/plots.geojson`);
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 1)], { type: "application/geo+json" }));
    const a = document.createElement("a"); a.href = url; a.download = `${farm.name.replace(/[^\p{L}\d]+/gu, "-") || "farm"}-plots.geojson`; a.click(); URL.revokeObjectURL(url);
  };

  const summary = pieces.length
    ? `${(m2 / (PER[unit] ?? PER.acre)).toFixed(2)} ${unit}${unit === "acre" ? "s" : ""} marked${pieces.length > 1 ? ` in ${pieces.length} pieces` : ""}`
    : hasPin ? "Location pinned — land not marked yet" : "No location yet";

  return (
    <section className="mb-5 overflow-hidden rounded-3xl border border-white/80 bg-white/85 shadow-[0_1px_2px_rgba(16,40,20,.04),0_14px_34px_-18px_rgba(16,40,20,.22)] ring-1 ring-leaf-900/[.04] backdrop-blur-md">
      <div className="flex flex-wrap items-center gap-3 px-4 py-3 sm:px-5">
        <span className="inline-flex h-9 w-9 items-center justify-center rounded-xl bg-leaf-100 text-leaf-700"><Box className="h-5 w-5" /></span>
        <div className="min-w-0 flex-1">
          <p className="font-bold tracking-tight text-gray-900">Your land in 3D</p>
          <p className="text-sm text-gray-600">{saving ? "Saving…" : summary}</p>
        </div>
        {canEdit && (hasPin || pieces.length > 0) && (
          <Button variant="secondary" onClick={() => setEditing(true)} busy={saving}><PenLine className="h-4 w-4" />{pieces.length ? "Edit land" : "Mark land"}</Button>
        )}
        {canEdit && (hasPin || pieces.length > 0) && (
          <Button variant="secondary" onClick={() => { void download().catch(() => undefined); }} title="A GeoJSON file of your plots and crops, for a buyer or certifier who asks where a crop was grown. It is not a certificate."><Download className="h-4 w-4" />Plot file</Button>
        )}
        <button type="button" onClick={toggle} aria-expanded={open} aria-label={open ? "Hide 3D view" : "Show 3D view"}
          className="inline-flex h-10 w-10 items-center justify-center rounded-xl text-gray-600 ring-1 ring-gray-200 transition hover:bg-gray-50">
          {open ? <ChevronUp className="h-5 w-5" /> : <ChevronDown className="h-5 w-5" />}
        </button>
      </div>
      {open && (hasPin || pieces.length > 0 ? (
        <Suspense fallback={<div className="flex h-[340px] items-center justify-center bg-leaf-50/60"><Spinner /></div>}>
          <Farm3DPreview key={JSON.stringify(farm.boundary_geojson) + farm.latitude + farm.longitude} boundary={farm.boundary_geojson}
            lat={farm.latitude} lon={farm.longitude} unit={unit} className="h-[300px] sm:h-[380px]" />
          <p className="px-4 py-2 text-xs text-gray-500 sm:px-5">Real satellite photo on real ground heights. Drag to look around; hold Ctrl (or use two fingers) to zoom and tilt.</p>
        </Suspense>
      ) : (
        <div className="border-t border-leaf-100 px-5 py-6 text-center text-sm text-gray-600">
          Add the farm's location in <strong>Settings</strong> (pin it on the map, or mark its land on the 3D satellite map) to see it here.
        </div>
      ))}
      {editing && (
        <Suspense fallback={null}>
          <Farm3DMap lat={farm.latitude?.toString() ?? ""} lon={farm.longitude?.toString() ?? ""}
            place={[farm.village, farm.district, farm.state].filter(Boolean).join(", ")}
            boundary={farm.boundary_geojson} unit={unit} onClose={() => setEditing(false)} onDone={(g, area) => void save(g, area)} />
        </Suspense>
      )}
    </section>
  );
}
