import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, CloudSun, Droplets, FlaskConical, Mail, MapPinned, ShieldCheck, Sparkles, Stethoscope, Users } from "lucide-react";
import { useEffect, useState, type FormEvent, type ReactNode } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router-dom";
import FarmHero, { FarmScene, HeroNav, sceneTimeNow } from "../components/FarmHero";
import { Button, Checkbox, ErrorNotice, Input, Notice, Select, Spinner, useAction } from "../components/ui";
import { api } from "../lib/api";
import { useMe, useSignOutPending } from "../lib/auth";
import LanguageSelect from "../components/LanguageSelect";
import { useI18n } from "../lib/i18n";
import { fmtDate } from "../lib/util";
import { useCountryOptions, withCurrent } from "../lib/world";

function useProviders() {
  return useQuery({ queryKey: ["providers"], queryFn: () => api<{ google: boolean; phone_otp: boolean; dev_outbox: boolean }>("/auth/providers") });
}

function AuthShell({ title, children, footer }: { title: string; children: ReactNode; footer?: ReactNode }) {
  const providers = useProviders();
  return (
    <FarmScene startAt={sceneTimeNow()} controls="full" className="min-h-[100svh]">
      <div className="flex flex-1 flex-col items-center justify-center px-4 py-10" onClick={(e) => e.stopPropagation()}>
        <Link to="/" className="mb-6 flex items-center gap-2 text-2xl font-extrabold tracking-tight text-white [text-shadow:0_2px_10px_rgba(10,30,60,.45)]">
          <img src="/icon.svg" alt="" className="h-11 w-11 rounded-xl bg-white/90 p-1 shadow-md" />AgriMind AI
        </Link>
        <div className="page-in w-full max-w-md rounded-3xl border border-white/60 bg-white/90 p-6 shadow-2xl shadow-[#14304a]/30 backdrop-blur-md sm:p-8">
          <h1 className="mb-5 text-xl font-bold text-gray-900">{title}</h1>
          {children}
        </div>
        {footer && <div className="mt-4 rounded-full bg-white/85 px-4 py-1.5 text-sm text-gray-700 shadow-md backdrop-blur">{footer}</div>}
        <div className="mt-4 flex items-center gap-3 rounded-full bg-white/85 px-3 py-1.5 text-sm shadow-md backdrop-blur">
          <LanguageSelect className="max-w-[12rem] rounded-lg border-gray-300 bg-transparent py-0.5 text-sm" />
          {providers.data?.dev_outbox && <Link to="/dev-mailbox" className="inline-flex items-center gap-1 text-leaf-700 underline"><Mail className="h-4 w-4" />Dev mailbox</Link>}
        </div>
      </div>
    </FarmScene>
  );
}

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
      <FarmHero nav={<HeroNav />} />
      {/* Previous hero (replaced by the animated farm scene above):
      <section className="mx-auto grid max-w-6xl items-center gap-10 px-4 py-8 sm:py-14 lg:grid-cols-2">
        <div className="page-in">
          <span className="inline-flex items-center gap-2 rounded-full bg-white px-3 py-1 text-xs font-semibold text-leaf-800 shadow-sm ring-1 ring-leaf-200"><Sprout className="h-4 w-4 text-leaf-600" />For farms in 196 countries</span>
          <h1 className="mt-4 text-4xl font-extrabold leading-[1.08] tracking-tight text-gray-900 sm:text-6xl">Better farm decisions, with <span className="bg-gradient-to-r from-leaf-600 to-emerald-500 bg-clip-text text-transparent">honest AI</span> and real experts.</h1>
          <p className="mt-5 max-w-xl text-lg text-gray-700">One place for your farms, soil, crop health, weather and records. When the AI isn't sure, we say so, and connect you to qualified help.</p>
          <div className="mt-8 flex flex-wrap gap-3"><Link to="/register"><Button className="px-6 py-3 text-base shadow-lg shadow-leaf-900/20">Create free account<ArrowRight className="h-4 w-4" /></Button></Link><Link to="/login"><Button variant="secondary" className="px-6 py-3 text-base">I have an account</Button></Link></div>
          <p className="mt-6 flex items-center gap-2 text-sm text-gray-600"><ShieldCheck className="h-5 w-5 text-leaf-600" />Your farm data is private. We never sell it.</p>
        </div>
      </section> */}
      <section id="features" className="mx-auto max-w-6xl scroll-mt-6 px-4 pb-16 pt-14">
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
        <div id="start" className="mt-12 scroll-mt-6 overflow-hidden rounded-3xl bg-gradient-to-br from-leaf-800 via-leaf-600 to-emerald-500 p-8 text-center text-white shadow-lg sm:p-12">
          <h2 className="text-2xl font-extrabold tracking-tight sm:text-3xl">Start with your first farm today</h2>
          <p className="mx-auto mt-2 max-w-xl text-white/90">It is free to begin. Add your farm, and get crop suggestions and local weather in a few minutes.</p>
          <Link to="/register" className="mt-6 inline-block"><Button className="!bg-none bg-white px-6 py-3 text-base !text-leaf-800 shadow-md hover:bg-leaf-50">Create free account<ArrowRight className="h-4 w-4" /></Button></Link>
        </div>
      </section>
    </div>
  );
}

export function Register() {
  const { languages } = useI18n();
  const providers = useProviders();
  const [params] = useSearchParams();
  const [mode, setMode] = useState<"email" | "phone">("email");
  const [kind, setKind] = useState<"farmer" | "expert">(params.get("as") === "expert" ? "expert" : "farmer");
  const [form, setForm] = useState({ display_name: "", email: params.get("email") ?? "", phone: "", password: "", country: "", state: "", district: "", preferred_language: "en",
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
        {kind === "expert" && (
          <div className="mt-3"><Notice tone="info" title="Next: your expert profile">
            After verifying, sign in with the <strong>Expert</strong> tab. You'll be asked for your graduation, government or government-supported
            certification, years of experience, fields of expertise, notable work and achievements. Our team checks them before farmers can choose you.
          </Notice></div>
        )}
        {mode === "phone" ? <PhoneVerify phone={form.phone} /> : <Link to={kind === "expert" ? "/login?as=expert" : "/login"} className="mt-4 block"><Button className="w-full">Go to sign in</Button></Link>}
      </AuthShell>
    );
  }
  return (
    <AuthShell title={kind === "expert" ? "Join as an agricultural expert" : "Create your account"} footer={<>Already registered? <Link to={kind === "expert" ? "/login?as=expert" : "/login"} className="font-semibold text-leaf-700">Sign in</Link></>}>
      <div className="mb-4 grid grid-cols-2 gap-2" role="radiogroup" aria-label="I am">
        {([["farmer", "I'm a farmer", "Get crop advice, weather and plant checks"], ["expert", "I'm an agricultural expert", "Scientists, KVK staff, extension officers"]] as const).map(([k, title, sub]) => (
          <button type="button" key={k} role="radio" aria-checked={kind === k} onClick={() => setKind(k)}
            className={`rounded-xl border p-3 text-left transition ${kind === k ? "border-leaf-600 bg-leaf-50 ring-1 ring-leaf-600" : "border-gray-200 hover:border-leaf-300"}`}>
            <span className="block text-sm font-bold text-gray-900">{title}</span><span className="block text-xs text-gray-600">{sub}</span>
          </button>
        ))}
      </div>
      {kind === "expert" && <div className="mb-4"><Notice tone="info">First create your account below. After you verify it, you'll fill in your professional profile (graduation, certification, experience and more).</Notice></div>}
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
            ? <Select label="State" value={form.state} onChange={(e) => set("state", e.target.value)} options={withCurrent(opts.states, form.state)} placeholder="Choose" />
            : <Input label="State / province / region" value={form.state} onChange={(e) => set("state", e.target.value)} />}
          <Input label="District" value={form.district} onChange={(e) => set("district", e.target.value)} />
        </div>
        <Select label="Language" translate="no" value={form.preferred_language} onChange={(e) => set("preferred_language", e.target.value)}
          options={languages.map((l) => ({ value: l.code, label: l.native }))} />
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
  const signOutPending = useSignOutPending();
  const [identifier, setIdentifier] = useState("");
  const [password, setPassword] = useState("");
  const [mfaToken, setMfaToken] = useState<string | null>(params.get("mfa_token"));
  const [code, setCode] = useState("");
  const [useRecovery, setUseRecovery] = useState(false);
  const [otpMode, setOtpMode] = useState(false);
  const [otpSent, setOtpSent] = useState(false);
  const { busy, error, run } = useAction();
  const [as, setAs] = useState<"user" | "expert" | "admin">(params.get("as") === "admin" ? "admin" : params.get("as") === "expert" ? "expert" : "user");
  const [roleError, setRoleError] = useState<string | null>(null);
  const next = params.get("next") || (as === "admin" ? "/admin?tab=activity" : as === "expert" ? "/expert" : "/dashboard");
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
    <AuthShell title={as === "admin" ? "Admin sign in" : as === "expert" ? "Expert sign in" : "Sign in"}
      footer={as === "admin" ? <>Admin accounts are created by an existing administrator.</>
        : as === "expert" ? <>New expert? <Link to="/register?as=expert" className="font-semibold text-leaf-700">Join as an expert</Link></>
        : <>New here? <Link to="/register" className="font-semibold text-leaf-700">Create an account</Link></>}>
      {signOutPending && <div className="mb-4"><Notice tone="warn" title="You are offline">You will be fully signed out when you reconnect.</Notice></div>}
      <div className="mb-4 grid grid-cols-3 gap-1 rounded-xl bg-gray-100 p-1" role="tablist" aria-label="Sign in as">
        {(["user", "expert", "admin"] as const).map((k) => (
          <button key={k} type="button" role="tab" aria-selected={as === k} onClick={() => { setAs(k); setOtpMode(false); setRoleError(null); }}
            className={`min-h-[40px] rounded-lg text-sm font-semibold ${as === k ? "bg-white text-leaf-800 shadow" : "text-gray-600 hover:text-gray-900"}`}>
            {k === "user" ? "Farmer" : k === "expert" ? "Expert" : "Admin"}
          </button>
        ))}
      </div>
      {as === "admin" && <div className="mb-4"><Notice tone="info">For platform administrators. Admin pages need two-factor authentication on the account.</Notice></div>}
      {as === "expert" && <div className="mb-4"><Notice tone="info">For agricultural experts. After signing in you'll see the farmers who chose you and their problems, or finish your expert profile if you're new.</Notice></div>}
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
          <Button type="submit" busy={busy} className="w-full">{as === "admin" ? "Sign in as admin" : as === "expert" ? "Sign in as expert" : "Sign in"}</Button>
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
          <li>The app keeps a copy of your farm information and waiting entries on your phone so it works without signal. It is removed when you sign out.</li>
          <li>If you choose to read a soil health card from a photo, the photo, which shows your name and address, is sent to Google's Gemini to read the numbers. Google handles it under its own terms and may keep it. This app does not keep it.</li>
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
