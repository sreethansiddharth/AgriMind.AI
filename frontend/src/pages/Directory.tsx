import { useQuery } from "@tanstack/react-query";
import { LocateFixed } from "lucide-react";
import { useEffect, useState } from "react";
import { useKept } from "../lib/kept";
import { Badge, Button, Card, Empty, Input, Notice, PageHeader, Select, Spinner, Tabs } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { INDIAN_STATES, label } from "../lib/util";
import { ExpertCredentials } from "./Expert";
import { CentreItem } from "./PlantDoctor";

export default function Directory() {
  const { data: me } = useMe();
  const [tab, setTab] = useKept<"centres" | "experts">("help.tab", "centres");
  // The list follows the chosen farm: its state, district and coordinates fill the filters, and they update again if the farm's location is edited.
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms"), refetchOnMount: "always" });
  const farmList: any[] = farms.data?.items ?? [];
  const [farmId, setFarmId] = useKept<string>("help.farmId", "");
  const farm = farmList.find((f) => f.id === farmId) ?? farmList[0];
  const [state, setState] = useKept("help.state", me?.profile.state ?? "");
  const [district, setDistrict] = useKept("help.district", me?.profile.district ?? "");
  const [type, setType] = useKept("help.type", "");
  const [expertise, setExpertise] = useKept("help.expertise", "");
  const [search, setSearch] = useKept("help.search", "");
  const [origin, setOrigin] = useKept<{ lat: number; lon: number } | null>("help.origin", null);
  const [locErr, setLocErr] = useState<string | null>(null);
  const [followed, setFollowed] = useKept("help.followed", "");  // the farm details already copied into the filters
  useEffect(() => {
    if (!farm) return;
    const now = JSON.stringify([farm.id, farm.state, farm.district, farm.latitude, farm.longitude]);
    if (now === followed) return;  // coming back to the page keeps your own filters
    setFollowed(now);
    if (farm.state) setState(farm.state);
    setDistrict(farm.district ?? "");
    setOrigin(farm.latitude != null && farm.longitude != null ? { lat: farm.latitude, lon: farm.longitude } : null);
    setUsing("farm");
  }, [farm?.id, farm?.state, farm?.district, farm?.latitude, farm?.longitude]);
  const [using, setUsing] = useKept<"farm" | "me">("help.using", "farm");
  const centres = useQuery({
    queryKey: ["centres", state, district, type, search, origin],
    queryFn: () => api("/support-centres", { query: { state, district, centre_type: type, q: search, lat: origin?.lat, lon: origin?.lon } }),
    enabled: tab === "centres",
  });
  const experts = useQuery({ queryKey: ["experts-dir", state, district, expertise], queryFn: () => api("/experts", { query: { state, district, expertise } }), enabled: tab === "experts" });
  const locate = () => navigator.geolocation?.getCurrentPosition(
    (p) => { setOrigin({ lat: p.coords.latitude, lon: p.coords.longitude }); setUsing("me"); setLocErr(null); },
    () => setLocErr("Location permission not given. Search by state and district instead."));
  return (
    <>
      <PageHeader title="Help & experts" subtitle="Verified agricultural help centres and experts. Every record shows its source and when it was last checked." />
      <Tabs tabs={[{ id: "centres", label: "Help centres" }, { id: "experts", label: "Experts" }]} value={tab} onChange={setTab} />
      <Card className="mb-4">
        {farmList.length > 0 && (
          <div className="mb-3 grid gap-3 sm:grid-cols-2">
            <Select label="Show help near my farm" value={farm?.id ?? ""} onChange={(e) => setFarmId(e.target.value)}
              options={farmList.map((f) => ({ value: f.id, label: `${f.name}${f.district ? ` — ${f.district}` : ""}${f.state ? `, ${f.state}` : ""}` }))} />
            <p className="self-end text-xs text-gray-600">State, district and distance are filled in from this farm and change when you pick another farm or edit its location.</p>
          </div>
        )}
        <div className="grid gap-3 sm:grid-cols-4">
          <Select label="State" value={state} onChange={(e) => setState(e.target.value)} options={INDIAN_STATES} placeholder="All states" />
          <Input label="District" value={district} onChange={(e) => setDistrict(e.target.value)} />
          {tab === "centres" ? (
            <>
              <Select label="Type" value={type} onChange={(e) => setType(e.target.value)} placeholder="All types"
                options={Object.entries(centres.data?.types ?? {}).map(([v, l]) => ({ value: v, label: l as string }))} />
              <Input label="Name contains" value={search} onChange={(e) => setSearch(e.target.value)} />
            </>
          ) : (
            <Select label="Expertise" value={expertise} onChange={(e) => setExpertise(e.target.value)} placeholder="Any"
              options={(experts.data?.expertise_options ?? []).map((v: string) => ({ value: v, label: label(v) }))} />
          )}
        </div>
        {tab === "centres" && (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            <Button variant="secondary" onClick={locate}><LocateFixed className="h-4 w-4" />{origin && using === "me" ? "Using your location" : "Sort by distance from me"}</Button>
            {origin && <span className="text-sm text-gray-600">{using === "farm" && farm ? `Sorted by distance from ${farm.name}` : "Sorted by distance from you"}</span>}
            {origin && <Button variant="ghost" onClick={() => setOrigin(null)}>Stop sorting by distance</Button>}
            {locErr && <span className="text-sm text-amber-700">{locErr}</span>}
          </div>
        )}
      </Card>
      {tab === "centres" ? (
        centres.isLoading ? <Spinner /> : !centres.data?.items.length ? (
          <Empty title="No verified centres found here yet">
            We only list centres from official or trusted sources. Try a wider search, or contact your district agriculture office. You can also ask an expert from a plant case.
          </Empty>
        ) : (
          <>
            <div className="mb-3"><Notice tone="info">{centres.data.note}</Notice></div>
            <ul className="grid gap-3 sm:grid-cols-2">{centres.data.items.map((s: any) => <CentreItem key={s.id} s={s} />)}</ul>
          </>
        )
      ) : experts.isLoading ? <Spinner /> : !experts.data?.items.length ? (
        <Empty title="No verified experts match">Try removing filters. All experts are checked by our team before they can review cases.</Empty>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">{experts.data.items.map((e: any) => (
          <Card key={e.user_id}>
            <p className="font-semibold">{e.full_name}</p>
            <p className="text-sm text-gray-600">{[e.designation, e.organisation_name].filter(Boolean).join(" · ")}</p>
            <div className="mt-2 flex flex-wrap gap-1">{e.expertise.map((x: string) => <Badge key={x} tone="green">{label(x)}</Badge>)}</div>
            {e.crops.length > 0 && <p className="mt-2 text-sm">Crops: {e.crops.map(label).join(", ")}</p>}
            {e.service_states.length > 0 && <p className="text-sm">Serves: {e.service_states.join(", ")}</p>}
            {e.languages?.length > 0 && <p className="text-sm">Speaks: {e.languages.join(", ")}</p>}
            <ExpertCredentials e={e} />
            <p className="mt-2 text-xs text-gray-500">{e.accepting_cases ? "Accepting cases" : "Not accepting new cases"} · verified {e.verified_at?.slice(0, 10)}</p>
            <p className="mt-1 text-xs text-gray-500">To ask this expert, open a plant case and choose them under “Expert help”.</p>
          </Card>
        ))}</div>
      )}
    </>
  );
}
