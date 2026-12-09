import { useQuery, useQueryClient } from "@tanstack/react-query";
import { LocateFixed, Plus, Sprout } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, useAction } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useMe } from "../lib/auth";
import { label } from "../lib/util";
import FarmMap from "../components/FarmMap";
import { useCountryOptions } from "../lib/world";
import { Locator, useDistricts, useLocator, usePlaceFinder, validCoords } from "../lib/geo";

export const UNITS = ["acre", "hectare", "bigha", "guntha"].map((v) => ({ value: v, label: label(v) }));

/** Latitude / longitude boxes + "use my location". With a `locator`, the country, state and district are looked up for whatever location is chosen. */
export function LocationPicker({ lat, lon, onChange, locator }: { lat: string; lon: string; onChange: (lat: string, lon: string) => void; locator?: Locator }) {
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const typed = useRef(false);
  // numbers typed by hand: look the place up once typing pauses
  useEffect(() => {
    if (!typed.current || !locator) return;
    const t = setTimeout(() => { typed.current = false; void locator.run(lat, lon); }, 900);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [lat, lon]);
  const locate = () => {
    if (!navigator.geolocation) return setErr("Location is not available on this device.");
    setBusy(true);
    navigator.geolocation.getCurrentPosition(
      (p) => {
        const a = p.coords.latitude.toFixed(5), b = p.coords.longitude.toFixed(5);
        typed.current = false;
        onChange(a, b); setBusy(false); setErr(null);
        void locator?.run(a, b);
      },
      () => { setErr("Location permission was not given. You can type the coordinates, drop a pin, or choose the country, state and district instead."); setBusy(false); },
      { enableHighAccuracy: false, timeout: 10000 },
    );
  };
  return (
    <div className="space-y-2">
      <div className="grid grid-cols-2 gap-3">
        <Input label="Latitude" inputMode="decimal" value={lat} onChange={(e) => { typed.current = true; onChange(e.target.value, lon); }} placeholder="18.52" />
        <Input label="Longitude" inputMode="decimal" value={lon} onChange={(e) => { typed.current = true; onChange(lat, e.target.value); }} placeholder="73.85" />
      </div>
      <Button type="button" variant="secondary" onClick={locate} busy={busy}><LocateFixed className="h-4 w-4" />Use my current location</Button>
      <p className="text-xs text-gray-500">
        {locator ? "Optional. Using your location, a map pin or typed coordinates fills in the country, state and district below for you. We ask your browser's permission first."
          : "Optional. Only used for weather and to find help near you. We ask your browser's permission first."}
      </p>
      {err && <p className="text-sm text-amber-700">{err}</p>}
      {locator && locator.status !== "idle" && validCoords(lat, lon) && (
        <p className={`text-sm ${locator.status === "ok" ? "text-leaf-800" : locator.status === "busy" ? "text-gray-500" : "text-amber-700"}`}>
          {locator.status === "ok" ? <>Filled in from this location: <strong>{locator.text}</strong>. You can change any of them.</> : locator.text}
        </p>
      )}
    </div>
  );
}

export function FarmForm({ initial, onSaved, submitLabel = "Save farm" }: { initial?: any; onSaved: (farm: any) => void; submitLabel?: string }) {
  const { data: me } = useMe();
  const [f, setF] = useState({
    name: initial?.name ?? "", village: initial?.village ?? "", country: initial?.country ?? me?.profile.country ?? (initial ? "" : "IN"),
    state: initial?.state ?? me?.profile.state ?? "",
    district: initial?.district ?? me?.profile.district ?? "", total_area: initial?.total_area?.toString() ?? "",
    area_unit: initial?.area_unit ?? "acre", irrigation_type: initial?.irrigation_type ?? "", soil_type: initial?.soil_type ?? "",
    latitude: initial?.latitude?.toString() ?? "", longitude: initial?.longitude?.toString() ?? "", boundary_geojson: (initial?.boundary_geojson ?? null) as any,
  });
  const { busy, error, run } = useAction();
  const set = (k: string, v: string) => setF((s) => ({ ...s, [k]: v }));
  const opts = useCountryOptions(f.country);
  // Where the coordinates came from: "user" (pin, device location, typed, saved farm) is never overwritten; "place" (found from the district name) may be refreshed.
  const [coordsFrom, setCoordsFrom] = useState<"none" | "place" | "user">(initial?.latitude != null ? "user" : "none");
  const [placeTouched, setPlaceTouched] = useState(false);
  const [coordsNote, setCoordsNote] = useState<string | null>(null);
  const districts = useDistricts(opts.isIndia ? f.state : null);
  const locator = useLocator((info) => {
    setCoordsFrom("user"); setCoordsNote(null);
    if (info.country) setCountry(info.country);
    setF((s) => ({ ...s, state: info.state ?? "", district: info.district ?? "" }));
  });
  const finder = usePlaceFinder({
    enabled: placeTouched && coordsFrom !== "user", country: f.country, state: f.state, district: f.district, village: f.village,
    onFound: (la, lo, source) => { setF((s) => ({ ...s, latitude: la, longitude: lo })); setCoordsFrom("place"); setCoordsNote(source); },
  });
  const pin = (la: string, lo: string) => { setF((s) => ({ ...s, latitude: la, longitude: lo })); setCoordsFrom("user"); setCoordsNote(null); void locator.run(la, lo); };
  // Changing country changes which soils / irrigation methods are offered: drop choices that no longer apply and use the local area unit.
  const setCountry = (code: string) => setF((s) => {
    const o = code === s.country ? opts : null;
    return { ...s, country: code, state: code.toUpperCase() === "IN" ? s.state : (s.country.toUpperCase() === "IN" ? "" : s.state),
      irrigation_type: o ? s.irrigation_type : "", soil_type: o ? s.soil_type : "", area_unit: initial ? s.area_unit : (["IN", "PK", "BD", "NP", "US", "LR", "MM"].includes(code) ? "acre" : "hectare") };
  });
  const submit = () => run(async () => {
    const body = {
      ...f, total_area: f.total_area ? Number(f.total_area) : null, latitude: f.latitude ? Number(f.latitude) : null,
      longitude: f.longitude ? Number(f.longitude) : null, irrigation_type: f.irrigation_type || null, soil_type: f.soil_type || null,
      country: f.country || null, state: f.state || null, district: f.district || null, village: f.village || null,
    };
    const farm = initial ? await api(`/farms/${initial.id}`, { method: "PATCH", body }) : await api("/farms", { body });
    onSaved(farm);
  });
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
      <Input label="Farm name" required value={f.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Home farm" />
      <Input label="Village / address" value={f.village} onChange={(e) => { setPlaceTouched(true); set("village", e.target.value); }} />
      <Select label="Country" value={f.country} onChange={(e) => { setPlaceTouched(true); setCountry(e.target.value); }} options={opts.countries} placeholder="Choose your country"
        hint={opts.zoneName ? `Soil and irrigation choices below are typical for: ${opts.zoneName}.` : undefined} />
      <div className="grid gap-3 sm:grid-cols-2">
        {opts.states
          ? <Select label="State" value={f.state} onChange={(e) => { setPlaceTouched(true); set("state", e.target.value); }} options={opts.states} placeholder="Choose" />
          : <Input label="State / province / region" value={f.state} onChange={(e) => { setPlaceTouched(true); set("state", e.target.value); }} />}
        <Input label={opts.isIndia ? "District" : "District / county / municipality"} value={f.district} list={opts.isIndia ? "farm-district-options" : undefined}
          onChange={(e) => { setPlaceTouched(true); set("district", e.target.value); }}
          hint={opts.isIndia ? "Pick from the list, or type it. Crop advice uses what farmers in your district grow." : undefined} />
        {opts.isIndia && <datalist id="farm-district-options">{(districts.data?.districts ?? []).map((d) => <option key={d} value={d} />)}</datalist>}
      </div>
      {(finder.busy || coordsNote || finder.note) && (
        <p className="-mt-2 text-xs text-gray-600">
          {finder.busy ? "Finding this place on the map…" : coordsNote ? <>Location set from the place name ({coordsNote}). Pin the farm below for an exact position.</> : finder.note}
        </p>
      )}
      <div className="grid grid-cols-2 gap-3">
        <Input label="Total area" type="number" step="0.01" min="0" value={f.total_area} onChange={(e) => set("total_area", e.target.value)} />
        <Select label="Unit" value={f.area_unit} onChange={(e) => set("area_unit", e.target.value)} options={UNITS} />
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <Select label="Main irrigation" value={f.irrigation_type} onChange={(e) => set("irrigation_type", e.target.value)} options={opts.irrigation} placeholder="Not sure" />
        <Select label="Soil type" value={f.soil_type} onChange={(e) => set("soil_type", e.target.value)} options={opts.soils} placeholder="Not sure" />
      </div>
      <LocationPicker lat={f.latitude} lon={f.longitude} locator={locator} onChange={(la, lo) => { setCoordsFrom("user"); setCoordsNote(null); setF((s) => ({ ...s, latitude: la, longitude: lo })); }} />
      <FarmMap lat={f.latitude} lon={f.longitude} boundary={f.boundary_geojson}
        place={[f.village, f.district, f.state, opts.countries.find((c) => c.value === f.country)?.label].filter(Boolean).join(", ")}
        onPin={pin}
        onShape={(g) => setF((s) => ({ ...s, boundary_geojson: g }))}
        onUseArea={(m2) => setF((s) => {
          const unit = s.area_unit === "bigha" ? "acre" : s.area_unit; // a bigha differs from state to state, so it is not used for measuring
          const per: Record<string, number> = { acre: 4046.856, hectare: 10000, guntha: 101.17 };
          return { ...s, area_unit: unit, total_area: (m2 / per[unit]).toFixed(2) };
        })} />
      <UpgradeAwareError error={error} />
      <Button type="submit" busy={busy}>{submitLabel}</Button>
    </form>
  );
}

export function UpgradeAwareError({ error }: { error: unknown }) {
  if (error instanceof ApiError && (error.code === "limit_reached" || error.code === "upgrade_required")) {
    return <Notice tone="warn" title="Plan limit reached">{error.message}</Notice>;
  }
  return <ErrorNotice error={error} />;
}

export default function Farms() {
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const q = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms") });
  const creating = params.get("new") === "1";
  return (
    <>
      <PageHeader title="Farms" subtitle="Your farms and the farms shared with you."
        actions={!creating && <Button onClick={() => setParams({ new: "1" })} disabled={!me?.verified}><Plus className="h-4 w-4" />Add farm</Button>} />
      {creating && (
        <Card title="New farm" className="mb-5">
          <FarmForm onSaved={(farm) => { qc.invalidateQueries({ queryKey: ["farms"] }); qc.invalidateQueries({ queryKey: ["dashboard"] }); nav(`/farms/${farm.id}`); }} />
          <Button variant="ghost" className="mt-2" onClick={() => setParams({})}>Cancel</Button>
        </Card>
      )}
      {q.isLoading ? <Spinner /> : q.error ? <ErrorNotice error={q.error} /> : q.data.items.length === 0 ? (
        !creating && <Empty title="No farms yet" icon={<Sprout className="h-10 w-10" />}>Add a farm to start tracking fields, crops and weather.</Empty>
      ) : (
        <>
          {/* Previous farms grid commented out below:
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {q.data.items.map((f: any) => (
              <Link key={f.id} to={`/farms/${f.id}`} className="rounded-xl border border-leaf-100 bg-white p-4 shadow-sm hover:border-leaf-300">
                <div className="flex items-start justify-between gap-2"><p className="text-lg font-semibold">{f.name}</p>{f.my_role && <Badge>{f.my_role}</Badge>}</div>
                <p className="text-sm text-gray-600">{[f.village, f.district, f.state].filter(Boolean).join(", ") || "No location"}</p>
                <p className="mt-2 text-sm text-gray-700">{f.field_count} field{f.field_count === 1 ? "" : "s"}{f.total_area ? ` · ${f.total_area} ${f.area_unit}` : ""}</p>
              </Link>
            ))}
          </div>
          */}
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {q.data.items.map((f: any) => (
              <Link key={f.id} to={`/farms/${f.id}`} className="rounded-2xl border border-leaf-100 bg-white p-5 shadow-sm transition hover:border-leaf-300 dark:border-[#1a3324] dark:bg-[#0e1c13] dark:hover:border-emerald-600">
                <div className="flex items-start justify-between gap-2"><p className="text-lg font-bold text-gray-900 dark:text-gray-100">{f.name}</p>{f.my_role && <Badge>{f.my_role}</Badge>}</div>
                <p className="text-sm text-gray-600 dark:text-gray-400">{[f.village, f.district, f.state].filter(Boolean).join(", ") || "No location"}</p>
                <p className="mt-2 text-sm text-gray-700 dark:text-gray-300">{f.field_count} field{f.field_count === 1 ? "" : "s"}{f.total_area ? ` · ${f.total_area} ${f.area_unit}` : ""}</p>
              </Link>
            ))}
          </div>
        </>
      )}
    </>
  );
}
