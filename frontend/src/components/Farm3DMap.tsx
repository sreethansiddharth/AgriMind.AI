import maplibregl, { type GeoJSONSource, type Map as MLMap, type Marker } from "maplibre-gl";
import "maplibre-gl/dist/maplibre-gl.css";
import { Box, Check, Crosshair, Eraser, Hand, LocateFixed, Map as MapIcon, PenLine, Plus, Search, Trash2, Undo2, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { createPortal } from "react-dom";
import { crosses, polygonAreaM2 } from "./FarmMap";

/* ===================================================================================================
   3D satellite land marker.
   Real satellite photos (Esri World Imagery: Maxar / Airbus imagery) draped over real terrain heights
   (AWS Terrain Tiles, from SRTM and other public elevation data). The farmer can tilt and rotate the
   view, then mark one or more separate pieces of land by tapping their corners. Corners can be dragged,
   added between two corners, or removed; the area of every piece and the total update live.
   =================================================================================================== */

type Pt = [number, number]; // [lat, lon]
const M2_PER: Record<string, number> = { acre: 4046.856, hectare: 10000, guntha: 101.17 };
const TERRAIN_EXAGGERATION = 1.4; // farmland is flat; a little exaggeration makes slopes and bunds readable
const PIECE_COLOURS = ["#facc15", "#38bdf8", "#f472b6", "#a3e635", "#fb923c", "#c084fc"];

/** GeoJSON Polygon / MultiPolygon -> list of pieces (outer rings only). */
export function piecesFromGeoJson(g: any): Pt[][] {
  if (!g?.coordinates) return [];
  const polys: number[][][][] = g.type === "MultiPolygon" ? g.coordinates : g.type === "Polygon" ? [g.coordinates] : [];
  return polys
    .map((poly) => poly?.[0])
    .filter((ring) => Array.isArray(ring) && ring.length >= 4)
    .map((ring) => ring.slice(0, -1).map((c) => [c[1], c[0]] as Pt));
}

/** Pieces -> GeoJSON (Polygon for one piece, MultiPolygon for several). Pieces with fewer than 3 corners are left out. */
export function piecesToGeoJson(pieces: Pt[][]) {
  const rings = pieces.filter((p) => p.length >= 3).map((p) => [...p, p[0]].map(([la, lo]) => [Number(lo.toFixed(7)), Number(la.toFixed(7))]));
  if (!rings.length) return null;
  return rings.length === 1 ? { type: "Polygon", coordinates: [rings[0]] } : { type: "MultiPolygon", coordinates: rings.map((r) => [r]) };
}

/** Top view (sharpest, terrain off) or 3D view (tilted, real ground heights). */
function setView3d(m: MLMap, on: boolean, bearing = -20, onTilted?: () => void) {
  if (on) {
    // Order matters: turning terrain on while the camera is tilting left the picture blank (MapLibre). So: terrain on,
    // let it settle, then tilt, then nudge the camera once so the draped photo is redrawn.
    const nudge = () => { m.jumpTo({ bearing: m.getBearing() + 0.001 }); m.triggerRepaint(); };
    const tilt = () => {
      m.easeTo({ pitch: 60, bearing, zoom: Math.min(m.getZoom(), 18), duration: 1000 });
      m.once("moveend", () => { nudge(); m.once("idle", () => { nudge(); onTilted?.(); }); window.setTimeout(nudge, 600); });
    };
    try {
      if (!m.getTerrain()) { m.setTerrain({ source: "terrain", exaggeration: TERRAIN_EXAGGERATION }); nudge(); m.once("idle", tilt); return; }
    } catch { /* flat is fine */ }
    tilt();
  } else {
    m.easeTo({ pitch: 0, bearing: 0, duration: 800 });
    m.once("moveend", () => { try { m.setTerrain(null); } catch { /* ignore */ } });
  }
}

const unitName = (unit: string, n: string) => (unit === "acre" ? (n === "1.00" ? "acre" : "acres") : unit === "hectare" ? "ha" : unit === "guntha" ? (n === "1.00" ? "guntha" : "gunthas") : unit);

const fmt = (m2: number, unit: string) => {
  const v = m2 / (M2_PER[unit] ?? M2_PER.acre);
  return v >= 100 ? v.toFixed(0) : v >= 10 ? v.toFixed(1) : v.toFixed(2);
};

/** On phones / HiDPI screens every CSS pixel is 2-3 device pixels; 256px satellite tiles then look soft. Declaring them as 128px makes
 *  MapLibre fetch the next, more detailed zoom level (the photo itself goes up to zoom 19, about 30 cm per pixel here). */
const SAT_TILE = typeof window !== "undefined" && window.devicePixelRatio >= 1.5 ? 128 : 256;
const MAX_ZOOM = 20.5; // beyond the photo's own zoom 19 the last level is enlarged, so you can still look closer
const TOP_ZOOM = 18.6; // opening zoom for a single farm, looking straight down like a phone's map app

const STYLE: maplibregl.StyleSpecification = {
  version: 8,
  sources: {
    satellite: {
      type: "raster", tileSize: SAT_TILE, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"],
      attribution: "Imagery © Esri, Maxar, Earthstar Geographics, and the GIS user community",
    },
    labels: {
      type: "raster", tileSize: 256, maxzoom: 19,
      tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/Reference/World_Boundaries_and_Places/MapServer/tile/{z}/{y}/{x}"],
    },
    terrain: {
      type: "raster-dem", tileSize: 256, maxzoom: 15, encoding: "terrarium",
      tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"],
      attribution: "Terrain: AWS Terrain Tiles (SRTM, USGS and others)",
    },
  },
  layers: [
    { id: "satellite", type: "raster", source: "satellite", paint: { "raster-fade-duration": 150, "raster-contrast": 0.08, "raster-saturation": 0.08 } },
    // No hillshade layer: combined with 3D terrain it made the whole map render blank (tested on GPU and software WebGL).
    { id: "labels", type: "raster", source: "labels", paint: { "raster-opacity": 0.85 } },
  ],
  // Terrain is switched on after the first tiles have drawn (see below), not here: starting with it made the first frames blank.
  // No WebGL "sky" either (it also blanked the map together with terrain); the sky is a CSS gradient behind the canvas.
} as maplibregl.StyleSpecification;

export default function Farm3DMap({ lat, lon, place, boundary, unit, onDone, onClose }: {
  lat: string; lon: string; place: string; boundary: any; unit: string;
  onDone: (geojson: any | null, m2: number) => void;
  onClose: () => void;
}) {
  const el = useRef<HTMLDivElement>(null);
  const map = useRef<MLMap | null>(null);
  const markers = useRef<Marker[]>([]);
  const [pieces, setPieces] = useState<Pt[][]>(() => { const p = piecesFromGeoJson(boundary); return p.length ? p : [[]]; });
  const piecesRef = useRef(pieces);
  piecesRef.current = pieces;
  const [active, setActive] = useState(() => 0);
  const activeRef = useRef(active);
  activeRef.current = active;
  const [drawing, setDrawing] = useState(true);
  const drawingRef = useRef(drawing);
  drawingRef.current = drawing;
  const [tilted, setTilted] = useState(false);
  const [ready, setReady] = useState(false);
  const [search, setSearch] = useState(place);
  const [msg, setMsg] = useState<string | null>(null);
  const [liveAreas, setLiveAreas] = useState<number[] | null>(null); // while a corner is being dragged
  const shownUnit = unit === "bigha" ? "acre" : unit;

  const areas = useMemo(() => liveAreas ?? pieces.map(polygonAreaM2), [pieces, liveAreas]);
  const total = areas.reduce((s, a) => s + a, 0);
  const tangled = useMemo(() => pieces.map(crosses), [pieces]);
  const goodPieces = pieces.filter((p, i) => p.length >= 3 && !tangled[i]).length;

  /* ---------------- map set-up ---------------- */
  useEffect(() => {
    if (!el.current) return;
    const la = parseFloat(lat), lo = parseFloat(lon);
    const start = piecesRef.current.flat();
    const has = Number.isFinite(la) && Number.isFinite(lo);
    const m = new maplibregl.Map({
      container: el.current, style: STYLE, maxPitch: 80, maxZoom: MAX_ZOOM, attributionControl: { compact: true },
      center: start.length ? [start[0][1], start[0][0]] : has ? [lo, la] : [78.9, 20.6],
      zoom: start.length || has ? TOP_ZOOM : 4.5, pitch: 0, bearing: 0,
    });
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    m.addControl(new maplibregl.ScaleControl({ unit: "metric" }), "bottom-left");
    // Set up the drawing as soon as the style is ready, not on "load" (which waits for every tile and can take long on a slow connection).
    let setUp = false;
    const init = () => {
      if (setUp) return;
      setUp = true;
      m.addSource("pieces", { type: "geojson", data: { type: "FeatureCollection", features: [] } });
      m.addLayer({ id: "pieces-fill", type: "fill", source: "pieces", paint: { "fill-color": ["get", "colour"], "fill-opacity": ["case", ["get", "active"], 0.32, 0.2] } });
      m.addLayer({ id: "pieces-line", type: "line", source: "pieces", paint: { "line-color": ["case", ["get", "bad"], "#ef4444", ["get", "colour"]], "line-width": ["case", ["get", "active"], 3.5, 2.5] } });
      setReady(true);
      if (start.length) {
        const b = new maplibregl.LngLatBounds();
        start.forEach(([a, o]) => b.extend([o, a]));
        m.fitBounds(b, { padding: 90, maxZoom: 19, duration: 0 });
      } else if (!has && place.trim()) void findPlace(place, m);
    };
    m.once("style.load", init);
    // Opens looking straight down (sharpest picture); "3D view" tilts it and raises the real ground heights.
    m.on("click", (e) => {
      if (!drawingRef.current) return;
      const i = activeRef.current;
      setPieces((ps) => ps.map((p, j) => (j === i ? [...p, [e.lngLat.lat, e.lngLat.lng] as Pt] : p)));
    });
    map.current = m;
    return () => { markers.current.forEach((k) => k.remove()); m.remove(); map.current = null; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => { if (map.current) map.current.getCanvas().style.cursor = drawing ? "crosshair" : ""; }, [drawing, ready]);

  /* ---------------- drawing: shapes + corner handles ---------------- */
  const pushShapes = (ps: Pt[][]) => {
    const src = map.current?.getSource("pieces") as GeoJSONSource | undefined;
    if (!src) return;
    src.setData({
      type: "FeatureCollection",
      features: ps.map((p, i) => {
        const colour = PIECE_COLOURS[i % PIECE_COLOURS.length];
        const props = { colour, active: i === activeRef.current, bad: crosses(p) };
        if (p.length >= 3) return { type: "Feature", properties: props, geometry: { type: "Polygon", coordinates: [[...p, p[0]].map(([a, o]) => [o, a])] } };
        return { type: "Feature", properties: props, geometry: { type: "LineString", coordinates: p.map(([a, o]) => [o, a]) } };
      }) as any,
    });
  };

  const pushShapesRef = useRef(pushShapes);
  pushShapesRef.current = pushShapes;

  useEffect(() => {
    const m = map.current;
    if (!m || !ready) return;
    pushShapes(pieces);
    markers.current.forEach((k) => k.remove());
    markers.current = [];
    pieces.forEach((p, pi) => {
      const colour = PIECE_COLOURS[pi % PIECE_COLOURS.length];
      const isActive = pi === active;
      // corners
      p.forEach(([a, o], vi) => {
        const node = document.createElement("div");
        node.title = "Drag to move this corner · double-click to remove it";
        node.style.cssText = `width:${isActive ? 18 : 13}px;height:${isActive ? 18 : 13}px;border-radius:9999px;background:${colour};border:2.5px solid #fff;box-shadow:0 1px 4px rgba(0,0,0,.55);cursor:grab`;
        const mk = new maplibregl.Marker({ element: node, draggable: true }).setLngLat([o, a]).addTo(m);
        mk.on("dragstart", () => { if (pi !== activeRef.current) setActive(pi); });
        mk.on("drag", () => {
          // live update without rebuilding the handles, so dragging stays smooth
          const ll = mk.getLngLat();
          const ps = piecesRef.current.map((q, j) => (j === pi ? q.map((v, k) => (k === vi ? [ll.lat, ll.lng] as Pt : v)) : q));
          piecesRef.current = ps;
          pushShapes(ps);
          setLiveAreas(ps.map(polygonAreaM2));
        });
        mk.on("dragend", () => { setLiveAreas(null); setPieces(piecesRef.current); });
        node.addEventListener("dblclick", (ev) => { ev.stopPropagation(); setPieces((ps) => ps.map((q, j) => (j === pi ? q.filter((_, k) => k !== vi) : q))); });
        node.addEventListener("click", (ev) => ev.stopPropagation());
        markers.current.push(mk);
      });
      // "+" handles halfway along each side of the active piece: tap to add a corner there
      if (isActive && p.length >= 3) {
        p.forEach(([a1, o1], vi) => {
          const [a2, o2] = p[(vi + 1) % p.length];
          const node = document.createElement("div");
          node.title = "Tap to add a corner here";
          node.style.cssText = "width:14px;height:14px;border-radius:9999px;background:rgba(255,255,255,.9);color:#1f2937;font:700 12px/13px Inter,sans-serif;text-align:center;box-shadow:0 1px 3px rgba(0,0,0,.5);cursor:copy";
          node.textContent = "+";
          node.addEventListener("click", (ev) => {
            ev.stopPropagation();
            setPieces((ps) => ps.map((q, j) => (j === pi ? [...q.slice(0, vi + 1), [(a1 + a2) / 2, (o1 + o2) / 2] as Pt, ...q.slice(vi + 1)] : q)));
          });
          markers.current.push(new maplibregl.Marker({ element: node }).setLngLat([(o1 + o2) / 2, (a1 + a2) / 2]).addTo(m));
        });
      }
      // area label in the middle of each finished piece
      if (p.length >= 3) {
        const c = p.reduce((s, q) => [s[0] + q[0] / p.length, s[1] + q[1] / p.length], [0, 0]);
        const tag = document.createElement("div");
        tag.style.cssText = `pointer-events:none;padding:3px 8px;border-radius:9999px;background:rgba(15,23,42,.78);color:#fff;font:700 12px Inter,sans-serif;white-space:nowrap;border:1.5px solid ${colour}`;
        tag.textContent = `Piece ${pi + 1} · ${fmt(polygonAreaM2(p), shownUnit)} ${unitName(shownUnit, fmt(polygonAreaM2(p), shownUnit))}`;
        markers.current.push(new maplibregl.Marker({ element: tag }).setLngLat([c[1], c[0]]).addTo(m));
      }
    });
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pieces, active, ready]);

  /* ---------------- actions ---------------- */
  async function findPlace(q: string, m = map.current) {
    setMsg(null);
    if (!q.trim() || !m) return;
    try {
      const r = await fetch(`https://nominatim.openstreetmap.org/search?format=json&limit=1&q=${encodeURIComponent(q)}`);
      const j = await r.json();
      if (!j.length) return setMsg("Could not find that place. Move the map by hand or use your current location.");
      m.flyTo({ center: [parseFloat(j[0].lon), parseFloat(j[0].lat)], zoom: 16, duration: 2200 });
    } catch { setMsg("Place search is not reachable right now. You can still move the map by hand."); }
  }
  const locateMe = () => {
    setMsg(null);
    if (!navigator.geolocation) return setMsg("This device cannot share its location.");
    navigator.geolocation.getCurrentPosition(
      (p) => map.current?.flyTo({ center: [p.coords.longitude, p.coords.latitude], zoom: TOP_ZOOM, duration: 2000 }),
      () => setMsg("Location permission was not given. Search for your village instead."), { enableHighAccuracy: true, timeout: 12000 });
  };
  const toggleTilt = () => {
    const m = map.current; if (!m) return;
    const next = !tilted; setTilted(next);
    setView3d(m, next);
  };
  const addPiece = () => {
    if (pieces[pieces.length - 1]?.length === 0) setActive(pieces.length - 1); // an empty piece is already waiting
    else { setPieces([...pieces, []]); setActive(pieces.length); }
    setDrawing(true);
  };
  const removePiece = (i: number) => {
    setPieces((ps) => { const n = ps.filter((_, j) => j !== i); return n.length ? n : [[]]; });
    setActive((a) => Math.max(0, a >= i ? a - 1 : a));
  };
  const undo = () => setPieces((ps) => ps.map((p, j) => (j === active ? p.slice(0, -1) : p)));
  const done = () => {
    const good = pieces.filter((p, i) => p.length >= 3 && !tangled[i]);
    onDone(piecesToGeoJson(good), good.reduce((s, p) => s + polygonAreaM2(p), 0));
  };

  // Escape closes
  useEffect(() => {
    const k = (e: KeyboardEvent) => { if (e.key === "Escape") onClose(); };
    window.addEventListener("keydown", k);
    return () => window.removeEventListener("keydown", k);
  }, [onClose]);

  const activeLen = pieces[active]?.length ?? 0;
  return createPortal(
    <div className="fixed inset-0 z-[90] flex flex-col bg-black/60 p-0 backdrop-blur-sm sm:p-4" role="dialog" aria-modal="true" aria-label="Mark your land on a 3D satellite map">
      <div className="relative flex min-h-0 flex-1 flex-col overflow-hidden bg-white shadow-2xl sm:rounded-3xl">
        {/* top bar */}
        <div className="flex flex-wrap items-center gap-2 border-b border-gray-100 px-3 py-2.5 sm:px-4">
          <Box className="h-5 w-5 text-leaf-700" />
          <h2 className="mr-auto text-base font-bold text-gray-900">Mark your land on the 3D satellite map</h2>
          {/* not a <form>: this editor is opened from inside the farm form, and Enter must not save the farm */}
          <div className="flex min-w-0 flex-1 items-center gap-1 rounded-xl border border-gray-200 bg-gray-50 px-2 sm:max-w-sm">
            <Search className="h-4 w-4 shrink-0 text-gray-400" />
            <input value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Village, district or place" aria-label="Search for a place"
              onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); e.stopPropagation(); void findPlace(search); } }}
              className="min-w-0 flex-1 border-0 bg-transparent py-1.5 text-sm focus:outline-none focus:ring-0" />
            <button type="button" onClick={() => void findPlace(search)} className="rounded-lg px-2 py-1 text-xs font-semibold text-leaf-700 hover:bg-leaf-50">Go</button>
          </div>
          <button type="button" onClick={onClose} aria-label="Close" className="inline-flex h-9 w-9 items-center justify-center rounded-xl text-gray-500 hover:bg-gray-100"><X className="h-5 w-5" /></button>
        </div>

        <div className="relative min-h-0 flex-1">
          {/* MapLibre's own CSS makes the map element position:relative, so it sits inside a positioned wrapper to fill the area */}
          <div className="absolute inset-0 bg-gradient-to-b from-[#6fb0e3] via-[#bcdcf3] to-[#e8f3fa]"><div ref={el} className="h-full w-full" /></div>

          {/* map tools */}
          <div className="absolute left-3 top-3 flex flex-col gap-2">
            <div className="flex overflow-hidden rounded-xl bg-white/95 shadow-lg ring-1 ring-black/10">
              <button type="button" onClick={() => setDrawing(true)} aria-pressed={drawing}
                className={`inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold ${drawing ? "bg-leaf-600 text-white" : "text-gray-700 hover:bg-gray-50"}`}><PenLine className="h-4 w-4" />Mark corners</button>
              <button type="button" onClick={() => setDrawing(false)} aria-pressed={!drawing}
                className={`inline-flex items-center gap-1.5 px-3 py-2 text-sm font-semibold ${!drawing ? "bg-leaf-600 text-white" : "text-gray-700 hover:bg-gray-50"}`}><Hand className="h-4 w-4" />Look around</button>
            </div>
            <div className="flex gap-2">
              <button type="button" onClick={toggleTilt} className="inline-flex items-center gap-1.5 rounded-xl bg-white/95 px-3 py-2 text-sm font-semibold text-gray-700 shadow-lg ring-1 ring-black/10 hover:bg-white">
                {tilted ? <><MapIcon className="h-4 w-4" />Top view (sharpest)</> : <><Box className="h-4 w-4" />3D view</>}
              </button>
              <button type="button" onClick={locateMe} className="inline-flex items-center gap-1.5 rounded-xl bg-white/95 px-3 py-2 text-sm font-semibold text-gray-700 shadow-lg ring-1 ring-black/10 hover:bg-white"><LocateFixed className="h-4 w-4" />I'm at my farm</button>
            </div>
          </div>

          {/* hint */}
          <div className="pointer-events-none absolute inset-x-0 top-3 flex justify-center px-24">
            <p className="hidden rounded-full bg-slate-900/75 px-4 py-1.5 text-center text-xs font-medium text-white shadow-lg md:block">
              {drawing
                ? activeLen < 3 ? `Tap each corner of piece ${active + 1} in order around the edge.` : "Drag a corner to adjust · tap “+” to add a corner · double-click a corner to remove it"
                : "Drag to move · right-drag (or two fingers) to tilt and turn · scroll to zoom"}
            </p>
          </div>
          {msg && <p className="absolute inset-x-3 top-28 mx-auto w-fit rounded-xl bg-amber-50 px-3 py-2 text-sm text-amber-800 shadow ring-1 ring-amber-200">{msg}</p>}

          {/* pieces + total */}
          <div className="absolute bottom-3 right-3 max-h-[calc(100%-1.5rem)] w-[min(92vw,330px)] overflow-y-auto rounded-2xl bg-white/95 p-3 shadow-2xl ring-1 ring-black/10 backdrop-blur">
            <p className="text-xs font-semibold uppercase tracking-wide text-gray-500">Land you have marked</p>
            <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto">
              {pieces.map((p, i) => (
                <li key={i}>
                  <div role="button" tabIndex={0} onClick={() => { setActive(i); setDrawing(true); }} onKeyDown={(e) => e.key === "Enter" && setActive(i)}
                    className={`flex cursor-pointer items-center gap-2 rounded-xl px-2 py-1.5 text-sm transition ${i === active ? "bg-leaf-50 ring-1 ring-leaf-200" : "hover:bg-gray-50"}`}>
                    <span className="h-3 w-3 shrink-0 rounded-full ring-2 ring-white" style={{ background: PIECE_COLOURS[i % PIECE_COLOURS.length] }} />
                    <span className="flex-1 font-medium text-gray-800">Piece {i + 1}</span>
                    <span className={`tabular-nums ${tangled[i] ? "text-red-600" : "text-gray-700"}`}>
                      {p.length < 3 ? `${p.length}/3 corners` : tangled[i] ? "lines cross" : `${fmt(areas[i] ?? 0, shownUnit)} ${unitName(shownUnit, fmt(areas[i] ?? 0, shownUnit))}`}
                    </span>
                    {(pieces.length > 1 || p.length > 0) && (
                      <button type="button" aria-label={`Remove piece ${i + 1}`} onClick={(e) => { e.stopPropagation(); removePiece(i); }} className="rounded-lg p-1 text-gray-400 hover:bg-red-50 hover:text-red-600"><Trash2 className="h-3.5 w-3.5" /></button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
            <div className="mt-2 flex flex-wrap gap-1.5">
              <button type="button" onClick={addPiece} className="inline-flex items-center gap-1 rounded-lg bg-gray-100 px-2.5 py-1.5 text-xs font-semibold text-gray-700 hover:bg-gray-200"><Plus className="h-3.5 w-3.5" />Add another piece</button>
              <button type="button" onClick={undo} disabled={!activeLen} className="inline-flex items-center gap-1 rounded-lg bg-gray-100 px-2.5 py-1.5 text-xs font-semibold text-gray-700 hover:bg-gray-200 disabled:opacity-40"><Undo2 className="h-3.5 w-3.5" />Undo corner</button>
              <button type="button" onClick={() => { setPieces([[]]); setActive(0); }} className="inline-flex items-center gap-1 rounded-lg bg-gray-100 px-2.5 py-1.5 text-xs font-semibold text-gray-700 hover:bg-gray-200"><Eraser className="h-3.5 w-3.5" />Clear all</button>
            </div>
            <div className="mt-3 rounded-xl bg-gradient-to-br from-leaf-600 to-emerald-600 p-3 text-white">
              <p className="text-xs font-medium text-white/85">Total selected{goodPieces > 1 ? ` (${goodPieces} pieces)` : ""}</p>
              <p className="font-display text-3xl leading-tight">{fmt(total, shownUnit)} <span className="font-sans text-base font-semibold">{unitName(shownUnit, fmt(total, shownUnit))}</span></p>
              <p className="text-xs text-white/85">{(total / 4046.856).toFixed(2)} acres · {(total / 10000).toFixed(2)} ha · {Math.round(total).toLocaleString()} m²</p>
            </div>
            {tangled.some(Boolean) && <p className="mt-2 text-xs text-red-600">A piece with crossing lines is left out. Drag its corners until the lines no longer cross.</p>}
            <button type="button" onClick={done} disabled={!goodPieces}
              className="mt-3 inline-flex w-full items-center justify-center gap-2 rounded-xl bg-leaf-700 px-4 py-2.5 text-sm font-bold text-white shadow-md transition hover:bg-leaf-800 disabled:cursor-not-allowed disabled:opacity-40">
              <Check className="h-4 w-4" />Done · use {fmt(total, shownUnit)} {unitName(shownUnit, fmt(total, shownUnit))} as total area
            </button>
            <p className="mt-2 flex items-start gap-1 text-[11px] leading-snug text-gray-500"><Crosshair className="mt-px h-3 w-3 shrink-0" />Measured from the satellite photo, so it is only as exact as your corners. Check it against your land records.</p>
          </div>
        </div>
      </div>
    </div>,
    document.body,
  );
}

/* ===================================================================================================
   Read-only 3D view of a saved farm, for the farm's own page. Shows every marked piece with its area,
   turns slowly until the user touches it, and can be dragged / tilted / zoomed like the editor.
   =================================================================================================== */
export function Farm3DPreview({ boundary, lat, lon, unit, className = "" }: { boundary: any; lat?: number | null; lon?: number | null; unit: string; className?: string }) {
  const el = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MLMap | null>(null);
  const spinRef = useRef<() => void>(() => {});
  const [in3d, setIn3d] = useState(false);
  const pieces = useMemo(() => piecesFromGeoJson(boundary), [boundary]);
  const shownUnit = unit === "bigha" ? "acre" : unit;

  useEffect(() => {
    if (!el.current) return;
    const all = pieces.flat();
    const hasPin = lat != null && lon != null;
    const m = new maplibregl.Map({
      container: el.current, style: STYLE, maxPitch: 80, maxZoom: MAX_ZOOM, attributionControl: { compact: true }, cooperativeGestures: true,
      center: all.length ? [all[0][1], all[0][0]] : hasPin ? [lon!, lat!] : [78.9, 20.6],
      zoom: all.length || hasPin ? TOP_ZOOM : 4.5, pitch: 0, bearing: 0,
    });
    m.addControl(new maplibregl.NavigationControl({ visualizePitch: true }), "top-right");
    const markers: Marker[] = [];
    let spinning = false;
    let frame = 0;
    const stop = () => { spinning = false; };
    m.on("mousedown", stop); m.on("touchstart", stop); m.on("wheel", stop);

    m.once("style.load", () => {
      m.addSource("pieces", {
        type: "geojson",
        data: { type: "FeatureCollection", features: pieces.map((p, i) => ({
          type: "Feature", properties: { colour: PIECE_COLOURS[i % PIECE_COLOURS.length] },
          geometry: { type: "Polygon", coordinates: [[...p, p[0]].map(([a, o]) => [o, a])] },
        })) } as any,
      });
      m.addLayer({ id: "pieces-fill", type: "fill", source: "pieces", paint: { "fill-color": ["get", "colour"], "fill-opacity": 0.28 } });
      m.addLayer({ id: "pieces-line", type: "line", source: "pieces", paint: { "line-color": ["get", "colour"], "line-width": 3 } });
      pieces.forEach((p, i) => {
        const c = p.reduce((s, q) => [s[0] + q[0] / p.length, s[1] + q[1] / p.length], [0, 0]);
        const area = fmt(polygonAreaM2(p), shownUnit);
        const tag = document.createElement("div");
        tag.style.cssText = `pointer-events:none;padding:3px 8px;border-radius:9999px;background:rgba(15,23,42,.78);color:#fff;font:700 12px Inter,sans-serif;white-space:nowrap;border:1.5px solid ${PIECE_COLOURS[i % PIECE_COLOURS.length]}`;
        tag.textContent = `${pieces.length > 1 ? `Piece ${i + 1} · ` : ""}${area} ${unitName(shownUnit, area)}`;
        markers.push(new maplibregl.Marker({ element: tag }).setLngLat([c[1], c[0]]).addTo(m));
      });
      if (!all.length && hasPin) {
        const pin = document.createElement("div");
        pin.style.cssText = "width:18px;height:18px;border-radius:9999px;background:#2f7d32;border:3px solid #fff;box-shadow:0 1px 6px rgba(0,0,0,.6)";
        markers.push(new maplibregl.Marker({ element: pin }).setLngLat([lon!, lat!]).addTo(m));
      }
      if (all.length) {
        const b = new maplibregl.LngLatBounds();
        all.forEach(([a, o]) => b.extend([o, a]));
        // Frame the land snugly, looking straight down for the sharpest picture.
        m.fitBounds(b, { padding: { top: 40, bottom: 40, left: 60, right: 60 }, maxZoom: 19, duration: 0 });
      }
    });
    // In 3D view the land turns slowly until it is touched.
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const turn = () => { if (!spinning || reduce) return; m.setBearing(m.getBearing() + 0.06); frame = requestAnimationFrame(turn); };
    // called once the 3D tilt has finished (a turning map is never "idle", so the turn must start last)
    spinRef.current = () => { cancelAnimationFrame(frame); spinning = true; frame = requestAnimationFrame(turn); };
    mapRef.current = m;
    return () => { cancelAnimationFrame(frame); markers.forEach((k) => k.remove()); m.remove(); mapRef.current = null; };
  }, [pieces, lat, lon, shownUnit]);

  return (
    <div className={`relative overflow-hidden bg-gradient-to-b from-[#6fb0e3] via-[#bcdcf3] to-[#e8f3fa] ${className}`}>
      <div className="absolute inset-0"><div ref={el} className="h-full w-full" /></div>
      <button type="button"
        onClick={() => { const m = mapRef.current; if (!m) return; const next = !in3d; setIn3d(next); setView3d(m, next, -25, () => spinRef.current()); }}
        className="absolute left-3 top-3 inline-flex items-center gap-1.5 rounded-xl bg-white/95 px-3 py-2 text-sm font-semibold text-gray-700 shadow-lg ring-1 ring-black/10 hover:bg-white">
        {in3d ? <><MapIcon className="h-4 w-4" />Top view (sharpest)</> : <><Box className="h-4 w-4" />3D view</>}
      </button>
    </div>
  );
}
