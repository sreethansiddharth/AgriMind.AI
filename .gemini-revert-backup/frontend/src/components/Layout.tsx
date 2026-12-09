/* ==========================================================================
   ORIGINAL LAYOUT CODE COMMENTED OUT BELOW (DO NOT DISTURB)
   ==========================================================================
import { useQuery } from "@tanstack/react-query";
import { Bell, Building2, FlaskConical, Home, LifeBuoy, LogOut, Map, Microscope, Shield, Sprout, Sparkles, Stethoscope, User } from "lucide-react";
import type { ReactNode } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { hasRole, useMe, useSignOut } from "../lib/auth";
import { LANGUAGES, useI18n } from "../lib/i18n";
import ChatWidget from "./ChatWidget";
import { Notice, Spinner } from "./ui";

export function RequireAuth({ children }: { children?: ReactNode }) {
  const { data: me, isLoading } = useMe();
  const loc = useLocation();
  if (isLoading) return <Spinner />;
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname)}`} replace />;
  return <>{children ?? <Outlet />}</>;
}

function NavItem({ to, icon, label, badge }: { to: string; icon: ReactNode; label: string; badge?: number }) {
  return (
    <NavLink to={to} className={({ isActive }) =>
      `group flex min-h-[44px] items-center gap-3 rounded-xl px-3 py-2 text-sm font-medium transition ${isActive ? "bg-gradient-to-r from-leaf-600 to-leaf-500 text-white shadow-md shadow-leaf-900/15" : "text-gray-700 hover:bg-leaf-50 hover:text-leaf-800"}`}>
      {icon}
      <span className="flex-1">{label}</span>
      {!!badge && <span className="rounded-full bg-red-600 px-2 text-xs text-white">{badge}</span>}
    </NavLink>
  );
}

export function AppLayout() {
  const { data: me } = useMe();
  const { t, lang, setLang } = useI18n();
  const signOut = useSignOut();
  const loc = useLocation();
  const unread = useQuery({ queryKey: ["notifications"], queryFn: () => api("/notifications"), refetchInterval: 60_000, enabled: !!me });
  if (!me) return null;
  const isExpert = hasRole(me, "expert");
  const isAdmin = hasRole(me, "platform_admin") || hasRole(me, "support_agent");
  const ic = "h-5 w-5";
  const items = [
    { to: "/dashboard", icon: <Home className={ic} />, label: t("dashboard") },
    { to: "/farms", icon: <Sprout className={ic} />, label: t("farms") },
    { to: "/crop-recommendation", icon: <Sparkles className={ic} />, label: "Crop Advisor" },
    { to: "/soil-test", icon: <FlaskConical className={ic} />, label: "Soil Test" },
    { to: "/cases", icon: <Stethoscope className={ic} />, label: t("plant_doctor") },
    { to: "/directory", icon: <Map className={ic} />, label: t("experts") },
  ];
  const more = [
    ...(isExpert ? [{ to: "/expert", icon: <Microscope className={ic} />, label: t("expert_workspace") }] : []),
    { to: "/organisations", icon: <Building2 className={ic} />, label: t("organisations") },
    // Plan and billing commented out for now:
    // { to: "/billing", icon: <CreditCard className={ic} />, label: t("billing") },
    { to: "/notifications", icon: <Bell className={ic} />, label: t("notifications"), badge: unread.data?.unread },
    { to: "/support", icon: <LifeBuoy className={ic} />, label: t("support") },
    { to: "/account", icon: <User className={ic} />, label: t("account") },
    ...(isAdmin ? [{ to: "/admin", icon: <Shield className={ic} />, label: t("admin") }] : []),
  ];
  return (
    <div className="min-h-screen lg:flex">
      <aside className="hidden w-64 shrink-0 border-r border-leaf-100 bg-white/90 backdrop-blur lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col">
        <Link to="/dashboard" className="flex items-center gap-3 px-5 py-5">
          <img src="/icon.svg" alt="" className="h-10 w-10 drop-shadow" />
          <span><span className="block text-lg font-extrabold leading-tight tracking-tight text-leaf-800">AgriMind AI</span><span className="block text-[11px] font-medium text-gray-500">Smarter farming, honest advice</span></span>
        </Link>
        <nav className="flex-1 space-y-1 overflow-y-auto px-3 pb-3" aria-label="Main">
          {[...items, ...more].map((i) => <NavItem key={i.to} {...i} />)}
        </nav>
        <div className="space-y-2 border-t border-leaf-100 p-3">
          <Link to="/account" className="flex items-center gap-3 rounded-xl bg-leaf-50 p-2.5 transition hover:bg-leaf-100">
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-leaf-500 to-emerald-600 text-sm font-bold text-white">{(me.profile.display_name || "?").trim().charAt(0).toUpperCase()}</span>
            <span className="min-w-0"><span className="block truncate text-sm font-semibold text-gray-900">{me.profile.display_name}</span><span className="block truncate text-xs text-gray-500">{me.email ?? "My account"}</span></span>
          </Link>
          <select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value)} className="w-full rounded-lg border-gray-300 text-sm">
            {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
          <button onClick={signOut} className="flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-sm text-gray-700 hover:bg-leaf-50">
            <LogOut className={ic} /> {t("sign_out")}
          </button>
        </div>
      </aside>

      <header className="sticky top-0 z-20 flex items-center justify-between border-b border-leaf-100 bg-white/85 px-4 py-3 backdrop-blur lg:hidden">
        <Link to="/dashboard" className="flex items-center gap-2 font-bold text-leaf-800"><img src="/icon.svg" alt="" className="h-7 w-7" /> AgriMind</Link>
        <div className="flex items-center gap-1">
          <select aria-label="Language" value={lang} onChange={(e) => setLang(e.target.value)} className="rounded-lg border-gray-300 py-1 text-sm">
            {LANGUAGES.map((l) => <option key={l.code} value={l.code}>{l.label}</option>)}
          </select>
          <Link to="/notifications" aria-label={t("notifications")} className="relative rounded-lg p-2.5 text-gray-700">
            <Bell className={ic} />
            {!!unread.data?.unread && <span className="absolute right-1 top-1 h-2.5 w-2.5 rounded-full bg-red-600" />}
          </Link>
          <Link to="/menu" aria-label="Menu" className="rounded-lg p-2.5 text-gray-700"><User className={ic} /></Link>
        </div>
      </header>

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 pb-24 pt-5 sm:px-6 lg:pb-10">
        {!me.verified && (
          <div className="mb-4"><Notice tone="warn" title="Verify your account">
            Check your {me.email ? "email" : "SMS"} for the verification link or code. Some features stay locked until you verify.{" "}
            <Link className="font-semibold underline" to="/verify-email">Resend or enter code</Link>
          </Notice></div>
        )}
        {me.mfa_required && !me.mfa_enabled && (
          <div className="mb-4"><Notice tone="warn" title="Turn on two-factor authentication">
            Your role needs extra protection. <Link className="font-semibold underline" to="/account?tab=security">Set it up now</Link>
          </Notice></div>
        )}
        <div key={loc.pathname} className="page-in"><Outlet /></div>
      </main>
      <ChatWidget />

      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-6 border-t border-leaf-100 bg-white/90 backdrop-blur lg:hidden">
        {items.map((i) => (
          <NavLink key={i.to} to={i.to} className={({ isActive }) =>
            `flex min-h-[60px] flex-col items-center justify-center gap-0.5 text-[10px] font-medium ${isActive ? "text-leaf-700" : "text-gray-500"}`}>
            {({ isActive }) => <><span className={`rounded-full px-3 py-0.5 transition ${isActive ? "bg-leaf-100" : ""}`}>{i.icon}</span><span className="truncate px-1">{i.label}</span></>}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export function MobileMenu() {
  const { data: me } = useMe();
  const { t } = useI18n();
  const signOut = useSignOut();
  const ic = "h-5 w-5";
  return (
    <div className="space-y-1">
      <p className="mb-3 text-sm text-gray-600">Signed in as <strong>{me?.profile.display_name}</strong></p>
      {hasRole(me, "expert") && <NavItem to="/expert" icon={<Microscope className={ic} />} label={t("expert_workspace")} />}
      <NavItem to="/organisations" icon={<Building2 className={ic} />} label={t("organisations")} />
      // Plan & billing commented out for now:
      // <NavItem to="/billing" icon={<CreditCard className={ic} />} label={t("billing")} />
      <NavItem to="/support" icon={<LifeBuoy className={ic} />} label={t("support")} />
      <NavItem to="/account" icon={<User className={ic} />} label={t("account")} />
      {(hasRole(me, "platform_admin") || hasRole(me, "support_agent")) && <NavItem to="/admin" icon={<Shield className={ic} />} label={t("admin")} />}
      <button onClick={signOut} className="flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-sm text-gray-700 hover:bg-leaf-50">
        <LogOut className={ic} /> {t("sign_out")}
      </button>
    </div>
  );
}
========================================================================== */

/* ==========================================================================
   NEW MODERN AGRISMART LAYOUT WITH COLLAPSIBLE SIDEBAR & LIGHT/DARK MODES
   ========================================================================== */
import { useQuery } from "@tanstack/react-query";
import {
  ArrowRight,
  Bell,
  Building2,
  ChevronDown,
  FlaskConical,
  Home,
  LifeBuoy,
  LogOut,
  Map,
  Menu,
  Microscope,
  Moon,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Settings,
  Shield,
  Sparkles,
  Sprout,
  Stethoscope,
  Sun,
  X
} from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation } from "react-router-dom";
import { api } from "../lib/api";
import { hasRole, useMe, useSignOut } from "../lib/auth";
import { LANGUAGES, useI18n } from "../lib/i18n";
import { useTheme } from "../lib/theme";
import ChatWidget from "./ChatWidget";
import { Notice, Spinner } from "./ui";

export function RequireAuth({ children }: { children?: ReactNode }) {
  const { data: me, isLoading } = useMe();
  const loc = useLocation();
  if (isLoading) return <Spinner />;
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname)}`} replace />;
  return <>{children ?? <Outlet />}</>;
}

function NavItem({
  to,
  icon,
  label,
  collapsed,
  badge
}: {
  to: string;
  icon: ReactNode;
  label: string;
  collapsed?: boolean;
  badge?: number;
}) {
  return (
    <NavLink
      to={to}
      title={collapsed ? label : undefined}
      className={({ isActive }) =>
        `group relative flex min-h-[44px] items-center gap-3 rounded-xl px-3 py-2.5 text-sm font-medium transition-all ${
          isActive
            ? "bg-leaf-600 text-white shadow-md shadow-leaf-900/20 dark:bg-emerald-600 dark:text-white"
            : "text-gray-600 hover:bg-leaf-50 hover:text-leaf-800 dark:text-gray-300 dark:hover:bg-[#13251a] dark:hover:text-emerald-300"
        } ${collapsed ? "justify-center px-2" : ""}`
      }
    >
      <span className="shrink-0">{icon}</span>
      {!collapsed && <span className="flex-1 truncate">{label}</span>}
      {!!badge && !collapsed && (
        <span className="rounded-full bg-red-600 px-2 py-0.5 text-xs text-white">
          {badge}
        </span>
      )}
      {!!badge && collapsed && (
        <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-red-600" />
      )}
    </NavLink>
  );
}

export function AppLayout() {
  const { data: me } = useMe();
  const { t, lang, setLang } = useI18n();
  const signOut = useSignOut();
  const loc = useLocation();
  const { isDark, toggle: toggleTheme } = useTheme();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const [searchQuery, setSearchQuery] = useState("");

  const unread = useQuery({
    queryKey: ["notifications"],
    queryFn: () => api("/notifications"),
    refetchInterval: 60_000,
    enabled: !!me
  });

  if (!me) return null;
  const isExpert = hasRole(me, "expert");
  const isAdmin = hasRole(me, "platform_admin") || hasRole(me, "support_agent");
  const ic = "h-5 w-5";

  const mainItems = [
    { to: "/dashboard", icon: <Home className={ic} />, label: t("dashboard") },
    { to: "/farms", icon: <Sprout className={ic} />, label: t("farms") },
    { to: "/crop-recommendation", icon: <Sparkles className={ic} />, label: "Crop Advisor" },
    { to: "/soil-test", icon: <FlaskConical className={ic} />, label: "Soil Test" },
    { to: "/cases", icon: <Stethoscope className={ic} />, label: t("plant_doctor") },
    { to: "/directory", icon: <Map className={ic} />, label: t("experts") },
  ];

  const moreItems = [
    ...(isExpert ? [{ to: "/expert", icon: <Microscope className={ic} />, label: t("expert_workspace") }] : []),
    { to: "/organisations", icon: <Building2 className={ic} />, label: t("organisations") },
    { to: "/support", icon: <LifeBuoy className={ic} />, label: t("support") },
    { to: "/account", icon: <Settings className={ic} />, label: "Settings" },
    ...(isAdmin ? [{ to: "/admin", icon: <Shield className={ic} />, label: t("admin") }] : []),
  ];

  return (
    <div className="min-h-screen bg-[#f8faf8] text-gray-900 transition-colors duration-200 dark:bg-[#070e0a] dark:text-gray-100 lg:flex">
      {/* Mobile Drawer Backdrop */}
      {mobileOpen && (
        <div
          className="fixed inset-0 z-40 bg-black/60 backdrop-blur-sm lg:hidden"
          onClick={() => setMobileOpen(false)}
        />
      )}

      {/* Modern Sidebar (Desktop & Mobile Drawer) */}
      <aside
        className={`fixed inset-y-0 left-0 z-50 flex flex-col border-r transition-all duration-300 ease-in-out lg:sticky lg:top-0 lg:h-screen ${
          mobileOpen ? "translate-x-0" : "-translate-x-full lg:translate-x-0"
        } ${
          collapsed ? "lg:w-20" : "lg:w-64"
        } w-64 border-leaf-100 bg-white/95 shadow-sm backdrop-blur dark:border-[#162a1c] dark:bg-[#0c1710]`}
      >
        {/* Brand / Logo + Collapse Toggle */}
        <div className="flex h-16 items-center justify-between px-4 border-b border-leaf-100 dark:border-[#162a1c]">
          <Link to="/dashboard" className="flex items-center gap-2.5 overflow-hidden">
            <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-leaf-600 text-white shadow-md shadow-leaf-700/20 dark:bg-emerald-600">
              <Sprout className="h-5 w-5" />
            </span>
            {!collapsed && (
              <span className="truncate">
                <span className="block text-lg font-black tracking-tight text-leaf-800 dark:text-emerald-400">
                  AgriSmart
                </span>
                <span className="block -mt-1 text-[10px] font-medium text-gray-400 dark:text-gray-400">
                  AgriMind AI
                </span>
              </span>
            )}
          </Link>
          <button
            type="button"
            onClick={() => setCollapsed(!collapsed)}
            aria-label="Toggle sidebar"
            className="hidden rounded-lg p-1.5 text-gray-400 hover:bg-leaf-50 hover:text-leaf-800 dark:hover:bg-[#152a1b] dark:hover:text-emerald-300 lg:block"
          >
            {collapsed ? <PanelLeftOpen className="h-5 w-5" /> : <PanelLeftClose className="h-5 w-5" />}
          </button>
          <button
            type="button"
            onClick={() => setMobileOpen(false)}
            aria-label="Close menu"
            className="rounded-lg p-1.5 text-gray-400 hover:bg-gray-100 dark:hover:bg-[#152a1b] lg:hidden"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Navigation items */}
        <nav className="flex-1 space-y-1.5 overflow-y-auto p-3" aria-label="Main">
          <div className="space-y-1">
            {mainItems.map((i) => (
              <NavItem key={i.to} {...i} collapsed={collapsed} />
            ))}
          </div>

          <div className="my-3 border-t border-leaf-100 dark:border-[#162a1c]" />

          <div className="space-y-1">
            {moreItems.map((i) => (
              <NavItem key={i.to} {...i} collapsed={collapsed} />
            ))}
          </div>
        </nav>

        {/* Sidebar Promo Card: "Grow Smarter with Technology" (Image 2 style) */}
        {!collapsed && (
          <div className="p-3">
            <div className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-leaf-700 via-leaf-800 to-emerald-950 p-4 text-white shadow-md">
              <div className="relative z-10">
                <span className="inline-block rounded-md bg-white/20 px-2 py-0.5 text-[10px] font-bold uppercase tracking-wider text-emerald-200">
                  AI + IoT
                </span>
                <p className="mt-2 text-sm font-bold leading-snug">
                  Grow Smarter with Technology
                </p>
                <Link
                  to="/crop-recommendation"
                  className="mt-3 inline-flex items-center gap-1.5 text-xs font-semibold text-emerald-300 hover:text-white"
                >
                  Explore insights
                  <span className="flex h-5 w-5 items-center justify-center rounded-full bg-white/20 text-white">
                    <ArrowRight className="h-3 w-3" />
                  </span>
                </Link>
              </div>
              <div className="pointer-events-none absolute -bottom-6 -right-6 h-24 w-24 rounded-full bg-emerald-500/20 blur-xl" />
            </div>
          </div>
        )}

        {/* Sidebar Footer User & Controls */}
        <div className="space-y-2 border-t border-leaf-100 p-3 dark:border-[#162a1c]">
          <Link
            to="/account"
            className="flex items-center gap-3 rounded-xl p-2 transition hover:bg-leaf-50 dark:hover:bg-[#152a1b]"
          >
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-leaf-500 to-emerald-600 text-sm font-bold text-white shadow">
              {(me.profile.display_name || "?").trim().charAt(0).toUpperCase()}
            </span>
            {!collapsed && (
              <span className="min-w-0 flex-1">
                <span className="block truncate text-sm font-semibold text-gray-900 dark:text-gray-100">
                  {me.profile.display_name}
                </span>
                <span className="block truncate text-xs text-gray-400">
                  Farm Manager
                </span>
              </span>
            )}
          </Link>
          {!collapsed && (
            <div className="flex items-center justify-between gap-1 pt-1">
              <select
                aria-label="Language"
                value={lang}
                onChange={(e) => setLang(e.target.value)}
                className="w-full rounded-lg border-gray-200 bg-gray-50 py-1 text-xs text-gray-700 dark:border-[#1e3827] dark:bg-[#101f16] dark:text-gray-200"
              >
                {LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.label}
                  </option>
                ))}
              </select>
              <button
                type="button"
                onClick={signOut}
                title={t("sign_out")}
                className="rounded-lg p-2 text-gray-400 hover:bg-red-50 hover:text-red-600 dark:hover:bg-red-950/40"
              >
                <LogOut className="h-4 w-4" />
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex min-w-0 flex-1 flex-col">
        {/* Top Header Bar (Image 2 style with Search, Theme toggle, Notifications, User) */}
        <header className="sticky top-0 z-30 flex h-16 items-center justify-between border-b border-leaf-100 bg-white/90 px-4 backdrop-blur dark:border-[#162a1c] dark:bg-[#0c1710]/90 sm:px-6">
          <div className="flex items-center gap-3">
            <button
              type="button"
              onClick={() => {
                if (window.innerWidth >= 1024) {
                  setCollapsed(!collapsed);
                } else {
                  setMobileOpen(true);
                }
              }}
              aria-label="Toggle navigation menu"
              className="flex h-10 w-10 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 hover:bg-leaf-50 dark:border-[#1e3827] dark:text-gray-300 dark:hover:bg-[#152a1b]"
            >
              <Menu className="h-5 w-5" />
            </button>

            {/* Top Search Input */}
            <div className="relative hidden w-72 sm:block md:w-96">
              <Search className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-gray-400" />
              <input
                type="text"
                value={searchQuery}
                onChange={(e) => setSearchQuery(e.target.value)}
                placeholder="Search fields, crops, alerts..."
                className="w-full rounded-xl border border-leaf-100 bg-gray-50/70 py-1.5 pl-9 pr-3 text-sm text-gray-800 transition focus:border-leaf-500 focus:bg-white focus:outline-none dark:border-[#1e3827] dark:bg-[#112217] dark:text-gray-100 dark:focus:border-emerald-500"
              />
            </div>
          </div>

          {/* Right Header Actions: Theme Toggle, Notifications, Settings, Profile */}
          <div className="flex items-center gap-2">
            {/* Theme Toggle Button (Light/Dark Mode) */}
            {/* Previous theme toggle button commented out below:
            <button
              type="button"
              onClick={toggleTheme}
              aria-label={isDark ? "Switch to light mode" : "Switch to dark mode"}
              className="flex h-10 w-10 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 hover:bg-leaf-50 dark:border-[#1e3827] dark:text-amber-300 dark:hover:bg-[#152a1b]"
              title={isDark ? "Switch to light mode" : "Switch to dark mode"}
            >
              {isDark ? <Sun className="h-5 w-5" /> : <Moon className="h-5 w-5" />}
            </button>
            */}
            <button
              type="button"
              onClick={() => toggleTheme()}
              aria-label={isDark ? "Night mode active. Click for Day mode." : "Day mode active. Click for Night mode."}
              className="flex h-10 w-10 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 transition-all hover:bg-leaf-50 active:scale-95 dark:border-[#1e3827] dark:text-amber-300 dark:hover:bg-[#152a1b]"
              title={isDark ? "Night mode active (click for Day mode)" : "Day mode active (click for Night mode)"}
            >
              {isDark ? (
                <Moon className="h-5 w-5 text-amber-300 transition-transform hover:rotate-12" />
              ) : (
                <Sun className="h-5 w-5 text-amber-500 transition-transform hover:rotate-45" />
              )}
            </button>

            {/* Notifications */}
            <Link
              to="/notifications"
              aria-label={t("notifications")}
              className="relative flex h-10 w-10 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 hover:bg-leaf-50 dark:border-[#1e3827] dark:text-gray-300 dark:hover:bg-[#152a1b]"
            >
              <Bell className="h-5 w-5" />
              {!!unread.data?.unread && (
                <span className="absolute right-2 top-2 h-2 w-2 rounded-full bg-red-600 ring-2 ring-white dark:ring-[#0c1710]" />
              )}
            </Link>

            {/* Settings Quick Icon */}
            <Link
              to="/account"
              aria-label="Settings"
              className="hidden h-10 w-10 items-center justify-center rounded-xl border border-leaf-100 text-gray-600 hover:bg-leaf-50 dark:border-[#1e3827] dark:text-gray-300 dark:hover:bg-[#152a1b] sm:flex"
            >
              <Settings className="h-5 w-5" />
            </Link>

            {/* User Profile Pill */}
            <Link
              to="/account"
              className="flex items-center gap-2.5 rounded-full border border-leaf-100 bg-white/70 py-1 pl-1 pr-3 shadow-sm transition hover:border-leaf-300 dark:border-[#1e3827] dark:bg-[#112217]"
            >
              <span className="flex h-8 w-8 items-center justify-center rounded-full bg-gradient-to-br from-leaf-600 to-emerald-600 text-xs font-bold text-white">
                {(me.profile.display_name || "?").trim().charAt(0).toUpperCase()}
              </span>
              <div className="hidden text-left text-xs leading-tight md:block">
                <span className="block font-semibold text-gray-900 dark:text-gray-100">
                  {me.profile.display_name}
                </span>
                <span className="block text-[11px] text-gray-400">
                  Farm Manager
                </span>
              </div>
              <ChevronDown className="hidden h-3.5 w-3.5 text-gray-400 md:block" />
            </Link>
          </div>
        </header>

        {/* Page Content View */}
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 pb-24 pt-5 sm:px-6 lg:pb-12">
          {!me.verified && (
            <div className="mb-4">
              <Notice tone="warn" title="Verify your account">
                Check your {me.email ? "email" : "SMS"} for the verification link or code. Some features stay locked until you verify.{" "}
                <Link className="font-semibold underline" to="/verify-email">Resend or enter code</Link>
              </Notice>
            </div>
          )}
          {me.mfa_required && !me.mfa_enabled && (
            <div className="mb-4">
              <Notice tone="warn" title="Turn on two-factor authentication">
                Your role needs extra protection.{" "}
                <Link className="font-semibold underline" to="/account?tab=security">Set it up now</Link>
              </Notice>
            </div>
          )}
          <div key={loc.pathname} className="page-in">
            <Outlet />
          </div>
        </main>
      </div>

      <ChatWidget />

      {/* Mobile Bottom Navigation Rail */}
      <nav
        aria-label="Main"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-leaf-100 bg-white/95 backdrop-blur dark:border-[#162a1c] dark:bg-[#0c1710]/95 lg:hidden"
      >
        {mainItems.slice(0, 5).map((i) => (
          <NavLink
            key={i.to}
            to={i.to}
            className={({ isActive }) =>
              `flex min-h-[58px] flex-col items-center justify-center gap-0.5 text-[10px] font-medium transition ${
                isActive
                  ? "text-leaf-700 dark:text-emerald-400"
                  : "text-gray-500 dark:text-gray-400"
              }`
            }
          >
            {({ isActive }) => (
              <>
                <span
                  className={`rounded-full px-3 py-0.5 transition ${
                    isActive
                      ? "bg-leaf-100 text-leaf-800 dark:bg-emerald-950/70 dark:text-emerald-300"
                      : ""
                  }`}
                >
                  {i.icon}
                </span>
                <span className="truncate px-1">{i.label}</span>
              </>
            )}
          </NavLink>
        ))}
      </nav>
    </div>
  );
}

export function MobileMenu() {
  const { data: me } = useMe();
  const { t } = useI18n();
  const signOut = useSignOut();
  const ic = "h-5 w-5";
  return (
    <div className="space-y-1">
      <p className="mb-3 text-sm text-gray-600 dark:text-gray-300">
        Signed in as <strong>{me?.profile.display_name}</strong>
      </p>
      {hasRole(me, "expert") && (
        <NavItem to="/expert" icon={<Microscope className={ic} />} label={t("expert_workspace")} />
      )}
      <NavItem to="/organisations" icon={<Building2 className={ic} />} label={t("organisations")} />
      <NavItem to="/support" icon={<LifeBuoy className={ic} />} label={t("support")} />
      <NavItem to="/account" icon={<Settings className={ic} />} label="Settings" />
      {(hasRole(me, "platform_admin") || hasRole(me, "support_agent")) && (
        <NavItem to="/admin" icon={<Shield className={ic} />} label={t("admin")} />
      )}
      <button
        onClick={signOut}
        className="flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-sm text-gray-700 hover:bg-leaf-50 dark:text-gray-200 dark:hover:bg-[#152a1b]"
      >
        <LogOut className={ic} /> {t("sign_out")}
      </button>
    </div>
  );
}
