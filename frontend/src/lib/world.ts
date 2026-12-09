import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api } from "./api";
import { INDIAN_STATES } from "./util";

export type Country = { code: string; name: string; zone: string };
type World = {
  countries: Country[];
  zones: Record<string, { name: string; soils: string[]; irrigation: string[] }>;
  soils: Record<string, { label: string; description: string }>;
  irrigation: Record<string, { label: string; description: string }>;
  acre_countries: string[];
};

export function useWorld() {
  return useQuery<World>({ queryKey: ["world"], queryFn: () => api("/reference/world"), staleTime: Infinity });
}

/** Everything a form needs once a country is chosen: soil and irrigation choices for that region, states (India), default area unit. */
export function useCountryOptions(country?: string | null) {
  const { data: w } = useWorld();
  return useMemo(() => {
    const c = w?.countries.find((x) => x.code === (country ?? "").toUpperCase());
    const zone = c ? w?.zones[c.zone] : undefined;
    const soilIds = zone?.soils ?? (w ? [...Object.keys(w.soils).filter((k) => k !== "unknown"), "unknown"] : []);
    const irrIds = zone?.irrigation ?? (w ? Object.keys(w.irrigation) : []);
    return {
      loaded: !!w,
      countries: (w?.countries ?? []).map((x) => ({ value: x.code, label: x.name })),
      soils: soilIds.map((id) => ({ value: id, label: w?.soils[id]?.label ?? id, hint: w?.soils[id]?.description })),
      irrigation: irrIds.map((id) => ({ value: id, label: w?.irrigation[id]?.label ?? id, hint: w?.irrigation[id]?.description })),
      states: country?.toUpperCase() === "IN" ? INDIAN_STATES : null, // other countries: free-text region
      isIndia: country?.toUpperCase() === "IN",
      zoneName: zone?.name ?? null,
      defaultUnit: w?.acre_countries.includes((country ?? "").toUpperCase()) ? "acre" : "hectare",
    };
  }, [w, country]);
}

export const soilLabel = (w: World | undefined, id?: string | null) => (id ? w?.soils[id]?.label ?? id.replace(/_/g, " ") : "—");
export const irrigationLabel = (w: World | undefined, id?: string | null) => (id ? w?.irrigation[id]?.label ?? id.replace(/_/g, " ") : "—");
