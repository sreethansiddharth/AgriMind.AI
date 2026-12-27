import { useQuery } from "@tanstack/react-query";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, ApiError } from "./api";

/** What the server knows about a coordinate: the country (ISO code), state and district, already matched to our state list and district names. */
export type Located = {
  found: boolean;
  country?: string | null;
  country_name?: string;
  state?: string | null;
  district?: string | null;
  place?: string | null;
  matched?: boolean;
  district_note?: string | null;
  source?: string;
};

export type LocatorStatus = { status: "idle" | "busy" | "ok" | "none" | "error"; text: string };

export const validCoords = (lat: string, lon: string) =>
  lat.trim() !== "" && lon.trim() !== "" && Number.isFinite(Number(lat)) && Number.isFinite(Number(lon)) && Math.abs(Number(lat)) <= 90 && Math.abs(Number(lon)) <= 180;

/**
 * Looks up the country / state / district of a coordinate (map pin, device location, typed numbers) and hands them to `onLocated`
 * so a form can fill them in. Out-of-date answers (the user moved the pin again meanwhile) are dropped.
 */
export function useLocator(onLocated: (info: Located, lat: string, lon: string) => void) {
  const [state, setState] = useState<LocatorStatus>({ status: "idle", text: "" });
  const seq = useRef(0);
  const cb = useRef(onLocated);
  cb.current = onLocated;
  const run = useCallback(async (lat: string, lon: string) => {
    if (!validCoords(lat, lon)) return;
    const id = ++seq.current;
    setState({ status: "busy", text: "Looking up the country, state and district for this spot…" });
    try {
      const info = await api<Located>("/reference/locate", { query: { lat: Number(lat), lon: Number(lon) } });
      if (id !== seq.current) return;
      if (!info.found) {
        setState({ status: "none", text: "No country was found at this spot (open water?). Please choose them yourself." });
        return;
      }
      cb.current(info, lat, lon);
      setState({ status: "ok", text: [info.district, info.state, info.country_name].filter(Boolean).join(", ") });
    } catch (e) {
      if (id !== seq.current) return;
      setState({ status: "error", text: e instanceof ApiError ? e.message : "Could not look up the place. Please choose the country, state and district yourself." });
    }
  }, []);
  return { ...state, run };
}
export type Locator = ReturnType<typeof useLocator>;

/**
 * The other direction: when a country / state / district is chosen and the location was not set by the user (no pin, no device location),
 * find it on the map and give the coordinates to `onFound`. Waits for typing to pause.
 */
export function usePlaceFinder(opts: { enabled: boolean; country?: string; state?: string; district?: string; village?: string; onFound: (lat: string, lon: string, source: string) => void }) {
  const { enabled, country, state, district, village } = opts;
  const cb = useRef(opts.onFound);
  cb.current = opts.onFound;
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  useEffect(() => {
    const specific = (district ?? "").trim().length >= 3 || (village ?? "").trim().length >= 3 || (state ?? "").trim().length >= 3;
    if (!enabled || !country || !specific) return;
    let live = true;
    const t = setTimeout(async () => {
      setBusy(true);
      try {
        const r = await api<{ found: boolean; lat?: number; lon?: number; source?: string }>("/reference/geocode", {
          query: { country, state: state || undefined, district: district || undefined, village: village || undefined },
        });
        if (!live) return;
        if (r.found && r.lat != null && r.lon != null) {
          cb.current(r.lat.toFixed(5), r.lon.toFixed(5), r.source ?? "");
          setNote(null);
        } else {
          setNote("We couldn't find that place on the map. You can still drop a pin or use your location.");
        }
      } catch {
        if (live) setNote(null);
      } finally {
        if (live) setBusy(false);
      }
    }, 900);
    return () => { live = false; clearTimeout(t); };
  }, [enabled, country, state, district, village]);
  return { busy, note };
}

/** District names of a state in any country (for the district picker). `kind` is "town" where the country has no districts in our data. */
export function useDistricts(country?: string | null, state?: string | null) {
  return useQuery<{ state: string; districts: string[]; kind: "district" | "town" }>({
    queryKey: ["districts", country, state],
    queryFn: () => api("/reference/districts", { query: { country: country ?? "IN", state: state ?? "" } }),
    enabled: !!country && !!state,
    staleTime: Infinity,
  });
}
