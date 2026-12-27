import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { WriteHint } from "../components/SavedNote";
import MfaNudge from "../components/MfaNudge";
import PushPanel from "../components/PushPanel";
import { Badge, Button, Card, Checkbox, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Tabs, useAction } from "../components/ui";
import { api, ApiError } from "../lib/api";
import { useMe, useSignOut, type Me } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import { forgetAll } from "../lib/kept";
import { confirmLeaveWithPending } from "../lib/offline/pending";
import { fmtDate, label } from "../lib/util";
import { useCountryOptions, withCurrent } from "../lib/world";

type Tab = "profile" | "security" | "notifications" | "privacy";

export default function Account() {
  const [params, setParams] = useSearchParams();
  const { data: me } = useMe();
  if (!me) return <Spinner />;
  const tab = (params.get("tab") as Tab) || "profile";
  return (
    <>
      <PageHeader title="Account" subtitle={me.email ?? me.phone ?? ""} />
      <WriteHint />
      <Tabs tabs={[{ id: "profile", label: "Profile" }, { id: "security", label: "Security" }, { id: "notifications", label: "Notifications" }, { id: "privacy", label: "Privacy & data" }]}
        value={tab} onChange={(t) => setParams({ tab: t })} />
      {tab === "profile" && <Profile me={me} />}
      {tab === "security" && <Security me={me} setupPrompt={params.get("setup") === "1"} />}
      {tab === "notifications" && <NotificationPrefs me={me} />}
      {tab === "privacy" && <Privacy />}
    </>
  );
}

function Profile({ me }: { me: Me }) {
  const qc = useQueryClient();
  const { setLang, languages } = useI18n();
  const [f, setF] = useState({ ...me.profile });
  const opts = useCountryOptions(f.country);
  const [saved, setSaved] = useState(false);
  const { busy, error, run } = useAction();
  const email = useAction();
  const [newEmail, setNewEmail] = useState({ new_email: "", password: "" });
  const [emailMsg, setEmailMsg] = useState<string | null>(null);
  return (
    <div className="space-y-4">
      <Card title="Profile">
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api("/account/profile", { method: "PATCH", body: { display_name: f.display_name, preferred_language: f.preferred_language, country: f.country || null, state: f.state || null, district: f.district || null, locality: f.locality || null, units: f.units } });
          setLang(f.preferred_language); setSaved(true); qc.invalidateQueries({ queryKey: ["me"] });
        }); }}>
          <Input label="Name" required value={f.display_name} onChange={(e) => setF({ ...f, display_name: e.target.value })} />
          <Select label="Language" translate="no" value={f.preferred_language} onChange={(e) => setF({ ...f, preferred_language: e.target.value })} options={languages.map((l) => ({ value: l.code, label: l.native }))} />
          <Select label="Country" value={f.country ?? ""} onChange={(e) => setF({ ...f, country: e.target.value, state: e.target.value === "IN" ? f.state : "" })} options={opts.countries} placeholder="—" />
          {opts.states
            ? <Select label="State" value={f.state ?? ""} onChange={(e) => setF({ ...f, state: e.target.value })} options={withCurrent(opts.states, f.state)} placeholder="—" />
            : <Input label="State / province / region" value={f.state ?? ""} onChange={(e) => setF({ ...f, state: e.target.value })} />}
          <Input label="District" value={f.district ?? ""} onChange={(e) => setF({ ...f, district: e.target.value })} />
          <Input label="Village / locality" value={f.locality ?? ""} onChange={(e) => setF({ ...f, locality: e.target.value })} />
          <Select label="Area unit" value={f.units} onChange={(e) => setF({ ...f, units: e.target.value })} options={[{ value: "acre", label: "Acre" }, { value: "hectare", label: "Hectare" }]} />
          <div className="sm:col-span-2">{saved && <Notice tone="success">Saved.</Notice>}<ErrorNotice error={error} /></div>
          <div><Button needsSignal type="submit" busy={busy}>Save</Button></div>
        </form>
      </Card>
      {me.has_password && (
        <Card title="Change email">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); email.run(async () => { const r = await api("/auth/change-email", { body: newEmail }); setEmailMsg(r.message); }); }}>
            <Input label="New email" type="email" required value={newEmail.new_email} onChange={(e) => setNewEmail({ ...newEmail, new_email: e.target.value })} />
            <Input label="Current password" type="password" required value={newEmail.password} onChange={(e) => setNewEmail({ ...newEmail, password: e.target.value })} />
            <div className="flex items-end"><Button needsSignal type="submit" busy={email.busy}>Send confirmation</Button></div>
            <div className="sm:col-span-3">{emailMsg && <Notice tone="success">{emailMsg}</Notice>}<ErrorNotice error={email.error} /></div>
          </form>
        </Card>
      )}
    </div>
  );
}

/** Asks for the password when the server requires recent re-authentication, then retries. */
function useStepUp() {
  const [needed, setNeeded] = useState<null | (() => Promise<unknown>)>(null);
  const [pw, setPw] = useState("");
  const action = useAction();
  const { data: me } = useMe();
  const signOut = useSignOut();
  const guarded = (fn: () => Promise<unknown>) => action.run(async () => {
    try {
      return await fn();
    } catch (e) {
      if (e instanceof ApiError && e.code === "reauth_required") { setNeeded(() => fn); return; }
      throw e;
    }
  });
  // Someone who signed up with Google has no password to confirm: a fresh sign-in counts as the confirmation.
  const prompt = needed && me && !me.has_password ? (
    <div className="mt-3 flex flex-wrap items-center justify-between gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3">
      <p className="text-sm">For your safety, sign in again to continue.</p>
      <Button type="button" onClick={() => { void signOut(); }}>Sign in again</Button>
    </div>
  ) : needed && (
    <form className="mt-3 flex flex-wrap items-end gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3" onSubmit={(e) => { e.preventDefault(); action.run(async () => {
      await api("/auth/reauth", { body: { password: pw } }); setPw(""); const fn = needed; setNeeded(null); await fn();
    }); }}>
      <div className="flex-1"><Input label="Confirm your password to continue" type="password" value={pw} onChange={(e) => setPw(e.target.value)} required autoFocus /></div>
      <Button needsSignal type="submit" busy={action.busy}>Confirm</Button>
    </form>
  );
  return { guarded, prompt, ...action };
}

function Security({ me, setupPrompt }: { me: Me; setupPrompt: boolean }) {
  const qc = useQueryClient();
  const sessions = useQuery({ queryKey: ["sessions"], queryFn: () => api("/auth/sessions") });
  const [pw, setPw] = useState({ current_password: "", new_password: "" });
  const [pwDone, setPwDone] = useState(false);
  const pwAction = useAction();
  const mfa = useStepUp();
  const [setup, setSetup] = useState<any>(null);
  const [code, setCode] = useState("");
  const [codes, setCodes] = useState<string[] | null>(null);
  const stepUp = useAction();
  const refreshMe = () => qc.invalidateQueries({ queryKey: ["me"] });
  return (
    <div className="space-y-4">
      {(setupPrompt || me.mfa_required) && !me.mfa_enabled && <Notice tone="warn" title="Your role needs 2-step verification. Set it up to continue." />}
      <MfaNudge me={me} />
      <Card title="Two-factor authentication" actions={<Badge tone={me.mfa_enabled ? "green" : "gray"}>{me.mfa_enabled ? "On" : "Off"}</Badge>}>
        {codes ? (
          <div className="space-y-2">
            <Notice tone="success" title="Save these recovery codes">Each code works once if you lose your phone. They won't be shown again.</Notice>
            <pre className="grid grid-cols-2 gap-1 rounded-lg bg-gray-50 p-3 font-mono text-sm">{codes.join("\n")}</pre>
            <Button variant="secondary" onClick={() => setCodes(null)}>I've saved them</Button>
          </div>
        ) : me.mfa_enabled ? (
          <div className="space-y-3">
            {!me.session?.mfa_verified && (
              <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); stepUp.run(async () => { await api("/auth/mfa/step-up", { body: { code } }); setCode(""); refreshMe(); }); }}>
                <div className="flex-1"><Input label="Verify this session with a code (needed for admin features)" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} /></div>
                <Button needsSignal type="submit" busy={stepUp.busy}>Verify</Button>
              </form>
            )}
            <ErrorNotice error={stepUp.error} />
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); const c = (e.currentTarget.elements.namedItem("off") as HTMLInputElement).value;
              mfa.guarded(async () => { await api("/auth/mfa/disable", { body: { code: c } }); refreshMe(); }); }}>
              <div className="flex-1"><Input name="off" label="Turn off — enter a current code" inputMode="numeric" /></div>
              <Button needsSignal type="submit" variant="danger" busy={mfa.busy}>Turn off</Button>
            </form>
          </div>
        ) : setup ? (
          <div className="space-y-3">
            <p className="text-sm">Scan this with an authenticator app (Google Authenticator, Microsoft Authenticator, etc.), then enter the 6-digit code.</p>
            <div className="h-48 w-48 rounded-lg border bg-white p-2 [&>svg]:h-full [&>svg]:w-full" dangerouslySetInnerHTML={{ __html: setup.qr_svg }} />
            <p className="break-all text-xs text-gray-600">Or enter this key: <code>{setup.secret}</code></p>
            <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); mfa.guarded(async () => { const r = await api("/auth/mfa/enable", { body: { code } }); setCodes(r.recovery_codes); setSetup(null); setCode(""); refreshMe(); }); }}>
              <div className="flex-1"><Input label="Code" inputMode="numeric" value={code} onChange={(e) => setCode(e.target.value)} required /></div>
              <Button needsSignal type="submit" busy={mfa.busy}>Turn on</Button>
            </form>
          </div>
        ) : (
          <Button needsSignal onClick={() => mfa.guarded(async () => setSetup(await api("/auth/mfa/setup", { method: "POST" })))} busy={mfa.busy}>Set up two-factor authentication</Button>
        )}
        {mfa.prompt}
        <ErrorNotice error={mfa.error} />
      </Card>

      {me.has_password && (
        <Card title="Change password">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); pwAction.run(async () => { await api("/auth/change-password", { body: pw }); setPw({ current_password: "", new_password: "" }); setPwDone(true); }); }}>
            <Input label="Current password" type="password" autoComplete="current-password" required value={pw.current_password} onChange={(e) => setPw({ ...pw, current_password: e.target.value })} />
            <Input label="New password" type="password" autoComplete="new-password" minLength={10} required value={pw.new_password} onChange={(e) => setPw({ ...pw, new_password: e.target.value })} />
            <div className="flex items-end"><Button needsSignal type="submit" busy={pwAction.busy}>Change</Button></div>
            <div className="sm:col-span-3">{pwDone && <Notice tone="success">Password changed. Your other devices were signed out.</Notice>}<ErrorNotice error={pwAction.error} /></div>
          </form>
        </Card>
      )}

      <Card title="Where you're signed in" actions={<Button needsSignal variant="secondary" onClick={async () => { if (!(await confirmLeaveWithPending())) return; await api("/auth/logout-all", { method: "POST" }); await forgetAll(); window.location.href = "/login"; }}>Sign out everywhere</Button>}>
        {sessions.isLoading ? <Spinner /> : (
          <ul className="divide-y text-sm">{sessions.data.items.map((s: any) => (
            <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div><p className="font-medium">{s.user_agent?.slice(0, 80) || "Unknown device"} {s.current && <Badge tone="green">This device</Badge>}</p>
                <p className="text-xs text-gray-500">{label(s.auth_method)} · {s.ip_address} · last active {fmtDate(s.last_seen_at, true)}</p></div>
              {!s.current && <Button needsSignal variant="ghost" onClick={async () => { await api(`/auth/sessions/${s.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["sessions"] }); }}>Sign out</Button>}
            </li>
          ))}</ul>
        )}
      </Card>
    </div>
  );
}

function NotificationPrefs({ me }: { me: Me }) {
  const qc = useQueryClient();
  const [prefs, setPrefs] = useState<Record<string, { in_app: boolean; email: boolean; push?: boolean }>>(me.profile.notification_prefs);
  const { busy, error, run } = useAction();
  const [saved, setSaved] = useState(false);
  return (
    <div className="space-y-4">
    <PushPanel userId={me.id} />
    <Card title="What we tell you about">
      <table className="w-full text-sm">
        <thead><tr className="text-left text-gray-500"><th className="py-2">Topic</th><th>In app</th><th>Email</th><th className="pl-2">Phone</th></tr></thead>
        <tbody>{Object.entries(prefs).map(([cat, p]) => (
          <tr key={cat} className="border-t">
            <td className="py-2">{label(cat)}{cat === "security" && <span className="block text-xs text-gray-500">Always on — protects your account</span>}</td>
            <td><input type="checkbox" className="h-5 w-5" aria-label={`${cat} in app`} disabled={cat === "security"} checked={p.in_app} onChange={(e) => setPrefs({ ...prefs, [cat]: { ...p, in_app: e.target.checked } })} /></td>
            <td><input type="checkbox" className="h-5 w-5" aria-label={`${cat} email`} disabled={cat === "security"} checked={p.email} onChange={(e) => setPrefs({ ...prefs, [cat]: { ...p, email: e.target.checked } })} /></td>
            <td className="pl-2"><input type="checkbox" className="h-5 w-5" aria-label={`${cat} phone`} disabled={cat === "security"} checked={cat === "security" || !!p.push} onChange={(e) => setPrefs({ ...prefs, [cat]: { ...p, push: e.target.checked } })} /></td>
          </tr>
        ))}</tbody>
      </table>
      {saved && <Notice tone="success">Saved.</Notice>}
      <ErrorNotice error={error} />
      <Button needsSignal className="mt-3" busy={busy} onClick={() => run(async () => { await api("/account/notification-prefs", { method: "PUT", body: { prefs } }); setSaved(true); qc.invalidateQueries({ queryKey: ["me"] }); })}>Save</Button>
    </Card>
    </div>
  );
}

const CONSENT_TEXT: Record<string, string> = {
  location: "Use my location for weather and nearby help", camera: "Use my camera for plant photos", microphone: "Use my microphone for voice input",
  marketing: "Send me product news and offers", research: "Use my anonymised data for agricultural research",
  model_training: "Allow my plant photos to help improve the AI (reviewed by experts first)",
};

function Privacy() {
  const qc = useQueryClient();
  const consents = useQuery({ queryKey: ["consents"], queryFn: () => api("/account/consents") });
  const requests = useQuery({ queryKey: ["privacy-requests"], queryFn: () => api("/account/privacy-requests") });
  const exp = useStepUp();
  const del = useStepUp();
  const [confirmText, setConfirmText] = useState("");
  const set = async (purpose: string, granted: boolean) => { await api("/account/consents", { body: { purpose, granted } }); qc.invalidateQueries({ queryKey: ["consents"] }); };
  const download = () => exp.guarded(async () => {
    const data = await api("/account/export", { method: "POST" });
    const url = URL.createObjectURL(new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }));
    const a = document.createElement("a"); a.href = url; a.download = "agrimind-export.json"; a.click(); URL.revokeObjectURL(url);
    qc.invalidateQueries({ queryKey: ["privacy-requests"] });
  });
  return (
    <div className="space-y-4">
      <Card title="Your choices">
        {consents.isLoading ? <Spinner /> : (
          <div className="space-y-3">{Object.keys(CONSENT_TEXT).map((p) => {
            const c = consents.data.consents[p];
            return <Checkbox key={p} label={CONSENT_TEXT[p]} checked={c.granted} onChange={(e) => set(p, e.target.checked)}
              hint={c.updated_at ? `Last changed ${fmtDate(c.updated_at, true)}` : undefined} />;
          })}</div>
        )}
        <p className="mt-3 text-xs text-gray-500">Policy version {consents.data?.policy_version}. We never sell identifiable farm data.</p>
      </Card>
      <Card title="Download your data">
        <p className="mb-3 text-sm text-gray-600">Get a copy of your profile, farms, records, cases and choices as a file.</p>
        <Button needsSignal variant="secondary" busy={exp.busy} onClick={download}>Download my data</Button>
        {exp.prompt}<ErrorNotice error={exp.error} />
      </Card>
      <Card title="Delete account">
        <p className="mb-3 text-sm text-gray-600">Your account is closed immediately and your personal data deleted after 30 days. Tax invoices are kept for the legally required period. Farms you own alone will be deleted.</p>
        <div className="flex flex-wrap items-end gap-2">
          <div className="flex-1"><Input label='Type DELETE to confirm' value={confirmText} onChange={(e) => setConfirmText(e.target.value)} /></div>
          <Button needsSignal variant="danger" disabled={confirmText !== "DELETE"} busy={del.busy}
            onClick={() => del.guarded(async () => { if (!(await confirmLeaveWithPending())) return; await api("/account/delete", { body: { confirm: "DELETE" } }); await forgetAll(); window.location.href = "/"; })}>Delete my account</Button>
        </div>
        {del.prompt}<ErrorNotice error={del.error} />
      </Card>
      {requests.data?.items?.length > 0 && (
        <Card title="Your privacy requests">
          <ul className="text-sm">{requests.data.items.map((r: any) => <li key={r.id}>{label(r.kind)} — {label(r.status)} · {fmtDate(r.created_at, true)}</li>)}</ul>
        </Card>
      )}
    </div>
  );
}
