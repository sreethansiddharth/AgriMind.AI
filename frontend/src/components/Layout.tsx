import { useQuery } from "@tanstack/react-query";
import { Bell, Building2, FlaskConical, Home, LifeBuoy, LogOut, Map, Microscope, PanelLeftClose, PanelLeftOpen, Shield, ShoppingCart, Sprout, Sparkles, Stethoscope, TrendingUp, User } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { Link, NavLink, Navigate, Outlet, useLocation, useNavigate } from "react-router-dom";
import { api, ApiError } from "../lib/api";
import { hasRole, useMe, useSignOut } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import { protect } from "../lib/translator";
import ChatWidget from "./ChatWidget";
import LanguageSelect from "./LanguageSelect";
import OfflineBar from "./OfflineBar";
import { AppBackdrop, SidebarScene } from "./Scenery";
import { Notice, Spinner } from "./ui";

export function RequireAuth({ children }: { children?: ReactNode }) {
  const { data: me, isLoading, error, refetch, isFetching } = useMe();
  const loc = useLocation();
  if (isLoading) return <Spinner />;
  // No connection and no saved sign-in on this phone: we cannot tell who this is, so do not send them to the login page.
  if (!me && error instanceof ApiError && error.status === 0) {
    return <div className="mx-auto max-w-md p-6"><Notice tone="warn" title="This needs a signal.">You are offline and nothing is saved on this phone yet. Connect to the internet to sign in.</Notice>
      <button type="button" onClick={() => void refetch()} disabled={isFetching} className="mt-3 min-h-[44px] rounded-lg bg-leaf-600 px-4 text-sm font-semibold text-white disabled:opacity-60">Try again</button></div>;
  }
  if (!me) return <Navigate to={`/login?next=${encodeURIComponent(loc.pathname)}`} replace />;
  return <>{children ?? <Outlet />}</>;
}

function NavItem({ to, icon, label, badge, collapsed = false }: { to: string; icon: ReactNode; label: string; badge?: number; collapsed?: boolean }) {
  return (
    <NavLink to={to} title={collapsed ? label : undefined} aria-label={collapsed ? label : undefined} className={({ isActive }) =>
      `group relative flex min-h-[44px] items-center gap-3 rounded-2xl py-2 text-sm font-semibold transition ${collapsed ? "justify-center px-0" : "px-3"} ${isActive
        ? "bg-white text-[#14304a] shadow-lg shadow-black/20"
        : "text-white/80 hover:bg-white/10 hover:text-white"}`}>
      {({ isActive }) => (
        <>
          {isActive && !collapsed && <span aria-hidden className="absolute -left-3 top-1/2 h-6 w-1.5 -translate-y-1/2 rounded-r-full bg-[#ffd34d]" />}
          <span className={`inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-xl transition ${isActive ? "bg-gradient-to-br from-[#ffd34d] to-[#f59e0b] text-[#14304a] shadow-sm" : "bg-white/10 text-white group-hover:bg-white/20"}`}>{icon}</span>
          {!collapsed && <span className="flex-1 truncate">{label}</span>}
          {!!badge && (collapsed
            ? <span className="absolute right-2 top-1.5 h-2.5 w-2.5 rounded-full bg-[#ff6b5b] ring-2 ring-[#14304a]" />
            : <span className="rounded-full bg-[#ff6b5b] px-2 text-xs font-bold text-white">{badge}</span>)}
        </>
      )}
    </NavLink>
  );
}

const SIDEBAR_KEY = "agrimind:sidebar-collapsed";

/** Sidebar open/closed state, remembered between visits; Ctrl+B (or Cmd+B) toggles it. */
function useSidebarCollapsed() {
  const [collapsed, setCollapsed] = useState(() => localStorage.getItem(SIDEBAR_KEY) === "1");
  useEffect(() => { localStorage.setItem(SIDEBAR_KEY, collapsed ? "1" : "0"); }, [collapsed]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "b" && !(e.target as HTMLElement)?.closest?.("input,textarea,select,[contenteditable]")) {
        e.preventDefault();
        setCollapsed((c) => !c);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, []);
  return [collapsed, setCollapsed] as const;
}

export function AppLayout() {
  const { data: me } = useMe();
  const { t } = useI18n();
  const signOut = useSignOut();
  const loc = useLocation();
  const navigate = useNavigate();
  const unread = useQuery({ queryKey: ["notifications"], queryFn: () => api("/notifications"), refetchInterval: 60_000, enabled: !!me });
  const [collapsed, setCollapsed] = useSidebarCollapsed();
  // The user's own names must never be translated or sent to the translator.
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms"), enabled: !!me });
  useEffect(() => { protect([me?.profile.display_name, me?.profile.display_name?.split(" ")[0], ...(farms.data?.items ?? []).map((f: any) => f.name)]); }, [me, farms.data]);
  // Roles that must use 2-step verification are sent to set it up (never while loading, never on /account, so no loop).
  const mustSetUp = !!me && me.mfa_required && !me.mfa_enabled;
  useEffect(() => { if (mustSetUp && loc.pathname !== "/account") navigate("/account?tab=security&setup=1", { replace: true }); }, [mustSetUp, loc.pathname, navigate]);
  if (!me) return null;
  if (mustSetUp && loc.pathname !== "/account") return null; // render nothing (and fetch nothing) until the redirect lands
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
    { to: "/market", icon: <TrendingUp className={ic} />, label: "Market prices" },
    { to: "/shop", icon: <ShoppingCart className={ic} />, label: "Buy inputs" },
    { to: "/organisations", icon: <Building2 className={ic} />, label: t("organisations") },
    // Plan and billing commented out for now:
    // { to: "/billing", icon: <CreditCard className={ic} />, label: t("billing") },
    { to: "/notifications", icon: <Bell className={ic} />, label: t("notifications"), badge: unread.data?.unread },
    { to: "/support", icon: <LifeBuoy className={ic} />, label: t("support") },
    { to: "/account", icon: <User className={ic} />, label: t("account") },
    ...(isAdmin ? [{ to: "/admin", icon: <Shield className={ic} />, label: t("admin") }] : []),
  ];
  return (
    <div className="min-h-screen">
    <OfflineBar />
    <div className="min-h-[calc(100vh-var(--offline-bar-h,0px))] lg:flex">
      <AppBackdrop />
      <aside className={`hidden shrink-0 bg-gradient-to-b from-[#14304a] via-[#16394f] to-[#123b33] text-white shadow-[6px_0_30px_-12px_rgba(10,30,50,.45)] transition-[width] duration-300 ease-out lg:sticky lg:top-[var(--offline-bar-h,0px)] lg:flex lg:h-[calc(100vh-var(--offline-bar-h,0px))] lg:flex-col ${collapsed ? "w-[84px]" : "w-64"}`}>
        <div className={`flex items-center gap-2 py-4 ${collapsed ? "flex-col px-2" : "px-4"}`}>
          <Link to="/dashboard" className="flex min-w-0 flex-1 items-center gap-3" title="AgriMind AI">
            <img src="/icon.svg" alt="" className="h-10 w-10 shrink-0 rounded-xl bg-white/95 p-0.5 shadow-md" />
            {!collapsed && <span className="min-w-0"><span className="block truncate text-lg font-extrabold leading-tight tracking-tight text-white">AgriMind AI</span><span className="block truncate text-[10px] font-semibold uppercase tracking-[0.16em] text-white/60">Smarter farming</span></span>}
          </Link>
          <button type="button" onClick={() => setCollapsed((c) => !c)}
            aria-label={collapsed ? "Expand side menu" : "Collapse side menu"} title={`${collapsed ? "Expand" : "Collapse"} side menu (Ctrl+B)`}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl text-white/80 ring-1 ring-white/20 transition hover:bg-white/10 hover:text-white">
            {collapsed ? <PanelLeftOpen className="h-5 w-5" /> : <PanelLeftClose className="h-5 w-5" />}
          </button>
        </div>
        <nav className={`flex-1 space-y-1 overflow-y-auto overflow-x-hidden pb-3 ${collapsed ? "px-3" : "px-3"}`} aria-label="Main">
          {[...items, ...more].map((i) => <NavItem key={i.to} {...i} collapsed={collapsed} />)}
        </nav>
        {!collapsed && (
          <div className="mx-3 mb-2 overflow-hidden rounded-2xl ring-1 ring-white/15">
            <SidebarScene />
          </div>
        )}
        <div className={`space-y-2 border-t border-white/10 ${collapsed ? "px-2 py-3" : "p-3"}`}>
          <Link to="/account" title={collapsed ? me.profile.display_name : undefined}
            className={`flex items-center gap-3 rounded-2xl bg-white/10 p-2.5 ring-1 ring-white/15 transition hover:bg-white/15 ${collapsed ? "justify-center" : ""}`}>
            <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-[#ffd34d] to-[#f59e0b] text-sm font-extrabold text-[#14304a]">{(me.profile.display_name || "?").trim().charAt(0).toUpperCase()}</span>
            {!collapsed && <span className="min-w-0" translate="no"><span className="block truncate text-sm font-semibold text-white">{me.profile.display_name}</span><span className="block truncate text-xs text-white/60">{me.email ?? "My account"}</span></span>}
          </Link>
          {!collapsed && <LanguageSelect className="w-full rounded-xl border-white/20 bg-white/10 text-sm text-white [&>option]:text-gray-900" />}
          <button onClick={signOut} title={collapsed ? t("sign_out") : undefined} aria-label={t("sign_out")}
            className={`flex min-h-[44px] w-full items-center gap-3 rounded-xl text-sm font-semibold text-white/80 transition hover:bg-white/10 hover:text-white ${collapsed ? "justify-center" : "px-3"}`}>
            <LogOut className={ic} /> {!collapsed && t("sign_out")}
          </button>
        </div>
      </aside>

      <header className="sticky top-[var(--offline-bar-h,0px)] z-20 flex items-center justify-between border-b border-white/70 bg-white/75 px-4 py-3 backdrop-blur-xl lg:hidden">
        <Link to="/dashboard" className="flex items-center gap-2 font-bold text-leaf-800"><img src="/icon.svg" alt="" className="h-7 w-7" /> AgriMind</Link>
        <div className="flex items-center gap-1">
          <LanguageSelect className="max-w-[9rem] rounded-lg border-gray-300 py-1 text-sm" />
          <Link to="/notifications" aria-label={t("notifications")} className="relative rounded-lg p-2.5 text-gray-700">
            <Bell className={ic} />
            {!!unread.data?.unread && <span className="absolute right-1 top-1 h-2.5 w-2.5 rounded-full bg-red-600" />}
          </Link>
          <Link to="/menu" aria-label="Menu" className="rounded-lg p-2.5 text-gray-700"><User className={ic} /></Link>
        </div>
      </header>

      <main className={`mx-auto w-full flex-1 px-4 pb-24 pt-5 transition-[max-width] duration-300 sm:px-6 lg:pb-10 ${collapsed ? "max-w-7xl" : "max-w-6xl"}`}>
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

      <nav aria-label="Main" className="fixed inset-x-0 bottom-0 z-20 grid grid-cols-6 border-t border-white/70 bg-white/80 backdrop-blur-xl lg:hidden">
        {items.map((i) => (
          <NavLink key={i.to} to={i.to} className={({ isActive }) =>
            `flex min-h-[60px] flex-col items-center justify-center gap-0.5 text-[10px] font-medium ${isActive ? "text-leaf-700" : "text-gray-500"}`}>
            {({ isActive }) => <><span className={`rounded-full px-3 py-0.5 transition ${isActive ? "bg-leaf-100" : ""}`}>{i.icon}</span><span className="truncate px-1">{i.label}</span></>}
          </NavLink>
        ))}
      </nav>
    </div>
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
      <p className="mb-3 text-sm text-gray-600">Signed in as <strong translate="no">{me?.profile.display_name}</strong></p>
      {hasRole(me, "expert") && <NavItem to="/expert" icon={<Microscope className={ic} />} label={t("expert_workspace")} />}
      <NavItem to="/market" icon={<TrendingUp className={ic} />} label="Market prices" />
      <NavItem to="/shop" icon={<ShoppingCart className={ic} />} label="Buy inputs" />
      <NavItem to="/organisations" icon={<Building2 className={ic} />} label={t("organisations")} />
      {/* Plan & billing commented out for now:
      <NavItem to="/billing" icon={<CreditCard className={ic} />} label={t("billing")} /> */}
      <NavItem to="/support" icon={<LifeBuoy className={ic} />} label={t("support")} />
      <NavItem to="/account" icon={<User className={ic} />} label={t("account")} />
      {(hasRole(me, "platform_admin") || hasRole(me, "support_agent")) && <NavItem to="/admin" icon={<Shield className={ic} />} label={t("admin")} />}
      <button onClick={signOut} className="flex min-h-[44px] w-full items-center gap-3 rounded-lg px-3 text-sm text-gray-700 hover:bg-leaf-50">
        <LogOut className={ic} /> {t("sign_out")}
      </button>
    </div>
  );
}
