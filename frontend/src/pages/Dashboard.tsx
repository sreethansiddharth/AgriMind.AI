import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowRight, ChevronDown, ClipboardList, Cloud, CloudFog, CloudLightning, CloudRain, CloudSun, Droplets, FlaskConical, Leaf, LocateFixed, Map as MapIcon,
  MapPin, Plus, Search, Snowflake, Sparkles, Sprout, Stethoscope, Sun, Tractor, Wind, X,
} from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { FarmScene, sceneTimeNow } from "../components/FarmHero";
import { CropArt, DoctorArt, EmptyArt, HelpArt, SoilArt, StatArt } from "../components/FarmArt";
import MfaNudge from "../components/MfaNudge";
import { useToast } from "../components/Toast";
import { SavedNote } from "../components/SavedNote";
import { Badge, Button, Card, ErrorNotice, Spinner, Stat, statusTone } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useMe } from "../lib/auth";
import { localToday } from "../lib/calendar";
import { useOnline } from "../lib/offline/status";
import { fmtDate, fmtMoney, label } from "../lib/util";

function weatherIcon(code: number | null | undefined, cls: string) {
  if (code == null) return <CloudSun className={cls} />;
  if (code <= 1) return <Sun className={cls} />;
  if (code === 2) return <CloudSun className={cls} />;
  if (code === 3) return <Cloud className={cls} />;
  if (code <= 48) return <CloudFog className={cls} />;
  if (code >= 95) return <CloudLightning className={cls} />;
  if (code >= 71 && code <= 77) return <Snowflake className={cls} />;
  return <CloudRain className={cls} />;
}

const WEATHER_NOW_MS = 5 * 60_000;

type Place = { key: string; name: string; farmId?: string; lat?: number; lon?: number; custom?: boolean };

const placesKey = (userId?: string) => `agrimind:weather-places:${userId ?? "me"}`;
const chosenKey = (userId?: string) => `agrimind:weather-place:${userId ?? "me"}`;
const readJson = <T,>(k: string, fallback: T): T => { try { return JSON.parse(localStorage.getItem(k) ?? "") as T; } catch { return fallback; } };

/** Live weather inside the greeting banner, for any of the user's farms or places they saved themselves (e.g. "College"). */
function HeroWeather({ farms, userId, country }: { farms: any[]; userId?: string; country?: string }) {
  const [custom, setCustom] = useState<Place[]>(() => readJson(placesKey(userId), []));
  const farmPlaces: Place[] = farms.filter((f) => f.has_location).map((f) => ({ key: `farm:${f.id}`, name: f.name, farmId: f.id }));
  const places = [...farmPlaces, ...custom];
  const [chosen, setChosen] = useState<string>(() => localStorage.getItem(chosenKey(userId)) ?? "");
  const place = places.find((p) => p.key === chosen) ?? places[0];
  const [view, setView] = useState<"weather" | "pick" | "add">("weather");
  const [newName, setNewName] = useState("");
  const [newWhere, setNewWhere] = useState("");
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => { localStorage.setItem(placesKey(userId), JSON.stringify(custom)); }, [custom, userId]);
  const choose = (key: string) => { setChosen(key); localStorage.setItem(chosenKey(userId), key); setView("weather"); };

  const q = useQuery({
    queryKey: ["weather", place?.key],
    queryFn: () => place!.farmId ? api(`/weather/farms/${place!.farmId}`) : api("/weather/point", { query: { lat: place!.lat, lon: place!.lon } }),
    enabled: !!place && view === "weather", staleTime: 5 * 60_000, retry: false,
  });
  const online = useOnline();
  const [, setMinute] = useState(0);   // "now" must stop being said as time passes, also when nothing else changes
  useEffect(() => { const t = window.setInterval(() => setMinute((n) => n + 1), 60_000); return () => window.clearInterval(t); }, []);

  const save = (lat: number, lon: number) => {
    const name = newName.trim() || newWhere.trim() || "My place";
    const p: Place = { key: `place:${Date.now()}`, name, lat: Number(lat.toFixed(4)), lon: Number(lon.toFixed(4)), custom: true };
    setCustom((c) => [...c, p]);
    setNewName(""); setNewWhere(""); setMsg(null);
    choose(p.key);
  };
  const findPlace = async () => {
    if (!newWhere.trim()) return setMsg("Type the town, village or area first.");
    setBusy(true); setMsg(null);
    try {
      const r = await api<{ found: boolean; lat?: number; lon?: number }>("/reference/geocode", { query: { village: newWhere.trim(), country: country || undefined }, toast: false });
      if (r.found && r.lat != null && r.lon != null) save(r.lat, r.lon);
      else setMsg("Couldn't find that place. Try adding the district, e.g. \"Rajendranagar, Hyderabad\".");
    } catch { setMsg("Place search isn't available right now. Try \"Use where I am now\"."); }
    setBusy(false);
  };
  const useHere = () => {
    if (!navigator.geolocation) return setMsg("This device can't share its location.");
    setBusy(true); setMsg(null);
    navigator.geolocation.getCurrentPosition(
      (p) => { setBusy(false); save(p.coords.latitude, p.coords.longitude); },
      () => { setBusy(false); setMsg("Location permission wasn't given. Search for the place instead."); },
      { enableHighAccuracy: false, timeout: 12000 });
  };

  const shell = "block w-full rounded-2xl bg-[#0d2a1c]/40 p-4 text-white ring-1 ring-white/30 backdrop-blur-md sm:w-72";
  const chip = "inline-flex items-center gap-1 rounded-full bg-white/15 px-2 py-0.5 text-xs font-semibold ring-1 ring-white/25 transition hover:bg-white/25";

  if (view === "add") {
    return (
      <div className={shell}>
        <div className="flex items-center justify-between"><p className="text-sm font-bold">Add a place</p>
          <button type="button" onClick={() => { setView(places.length ? "pick" : "weather"); setMsg(null); }} className="text-xs font-semibold text-white/80 hover:text-white">Cancel</button></div>
        <input value={newName} onChange={(e) => setNewName(e.target.value)} placeholder="Name, e.g. College" aria-label="Name for this place"
          className="mt-2 w-full rounded-lg border-0 bg-white/90 px-2.5 py-1.5 text-sm text-gray-900 placeholder:text-gray-500 focus:ring-2 focus:ring-white" />
        <div className="mt-2 flex gap-1.5">
          <input value={newWhere} onChange={(e) => setNewWhere(e.target.value)} placeholder="Town, village or area" aria-label="Where is it"
            onKeyDown={(e) => { if (e.key === "Enter") { e.preventDefault(); void findPlace(); } }}
            className="min-w-0 flex-1 rounded-lg border-0 bg-white/90 px-2.5 py-1.5 text-sm text-gray-900 placeholder:text-gray-500 focus:ring-2 focus:ring-white" />
          <button type="button" onClick={findPlace} disabled={busy} className="rounded-lg bg-white px-2.5 text-xs font-bold text-leaf-800 disabled:opacity-60"><Search className="h-4 w-4" /></button>
        </div>
        <button type="button" onClick={useHere} disabled={busy} className="mt-2 inline-flex items-center gap-1 text-xs font-semibold text-white/90 underline-offset-2 hover:underline disabled:opacity-60">
          <LocateFixed className="h-3.5 w-3.5" />{busy ? "Finding…" : "Use where I am now"}
        </button>
        {msg && <p className="mt-1.5 text-xs text-amber-200">{msg}</p>}
      </div>
    );
  }

  if (view === "pick" || !place) {
    return (
      <div className={shell}>
        <p className="text-sm font-bold">{place ? "Show weather for" : "See the weather for a place"}</p>
        <ul className="mt-2 max-h-36 space-y-1 overflow-y-auto">
          {places.map((p) => (
            <li key={p.key} className="flex items-center gap-1">
              <button type="button" onClick={() => choose(p.key)}
                className={`flex flex-1 items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-sm transition ${p.key === place?.key ? "bg-white text-leaf-800 font-semibold" : "hover:bg-white/15"}`}>
                {p.farmId ? <Tractor className="h-3.5 w-3.5 shrink-0" /> : <MapPin className="h-3.5 w-3.5 shrink-0" />}<span className="truncate">{p.name}</span>
              </button>
              {p.custom && (
                <button type="button" aria-label={`Remove ${p.name}`} title="Remove this place"
                  onClick={() => { setCustom((c) => c.filter((x) => x.key !== p.key)); if (p.key === place?.key) choose(farmPlaces[0]?.key ?? ""); }}
                  className="rounded-lg p-1 text-white/70 hover:bg-white/15 hover:text-white"><X className="h-3.5 w-3.5" /></button>
              )}
            </li>
          ))}
        </ul>
        <div className="mt-2 flex items-center justify-between">
          <button type="button" onClick={() => setView("add")} className={chip}><Plus className="h-3.5 w-3.5" />Add a place</button>
          {place && <button type="button" onClick={() => setView("weather")} className="text-xs font-semibold text-white/80 hover:text-white">Done</button>}
        </div>
      </div>
    );
  }

  const w = q.data;
  const cur = w?.current;
  const today = (w?.days ?? []).find((d: any) => d.kind === "forecast");
  const num = (v: unknown) => (typeof v === "number" ? Math.round(v) : "–");
  // "now" only for an answer just received; otherwise say when the figures are from
  const fresh = online && !q.isError && !w?.stale && Date.now() - q.dataUpdatedAt < WEATHER_NOW_MS;
  const asOf = w?.stale && w.fetched_at ? new Date(w.fetched_at) : new Date(q.dataUpdatedAt);
  const sameDay = asOf.toDateString() === new Date().toDateString();
  const age = !w || !q.dataUpdatedAt ? "" : fresh ? "now"
    : `saved ${asOf.toLocaleString([], sameDay ? { hour: "numeric", minute: "2-digit" } : { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" })}`;
  const header = (
    <div className="flex items-center justify-between gap-2">
      <button type="button" onClick={(e) => { e.preventDefault(); e.stopPropagation(); setView("pick"); }} title="Change place" className={chip}>
        <MapPin className="h-3.5 w-3.5" /><span className="max-w-[9rem] truncate">{place.name}</span><ChevronDown className="h-3.5 w-3.5" />
      </button>
      <span className="text-right text-xs font-medium text-white/75" data-testid="weather-age">{age}</span>
    </div>
  );
  if (q.isLoading) return <div className={shell}>{header}<div className="mt-2 h-[64px] animate-pulse rounded-xl bg-white/15" /></div>;
  if (!w?.available || !cur || cur.temperature_2m == null) {
    return <div className={shell}>{header}<p className="mt-2 text-sm text-white/90">{w?.message ?? (q.error instanceof ApiError && q.error.status !== 0 ? q.error.message : "Weather isn't available for this place right now.")}</p></div>;
  }
  const body = (
    <>
      <div className="mt-1 flex items-center gap-3">
        {weatherIcon(cur.weather_code, "h-10 w-10 shrink-0")}
        <p className="text-4xl font-extrabold leading-none tracking-tight">{num(cur.temperature_2m)}°<span className="text-xl font-semibold">C</span></p>
        {today && <p className="ml-auto text-right text-xs leading-5 text-white/85">High {num(today.temperature_2m_max)}°<br />Low {num(today.temperature_2m_min)}°</p>}
      </div>
      <p className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-white/90">
        <span className="inline-flex items-center gap-1"><Droplets className="h-3.5 w-3.5" />{num(cur.relative_humidity_2m)}% humidity</span>
        <span className="inline-flex items-center gap-1"><Wind className="h-3.5 w-3.5" />{num(cur.wind_speed_10m)} km/h</span>
        {today?.precipitation_probability_max != null && <span className="inline-flex items-center gap-1"><CloudRain className="h-3.5 w-3.5" />{num(today.precipitation_probability_max)}% rain</span>}
      </p>
    </>
  );
  return (
    <div className={shell}>
      {header}
      {place.farmId
        ? <Link to={`/farms/${place.farmId}?tab=weather`} title="Open the full forecast for this farm" className="block rounded-xl transition hover:bg-white/5">{body}</Link>
        : body}
    </div>
  );
}

function Hero({ name, plan: _plan, farms, userId, country, action }: { name: string; plan?: string; farms: any[]; userId?: string; country?: string; action?: ReactNode }) {
  const h = new Date().getHours();
  const part = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  const day = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  return (
    <FarmScene variant="banner" controls="compact" startAt={sceneTimeNow()}
      className="mb-5 min-h-[280px] rounded-3xl text-white shadow-lg shadow-leaf-900/20 ring-1 ring-black/5 sm:min-h-[300px]">
      {/* soft dark wash behind the text so it reads over a bright sky */}
      <div aria-hidden className="pointer-events-none absolute inset-0 !pointer-events-none bg-gradient-to-r from-[#0d2a1c]/60 via-[#0d2a1c]/20 to-transparent" />
      <div className="relative flex flex-1 flex-col gap-5 p-5 sm:flex-row sm:items-start sm:justify-between sm:p-7" onClick={(e) => e.stopPropagation()}>
        <div className="[text-shadow:0_1px_2px_rgba(0,0,0,.35),0_2px_12px_rgba(0,0,0,.25)]">
          <p className="text-sm font-semibold text-white/90">{part} · {day}</p>
          <h1 className="mt-1 font-display text-4xl tracking-tight sm:text-5xl">Namaste, {name}</h1>
          <p className="mt-2 flex flex-wrap items-center gap-2 text-sm font-medium text-white">
            {/* Plan badge commented out for now:
            <span className="inline-flex items-center gap-1 rounded-full bg-white/15 px-2.5 py-0.5 text-xs font-semibold ring-1 ring-white/25"><Leaf className="h-3.5 w-3.5" />{plan} plan</span> */}
            Here is what is happening on your farms today.
          </p>
          {action && <div className="mt-4">{action}</div>}
        </div>
        <HeroWeather farms={farms} userId={userId} country={country} />
      </div>
    </FarmScene>
  );
}

const QUICK = [
  { to: "/crop-recommendation", icon: Sparkles, title: "Crop Advisor", text: "What grows best on your land", Art: CropArt, bg: "from-[#ffb547] via-[#ff9a3d] to-[#f97316]" },
  { to: "/soil-test", icon: FlaskConical, title: "Soil Test", text: "Enter your lab report", Art: SoilArt, bg: "from-[#4fb3f6] via-[#3b9cf0] to-[#2563eb]" },
  { to: "/cases/new", icon: Stethoscope, title: "Plant Doctor", text: "Check a sick plant by photo", Art: DoctorArt, bg: "from-[#ff7a8a] via-[#f5566b] to-[#e11d48]" },
  { to: "/directory", icon: MapIcon, title: "Help & Experts", text: "Experts and centres near your farm", Art: HelpArt, bg: "from-[#a78bfa] via-[#8b5cf6] to-[#6d28d9]" },
];

function QuickActions() {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {QUICK.map((a) => (
        <Link key={a.to} to={a.to}
          className={`group relative isolate min-h-[196px] overflow-hidden rounded-[28px] bg-gradient-to-br ${a.bg} p-4 text-white shadow-[0_18px_36px_-18px_rgba(20,48,74,.55)] ring-2 ring-white/70 transition duration-300 hover:-translate-y-1.5 hover:shadow-[0_26px_44px_-18px_rgba(20,48,74,.6)] active:translate-y-0 active:scale-[.98]`}>
          {/* soft light in the corner, like the sun glow in the landing scene */}
          <span aria-hidden className="absolute -right-10 -top-10 -z-10 h-32 w-32 rounded-full bg-white/20 blur-xl" />
          <a.Art className="pointer-events-none absolute -bottom-1 right-0 -z-10 w-[56%] max-w-[150px] transition duration-300 group-hover:-translate-y-1 group-hover:scale-105" />
          <span className="scene-bob inline-flex h-11 w-11 items-center justify-center rounded-2xl bg-white/95 text-[#14304a] shadow-md"><a.icon className="h-5 w-5" /></span>
          <p className="mt-3 flex items-center gap-1 font-display text-xl leading-tight [text-shadow:0_1px_2px_rgba(0,0,0,.18)]">
            {a.title}<ArrowRight className="h-4 w-4 -translate-x-1 opacity-0 transition group-hover:translate-x-0 group-hover:opacity-100" />
          </p>
          <p className="mt-0.5 max-w-[52%] text-sm font-medium leading-snug text-white/90">{a.text}</p>
        </Link>
      ))}
    </div>
  );
}

function greeting(hour: number) {
  if (hour < 5) return "Working late";
  if (hour < 12) return "Good morning";
  if (hour < 17) return "Good afternoon";
  return "Good evening";
}

/** A friendly once-per-session summary of the farm's day, shown when the homepage opens. */
function WelcomeToast({ d, name, userId }: { d: any; name: string; userId?: string }) {
  const { toast } = useToast();
  useEffect(() => {
    const key = `agrimind:welcomed:${userId ?? "me"}`;
    if (sessionStorage.getItem(key)) return;
    const hello = `${greeting(new Date().getHours())}${name ? `, ${name}` : ""}!`;
    const id = window.setTimeout(() => {
      sessionStorage.setItem(key, "1");
      const due = d.tasks.filter((tk: any) => tk.due_date && tk.due_date <= localToday()).length;
      if (d.farms.length === 0) {
        toast({ tone: "welcome", title: `${hello} Welcome to AgriMind`, description: "Add your first farm to unlock weather, irrigation advice and crop health checks.", action: { label: "Add a farm", to: "/farms?new=1" }, duration: 9000 });
      } else if (d.alerts.length > 0) {
        const a = d.alerts[0];
        toast({ tone: "warning", title: `${hello} ${d.alerts.length} weather alert${d.alerts.length > 1 ? "s" : ""} today`, description: a.title, duration: 9000 });
      } else if (d.open_cases > 0) {
        toast({ tone: "welcome", title: hello, description: `You have ${d.open_cases} open plant case${d.open_cases > 1 ? "s" : ""}. Let's check how they are doing.`, action: { label: "View cases", to: "/cases" }, duration: 8000 });
      } else if (due > 0) {
        toast({ tone: "welcome", title: hello, description: `${due} task${due > 1 ? "s are" : " is"} waiting on your farms today.`, duration: 7000 });
      } else {
        toast({ tone: "welcome", title: hello, description: `All looks calm across your ${d.farms.length} farm${d.farms.length > 1 ? "s" : ""}. Have a good day in the fields.`, duration: 6000 });
      }
    }, 450); // let the page settle in first
    return () => window.clearTimeout(id);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  return null;
}

export default function Dashboard() {
  const { data: me } = useMe();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api("/dashboard") });
  if (q.isLoading) return <Spinner />;
  if (q.error && !q.data) return <ErrorNotice error={q.error} />;   // a failed refresh keeps showing what is there
  const d = q.data;
  const name = me?.profile.display_name.split(" ")[0] ?? "";
  return (
    <>
      <WelcomeToast d={d} name={name} userId={me?.id} />
      <SavedNote query={q} />
      <Hero name={name} plan={d.plan.name} farms={d.farms} userId={me?.id} country={me?.profile.country ?? undefined}
        action={d.farms.length === 0
          ? <Link to="/farms?new=1"><Button className="!bg-none bg-white !text-leaf-800 shadow-md hover:bg-leaf-50"><Plus className="h-4 w-4" />Add your first farm</Button></Link>
          : undefined} />

      <div className="space-y-5">
        <MfaNudge me={me} />
        <QuickActions />

        {d.farms.length === 0 ? (
          <Card>
            <div className="flex flex-col items-center px-2 py-6 text-center">
              <span className="mb-3 inline-flex h-16 w-16 items-center justify-center rounded-full bg-leaf-100 text-leaf-600"><Sprout className="h-8 w-8" /></span>
              <p className="text-lg font-semibold text-gray-900">Add your first farm</p>
              <p className="mt-1 max-w-md text-sm text-gray-600">Tell us about your farm and fields to get weather, irrigation advice and better crop-health checks. You can pin it on a satellite map.</p>
              <Link to="/farms?new=1" className="mt-4 inline-block"><Button><Plus className="h-4 w-4" />Add farm</Button></Link>
            </div>
          </Card>
        ) : (
          <>
            <div className="grid grid-cols-2 gap-3 md:grid-cols-3">
              <Stat art={<StatArt kind="farms" />} tone="amber" label="Farms" value={d.farms.length} hint={`${d.fields} field${d.fields === 1 ? "" : "s"}`} />
              <Stat art={<StatArt kind="crops" />} tone="lime" label="Growing crops" value={d.active_cycles.length} hint={d.active_cycles.length ? "being tracked" : "none yet"} />
              <Stat art={<StatArt kind="cases" />} tone="rose" label="Open plant cases" value={d.open_cases} hint={d.open_cases ? "need attention" : "all plants healthy"} />
              {/* Photo checks usage/limit card commented out:
              <Stat icon={<Camera className="h-5 w-5" />} tone="blue" label="Photo checks this month" value={`${d.usage.crop_scans}${d.usage.crop_scans_limit != null ? ` / ${d.usage.crop_scans_limit}` : ""}`} /> */}
            </div>

            {d.alerts.length > 0 && (
              <Card className="border-amber-200 bg-amber-50/60" title={<span className="flex items-center gap-2"><AlertTriangle className="h-5 w-5 text-amber-600" />Weather alerts</span>}>
                <ul className="divide-y divide-amber-100">
                  {d.alerts.map((a: any) => (
                    <li key={a.id} className="py-2">
                      <div className="flex items-center gap-2"><Badge tone={statusTone(a.severity)}>{a.severity}</Badge><span className="font-medium">{a.title}</span></div>
                      <p className="text-sm text-gray-700">{a.message}</p>
                      <p className="text-xs text-gray-500">{a.source}</p>
                    </li>
                  ))}
                </ul>
              </Card>
            )}

            <div className="grid gap-5 lg:grid-cols-2">
              <Card title={<span className="flex items-center gap-2"><Stethoscope className="h-5 w-5 text-rose-500" />Recent plant cases</span>} actions={<Link to="/cases" className="rounded-full bg-[#14304a]/5 px-3 py-1 text-sm font-semibold text-[#14304a] hover:bg-[#14304a]/10">All cases <ArrowRight className="inline h-4 w-4" /></Link>}>
                {d.recent_cases.length === 0 ? (
                  <div className="flex items-center gap-4 rounded-2xl bg-rose-50/70 p-3"><EmptyArt kind="leaf" />
                    <div><p className="font-semibold text-[#14304a]">No plant problems so far</p><p className="text-sm text-gray-600">If a plant looks sick, take photos and start a check.</p>
                      <Link to="/cases/new" className="mt-1 inline-block text-sm font-bold text-rose-600 hover:underline">Check a plant →</Link></div></div>
                ) : (
                  <ul className="divide-y divide-leaf-50">
                    {d.recent_cases.map((c: any) => (
                      <li key={c.id}><Link to={`/cases/${c.id}`} className="-mx-2 flex items-center gap-3 rounded-xl px-2 py-2 transition hover:bg-leaf-50">
                        {c.thumbnail_url ? <img src={c.thumbnail_url} alt="" className="h-12 w-12 rounded-xl object-cover ring-1 ring-leaf-100" /> : <div className="flex h-12 w-12 items-center justify-center rounded-xl bg-leaf-100 text-leaf-500"><Leaf className="h-5 w-5" /></div>}
                        <div className="flex-1"><p className="font-medium">{c.case_number} · {c.crop_name ?? "Crop not set"}</p><p className="text-xs text-gray-500">{fmtDate(c.updated_at)}</p></div>
                        <Badge tone={statusTone(c.status)}>{label(c.status)}</Badge>
                      </Link></li>
                    ))}
                  </ul>
                )}
              </Card>

              <Card title={<span className="flex items-center gap-2"><ClipboardList className="h-5 w-5 text-sky-500" />Pending tasks</span>}>
                {d.tasks.length === 0 ? (
                  <div className="flex items-center gap-4 rounded-2xl bg-sky-50/70 p-3"><EmptyArt kind="clipboard" />
                    <div><p className="font-semibold text-[#14304a]">All done for now</p><p className="text-sm text-gray-600">Tasks you add on a farm (sowing, spraying, harvest) show up here.</p></div></div>
                ) : (
                  <ul className="divide-y divide-leaf-50">{d.tasks.map((tk: any) => (
                    <li key={tk.id} className="flex items-center justify-between gap-2 py-2"><Link to={`/farms/${tk.farm_id}?tab=tasks`} className="font-medium hover:underline">{tk.title}</Link>
                      <span className="shrink-0 text-xs text-gray-500">{tk.due_date ? `Due ${fmtDate(tk.due_date)}` : ""}</span></li>
                  ))}</ul>
                )}
              </Card>

              <Card title={<span className="flex items-center gap-2"><Sprout className="h-5 w-5 text-lime-600" />Growing now</span>}>
                {d.active_cycles.length === 0 ? (
                  <div className="flex items-center gap-4 rounded-2xl bg-lime-50/80 p-3"><EmptyArt kind="sprout" />
                    <div><p className="font-semibold text-[#14304a]">Nothing growing yet</p><p className="text-sm text-gray-600">Add a crop to a field to follow its growth stages.</p>
                      <Link to="/farms" className="mt-1 inline-block text-sm font-bold text-leaf-700 hover:underline">Go to my farms →</Link></div></div>
                ) : (
                  <ul className="divide-y divide-leaf-50">{d.active_cycles.map((c: any) => (
                    <li key={c.id} className="flex items-center justify-between gap-2 py-2">
                      <Link to={`/farms/${c.farm_id}`} className="font-medium hover:underline">{c.crop_name}{c.variety ? ` (${c.variety})` : ""}</Link>
                      <span className="shrink-0 text-sm text-gray-600">{c.age_days != null ? `${c.age_days} days · ${label(c.stage)}` : "Sowing date not set"}</span>
                    </li>
                  ))}</ul>
                )}
              </Card>

              {d.finance && (
                <Card title={`Money this month (${d.finance.month})`}>
                  <div className="grid grid-cols-3 gap-2 text-center">
                    <div className="rounded-xl bg-leaf-50 p-3"><p className="text-xs text-gray-500">Income</p><p className="font-bold text-leaf-700">{fmtMoney(d.finance.income, d.finance.currency)}</p></div>
                    <div className="rounded-xl bg-red-50 p-3"><p className="text-xs text-gray-500">Expenses</p><p className="font-bold text-red-700">{fmtMoney(d.finance.expense, d.finance.currency)}</p></div>
                    <div className="rounded-xl bg-gray-50 p-3"><p className="text-xs text-gray-500">Net</p><p className="font-bold">{fmtMoney(d.finance.net, d.finance.currency)}</p></div>
                  </div>
                  <p className="mt-2 text-xs text-gray-500">From records you entered.{d.finance.other_currencies?.length > 0 && ` Records in ${d.finance.other_currencies.join(", ")} are not included.`}</p>
                </Card>
              )}
            </div>

            <Card title={<span className="flex items-center gap-2"><Tractor className="h-5 w-5 text-amber-500" />Your farms</span>} actions={<Link to="/farms?new=1" className="rounded-full bg-[#14304a] px-3 py-1 text-sm font-semibold text-white hover:bg-[#1c3f5f]"><Plus className="inline h-4 w-4" /> Add farm</Link>}>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                {d.farms.map((f: any) => (
                  <Link key={f.id} to={`/farms/${f.id}`} className="group flex items-center gap-3 rounded-xl border border-leaf-100 bg-gradient-to-br from-white to-leaf-50/60 p-3 transition hover:-translate-y-0.5 hover:border-leaf-300 hover:shadow-md">
                    <span className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-leaf-100 text-leaf-700"><Tractor className="h-5 w-5" /></span>
                    <span className="min-w-0 flex-1">
                      <span className="block truncate font-semibold">{f.name}</span>
                      <span className="block truncate text-sm text-gray-600">{[f.district, f.state].filter(Boolean).join(", ") || "Location not set"}</span>
                      {!f.has_location && <span className="mt-0.5 block text-xs text-amber-700">Add location for weather</span>}
                    </span>
                    <ArrowRight className="h-4 w-4 text-leaf-500 transition group-hover:translate-x-0.5" />
                  </Link>
                ))}
              </div>
            </Card>
          </>
        )}
      </div>
    </>
  );
}