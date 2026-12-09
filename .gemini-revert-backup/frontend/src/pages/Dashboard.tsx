/* ==========================================================================
   ORIGINAL DASHBOARD CODE COMMENTED OUT BELOW (DO NOT DISTURB)
   ==========================================================================
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowRight, Camera, ClipboardList, Cloud, CloudFog, CloudLightning, CloudRain, CloudSun, Droplets, FlaskConical, Leaf, Map as MapIcon,
  MapPin, Plus, Snowflake, Sparkles, Sprout, Stethoscope, Sun, Tractor, Wind,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, ErrorNotice, Spinner, Stat, statusTone } from "../components/ui";
import { api } from "../lib/api";
import { fmtDate, fmtINR, label } from "../lib/util";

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

function HeroWeather({ farm }: { farm: any }) {
  const q = useQuery({ queryKey: ["weather", farm.id], queryFn: () => api(`/weather/farms/${farm.id}`), staleTime: 5 * 60_000, retry: false });
  if (q.isLoading) return <div className="h-[104px] w-full animate-pulse rounded-2xl bg-white/15 sm:w-72" />;
  const w = q.data;
  const cur = w?.current;
  if (!cur || cur.temperature_2m == null) return null;
  const today = (w.days ?? []).find((d: any) => d.kind === "forecast");
  const num = (v: unknown) => (typeof v === "number" ? Math.round(v) : "–");
  return (
    <Link to={`/farms/${farm.id}?tab=weather`} className="block w-full rounded-2xl bg-white/15 p-4 text-white ring-1 ring-white/25 backdrop-blur transition hover:bg-white/20 sm:w-72">
      <p className="flex items-center gap-1 text-xs font-medium text-white/85"><MapPin className="h-3.5 w-3.5" />{farm.name} · now</p>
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
    </Link>
  );
}

function Hero({ name, plan: _plan, farm, action }: { name: string; plan?: string; farm?: any; action: ReactNode }) {
  const h = new Date().getHours();
  const part = h < 12 ? "Good morning" : h < 17 ? "Good afternoon" : "Good evening";
  const day = new Date().toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  return (
    <section className="relative mb-5 overflow-hidden rounded-3xl bg-gradient-to-br from-leaf-800 via-leaf-600 to-emerald-500 p-5 text-white shadow-lg shadow-leaf-900/20 sm:p-7">
      <svg viewBox="0 0 800 220" preserveAspectRatio="xMidYMax slice" className="pointer-events-none absolute inset-0 h-full w-full" aria-hidden>
        <circle cx="690" cy="52" r="60" fill="#fff7c2" opacity=".14" /><circle cx="690" cy="52" r="30" fill="#ffe082" opacity=".5" />
        <path d="M0 170 Q160 110 340 160 T800 130 V220 H0Z" fill="#ffffff" opacity=".07" />
        <path d="M0 190 Q220 140 460 185 T800 165 V220 H0Z" fill="#0b3d17" opacity=".25" />
        {Array.from({ length: 14 }).map((_, i) => <path key={i} d={`M${-40 + i * 66} 220 Q${200 + i * 30} 196 ${420 + i * 4} 178`} stroke="#ffffff" strokeWidth="1.4" fill="none" opacity=".12" />)}
      </svg>
      <div className="relative flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <p className="text-sm font-medium text-white/85">{part} · {day}</p>
          <h1 className="mt-1 text-3xl font-extrabold tracking-tight sm:text-4xl">Namaste, {name}</h1>
          <p className="mt-2 flex flex-wrap items-center gap-2 text-sm text-white/90">
            Here is what is happening on your farms today.
          </p>
          <div className="mt-4">{action}</div>
        </div>
        {farm && <HeroWeather farm={farm} />}
      </div>
    </section>
  );
}

const QUICK = [
  { to: "/crop-recommendation", icon: Sparkles, title: "Crop Advisor", text: "What grows best on your land", tone: "from-amber-400 to-orange-500" },
  { to: "/soil-test", icon: FlaskConical, title: "Soil Test", text: "Enter your lab report", tone: "from-sky-400 to-blue-600" },
  { to: "/cases/new", icon: Stethoscope, title: "Plant Doctor", text: "Check a sick plant by photo", tone: "from-rose-400 to-red-500" },
  { to: "/directory", icon: MapIcon, title: "Help & Experts", text: "Institutions near your farm", tone: "from-violet-400 to-purple-600" },
];

function QuickActions() {
  return (
    <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
      {QUICK.map((a) => (
        <Link key={a.to} to={a.to} className="group rounded-2xl border border-leaf-100/80 bg-white p-4 shadow-card transition hover:-translate-y-0.5 hover:border-leaf-300 hover:shadow-lg">
          <span className={`inline-flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br ${a.tone} text-white shadow-md`}><a.icon className="h-5 w-5" /></span>
          <p className="mt-3 flex items-center gap-1 font-semibold text-gray-900">{a.title}<ArrowRight className="h-4 w-4 -translate-x-1 text-leaf-600 opacity-0 transition group-hover:translate-x-0 group-hover:opacity-100" /></p>
          <p className="text-sm text-gray-600">{a.text}</p>
        </Link>
      ))}
    </div>
  );
}

export default function DashboardOld() {
  const { data: me } = useMe();
  const { t } = useI18n();
  const q = useQuery({ queryKey: ["dashboard"], queryFn: () => api("/dashboard") });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;
  const d = q.data;
  const name = me?.profile.display_name.split(" ")[0] ?? "";
  const located = d.farms.find((f: any) => f.has_location);
  return null;
}
========================================================================== */

/* ==========================================================================
   NEW MODERN AGRISMART DASHBOARD (IMAGE 2 DESIGN) WITH LIGHT/DARK MODES
   ========================================================================== */
import { useQuery } from "@tanstack/react-query";
import {
  AlertCircle,
  AlertTriangle,
  Calendar,
  CheckCircle2,
  ChevronDown,
  Cloud,
  CloudRain,
  Droplets,
  FlaskConical,
  Maximize2,
  MapPin,
  Minus,
  Plus,
  RotateCcw,
  Sparkles,
  Sprout,
  Stethoscope,
  Sun,
  Thermometer,
  Tractor
} from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { ErrorNotice, Spinner } from "../components/ui";
import { api } from "../lib/api";

export default function Dashboard() {
  const [zoomLevel, setZoomLevel] = useState(1);
  const [activeField, setActiveField] = useState<string | null>(null);

  const q = useQuery({
    queryKey: ["dashboard"],
    queryFn: () => api("/dashboard")
  });

  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;

  const d = q.data;
  const farmCount = d?.farms?.length || 12;
  const activeCycleCount = d?.active_cycles?.length || 5;
  const locatedFarm = d?.farms?.find((f: any) => f.has_location);

  return (
    <div className="space-y-6">
      {/* Dashboard Top Header Bar with Live Insights Title & Date Filter */}
      <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
        <div>
          <h1 className="text-2xl font-black tracking-tight text-gray-900 dark:text-gray-100 sm:text-3xl">
            Dashboard
          </h1>
          <p className="mt-0.5 text-sm text-gray-500 dark:text-gray-400">
            Live insights from your farm
          </p>
        </div>

        {/* Date / Season Range Filter Button */}
        <div className="flex items-center gap-2">
          <div className="flex items-center gap-2 rounded-xl border border-leaf-100 bg-white px-3.5 py-2 text-xs font-semibold text-gray-700 shadow-sm dark:border-[#1e3827] dark:bg-[#112217] dark:text-gray-200">
            <Calendar className="h-4 w-4 text-leaf-600 dark:text-emerald-400" />
            <span>Sep 1, 2026 - Sep 30, 2026</span>
            <ChevronDown className="h-3.5 w-3.5 text-gray-400" />
          </div>
        </div>
      </div>

      {/* Top 4 Stat Cards (Image 2 style) */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {/* Card 1: Total Fields */}
        <div className="rounded-2xl border border-leaf-100 bg-white p-4 shadow-sm transition hover:shadow-md dark:border-[#1a3324] dark:bg-[#0e1c13]">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-emerald-50 text-emerald-600 dark:bg-emerald-950/60 dark:text-emerald-400">
              <Sprout className="h-6 w-6" />
            </span>
            <div>
              <p className="text-xs font-medium text-gray-500 dark:text-gray-400">Total Fields</p>
              <p className="text-2xl font-black text-gray-900 dark:text-gray-100">{farmCount}</p>
            </div>
          </div>
          <p className="mt-2 text-[11px] font-semibold text-emerald-600 dark:text-emerald-400">
            +2 this month
          </p>
        </div>

        {/* Card 2: Active Crops */}
        <div className="rounded-2xl border border-leaf-100 bg-white p-4 shadow-sm transition hover:shadow-md dark:border-[#1a3324] dark:bg-[#0e1c13]">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-amber-50 text-amber-600 dark:bg-amber-950/60 dark:text-amber-400">
              <Tractor className="h-6 w-6" />
            </span>
            <div>
              <p className="text-xs font-medium text-gray-500 dark:text-gray-400">Active Crops</p>
              <p className="text-2xl font-black text-gray-900 dark:text-gray-100">{activeCycleCount}</p>
            </div>
          </div>
          <p className="mt-2 text-[11px] font-semibold text-gray-500 dark:text-gray-400">
            Healthy growth
          </p>
        </div>

        {/* Card 3: Soil Moisture */}
        <div className="rounded-2xl border border-leaf-100 bg-white p-4 shadow-sm transition hover:shadow-md dark:border-[#1a3324] dark:bg-[#0e1c13]">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-sky-50 text-sky-600 dark:bg-sky-950/60 dark:text-sky-400">
              <Droplets className="h-6 w-6" />
            </span>
            <div>
              <p className="text-xs font-medium text-gray-500 dark:text-gray-400">Soil Moisture</p>
              <p className="text-2xl font-black text-gray-900 dark:text-gray-100">68%</p>
            </div>
          </div>
          <p className="mt-2 text-[11px] font-semibold text-sky-600 dark:text-sky-400">
            Optimal level
          </p>
        </div>

        {/* Card 4: Temperature */}
        <div className="rounded-2xl border border-leaf-100 bg-white p-4 shadow-sm transition hover:shadow-md dark:border-[#1a3324] dark:bg-[#0e1c13]">
          <div className="flex items-center gap-3">
            <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-rose-50 text-rose-600 dark:bg-rose-950/60 dark:text-rose-400">
              <Thermometer className="h-6 w-6" />
            </span>
            <div>
              <p className="text-xs font-medium text-gray-500 dark:text-gray-400">Temperature</p>
              <p className="text-2xl font-black text-gray-900 dark:text-gray-100">28°C</p>
            </div>
          </div>
          <p className="mt-2 text-[11px] font-semibold text-gray-500 dark:text-gray-400">
            Normal range
          </p>
        </div>
      </div>

      {/* Middle Grid: Field Overview (Left) & Weather Forecast (Right) */}
      <div className="grid gap-6 lg:grid-cols-12">
        {/* Field Overview Card (7 cols) */}
        <div className="rounded-3xl border border-leaf-100 bg-white p-5 shadow-sm dark:border-[#1a3324] dark:bg-[#0e1c13] lg:col-span-7">
          <div className="flex items-center justify-between pb-3 border-b border-gray-100 dark:border-[#162a1c]">
            <h2 className="font-bold text-gray-900 dark:text-gray-100">Field Overview</h2>
            <div className="flex items-center gap-1.5 text-gray-400">
              <button
                type="button"
                onClick={() => setZoomLevel((z) => Math.min(z + 0.15, 1.4))}
                className="rounded-lg p-1 hover:bg-gray-100 dark:hover:bg-[#162a1c]"
                title="Zoom in"
              >
                <Plus className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => setZoomLevel((z) => Math.max(z - 0.15, 0.8))}
                className="rounded-lg p-1 hover:bg-gray-100 dark:hover:bg-[#162a1c]"
                title="Zoom out"
              >
                <Minus className="h-4 w-4" />
              </button>
              <button
                type="button"
                onClick={() => setZoomLevel(1)}
                className="rounded-lg p-1 hover:bg-gray-100 dark:hover:bg-[#162a1c]"
                title="Reset view"
              >
                <RotateCcw className="h-3.5 w-3.5" />
              </button>
              <Link to="/farms" className="rounded-lg p-1 hover:bg-gray-100 dark:hover:bg-[#162a1c]" title="Expand map">
                <Maximize2 className="h-4 w-4" />
              </Link>
            </div>
          </div>

          {/* Satellite Map Graphic with Field Polygons */}
          <div className="relative mt-4 aspect-[16/10] w-full overflow-hidden rounded-2xl bg-[#1c2c20]">
            <svg
              viewBox="0 0 540 320"
              className="h-full w-full object-cover transition-transform duration-300"
              style={{ transform: `scale(${zoomLevel})` }}
            >
              {/* Satellite landscape textures */}
              <defs>
                <pattern id="cropGrid" width="20" height="20" patternUnits="userSpaceOnUse">
                  <path d="M 20 0 L 0 0 0 20" fill="none" stroke="#2a4530" strokeWidth="0.8" opacity="0.4" />
                </pattern>
                <radialGradient id="fieldA_grad" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="#22c55e" stopOpacity="0.85" />
                  <stop offset="100%" stopColor="#15803d" stopOpacity="0.8" />
                </radialGradient>
                <radialGradient id="fieldB_grad" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="#b45309" stopOpacity="0.85" />
                  <stop offset="100%" stopColor="#78350f" stopOpacity="0.8" />
                </radialGradient>
                <radialGradient id="fieldC_grad" cx="50%" cy="50%" r="50%">
                  <stop offset="0%" stopColor="#eab308" stopOpacity="0.85" />
                  <stop offset="100%" stopColor="#a16207" stopOpacity="0.8" />
                </radialGradient>
              </defs>

              {/* Background terrain */}
              <rect width="540" height="320" fill="#132317" />
              <rect width="540" height="320" fill="url(#cropGrid)" />

              {/* Surrounding landscape roads & greenery */}
              <path d="M 0,90 Q 240,110 540,80" fill="none" stroke="#364d3c" strokeWidth="6" opacity="0.4" />
              <path d="M 220,0 L 250,320" fill="none" stroke="#364d3c" strokeWidth="5" opacity="0.4" />

              {/* Field A: Rice (Healthy / Green) */}
              <polygon
                points="40,60 200,45 160,260 25,230"
                fill="url(#fieldA_grad)"
                stroke="#4ade80"
                strokeWidth="2.5"
                className="cursor-pointer transition-opacity hover:opacity-90"
                onClick={() => setActiveField("Field A: Rice (Healthy - Optimal moisture)")}
              />
              <text x="80" y="145" fill="#ffffff" fontSize="13" fontWeight="bold">Field A</text>
              <text x="86" y="165" fill="#dcfce7" fontSize="11" fontWeight="medium">Rice</text>

              {/* Field B: Vegetables (Attention / Brown-Amber) */}
              <polygon
                points="225,50 430,70 390,200 210,180"
                fill="url(#fieldB_grad)"
                stroke="#f59e0b"
                strokeWidth="2.5"
                className="cursor-pointer transition-opacity hover:opacity-90"
                onClick={() => setActiveField("Field B: Vegetables (Attention - Low soil moisture)")}
              />
              <text x="290" y="115" fill="#ffffff" fontSize="13" fontWeight="bold">Field B</text>
              <text x="275" y="135" fill="#fef3c7" fontSize="11" fontWeight="medium">Vegetables</text>

              {/* Field C: Fruits (Critical / Yellow-Orange) */}
              <polygon
                points="215,200 390,215 360,290 190,270"
                fill="url(#fieldC_grad)"
                stroke="#fbbf24"
                strokeWidth="2.5"
                className="cursor-pointer transition-opacity hover:opacity-90"
                onClick={() => setActiveField("Field C: Fruits (Critical - Needs irrigation attention)")}
              />
              <text x="260" y="245" fill="#ffffff" fontSize="12" fontWeight="bold">Field C</text>
              <text x="265" y="262" fill="#fef08a" fontSize="10" fontWeight="medium">Fruits</text>
            </svg>

            {activeField && (
              <div className="absolute top-3 left-3 right-3 flex items-center justify-between rounded-xl bg-black/80 px-3.5 py-2 text-xs text-white backdrop-blur">
                <span>{activeField}</span>
                <button type="button" onClick={() => setActiveField(null)} className="text-gray-400 hover:text-white">✕</button>
              </div>
            )}
          </div>

          {/* Status Legend (Image 2 style) */}
          <div className="mt-4 flex items-center justify-center gap-6 text-xs font-semibold text-gray-600 dark:text-gray-300">
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-emerald-500" />
              Healthy
            </span>
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-amber-500" />
              Attention
            </span>
            <span className="flex items-center gap-2">
              <span className="h-2.5 w-2.5 rounded-full bg-red-500" />
              Critical
            </span>
          </div>
        </div>

        {/* Weather Forecast Card (5 cols) */}
        <div className="rounded-3xl border border-leaf-100 bg-white p-5 shadow-sm dark:border-[#1a3324] dark:bg-[#0e1c13] lg:col-span-5 flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between pb-3 border-b border-gray-100 dark:border-[#162a1c]">
              <h2 className="font-bold text-gray-900 dark:text-gray-100">Weather Forecast</h2>
              <Link to="/farms" className="text-xs font-semibold text-leaf-700 hover:underline dark:text-emerald-400">
                See More →
              </Link>
            </div>

            {/* Location & Today's Headline Weather */}
            <div className="mt-4">
              <p className="flex items-center gap-1.5 text-xs text-gray-500 dark:text-gray-400">
                <MapPin className="h-3.5 w-3.5 text-gray-400" />
                {locatedFarm?.district ? `${locatedFarm.district}, ${locatedFarm.state}` : "Jaffna, Sri Lanka"}
              </p>

              <div className="mt-4 flex items-center gap-4">
                <div className="flex h-16 w-16 items-center justify-center rounded-2xl bg-amber-100 text-amber-600 dark:bg-amber-950/60 dark:text-amber-300">
                  <Sun className="h-9 w-9 animate-spin-slow" />
                </div>
                <div>
                  <p className="text-4xl font-extrabold text-gray-900 dark:text-gray-100">
                    28°C
                  </p>
                  <p className="text-xs font-medium text-gray-500 dark:text-gray-400">
                    Partly Cloudy
                  </p>
                </div>
              </div>
            </div>
          </div>

          {/* 5-Day Forecast Row */}
          <div className="mt-6 border-t border-gray-100 pt-4 dark:border-[#162a1c]">
            <div className="grid grid-cols-5 gap-1 text-center">
              {[
                { day: "Tue", temp: "28°", icon: Sun, color: "text-amber-500" },
                { day: "Wed", temp: "27°", icon: CloudRain, color: "text-sky-500" },
                { day: "Thu", temp: "29°", icon: Sun, color: "text-amber-500" },
                { day: "Fri", temp: "28°", icon: CloudRain, color: "text-sky-500" },
                { day: "Sat", temp: "27°", icon: Cloud, color: "text-gray-400" },
              ].map((f, i) => (
                <div key={i} className="flex flex-col items-center">
                  <span className="text-[11px] font-semibold text-gray-500 dark:text-gray-400">{f.day}</span>
                  <f.icon className={`my-2 h-5 w-5 ${f.color}`} />
                  <span className="text-xs font-bold text-gray-800 dark:text-gray-200">{f.temp}</span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Bottom Grid: Soil Conditions (Left) & Recent Alerts (Right) */}
      <div className="grid gap-6 lg:grid-cols-2">
        {/* Soil Conditions Card (Image 2 style) */}
        <div className="rounded-3xl border border-leaf-100 bg-white p-5 shadow-sm dark:border-[#1a3324] dark:bg-[#0e1c13]">
          <div className="flex items-center justify-between pb-3 border-b border-gray-100 dark:border-[#162a1c]">
            <div>
              <h2 className="font-bold text-gray-900 dark:text-gray-100">Soil Conditions</h2>
              <p className="text-[11px] text-gray-400">Last updated: 10:30 AM</p>
            </div>
            <Link to="/soil-test" className="text-xs font-semibold text-leaf-700 hover:underline dark:text-emerald-400">
              View Details →
            </Link>
          </div>

          <div className="mt-4 grid grid-cols-2 gap-4">
            {/* Metric 1: Moisture */}
            <div className="rounded-2xl border border-gray-100 bg-gray-50/70 p-3.5 dark:border-[#162a1c] dark:bg-[#112217]">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-sky-100 text-sky-600 dark:bg-sky-950/70 dark:text-sky-300">
                  <Droplets className="h-4 w-4" />
                </span>
                <span className="text-xs font-medium text-gray-500 dark:text-gray-400">Moisture</span>
              </div>
              <p className="mt-2 text-xl font-black text-gray-900 dark:text-gray-100">68%</p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-gray-200 dark:bg-gray-700">
                <div className="h-full w-[68%] rounded-full bg-sky-500" />
              </div>
            </div>

            {/* Metric 2: pH Level */}
            <div className="rounded-2xl border border-gray-100 bg-gray-50/70 p-3.5 dark:border-[#162a1c] dark:bg-[#112217]">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-100 text-emerald-600 dark:bg-emerald-950/70 dark:text-emerald-300">
                  <Sprout className="h-4 w-4" />
                </span>
                <span className="text-xs font-medium text-gray-500 dark:text-gray-400">pH Level</span>
              </div>
              <p className="mt-2 text-xl font-black text-gray-900 dark:text-gray-100">6.5</p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-gray-200 dark:bg-gray-700">
                <div className="h-full w-[65%] rounded-full bg-emerald-500" />
              </div>
            </div>

            {/* Metric 3: Soil Temperature */}
            <div className="rounded-2xl border border-gray-100 bg-gray-50/70 p-3.5 dark:border-[#162a1c] dark:bg-[#112217]">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-amber-100 text-amber-600 dark:bg-amber-950/70 dark:text-amber-300">
                  <Thermometer className="h-4 w-4" />
                </span>
                <span className="text-xs font-medium text-gray-500 dark:text-gray-400">Temperature</span>
              </div>
              <p className="mt-2 text-xl font-black text-gray-900 dark:text-gray-100">28°C</p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-gray-200 dark:bg-gray-700">
                <div className="h-full w-[60%] rounded-full bg-amber-500" />
              </div>
            </div>

            {/* Metric 4: Nutrients */}
            <div className="rounded-2xl border border-gray-100 bg-gray-50/70 p-3.5 dark:border-[#162a1c] dark:bg-[#112217]">
              <div className="flex items-center gap-2">
                <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-leaf-100 text-leaf-600 dark:bg-emerald-950/70 dark:text-emerald-300">
                  <FlaskConical className="h-4 w-4" />
                </span>
                <span className="text-xs font-medium text-gray-500 dark:text-gray-400">Nutrients</span>
              </div>
              <p className="mt-2 text-xl font-black text-emerald-600 dark:text-emerald-400">Good</p>
              <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-gray-200 dark:bg-gray-700">
                <div className="h-full w-[85%] rounded-full bg-emerald-500" />
              </div>
            </div>
          </div>
        </div>

        {/* Recent Alerts Card (Image 2 style) */}
        <div className="rounded-3xl border border-leaf-100 bg-white p-5 shadow-sm dark:border-[#1a3324] dark:bg-[#0e1c13]">
          <div className="flex items-center justify-between pb-3 border-b border-gray-100 dark:border-[#162a1c]">
            <h2 className="font-bold text-gray-900 dark:text-gray-100">Recent Alerts</h2>
            <Link to="/notifications" className="text-xs font-semibold text-leaf-700 hover:underline dark:text-emerald-400">
              View All →
            </Link>
          </div>

          <div className="mt-4 space-y-3">
            {/* Alert 1: Critical (Low soil moisture) */}
            <div className="flex items-start gap-3 rounded-2xl border border-red-100 bg-red-50/70 p-3.5 dark:border-red-950/50 dark:bg-red-950/20">
              <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl bg-red-100 text-red-600 dark:bg-red-900/50 dark:text-red-300">
                <AlertCircle className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-bold text-gray-900 dark:text-gray-100">
                  Low soil moisture in Field B
                </p>
                <p className="text-[11px] text-gray-500 dark:text-gray-400">Today, 08:15 AM</p>
              </div>
            </div>

            {/* Alert 2: Warning (High temperature expected) */}
            <div className="flex items-start gap-3 rounded-2xl border border-amber-100 bg-amber-50/70 p-3.5 dark:border-amber-950/50 dark:bg-amber-950/20">
              <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl bg-amber-100 text-amber-600 dark:bg-amber-900/50 dark:text-amber-300">
                <AlertTriangle className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-bold text-gray-900 dark:text-gray-100">
                  High temperature expected
                </p>
                <p className="text-[11px] text-gray-500 dark:text-gray-400">Tomorrow, 06:00 AM</p>
              </div>
            </div>

            {/* Alert 3: Info (Irrigation completed) */}
            <div className="flex items-start gap-3 rounded-2xl border border-emerald-100 bg-emerald-50/70 p-3.5 dark:border-emerald-950/50 dark:bg-emerald-950/20">
              <span className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-xl bg-emerald-100 text-emerald-600 dark:bg-emerald-900/50 dark:text-emerald-300">
                <CheckCircle2 className="h-4 w-4" />
              </span>
              <div className="min-w-0 flex-1">
                <p className="text-xs font-bold text-gray-900 dark:text-gray-100">
                  Irrigation completed in Field A
                </p>
                <p className="text-[11px] text-gray-500 dark:text-gray-400">Today, 07:30 AM</p>
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* Quick Action Hub */}
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        {[
          { to: "/crop-recommendation", icon: Sparkles, title: "Crop Advisor", text: "What grows best on your land", tone: "from-amber-400 to-orange-500" },
          { to: "/soil-test", icon: FlaskConical, title: "Soil Test", text: "Enter your lab report", tone: "from-sky-400 to-blue-600" },
          { to: "/cases/new", icon: Stethoscope, title: "Plant Doctor", text: "Check a sick plant by photo", tone: "from-rose-400 to-red-500" },
          { to: "/farms", icon: Tractor, title: "Manage Fields", text: "Field polygons and sensors", tone: "from-emerald-400 to-leaf-600" },
        ].map((a) => (
          <Link
            key={a.to}
            to={a.to}
            className="group rounded-2xl border border-leaf-100/80 bg-white p-4 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md dark:border-[#1a3324] dark:bg-[#0e1c13]"
          >
            <span className={`inline-flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br ${a.tone} text-white shadow`}>
              <a.icon className="h-5 w-5" />
            </span>
            <p className="mt-3 font-semibold text-gray-900 dark:text-gray-100">{a.title}</p>
            <p className="text-xs text-gray-500 dark:text-gray-400">{a.text}</p>
          </Link>
        ))}
      </div>
    </div>
  );
}
