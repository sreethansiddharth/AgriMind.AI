import L from "leaflet";
import "leaflet/dist/leaflet.css";
import { Box, Eraser, Map as MapIcon, MapPin, PenLine, Search, Undo2 } from "lucide-react";
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from "react";
import { Button, Spinner } from "./ui";

// The 3D editor (MapLibre GL) is large, so it is only downloaded when the farmer opens it.
const Farm3DMap = lazy(() => import("./Farm3DMap"));

type Pt = [number, number]; // [lat, lon]

/** Area in square metres of a small polygon (a farm): local flat projection + shoelace. Accurate to well under 1% at farm scale. */
export function polygonAreaM2(pts: Pt[]): number {
  if (pts.length < 3) return 0;
  const lat0 = pts.reduce((s, p) => s + p[0], 0) / pts.length;
  const kx = 111320 * Math.cos((lat0 * Math.PI) / 180);
  const ky = 110540;
  const xy = pts.map(([la, lo]) => [lo * kx, la * ky]);
  let a = 0;
  for (let i = 0; i < xy.length; i++) {
    const [x1, y1] = xy[i];
    const [x2, y2] = xy[(i + 1) % xy.length];
    a += x1 * y2 - x2 * y1;
  }
  return Math.abs(a) / 2;
}

export function crosses(pts: Pt[]): boolean {
  const n = pts.length;
  if (n < 4) return false;
  const ccw = (a: Pt, b: Pt, c: Pt) => (c[0] - a[0]) * (b[1] - a[1]) > (b[0] - a[0]) * (c[1] - a[1]);
  const hit = (a: Pt, b: Pt, c: Pt, d: Pt) => ccw(a, c, d) !== ccw(b, c, d) && ccw(a, b, c) !== ccw(a, b, d);
  for (let i = 0; i < n; i++)
    for (let j = i + 1; j < n; j++) {
      if (Math.abs(i - j) <= 1 || (i === 0 && j === n - 1)) continue;
      if (hit(pts[i], pts[(i + 1) % n], pts[j], pts[(j + 1) % n])) return true;
    }
  return false;
}

export function fromGeoJson(g: any): Pt[] {
  if (g?.type === "MultiPolygon") return [];
  const ring: number[][] | undefined = g?.coordinates?.[0];
  if (!ring || ring.length < 4) return [];
  return ring.slice(0, -1).map((c) => [c[1], c[0]] as Pt);
}

/** All outer rings of a Polygon or MultiPolygon (for showing land that is in several pieces). */
function allRings(g: any): Pt[][] {
  const polys: number[][][][] = g?.type === "MultiPolygon" ? g.coordinates : g?.type === "Polygon" ? [g.coordinates] : [];
  return (polys ?? []).map((p) => p?.[0]).filter((r) => Array.isArray(r) && r.length >= 4).map((r) => r.slice(0, -1).map((c) => [c[1], c[0]] as Pt));
}

function toGeoJson(pts: Pt[]) {
  if (pts.length < 3) return null;
  const ring = [...pts, pts[0]].map(([la, lo]) => [Number(lo.toFixed(6)), Number(la.toFixed(6))]);
  return { type: "Polygon", coordinates: [ring] };
}

const dot = (cls: string) => L.divIcon({ className: "", html: `<div class="${cls}"></div>`, iconSize: [22, 22], iconAnchor: [11, 11] });
const VERTEX = dot("h-[18px] w-[18px] rounded-full border-2 border-white bg-amber-400 shadow ring-1 ring-black/40");
const PIN = L.divIcon({
  className: "", iconSize: [28, 36], iconAnchor: [14, 34],
  html: `<svg width="28" height="36" viewBox="0 0 28 36"><path d="M14 0C6.3 0 0 6.2 0 13.9 0 24 14 36 14 36s14-12 14-22.1C28 6.2 21.7 0 14 0z" fill="#2f7d32" stroke="white" stroke-width="2"/><circle cx="14" cy="14" r="5" fill="white"/></svg>`,
});

export default function FarmMap({ lat, lon, place, boundary, unit = "acre", onPin, onShape, onUseArea }: {
  lat: string; lon: string; place: string; boundary: any; unit?: string;
  onPin: (lat: string, lon: string) => void;
  onShape: (geojson: any | null) => void;
  onUseArea: (m2: number) => void;
}) {
  const [open, setOpen] = useState(!!boundary);
  const [show3d, setShow3d] = useState(false);
  const multi = boundary?.type === "MultiPolygon";
  const rings = useMemo(() => allRings(boundary), [boundary]);
  const multiArea = useMemo(() => rings.reduce((s, r) => s + polygonAreaM2(r), 0), [rings]);
  const [mode, setMode] = useState<"pin" | "draw">("pin");
  const [pts, setPts] = useState<Pt[]>(() => fromGeoJson(boundary));
  const [satellite, setSatellite] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<L.Map | null>(null);
  const shapeLayer = useRef<L.LayerGroup | null>(null);
  const pin = useRef<L.Marker | null>(null);
  const sat = useRef<L.TileLayer | null>(null);
  const street = useRef<L.TileLayer | null>(null);
  const modeRef = useRef(mode);
  modeRef.current = mode;
  const cb = useRef({ onPin, onShape });
  cb.current = { onPin, onShape };

  const area = useMemo(() => polygonAreaM2(pts), [pts]);
  const tangled = useMemo(() => crosses(pts), [pts]);

  const update = (next: Pt[]) => {
    setPts(next); cb.current.onShape(toGeoJson(next));
    if (next.length >= 3 && !lat && !lon) cb.current.onPin((next.reduce((s, p) => s + p[0], 0) / next.length).toFixed(5), (next.reduce((s, p) => s + p[1], 0) / next.length).toFixed(5));
  };

  // create the map once it is opened
  useEffect(() => {
    if (!open || !el.current || map.current) return;
    const la = parseFloat(lat), lo = parseFloat(lon);
    const has = Number.isFinite(la) && Number.isFinite(lo);
    const m = L.map(el.current, { center: has ? [la, lo] : [20.6, 78.9], zoom: has ? 17 : 5, maxZoom: 19 });
    sat.current = L.tileLayer("https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}", {
      maxZoom: 19, attribution: "Imagery © Esri, Maxar, Earthstar Geographics",
    }).addTo(m);
    street.current = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", { maxZoom: 19, attribution: "© OpenStreetMap contributors" });
    shapeLayer.current = L.layerGroup().addTo(m);
    m.on("click", (e: L.LeafletMouseEvent) => {
      if (modeRef.current === "draw") setPts((p) => { const n: Pt[] = [...p, [e.latlng.lat, e.latlng.lng]]; cb.current.onShape(toGeoJson(n)); return n; });
      else cb.current.onPin(e.latlng.lat.toFixed(5), e.latlng.lng.toFixed(5));
    });
    map.current = m;
    setTimeout(() => m.invalidateSize(), 50);
    if (pts.length >= 3) m.fitBounds(L.latLngBounds(pts), { maxZoom: 18, padding: [20, 20] });
    return () => { m.remove(); map.current = null; pin.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open]);

  // satellite / street
  useEffect(() => {
    const m = map.current;
    if (!m || !sat.current || !street.current) return;
    if (satellite) { m.removeLayer(street.current); sat.current.addTo(m); } else { m.removeLayer(sat.current); street.current.addTo(m); }
  }, [satellite, open]);

  // the pin follows the latitude / longitude boxes
  useEffect(() => {
    const m = map.current;
    if (!m) return;
    const la = parseFloat(lat), lo = parseFloat(lon);
    if (!Number.isFinite(la) || !Number.isFinite(lo) || Math.abs(la) > 90 || Math.abs(lo) > 180) { pin.current?.remove(); pin.current = null; return; }
    if (!pin.current) {
      pin.current = L.marker([la, lo], { icon: PIN, draggable: true }).addTo(m);
      pin.current.on("dragend", () => { const p = pin.current!.getLatLng(); cb.current.onPin(p.lat.toFixed(5), p.lng.toFixed(5)); });
    } else pin.current.setLatLng([la, lo]);
  }, [lat, lon, open]);

  // the drawn outline
  useEffect(() => {
    const g = shapeLayer.current;
    if (!g || !open) return;
    g.clearLayers();
    if (multi) {
      rings.forEach((r) => L.polygon(r, { color: "#facc15", weight: 3, fillOpacity: 0.2 }).addTo(g));
      if (rings.length) map.current?.fitBounds(L.latLngBounds(rings.flat()), { maxZoom: 18, padding: [20, 20] });
      return;
    }
    if (pts.length >= 3) L.polygon(pts, { color: tangled ? "#dc2626" : "#facc15", weight: 3, fillOpacity: 0.2 }).addTo(g);
    else if (pts.length === 2) L.polyline(pts, { color: "#facc15", weight: 3 }).addTo(g);
    pts.forEach((p, i) => {
      const mk = L.marker(p, { icon: VERTEX, draggable: true }).addTo(g);
      mk.on("dragend", () => { const ll = mk.getLatLng(); update(pts.map((q, j) => (j === i ? [ll.lat, ll.lng] as Pt : q))); });
      mk.on("contextmenu", () => update(pts.filter((_, j) => j !== i))); // right-click / long-press removes a corner
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pts, tangled, open, multi, rings]);

  const editor3d = show3d && (
    <Suspense fallback={<div className="fixed inset-0 z-[90] flex items-center justify-center bg-black/50"><div className="rounded-2xl bg-white p-6"><Spinner /></div></div>}>
      <Farm3DMap lat={lat} lon={lon} place={place} boundary={boundary} unit={unit} onClose={() => setShow3d(false)}
        onDone={(g, m2) => {
          setShow3d(false); setOpen(true);
          setPts(fromGeoJson(g));
          cb.current.onShape(g);
          const all = allRings(g).flat();
          if (all.length && !lat && !lon) cb.current.onPin((all.reduce((s, p) => s + p[0], 0) / all.length).toFixed(5), (all.reduce((s, p) => s + p[1], 0) / all.length).toFixed(5));
          if (m2 > 0) onUseArea(m2);
        }} />
    </Suspense>
  );
  const open3dButton = (
    <Button type="button" onClick={() => setShow3d(true)}><Box className="h-4 w-4" />Mark land on 3D satellite map</Button>
  );

  const find = async () => {
    setMsg(null);
    if (!place.trim()) return setMsg("Fill in the country, state and district above first.");
    setBusy(true);
    try {
      const r = await fetch(`https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(place)}`);
      const j = await r.json();
      if (!j.length) setMsg("Could not find that place. Zoom the map by hand or use your current location.");
      else map.current?.setView([parseFloat(j[0].lat), parseFloat(j[0].lon)], 14);
    } catch { setMsg("The place search is not reachable right now. You can still zoom the map by hand."); }
    setBusy(false);
  };

  // when the map first opens, jump to the place typed above (unless there is already a pin or outline)
  useEffect(() => { if (open && !lat && !lon && pts.length < 3 && place.trim()) void find(); /* eslint-disable-next-line */ }, [open]);

  if (!open) {
    return (
      <div className="rounded-lg border border-dashed border-gray-300 p-3">
        <div className="flex flex-wrap gap-2">
          {open3dButton}
          <Button type="button" variant="secondary" onClick={() => setOpen(true)}><MapIcon className="h-4 w-4" />Pin the farm on a flat map</Button>
        </div>
        <p className="mt-2 text-xs text-gray-500">Optional. On the 3D satellite map you can tilt and turn your land, mark one or more separate pieces by their corners, and get the exact area in acres.</p>
        {editor3d}
      </div>
    );
  }
  const ha = area / 10000;
  return (
    <div className="space-y-2 rounded-lg border border-gray-200 p-3">
      {editor3d}
      <div className="flex flex-wrap gap-2">
        {open3dButton}
        <Button type="button" variant={mode === "pin" ? "primary" : "secondary"} onClick={() => setMode("pin")}><MapPin className="h-4 w-4" />Place pin</Button>
        {!multi && <Button type="button" variant={mode === "draw" ? "primary" : "secondary"} onClick={() => setMode("draw")}><PenLine className="h-4 w-4" />Draw farm outline</Button>}
        <Button type="button" variant="secondary" onClick={find} busy={busy}><Search className="h-4 w-4" />Find my district</Button>
        <Button type="button" variant="secondary" onClick={() => setSatellite((s) => !s)}><MapIcon className="h-4 w-4" />{satellite ? "Street map" : "Satellite"}</Button>
      </div>
      <div ref={el} className="z-0 h-80 w-full overflow-hidden rounded-lg border border-gray-200" />
      <p className="text-xs text-gray-600">
        {mode === "pin"
          ? "Tap the map or drag the green pin onto your farm."
          : "Tap each corner of the farm in order. Drag a corner to adjust it; right-click (or long-press) a corner to remove it."}
      </p>
      {multi && (
        <div className="rounded-lg bg-leaf-50 p-3 text-sm">
          <p className="font-semibold">Your land is marked in {rings.length} pieces: {(multiArea / 4046.856).toFixed(2)} acres · {(multiArea / 10000).toFixed(2)} hectares in total</p>
          <p className="mt-1 text-xs text-gray-600">To change the pieces, open the 3D satellite map.</p>
        </div>
      )}
      {pts.length > 0 && (
        <div className="flex flex-wrap items-center gap-2">
          <Button type="button" variant="secondary" onClick={() => update(pts.slice(0, -1))}><Undo2 className="h-4 w-4" />Undo last corner</Button>
          <Button type="button" variant="secondary" onClick={() => update([])}><Eraser className="h-4 w-4" />Clear outline</Button>
        </div>
      )}
      {pts.length >= 3 && !tangled && (
        <div className="rounded-lg bg-leaf-50 p-3 text-sm">
          <p className="font-semibold">Outlined area: {(area / 4046.856).toFixed(2)} acres · {ha.toFixed(2)} hectares · {Math.round(area).toLocaleString()} m²</p>
          <p className="mt-1 text-xs text-gray-600">Measured from the shape you drew on the satellite image, so it is only as exact as your corners. Check it against your land records.</p>
          <Button type="button" className="mt-2" onClick={() => onUseArea(area)}>Use this as the farm's total area</Button>
        </div>
      )}
      {tangled && <p className="text-sm text-red-700">The outline crosses itself, so the area is not reliable. Drag the corners until the lines no longer cross.</p>}
      {pts.length > 0 && pts.length < 3 && <p className="text-xs text-gray-500">Add at least 3 corners to get an area.</p>}
      {msg && <p className="text-sm text-amber-700">{msg}</p>}
    </div>
  );
}
