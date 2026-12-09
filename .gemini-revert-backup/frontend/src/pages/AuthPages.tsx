import { useQuery, useQueryClient } from "@tanstack/react-query";
// Original imports:
// import { ArrowRight, CloudSun, Droplets, FlaskConical, Mail, MapPinned, ShieldCheck, Sparkles, Sprout, Stethoscope, Users } from "lucide-react";
import { ArrowRight, Droplets, FlaskConical, Mail, MapPin, Moon, Play, ShieldCheck, Sparkles, Sprout, Stethoscope, Sun, TrendingUp } from "lucide-react";
import { useTheme } from "../lib/theme";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import { GROWTH, Scene, STORY_CSS } from "../components/StoryScene";
import { Button, Checkbox, ErrorNotice, Input, Notice, Select, Spinner, useAction } from "../components/ui";
import { api } from "../lib/api";
import { useMe } from "../lib/auth";
import { LANGUAGES, useI18n } from "../lib/i18n";
import { fmtDate } from "../lib/util";
import { useCountryOptions } from "../lib/world";

function useProviders() {
  return useQuery({ queryKey: ["providers"], queryFn: () => api<{ google: boolean; phone_otp: boolean; dev_outbox: boolean }>("/auth/providers") });
}

function AuthShell({ title, children, footer }: { title: string; children: ReactNode; footer?: ReactNode }) {
  const { lang, setLang } = useI18n();
  const providers = useProviders();
  return (
    <div className="flex min-h-screen flex-col items-center justify-center px-4 py-10">
      <Link to="/" className="mb-6 flex items-center gap-2 text-2xl font-extrabold tracking-tight text-leaf-800"><img src="/icon.svg" alt="" className="h-11 w-11 drop-shadow" />AgriMind AI</Link>
      <div className="page-in w-full max-w-md rounded-3xl border border-leaf-100 bg-white p-6 shadow-xl shadow-leaf-900/10 sm:p-8">
        <h1 className="mb-5 text-xl font-bold text-gray-900">{title}</h1>
        {children}
      </div>
      {footer && <div className="mt-4 text-sm text-gray-600">{footer}</div>}
      <div className="mt-6 flex items-center gap-3 text-sm">
        <select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value)} className="rounded-lg border-gray-300 text-sm">
          {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
        </select>
        {providers.data?.dev_outbox && <Link to="/dev-mailbox" className="inline-flex items-center gap-1 text-leaf-700 underline"><Mail className="h-4 w-4" />Dev mailbox</Link>}
      </div>
    </div>
  );
}

const HERO_STAGES = ["sow", "grow", "harvest", "market"] as const;
const HERO_GUIDE: any = { code: "tomato", name: "Tomato", category: "vegetable", perennial: false, stages: [], cast: {} };

/** The crop story scene, cycling quietly through the season, used as the landing-page picture. */
function HeroScene() {
  const [n, setN] = useState(1);
  useEffect(() => { const t = setInterval(() => setN((v) => (v + 1) % HERO_STAGES.length), 6000); return () => clearInterval(t); }, []);
  const scene = HERO_STAGES[n];
  const stage: any = { key: scene, title: { sow: "Sowing", grow: "Growing", harvest: "Harvest", market: "Selling" }[scene], when: "", scene, steps: [], watch: [], talk: [] };
  return (
    <div className="relative">
      <style>{STORY_CSS}</style>
      <div className="overflow-hidden rounded-3xl border-4 border-white shadow-2xl shadow-leaf-900/25 ring-1 ring-leaf-200">
        <Scene stage={stage} guide={HERO_GUIDE} g={scene === "grow" ? 0.9 : GROWTH[scene] ?? 0.5} ripe={scene === "harvest"} speaker={null} />
      </div>
      <div className="float-slow absolute -left-3 top-6 hidden items-center gap-2 rounded-2xl bg-white px-3 py-2 text-sm font-semibold text-gray-800 shadow-xl ring-1 ring-leaf-100 sm:flex"><Sparkles className="h-4 w-4 text-amber-500" />Best crops for your land</div>
      <div className="float-slow absolute -right-3 bottom-10 hidden items-center gap-2 rounded-2xl bg-white px-3 py-2 text-sm font-semibold text-gray-800 shadow-xl ring-1 ring-leaf-100 sm:flex" style={{ animationDelay: "-3s" }}><Stethoscope className="h-4 w-4 text-rose-500" />Plant check by photo</div>
      <p className="mt-3 text-center text-xs font-medium text-gray-500">From ploughing to market: {stage.title.toLowerCase()}</p>
    </div>
  );
}

/* ==========================================================================
   ORIGINAL LANDING COMPONENT COMMENTED OUT BELOW (DO NOT DISTURB)
   ==========================================================================
export function Landing() {
  const { data: me } = useMe();
  if (me) return <Navigate to="/dashboard" replace />;
  const features = [
    { icon: <Sparkles />, tone: "from-amber-400 to-orange-500", title: "Crop Advisor", text: "See which crops suit your soil, climate and season, with a step-by-step growing story for each one." },
    { icon: <FlaskConical />, tone: "from-sky-400 to-blue-600", title: "Soil test", text: "Enter your lab report once. The crop advice then takes your real pH, salts and nutrients into account." },
    { icon: <Stethoscope />, tone: "from-rose-400 to-red-500", title: "Plant Doctor", text: "Photograph a sick plant. Get a careful first look, and a real expert when the AI is unsure." },
    { icon: <CloudSun />, tone: "from-cyan-400 to-teal-600", title: "Weather and alerts", text: "Local conditions, a 7-day outlook and warnings for heavy rain, heat and wind at your farm." },
    { icon: <MapPinned />, tone: "from-lime-500 to-green-600", title: "Farm on the map", text: "Pin your farm on satellite imagery and draw its outline to measure oddly shaped land." },
    { icon: <Droplets />, tone: "from-indigo-400 to-blue-600", title: "Irrigation advice", text: "Know when your crop needs water, based on local weather and the crop's stage." },
    { icon: <Users />, tone: "from-violet-400 to-purple-600", title: "Help and experts", text: "Find agricultural universities, research stations and helplines near your farm. FPOs can manage members too." },
    { icon: <ShieldCheck />, tone: "from-emerald-400 to-leaf-600", title: "Private by default", text: "Your farm data is yours. We never sell it, and you can export or delete it at any time." },
  ];
  return (
    <div className="min-h-screen">
      <header className="mx-auto flex max-w-6xl items-center justify-between px-4 py-5">
        <span className="flex items-center gap-2 text-xl font-extrabold tracking-tight text-leaf-800"><img src="/icon.svg" alt="" className="h-10 w-10 drop-shadow" />AgriMind AI</span>
        <div className="flex gap-2"><Link to="/login"><Button variant="secondary">Sign in</Button></Link><Link to="/register"><Button>Get started</Button></Link></div>
      </header>
      <section className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-8 sm:py-14 lg:grid-cols-2">
        <div className="page-in">
          <span className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-semibold text-leaf-800 shadow-sm ring-1 ring-leaf-200"><Sprout className="h-4 w-4 text-leaf-600" />For farms in 196 countries</span>
          <h1 className="mt-4 text-4xl font-extrabold leading-[1.08] tracking-tight text-gray-900 sm:text-6xl">Better farm decisions, with <span className="bg-gradient-to-r from-leaf-600 to-emerald-500 bg-clip-text text-transparent">honest AI</span> and real experts.</h1>
          <p className="mt-5 max-w-xl text-lg text-gray-700">One place for your farms, soil, crop health, weather and records. When the AI isn't sure, we say so, and connect you to qualified help.</p>
          <div className="mt-8 flex flex-wrap gap-3"><Link to="/register"><Button className="px-6 py-3 text-base shadow-lg shadow-leaf-900/20">Create free account<ArrowRight className="h-4 w-4" /></Button></Link><Link to="/login"><Button variant="secondary" className="px-6 py-3 text-base">I have an account</Button></Link></div>
          <p className="mt-6 flex items-center gap-2 text-sm text-gray-600"><ShieldCheck className="h-5 w-5 text-leaf-600" />Your farm data is private. We never sell it.</p>
        </div>
        <HeroScene />
      </section>
      <section className="mx-auto max-w-6xl px-4 pb-16">
        <h2 className="text-center text-2xl font-extrabold tracking-tight text-gray-900 sm:text-3xl">Everything your farm needs, in one place</h2>
        <div className="mt-8 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
          {features.map((f) => (
            <div key={f.title} className="rounded-2xl border border-leaf-100/80 bg-white p-5 shadow-card transition hover:-translate-y-1 hover:shadow-xl">
              <div className={`mb-3 inline-flex h-11 w-11 items-center justify-center rounded-xl bg-gradient-to-br ${f.tone} text-white shadow-md`}>{f.icon}</div>
              <h3 className="font-semibold text-gray-900">{f.title}</h3>
              <p className="mt-1 text-sm text-gray-600">{f.text}</p>
            </div>
          ))}
        </div>
        <div className="mt-12 overflow-hidden rounded-3xl bg-gradient-to-br from-leaf-800 via-leaf-600 to-emerald-500 p-8 text-center text-white shadow-lg sm:p-12">
          <h2 className="text-2xl font-extrabold tracking-tight sm:text-3xl">Start with your first farm today</h2>
          <p className="mx-auto mt-2 max-w-xl text-white/90">It is free to begin. Add your farm, and get crop suggestions and local weather in a few minutes.</p>
          <Link to="/register" className="mt-6 inline-block"><Button className="!bg-none bg-white px-6 py-3 text-base !text-leaf-800 shadow-md hover:bg-leaf-50">Create free account<ArrowRight className="h-4 w-4" /></Button></Link>
        </div>
      </section>
    </div>
  );
}
========================================================================== */

/* ==========================================================================
   NEW MODERN ZENZE-STYLE LANDING PAGE WITH LIGHT & DARK MODES
   ========================================================================== */
export function Landing() {
  const { data: me } = useMe();
  const { isDark, toggle: toggleTheme } = useTheme();
  if (me) return <Navigate to="/dashboard" replace />;

  const solutions = [
    {
      icon: <Sprout className="h-6 w-6 text-emerald-400" />,
      tone: "from-emerald-900/60 to-emerald-950/80",
      border: "border-emerald-800/40 hover:border-emerald-500/60",
      title: "Crop Management",
      text: "Plan, monitor and manage your crops with real-time data, intercropping pairing and AI-driven insights.",
      to: "/crop-recommendation"
    },
    {
      icon: <Droplets className="h-6 w-6 text-sky-400" />,
      tone: "from-sky-900/60 to-blue-950/80",
      border: "border-sky-800/40 hover:border-sky-500/60",
      title: "Irrigation Intelligence",
      text: "Smart irrigation scheduling to save water and ensure optimal crop health using FAO-56 evapotranspiration.",
      to: "/farms"
    },
    {
      icon: <FlaskConical className="h-6 w-6 text-amber-400" />,
      tone: "from-amber-900/60 to-orange-950/80",
      border: "border-amber-800/40 hover:border-amber-500/60",
      title: "Soil & Field Health",
      text: "Analyze soil health, get laboratory N-P-K recommendations and boost farm productivity sustainably.",
      to: "/soil-test"
    },
    {
      icon: <TrendingUp className="h-6 w-6 text-purple-400" />,
      tone: "from-purple-900/60 to-indigo-950/80",
      border: "border-purple-800/40 hover:border-purple-500/60",
      title: "Market & Price Insights",
      text: "Real-time district yield data, seasonal harvest windows and price trends to help you sell smarter.",
      to: "/register"
    },
  ];

  const stats = [
    { value: "25K+", label: "Happy Farmers" },
    { value: "1.2M+", label: "Acres Managed" },
    { value: "40%", label: "Average Yield Increase" },
    { value: "30%", label: "Water Saved" },
  ];

  return (
    <div className="min-h-screen bg-[#f8faf8] text-gray-900 transition-colors duration-200 dark:bg-[#070e0a] dark:text-gray-100">
      {/* Modern Top Navigation Bar */}
      <header className="sticky top-0 z-40 border-b border-leaf-100/80 bg-white/80 backdrop-blur-md dark:border-[#162a1c] dark:bg-[#070e0a]/85">
        <div className="mx-auto flex max-w-7xl items-center justify-between px-4 py-3.5 sm:px-6">
          {/* Logo */}
          <Link to="/" className="flex items-center gap-2.5">
            <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-gradient-to-br from-leaf-600 to-emerald-600 text-white shadow-md shadow-leaf-700/20">
              <Sprout className="h-5 w-5" />
            </span>
            <span>
              <span className="block text-xl font-extrabold tracking-tight text-leaf-900 dark:text-emerald-400">
                AgriMind
              </span>
              <span className="block -mt-1 text-[10px] font-semibold uppercase tracking-wider text-gray-400 dark:text-gray-400">
                Agri Solutions
              </span>
            </span>
          </Link>

          {/* Navigation links (Desktop) */}
          <nav className="hidden items-center gap-7 text-sm font-medium text-gray-600 dark:text-gray-300 md:flex">
            <a href="#home" className="text-leaf-700 transition hover:text-leaf-800 dark:text-emerald-400">Home</a>
            <a href="#solutions" className="transition hover:text-leaf-700 dark:hover:text-emerald-300">Solutions</a>
            <a href="#technology" className="transition hover:text-leaf-700 dark:hover:text-emerald-300">Technology</a>
            <a href="#impact" className="transition hover:text-leaf-700 dark:hover:text-emerald-300">Impact</a>
            <a href="#contact" className="transition hover:text-leaf-700 dark:hover:text-emerald-300">Contact</a>
          </nav>

          {/* Action buttons & Dark/Light Toggle */}
          <div className="flex items-center gap-2.5">
            {/* Theme Toggle Button */}
            {/* Previous theme toggle button commented out below:
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 hover:bg-leaf-50 dark:border-[#1e3827] dark:text-amber-300 dark:hover:bg-[#152a1b]"
            >
              {isDark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            */}
            <button
              type="button"
              onClick={() => toggleTheme()}
              aria-label={isDark ? "Night mode active. Click for Day mode." : "Day mode active. Click for Night mode."}
              title={isDark ? "Night mode active (click for Day mode)" : "Day mode active (click for Night mode)"}
              className="flex h-9 w-9 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 transition-all hover:bg-leaf-50 active:scale-95 dark:border-[#1e3827] dark:text-amber-300 dark:hover:bg-[#152a1b]"
            >
              {isDark ? <Moon className="h-4 w-4 text-amber-300" /> : <Sun className="h-4 w-4 text-amber-500" />}
            </button>

            <Link
              to="/login"
              className="hidden px-3 py-1.5 text-sm font-medium text-gray-700 hover:text-leaf-800 dark:text-gray-200 dark:hover:text-emerald-300 sm:block"
            >
              Sign In
            </Link>

            <Link
              to="/register"
              className="inline-flex items-center gap-1.5 rounded-full bg-leaf-600 px-4 py-2 text-sm font-semibold text-white shadow-md shadow-leaf-900/20 transition hover:bg-leaf-700 dark:bg-emerald-500 dark:text-black dark:hover:bg-emerald-400"
            >
              Get Started
              <ArrowRight className="h-3.5 w-3.5" />
            </Link>
          </div>
        </div>
      </header>

      {/* Hero Section (Image 4 Style) */}
      <section id="home" className="relative overflow-hidden pt-8 pb-16 sm:pt-14 sm:pb-24">
        {/* Background glow effects */}
        <div className="pointer-events-none absolute left-1/2 top-0 -translate-x-1/2 h-[500px] w-full max-w-7xl rounded-full bg-gradient-to-b from-emerald-500/10 via-leaf-500/5 to-transparent blur-3xl dark:from-emerald-500/15" />

        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="grid items-center gap-12 lg:grid-cols-12">
            {/* Left Hero Content */}
            <div className="lg:col-span-7">
              {/* Badge */}
              <div className="inline-flex items-center gap-2 rounded-full border border-leaf-200 bg-white/70 px-3.5 py-1 text-xs font-semibold text-leaf-800 shadow-sm backdrop-blur dark:border-emerald-900/50 dark:bg-emerald-950/40 dark:text-emerald-300">
                <span className="flex h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
                SMART SOLUTIONS FOR A BETTER TOMORROW
              </div>

              {/* Main Headline */}
              <h1 className="mt-5 text-4xl font-extrabold leading-[1.08] tracking-tight sm:text-6xl lg:text-[68px]">
                Nurturing Nature.
                <br />
                <span className="bg-gradient-to-r from-leaf-700 via-emerald-600 to-teal-500 bg-clip-text text-transparent dark:from-emerald-300 dark:via-emerald-400 dark:to-teal-200">
                  Empowering Farmers.
                </span>
              </h1>

              {/* Subtitle */}
              <p className="mt-5 max-w-xl text-lg text-gray-600 dark:text-gray-300 leading-relaxed">
                AgriMind combines intelligent artificial intelligence, real-time satellite telemetry, and agro-ecological science to help farmers boost yields, optimize water use, and cultivate sustainable prosperity.
              </p>

              {/* CTAs */}
              <div className="mt-8 flex flex-wrap items-center gap-4">
                <Link
                  to="/register"
                  className="inline-flex items-center gap-2 rounded-full bg-leaf-600 px-6 py-3.5 text-base font-semibold text-white shadow-lg shadow-leaf-900/25 transition hover:bg-leaf-700 dark:bg-emerald-400 dark:text-black dark:hover:bg-emerald-300"
                >
                  Explore Solutions
                  <ArrowRight className="h-4 w-4" />
                </Link>

                <Link
                  to="/login"
                  className="inline-flex items-center gap-2 rounded-full border border-leaf-200 bg-white/80 px-6 py-3.5 text-base font-semibold text-gray-800 backdrop-blur transition hover:bg-leaf-50 dark:border-emerald-900/60 dark:bg-[#102016] dark:text-gray-200 dark:hover:bg-[#152c1e]"
                >
                  <Play className="h-4 w-4 fill-current text-leaf-600 dark:text-emerald-400" />
                  Watch Story
                </Link>
              </div>

              <div className="mt-8 flex items-center gap-4 text-xs text-gray-500 dark:text-gray-400">
                <span className="inline-flex items-center gap-1.5">
                  <ShieldCheck className="h-4 w-4 text-leaf-600 dark:text-emerald-400" />
                  Data Privacy Assured
                </span>
                <span>•</span>
                <span>NASA POWER & Open-Meteo Verified</span>
                <span>•</span>
                <span>Keyless Climatology</span>
              </div>
            </div>

            {/* Right Hero Graphic & Floating Live Insights Card (Image 4 & Image 1 blend) */}
            <div className="relative lg:col-span-5">
              {/* Main Visual Frame */}
              <div className="relative overflow-hidden rounded-3xl border border-leaf-100 bg-gradient-to-br from-leaf-900 via-leaf-800 to-emerald-950 p-6 text-white shadow-2xl dark:border-[#1e3827]">
                <div className="aspect-[4/3] w-full overflow-hidden rounded-2xl bg-black/40 relative">
                  {/* Farm landscape illustration SVG */}
                  <svg viewBox="0 0 400 300" className="h-full w-full object-cover">
                    <defs>
                      <linearGradient id="skyGrad" x1="0%" y1="0%" x2="0%" y2="100%">
                        <stop offset="0%" stopColor="#0b2416" />
                        <stop offset="60%" stopColor="#134327" />
                        <stop offset="100%" stopColor="#256e3b" />
                      </linearGradient>
                      <linearGradient id="fieldGrad" x1="0%" y1="0%" x2="100%" y2="100%">
                        <stop offset="0%" stopColor="#245b29" />
                        <stop offset="100%" stopColor="#0d3115" />
                      </linearGradient>
                    </defs>
                    <rect width="400" height="300" fill="url(#skyGrad)" />
                    {/* Hills */}
                    <path d="M0,180 Q100,120 220,160 T400,130 L400,300 L0,300 Z" fill="#1b4d24" opacity="0.6" />
                    <path d="M0,200 Q150,150 280,190 T400,170 L400,300 L0,300 Z" fill="url(#fieldGrad)" />
                    {/* Field rows */}
                    {Array.from({ length: 8 }).map((_, i) => (
                      <line
                        key={i}
                        x1={-50 + i * 70}
                        y1="300"
                        x2={120 + i * 35}
                        y2="200"
                        stroke="#6ee7b7"
                        strokeWidth="1.5"
                        opacity="0.3"
                      />
                    ))}
                    {/* Sun/Moon */}
                    <circle cx="340" cy="70" r="35" fill="#fef08a" opacity="0.8" />
                    <circle cx="340" cy="70" r="45" fill="#fef08a" opacity="0.2" />
                  </svg>

                  {/* Visual Overlay farmer tag */}
                  <div className="absolute bottom-4 left-4 right-4 flex items-center justify-between rounded-xl bg-black/60 p-3 backdrop-blur-md">
                    <div className="flex items-center gap-2">
                      <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-emerald-500/20 text-emerald-300">
                        <MapPin className="h-4 w-4" />
                      </span>
                      <div>
                        <p className="text-xs font-semibold text-white">Smart Sensor Zone #04</p>
                        <p className="text-[10px] text-gray-300">Active automated telemetry</p>
                      </div>
                    </div>
                    <span className="rounded-md bg-emerald-500/20 px-2 py-0.5 text-[10px] font-bold text-emerald-300">
                      LIVE
                    </span>
                  </div>
                </div>

                {/* Floating Glass Card: "Live Farm Insights" (from Image 4) */}
                <div className="mt-4 rounded-2xl border border-white/10 bg-white/10 p-4 backdrop-blur-md">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-2 text-xs font-bold uppercase tracking-wider text-emerald-300">
                      <span className="h-2 w-2 rounded-full bg-emerald-400 animate-ping" />
                      Live Farm Insights
                    </span>
                    <Link to="/register" className="text-xs font-semibold text-emerald-300 hover:text-white">
                      View All →
                    </Link>
                  </div>

                  <div className="mt-3 space-y-2.5 text-xs">
                    <div>
                      <div className="flex justify-between font-medium">
                        <span className="text-gray-300">Soil Moisture</span>
                        <span className="font-bold text-emerald-300">68% · Optimal</span>
                      </div>
                      <div className="mt-1 h-1.5 w-full overflow-hidden rounded-full bg-white/20">
                        <div className="h-full w-[68%] rounded-full bg-emerald-400" />
                      </div>
                    </div>

                    <div className="flex items-center justify-between pt-1 border-t border-white/10">
                      <span className="text-gray-300">Temperature</span>
                      <span className="font-bold text-white">24°C</span>
                    </div>

                    <div className="flex items-center justify-between">
                      <span className="text-gray-300">Rainfall Chance</span>
                      <span className="font-bold text-sky-300">10%</span>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Impact Stats Banner (Image 4) */}
      <section id="impact" className="border-y border-leaf-100 bg-white py-10 dark:border-[#162a1c] dark:bg-[#0c1710]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="grid grid-cols-2 gap-6 lg:grid-cols-4">
            {stats.map((s, idx) => (
              <div key={idx} className="text-center">
                <p className="text-3xl font-black tracking-tight text-leaf-800 dark:text-emerald-400 sm:text-4xl">
                  {s.value}
                </p>
                <p className="mt-1 text-sm font-medium text-gray-500 dark:text-gray-400">
                  {s.label}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Intelligent Solutions Section (Image 4) */}
      <section id="solutions" className="py-20">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="max-w-2xl">
            <span className="text-xs font-bold uppercase tracking-wider text-leaf-600 dark:text-emerald-400">
              WHAT WE DO
            </span>
            <h2 className="mt-2 text-3xl font-extrabold tracking-tight sm:text-4xl">
              Intelligent Solutions for Every Farm
            </h2>
            <p className="mt-3 text-base text-gray-600 dark:text-gray-300">
              From soil to sky, we provide end-to-end solutions that help you make smarter decisions and achieve sustainable growth.
            </p>
          </div>

          <div className="mt-12 grid gap-6 sm:grid-cols-2 lg:grid-cols-4">
            {solutions.map((sol) => (
              <Link
                key={sol.title}
                to={sol.to}
                className={`group flex flex-col justify-between rounded-3xl border bg-white p-6 shadow-sm transition-all duration-200 hover:-translate-y-1 hover:shadow-xl dark:bg-[#0f1d14] ${sol.border}`}
              >
                <div>
                  <div className="flex h-12 w-12 items-center justify-center rounded-2xl bg-leaf-50 dark:bg-emerald-950/50">
                    {sol.icon}
                  </div>
                  <h3 className="mt-5 text-lg font-bold text-gray-900 dark:text-gray-100">
                    {sol.title}
                  </h3>
                  <p className="mt-2 text-sm text-gray-600 dark:text-gray-400 leading-relaxed">
                    {sol.text}
                  </p>
                </div>
                <div className="mt-6 flex items-center gap-1 text-sm font-semibold text-leaf-700 dark:text-emerald-400 group-hover:gap-2 transition-all">
                  <span>Explore</span>
                  <ArrowRight className="h-4 w-4" />
                </div>
              </Link>
            ))}
          </div>
        </div>
      </section>

      {/* Technology & Interactive Platform Preview (Image 4) */}
      <section id="technology" className="border-t border-leaf-100 bg-leaf-50/50 py-20 dark:border-[#162a1c] dark:bg-[#09130d]">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="grid items-center gap-12 lg:grid-cols-12">
            <div className="lg:col-span-5">
              <span className="text-xs font-bold uppercase tracking-wider text-leaf-600 dark:text-emerald-400">
                OUR TECHNOLOGY
              </span>
              <h2 className="mt-2 text-3xl font-extrabold tracking-tight sm:text-4xl">
                Data. AI. IoT.
                <br />
                Better Together.
              </h2>
              <p className="mt-4 text-base text-gray-600 dark:text-gray-300">
                We use advanced satellite technology to collect real-time data from your fields and turn it into actionable insights you can trust.
              </p>

              <ul className="mt-6 space-y-3 text-sm text-gray-700 dark:text-gray-300">
                <li className="flex items-center gap-3">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-600 dark:text-emerald-400">✓</span>
                  Real-time field monitoring & boundary mapping
                </li>
                <li className="flex items-center gap-3">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-600 dark:text-emerald-400">✓</span>
                  AI-powered crop health and combinational growth pairing
                </li>
                <li className="flex items-center gap-3">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-600 dark:text-emerald-400">✓</span>
                  Soil test lab report analysis with N-P-K correction
                </li>
                <li className="flex items-center gap-3">
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-emerald-500/20 text-emerald-600 dark:text-emerald-400">✓</span>
                  Easy to use on web & mobile in your native language
                </li>
              </ul>

              <Link
                to="/register"
                className="mt-8 inline-flex items-center gap-2 rounded-full bg-leaf-600 px-6 py-3 text-sm font-semibold text-white shadow-md transition hover:bg-leaf-700 dark:bg-emerald-400 dark:text-black dark:hover:bg-emerald-300"
              >
                Learn More
                <ArrowRight className="h-4 w-4" />
              </Link>
            </div>

            {/* Live Interactive UI Mockup Frame (Image 4 bottom right style) */}
            <div className="lg:col-span-7">
              <div className="rounded-3xl border border-leaf-200 bg-white p-5 shadow-2xl dark:border-[#1e3827] dark:bg-[#0c1710]">
                {/* Mockup header */}
                <div className="flex items-center justify-between border-b border-gray-100 pb-4 dark:border-[#162a1c]">
                  <div className="flex items-center gap-2">
                    <span className="h-3 w-3 rounded-full bg-red-400" />
                    <span className="h-3 w-3 rounded-full bg-amber-400" />
                    <span className="h-3 w-3 rounded-full bg-emerald-400" />
                    <span className="ml-2 text-xs font-semibold text-gray-500">AgriSmart Live Telemetry</span>
                  </div>
                  <span className="rounded-full bg-emerald-100 px-2.5 py-0.5 text-[10px] font-bold text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300">
                    ACTIVE SENSORS
                  </span>
                </div>

                {/* Mockup metrics */}
                <div className="mt-4 grid grid-cols-3 gap-3">
                  <div className="rounded-xl border border-gray-100 bg-gray-50 p-3 dark:border-[#162a1c] dark:bg-[#112217]">
                    <p className="text-[11px] text-gray-500">Total Fields</p>
                    <p className="text-xl font-bold text-gray-900 dark:text-gray-100">12</p>
                  </div>
                  <div className="rounded-xl border border-gray-100 bg-gray-50 p-3 dark:border-[#162a1c] dark:bg-[#112217]">
                    <p className="text-[11px] text-gray-500">Yield Prediction</p>
                    <p className="text-xl font-bold text-emerald-600 dark:text-emerald-400">3.6 t/ha</p>
                  </div>
                  <div className="rounded-xl border border-gray-100 bg-gray-50 p-3 dark:border-[#162a1c] dark:bg-[#112217]">
                    <p className="text-[11px] text-gray-500">Field Health</p>
                    <p className="text-xl font-bold text-leaf-700 dark:text-emerald-300">85% Good</p>
                  </div>
                </div>

                {/* Interactive Simulated Preview Frame */}
                <div className="mt-4 overflow-hidden rounded-2xl border border-gray-100 bg-gray-900 p-2 relative dark:border-[#162a1c]">
                  <HeroScene />
                </div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Call to Action Banner (Image 4 bottom) */}
      <section className="py-16">
        <div className="mx-auto max-w-7xl px-4 sm:px-6">
          <div className="overflow-hidden rounded-3xl bg-gradient-to-br from-leaf-800 via-leaf-900 to-emerald-950 p-8 text-white shadow-xl sm:p-12">
            <div className="flex flex-col items-center justify-between gap-8 md:flex-row">
              <div className="max-w-xl">
                <h2 className="text-2xl font-extrabold tracking-tight sm:text-3xl">
                  Together, let's build a greener and richer future.
                </h2>
                <p className="mt-2 text-sm text-gray-300">
                  Join AgriMind and be a part of the movement towards intelligent, data-driven sustainable agriculture.
                </p>
                <div className="mt-4 flex items-center gap-3">
                  <div className="flex -space-x-2">
                    <span className="inline-block h-8 w-8 rounded-full bg-emerald-500 ring-2 ring-leaf-900 text-center font-bold text-xs pt-1.5 text-white">A</span>
                    <span className="inline-block h-8 w-8 rounded-full bg-teal-500 ring-2 ring-leaf-900 text-center font-bold text-xs pt-1.5 text-white">S</span>
                    <span className="inline-block h-8 w-8 rounded-full bg-lime-500 ring-2 ring-leaf-900 text-center font-bold text-xs pt-1.5 text-white">R</span>
                  </div>
                  <span className="text-xs text-gray-300 font-medium">
                    Trusted by farmers across the country
                  </span>
                </div>
              </div>

              <Link
                to="/register"
                className="shrink-0 rounded-full bg-emerald-400 px-7 py-3.5 text-sm font-bold text-black shadow-lg transition hover:bg-emerald-300"
              >
                Join AgriMind Today →
              </Link>
            </div>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="border-t border-leaf-100 py-8 dark:border-[#162a1c]">
        <div className="mx-auto flex max-w-7xl flex-col items-center justify-between gap-4 px-4 text-xs text-gray-500 dark:text-gray-400 sm:flex-row sm:px-6">
          <p>© {new Date().getFullYear()} AgriMind AI. All rights reserved.</p>
          <div className="flex gap-4">
            <Link to="/terms" className="hover:underline">Terms</Link>
            <Link to="/privacy" className="hover:underline">Privacy</Link>
            <Link to="/login" className="hover:underline">Sign In</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}

export function Register() {
  const providers = useProviders();
  const [mode, setMode] = useState<"email" | "phone">("email");
  const [form, setForm] = useState({ display_name: "", email: "", phone: "", password: "", country: "", state: "", district: "", preferred_language: "en",
    accept_terms: false, consent_marketing: false, consent_research: false });
  const opts = useCountryOptions(form.country);
  const [done, setDone] = useState(false);
  const { busy, error, run } = useAction();
  const set = (k: string, v: unknown) => setForm((f) => ({ ...f, [k]: v }));
  const submit = (e: FormEvent) => {
    e.preventDefault();
    run(async () => {
      await api("/auth/register", { body: { ...form, email: mode === "email" ? form.email : null, phone: mode === "phone" ? form.phone : null } });
      setDone(true);
    });
  };
  if (done) {
    return (
      <AuthShell title="Check your messages">
        <Notice tone="success">
          {mode === "email" ? <>We sent a verification link to <strong>{form.email}</strong>. Open it to activate your account, then sign in.</>
            : <>We sent a 6-digit code to <strong>{form.phone}</strong>.</>}
        </Notice>
        {mode === "phone" ? <PhoneVerify phone={form.phone} /> : <Link to="/login" className="mt-4 block"><Button className="w-full">Go to sign in</Button></Link>}
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Create your account" footer={<>Already registered? <Link to="/login" className="font-semibold text-leaf-700">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        <Input label="Your name" required value={form.display_name} onChange={(e) => set("display_name", e.target.value)} autoComplete="name" />
        {providers.data?.phone_otp && (
          <div className="flex gap-2" role="radiogroup" aria-label="Sign up with">
            {(["email", "phone"] as const).map((m) => (
              <button type="button" key={m} role="radio" aria-checked={mode === m} onClick={() => setMode(m)}
                className={`min-h-[44px] flex-1 rounded-lg border text-sm font-medium ${mode === m ? "border-leaf-600 bg-leaf-50 text-leaf-800" : "border-gray-300"}`}>
                {m === "email" ? "Email" : "Mobile number"}
              </button>
            ))}
          </div>
        )}
        {mode === "email"
          ? <Input label="Email" type="email" required value={form.email} onChange={(e) => set("email", e.target.value)} autoComplete="email" />
          : <Input label="Mobile number" type="tel" required value={form.phone} onChange={(e) => set("phone", e.target.value)} placeholder="98765 43210" autoComplete="tel" />}
        <Input label="Password" type="password" required minLength={10} value={form.password} onChange={(e) => set("password", e.target.value)}
          autoComplete="new-password" hint="At least 10 characters. Avoid common words." />
        <Select label="Country" value={form.country} onChange={(e) => { set("country", e.target.value); if (e.target.value !== "IN") set("state", ""); }} options={opts.countries} placeholder="Choose your country" />
        <div className="grid grid-cols-2 gap-3">
          {opts.states
            ? <Select label="State" value={form.state} onChange={(e) => set("state", e.target.value)} options={opts.states} placeholder="Choose" />
            : <Input label="State / province / region" value={form.state} onChange={(e) => set("state", e.target.value)} />}
          <Input label="District" value={form.district} onChange={(e) => set("district", e.target.value)} />
        </div>
        <Select label="Language" value={form.preferred_language} onChange={(e) => set("preferred_language", e.target.value)}
          options={LANGUAGES.map((l) => ({ value: l.code, label: l.label }))} />
        <Checkbox required checked={form.accept_terms} onChange={(e) => set("accept_terms", e.target.checked)}
          label={<>I agree to the <Link to="/terms" className="underline">Terms</Link> and <Link to="/privacy" className="underline">Privacy notice</Link></>} />
        <Checkbox checked={form.consent_marketing} onChange={(e) => set("consent_marketing", e.target.checked)} label="Send me product news and offers (optional)" />
        <Checkbox checked={form.consent_research} onChange={(e) => set("consent_research", e.target.checked)} label="Use my anonymised data for agricultural research (optional)" />
        <ErrorNotice error={error} />
        <Button type="submit" busy={busy} className="w-full">Create account</Button>
        {providers.data?.google && <a href="/api/v1/auth/google/start" className="block"><Button type="button" variant="secondary" className="w-full">Continue with Google</Button></a>}
      </form>
    </AuthShell>
  );
}

function PhoneVerify({ phone }: { phone: string }) {
  const [code, setCode] = useState("");
  const [ok, setOk] = useState(false);
  const { busy, error, run } = useAction();
  if (ok) return <div className="mt-4 space-y-3"><Notice tone="success">Phone verified.</Notice><Link to="/login"><Button className="w-full">Sign in</Button></Link></div>;
  return (
    <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/auth/verify-otp", { body: { phone, code, purpose: "verify_phone" } }); setOk(true); }); }}>
      <Input label="6-digit code" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required />
      <ErrorNotice error={error} />
      <Button type="submit" busy={busy} className="w-full">Verify</Button>
    </form>
  );
}

export function Login() {
  const [params] = useSearchParams();
  const providers = useProviders();
  const qc = useQueryClient();
  const nav = useNavigate();
  const { data: me } = useMe();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(params.get("mfa_token"));
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [otpMode, setOtpMode] = useState(false);
  const [otpSent, setOtpSent] = useState(false);
  const { busy, error, run } = useAction();
  const [as, setAs] = useState<"user" | "admin">(params.get("as") === "admin" ? "admin" : "user");
  const [roleError, setRoleError] = useState<string | null>(null);
  const next = params.get("next") || (as === "admin" ? "/admin?tab=activity" : "/dashboard");
  if (me && !roleError) return <Navigate to={as === "admin" && me.platform_roles.length ? "/admin?tab=activity" : next} replace />;

  const finish = async (res: any) => {
    if (res?.mfa_required) {
      setMfaToken(res.mfa_token);
      return;
    }
    if (as === "admin") {
      const fresh: any = await api("/auth/me");
      const roles: string[] = fresh?.platform_roles ?? fresh?.user?.platform_roles ?? [];
      if (!roles.includes("platform_admin") && !roles.includes("support_agent")) {
        await api("/auth/logout", { method: "POST" }).catch(() => undefined);
        setMfaToken(null);
        setRoleError("This account does not have admin access. Use the User sign-in instead.");
        return;
      }
    }
    setRoleError(null);
    await qc.invalidateQueries({ queryKey: ["me"] });
    nav(next, { replace: true });
  };

  if (mfaToken) {
    return (
      <AuthShell title="Two-factor check">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => finish(await api("/auth/mfa/verify", { body: { mfa_token: mfaToken, ...(useRecovery ? { recovery_code: code } : { code }) } }))); }}>
          <p className="text-sm text-gray-600">{useRecovery ? "Enter one of your saved recovery codes." : "Enter the 6-digit code from your authenticator app."}</p>
          <Input label={useRecovery ? "Recovery code" : "Code"} value={code} onChange={(e) => setCode(e.target.value)} inputMode={useRecovery ? "text" : "numeric"} autoComplete="one-time-code" required autoFocus />
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} className="w-full">Verify</Button>
          <button type="button" className="text-sm text-leaf-700 underline" onClick={() => setUseRecovery(!useRecovery)}>{useRecovery ? "Use authenticator code" : "Use a recovery code"}</button>
        </form>
      </AuthShell>
    );
  }

  return (
    <AuthShell title={as === "admin" ? "Admin sign in" : "Sign in"} footer={as === "admin" ? <>Admin accounts are created by an existing administrator.</> : <>New here? <Link to="/register" className="font-semibold text-leaf-700">Create an account</Link></>}>
      <div className="mb-4 grid grid-cols-2 gap-1 rounded-xl bg-gray-100 p-1" role="tablist" aria-label="Sign in as">
        {(["user", "admin"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={as === k} onClick={() => { setAs(k); setOtpMode(false); setRoleError(null); }}
            className={`min-h-[40px] rounded-lg text-sm font-semibold ${as === k ? "bg-white text-leaf-800 shadow" : "text-gray-600 hover:text-gray-900"}`}>
            {k === "user" ? "User" : "Admin"}
          </button>
        ))}
      </div>
      {as === "admin" && <div className="mb-4"><Notice tone="info">For platform administrators. Admin pages need two-factor authentication on the account.</Notice></div>}
      {roleError && <div className="mb-4"><Notice tone="error">{roleError}</Notice></div>}
      {params.get("error") && <div className="mb-4"><Notice tone="error">Google sign-in did not complete. Please try again.</Notice></div>}
      {otpMode ? (
        <form className="space-y-4" onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            if (!otpSent) { await api("/auth/send-otp", { body: { phone: identifier, purpose: "login" } }); setOtpSent(true); }
            else await finish(await api("/auth/verify-otp", { body: { phone: identifier, code, purpose: "login" } }));
          });
        }}>
          <Input label="Mobile number" type="tel" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required disabled={otpSent} />
          {otpSent && <Input label="6-digit code" inputMode="numeric" autoComplete="one-time-code" value={code} onChange={(e) => setCode(e.target.value)} required />}
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} className="w-full">{otpSent ? "Sign in" : "Send code"}</Button>
          <button type="button" className="text-sm text-leaf-700 underline" onClick={() => { setOtpMode(false); setOtpSent(false); }}>Use password instead</button>
        </form>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => finish(await api("/auth/login", { body: { identifier, password } }))); }}>
          <Input label="Email or mobile number" value={identifier} onChange={(e) => setIdentifier(e.target.value)} autoComplete="username" required />
          <Input label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} className="w-full">{as === "admin" ? "Sign in as admin" : "Sign in"}</Button>
          <div className="flex flex-wrap justify-between gap-2 text-sm">
            <Link to="/forgot-password" className="text-leaf-700 underline">Forgot password?</Link>
            {as === "user" && providers.data?.phone_otp && <button type="button" className="text-leaf-700 underline" onClick={() => setOtpMode(true)}>Sign in with SMS code</button>}
          </div>
          {as === "user" && providers.data?.google && <a href="/api/v1/auth/google/start" className="block"><Button type="button" variant="secondary" className="w-full">Continue with Google</Button></a>}
        </form>
      )}
    </AuthShell>
  );
}

export function VerifyEmail() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const qc = useQueryClient();
  const { data: me } = useMe();
  const [state, setState] = useState<"idle" | "ok" | "fail">("idle");
  const [email, setEmail] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, run } = useAction();
  useEffect(() => {
    if (!token) return;
    api("/auth/verify-email", { body: { token } })
      .then(() => { setState("ok"); qc.invalidateQueries({ queryKey: ["me"] }); })
      .catch(() => setState("fail"));
  }, [token, qc]);
  if (token) {
    return (
      <AuthShell title="Email verification">
        {state === "idle" && <Spinner label="Checking your link…" />}
        {state === "ok" && <><Notice tone="success">Your email is verified.</Notice><Link to={me ? "/dashboard" : "/login"} className="mt-4 block"><Button className="w-full">Continue</Button></Link></>}
        {state === "fail" && <Notice tone="error">This link is invalid or has expired. Request a new one below.</Notice>}
      </AuthShell>
    );
  }
  return (
    <AuthShell title="Verify your account">
      {me?.phone && !me.phone_verified && !me.email ? <PhoneVerify phone={me.phone} /> : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/auth/resend-verification", { body: { email: email || me?.email } }); setSent(true); }); }}>
          {!me?.email && <Input label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />}
          {me?.email && <p className="text-sm text-gray-600">We'll send a new link to <strong>{me.email}</strong>.</p>}
          {sent && <Notice tone="success">If your account still needs verification, a new link is on its way.</Notice>}
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} className="w-full">Send new link</Button>
        </form>
      )}
    </AuthShell>
  );
}

export function ForgotPassword() {
  const [identifier, setIdentifier] = useState("");
  const [sent, setSent] = useState(false);
  const { busy, error, run } = useAction();
  return (
    <AuthShell title="Reset your password" footer={<Link to="/login" className="text-leaf-700">Back to sign in</Link>}>
      {sent ? (
        <>
          <Notice tone="success">If an account matches, we've sent reset instructions. Links expire in 30 minutes.</Notice>
          {!identifier.includes("@") && <Link to={`/reset-password?phone=${encodeURIComponent(identifier)}`} className="mt-4 block"><Button className="w-full">I have a code</Button></Link>}
        </>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/auth/forgot-password", { body: { identifier } }); setSent(true); }); }}>
          <Input label="Email or mobile number" value={identifier} onChange={(e) => setIdentifier(e.target.value)} required />
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} className="w-full">Send reset instructions</Button>
        </form>
      )}
    </AuthShell>
  );
}

export function ResetPassword() {
  const [params] = useSearchParams();
  const token = params.get("token");
  const phone = params.get("phone");
  const [code, setCode] = useState("");
  const [pw, setPw] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, run } = useAction();
  return (
    <AuthShell title="Choose a new password">
      {done ? (
        <><Notice tone="success">Password changed. All devices were signed out.</Notice><Link to="/login" className="mt-4 block"><Button className="w-full">Sign in</Button></Link></>
      ) : (
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api("/auth/reset-password", { body: token ? { token, new_password: pw } : { phone, code, new_password: pw } });
          setDone(true);
        }); }}>
          {!token && <Input label="Code from SMS" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required />}
          <Input label="New password" type="password" minLength={10} value={pw} onChange={(e) => setPw(e.target.value)} autoComplete="new-password" required />
          <ErrorNotice error={error} />
          <Button type="submit" busy={busy} className="w-full">Save password</Button>
        </form>
      )}
    </AuthShell>
  );
}

export function DevMailbox() {
  const q = useQuery({ queryKey: ["outbox"], queryFn: () => api("/dev/outbox"), refetchInterval: 4000 });
  const linkify = (text: string) => text.split(/(https?:\/\/\S+)/g).map((part, i) =>
    part.startsWith("http") ? <a key={i} href={part.replace(/^https?:\/\/[^/]+/, "")} className="break-all text-leaf-700 underline">{part}</a> : part);
  return (
    <div className="mx-auto max-w-3xl px-4 py-8">
      <h1 className="text-2xl font-bold">Development mailbox</h1>
      <p className="mb-4 text-sm text-gray-600">Emails and SMS captured locally. This page does not exist in production.</p>
      {q.isLoading ? <Spinner /> : (q.data?.items ?? []).map((m: any) => (
        <div key={m.id} className="mb-3 rounded-xl border bg-white p-4">
          <p className="text-xs text-gray-500">{m.channel.toUpperCase()} → {m.recipient} · {fmtDate(m.created_at, true)}</p>
          <p className="font-semibold">{m.subject}</p>
          <pre className="mt-2 whitespace-pre-wrap font-sans text-sm">{linkify(m.body)}</pre>
        </div>
      ))}
      <Link to="/login" className="text-leaf-700 underline">Back to sign in</Link>
    </div>
  );
}

export function LegalPage({ kind }: { kind: "terms" | "privacy" }) {
  return (
    <div className="mx-auto max-w-3xl px-4 py-10 text-gray-800">
      <h1 className="mb-4 text-2xl font-bold">{kind === "terms" ? "Terms of service" : "Privacy notice"} (draft)</h1>
      <Notice tone="warn">This is a placeholder pending review by qualified counsel (including the Digital Personal Data Protection Act, 2023, consumer-protection and e-commerce rules). Do not launch publicly with this text.</Notice>
      {kind === "privacy" ? (
        <ul className="mt-4 list-disc space-y-2 pl-5 text-sm">
          <li>We collect only what we need to run the service: your name, contact, farm and field details you enter, photos you upload and records you keep.</li>
          <li>Location, camera, microphone, marketing and research uses need separate consent, which you can change at any time in Account → Privacy.</li>
          <li>Your photos are not used to train AI models unless you allow it.</li>
          <li>We never sell identifiable farm data.</li>
          <li>You can export or delete your data from Account → Privacy. Tax invoices are kept for the period the law requires.</li>
        </ul>
      ) : (
        <ul className="mt-4 list-disc space-y-2 pl-5 text-sm">
          <li>AI results are preliminary and can be wrong. They are not a substitute for a qualified agricultural or veterinary professional.</li>
          <li>Never apply pesticides based only on an AI result; follow approved labels and expert advice.</li>
          <li>Paid plans renew until cancelled; cancellation takes effect at the end of the paid period.</li>
        </ul>
      )}
      <Link to="/" className="mt-6 inline-block text-leaf-700 underline">Back</Link>
    </div>
  );
}
