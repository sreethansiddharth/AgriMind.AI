import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { Badge, Button, Card, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Stat, Tabs, Textarea, statusTone, useAction } from "../../components/ui";
import { api, ApiError } from "../../lib/api";
import { notify, promptToast } from "../../lib/toast";
import { hasRole, useMe } from "../../lib/auth";
import { INDIAN_STATES, fmtDate, fmtINR, label } from "../../lib/util";
import { ExpertCredentials, TriageQueue } from "../Expert";

type Tab = "overview" | "activity" | "users" | "directory" | "shop" | "experts" | "cases" | "plans" | "payments" | "ai" | "privacy" | "support" | "audit";

/** Sensitive admin actions need a written reason, which is stored in the audit log. */
async function askReason(what: string): Promise<string | null> {
  const r = await promptToast({ title: `Reason for: ${what}`, description: "This is recorded in the audit log.", placeholder: "Write at least 3 characters", confirmLabel: "Continue" });
  if (r === null) return null;
  if (r.trim().length < 3) { notify({ tone: "warning", title: "Reason too short", description: "Please write at least 3 characters." }); return null; }
  return r.trim();
}

export default function Admin() {
  const { data: me } = useMe();
  const [params, setParams] = useSearchParams();
  const isAdmin = hasRole(me, "platform_admin");
  const probe = useQuery({ queryKey: ["admin-probe"], queryFn: () => api(isAdmin ? "/admin/metrics" : "/support/staff/tickets"), retry: false });
  const tabs: { id: Tab; label: string }[] = isAdmin ? [
    { id: "overview", label: "Overview" }, { id: "activity", label: "User activity" }, { id: "users", label: "Users" }, { id: "directory", label: "Directory" }, { id: "shop", label: "Shop" }, { id: "experts", label: "Experts" },
    { id: "cases", label: "Cases" }, { id: "plans", label: "Plans" }, { id: "payments", label: "Payments" }, { id: "ai", label: "AI & knowledge" },
    { id: "privacy", label: "Privacy" }, { id: "support", label: "Support" }, { id: "audit", label: "Audit log" },
  ] : [{ id: "support", label: "Support" }];
  const tab = (params.get("tab") as Tab) || tabs[0].id;
  if (probe.error instanceof ApiError && probe.error.code === "mfa_required") {
    return <><PageHeader title="Admin console" /><Notice tone="warn" title="Two-factor authentication needed">
      Admin features require a session verified with two-factor authentication. <Link to="/account?tab=security" className="font-semibold underline">Set up or verify now</Link></Notice></>;
  }
  if (probe.isLoading) return <Spinner />;
  if (probe.error) return <ErrorNotice error={probe.error} />;
  return (
    <div translate="no">
      <PageHeader title="Admin console" subtitle="All actions here are recorded in the tamper-evident audit log." />
      <Tabs tabs={tabs} value={tab} onChange={(t) => setParams({ tab: t })} />
      {tab === "overview" && <Overview />}
      {tab === "activity" && <ActivityMonitor />}
      {tab === "users" && <Users />}
      {tab === "directory" && <DirectoryAdmin />}
      {tab === "shop" && <ShopAdmin />}
      {tab === "experts" && <ExpertsAdmin />}
      {tab === "cases" && <CasesAdmin />}
      {tab === "plans" && <PlansAdmin />}
      {tab === "payments" && <PaymentsAdmin />}
      {tab === "ai" && <AiAdmin />}
      {tab === "privacy" && <PrivacyAdmin />}
      {tab === "support" && <SupportAdmin />}
      {tab === "audit" && <AuditAdmin />}
    </div>
  );
}

function Overview() {
  const q = useQuery({ queryKey: ["admin-metrics"], queryFn: () => api("/admin/metrics") });
  if (q.isLoading) return <Spinner />;
  const m = q.data;
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Users" value={m.users.total} hint={`${m.users.verified} verified · ${m.users.active_30d} active 30d`} />
        <Stat label="Farms" value={m.farms} hint={`${m.organisations} organisations`} />
        <Stat label="MRR" value={fmtINR(m.mrr_inr)} hint={`Revenue this month ${fmtINR(m.revenue_this_month_inr)}`} />
        <Stat label="Refunds this month" value={fmtINR(m.refunds_this_month_inr)} />
        <Stat label="Scans this month" value={m.scans_this_month} hint={`${m.scans_failed_this_month} failed`} />
        <Stat label="Open cases" value={m.cases_open} hint={`${m.escalations_waiting} waiting for expert`} />
        <Stat label="Support tickets open" value={m.tickets_open} />
        <Stat label="Review queues" value={m.experts_pending + m.directory_reports_open + m.feedback_pending + m.privacy_requests_open}
          hint={`${m.experts_pending} experts · ${m.directory_reports_open} directory · ${m.feedback_pending} feedback · ${m.privacy_requests_open} privacy`} />
      </div>
      <Card title="Paid subscriptions">
        {m.subscriptions.length === 0 ? <p className="text-sm text-gray-600">None yet.</p> : <ul className="text-sm">{m.subscriptions.map((s: any) => <li key={s.plan}>{s.name}: {s.count}</li>)}</ul>}
      </Card>
    </div>
  );
}

function Users() {
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const q = useQuery({ queryKey: ["admin-users", search], queryFn: () => api("/admin/users", { query: { q: search } }) });
  const { error, run } = useAction();
  const refresh = () => qc.invalidateQueries({ queryKey: ["admin-users"] });
  const setStatus = async (u: any, status: string) => { const reason = await askReason(`${status} ${u.email}`); if (reason) run(async () => { await api(`/admin/users/${u.id}/status`, { body: { status, reason } }); refresh(); }); };
  const setRole = async (u: any, role: string, grant: boolean) => { const reason = await askReason(`${grant ? "grant" : "revoke"} ${role} for ${u.email}`); if (reason) run(async () => { await api(`/admin/users/${u.id}/roles`, { body: { role, grant, reason } }); refresh(); }); };
  return (
    <Card>
      <Input label="Search by email, phone or name" value={search} onChange={(e) => setSearch(e.target.value)} />
      <ErrorNotice error={error} />
      {q.isLoading ? <Spinner /> : (
        <div className="mt-3 overflow-x-auto"><table className="min-w-full text-sm">
          <thead><tr className="text-left text-gray-500"><th className="py-2 pr-3">User</th><th className="pr-3">Status</th><th className="pr-3">Roles</th><th className="pr-3">Joined</th><th>Actions</th></tr></thead>
          <tbody>{q.data.items.map((u: any) => (
            <tr key={u.id} className="border-t align-top">
              <td className="py-2 pr-3"><p className="font-medium">{u.display_name}</p><p className="text-xs text-gray-500">{u.email ?? u.phone}{u.verified ? "" : " · unverified"}{u.mfa_enabled ? " · MFA" : ""}</p></td>
              <td className="pr-3"><Badge tone={statusTone(u.status)}>{label(u.status)}</Badge></td>
              <td className="pr-3">{u.roles.map((r: string) => <Badge key={r} tone="blue">{r}</Badge>)}</td>
              <td className="pr-3 whitespace-nowrap">{fmtDate(u.created_at)}</td>
              <td className="space-x-1 whitespace-nowrap">
                {u.status === "active" ? <Button variant="ghost" onClick={() => setStatus(u, "suspended")}>Suspend</Button>
                  : u.status === "suspended" ? <Button variant="ghost" onClick={() => setStatus(u, "active")}>Reactivate</Button> : null}
                <select aria-label="Role change" className="rounded border-gray-300 text-xs" value="" onChange={(e) => { const [g, r] = e.target.value.split(":"); if (r) setRole(u, r, g === "grant"); }}>
                  <option value="">Roles…</option>
                  {["platform_admin", "support_agent"].map((r) => u.roles.includes(r) ? <option key={r} value={`revoke:${r}`}>Revoke {r}</option> : <option key={r} value={`grant:${r}`}>Grant {r}</option>)}
                </select>
              </td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
    </Card>
  );
}

const EMPTY_CENTRE = { name: "", centre_type: "kvk", parent_organisation: "", address: "", state: "", district: "", pincode: "", latitude: "", longitude: "", phone: "", email: "", website: "", hours: "", source_name: "", source_url: "" };

function DirectoryAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-centres"], queryFn: () => api("/admin/support-centres") });
  const reports = useQuery({ queryKey: ["admin-dir-reports"], queryFn: () => api("/admin/directory-reports") });
  const [f, setF] = useState<any>(EMPTY_CENTRE);
  const [show, setShow] = useState(false);
  const create = useAction();
  const act = useAction();
  const refresh = () => { qc.invalidateQueries({ queryKey: ["admin-centres"] }); qc.invalidateQueries({ queryKey: ["admin-dir-reports"] }); };
  const verify = async (c: any, action: string) => {
    const method = await promptToast({ title: "Verification method", description: "phone_call, official_website, email, site_visit or official_letter", defaultValue: "official_website", confirmLabel: "Next" });
    const notes = method && (await askReason(`${action} ${c.name}`));
    if (method && notes) act.run(async () => { await api(`/admin/support-centres/${c.id}/verify`, { body: { action, method, notes } }); refresh(); });
  };
  const opt = (v: string) => v || null;
  return (
    <div className="space-y-4">
      <Notice tone="info">Only add centres from official or trusted sources (e.g. KVK portal, State Agriculture Department, ICAR websites). Never guess phone numbers or hours. New records start as “unverified” until you confirm them.</Notice>
      {reports.data?.items?.length > 0 && (
        <Card title="Reports of incorrect details">
          <ul className="divide-y text-sm">{reports.data.items.map((r: any) => (
            <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2"><span><strong>{r.centre_name}</strong> — {label(r.field)}: {r.comment}</span>
              <Button variant="ghost" onClick={async () => { const reason = await askReason("resolve report"); if (reason) act.run(async () => { await api(`/admin/directory-reports/${r.id}/resolve`, { body: { reason } }); refresh(); }); }}>Resolve</Button></li>
          ))}</ul>
        </Card>
      )}
      {!show ? <Button onClick={() => setShow(true)}>Add support centre</Button> : (
        <Card title="New support centre">
          <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); create.run(async () => {
            await api("/admin/support-centres", { body: { ...f, parent_organisation: opt(f.parent_organisation), address: opt(f.address), district: opt(f.district), pincode: opt(f.pincode),
              latitude: f.latitude ? Number(f.latitude) : null, longitude: f.longitude ? Number(f.longitude) : null, phone: opt(f.phone), email: opt(f.email), website: opt(f.website),
              hours: opt(f.hours), source_url: opt(f.source_url) } });
            setF(EMPTY_CENTRE); setShow(false); refresh();
          }); }}>
            <Input label="Name" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <Select label="Type" value={f.centre_type} onChange={(e) => setF({ ...f, centre_type: e.target.value })} options={Object.entries(q.data?.types ?? {}).map(([v, l]) => ({ value: v, label: l as string }))} />
            <Input label="Parent organisation" value={f.parent_organisation} onChange={(e) => setF({ ...f, parent_organisation: e.target.value })} />
            <Select label="State" required value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} options={INDIAN_STATES} placeholder="Choose" />
            <Input label="District" value={f.district} onChange={(e) => setF({ ...f, district: e.target.value })} />
            <Input label="PIN code" value={f.pincode} onChange={(e) => setF({ ...f, pincode: e.target.value })} pattern="\d{6}" />
            <div className="sm:col-span-3"><Textarea label="Address" value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></div>
            <Input label="Latitude" value={f.latitude} onChange={(e) => setF({ ...f, latitude: e.target.value })} />
            <Input label="Longitude" value={f.longitude} onChange={(e) => setF({ ...f, longitude: e.target.value })} />
            <Input label="Phone" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
            <Input label="Email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
            <Input label="Website" value={f.website} onChange={(e) => setF({ ...f, website: e.target.value })} />
            <Input label="Hours" value={f.hours} onChange={(e) => setF({ ...f, hours: e.target.value })} />
            <Input label="Source name (required)" required value={f.source_name} onChange={(e) => setF({ ...f, source_name: e.target.value })} />
            <Input label="Source URL" value={f.source_url} onChange={(e) => setF({ ...f, source_url: e.target.value })} />
            <div className="sm:col-span-3"><ErrorNotice error={create.error} /></div>
            <div className="flex gap-2"><Button type="submit" busy={create.busy}>Save</Button><Button type="button" variant="ghost" onClick={() => setShow(false)}>Cancel</Button></div>
          </form>
        </Card>
      )}
      <ErrorNotice error={act.error} />
      <Card title="Centres">
        {q.isLoading ? <Spinner /> : !q.data.items.length ? <p className="text-sm text-gray-600">No centres yet.</p> : (
          <ul className="divide-y text-sm">{q.data.items.map((c: any) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div><p className="font-medium">{c.name} <Badge tone={statusTone(c.verification_status)}>{c.verification_status}</Badge></p>
                <p className="text-xs text-gray-500">{c.centre_type_label} · {[c.district, c.state].filter(Boolean).join(", ")} · {c.phone ?? "no phone"} · source: {c.source_name} · last verified {fmtDate(c.last_verified_at)}</p></div>
              <div className="space-x-1"><Button variant="ghost" onClick={() => verify(c, "verified")}>Mark verified</Button><Button variant="ghost" onClick={() => verify(c, "disputed")}>Dispute</Button><Button variant="ghost" onClick={() => verify(c, "inactive")}>Deactivate</Button></div>
            </li>
          ))}</ul>
        )}
      </Card>
    </div>
  );
}

function ExpertsAdmin() {
  const qc = useQueryClient();
  const [status, setStatus] = useState("pending");
  const q = useQuery({ queryKey: ["admin-experts", status], queryFn: () => api("/admin/experts", { query: { status } }) });
  const { error, run } = useAction();
  const decide = async (p: any, decision: string) => { const notes = await askReason(`${decision} expert ${p.full_name}`); if (notes) run(async () => { await api(`/admin/experts/${p.user_id}/decision`, { body: { decision, notes } }); qc.invalidateQueries({ queryKey: ["admin-experts"] }); }); };
  return (
    <Card>
      <Select label="Show" value={status} onChange={(e) => setStatus(e.target.value)} options={["pending", "verified", "rejected", "suspended"].map((s) => ({ value: s, label: label(s) }))} />
      <ErrorNotice error={error} />
      {q.isLoading ? <Spinner /> : !q.data.items.length ? <p className="mt-3 text-sm text-gray-600">None.</p> : (
        <ul className="mt-3 divide-y">{q.data.items.map((p: any) => (
          <li key={p.user_id} className="py-3 text-sm">
            <p className="font-semibold">{p.full_name} <span className="font-normal text-gray-600">{[p.designation, p.organisation_name].filter(Boolean).join(" · ")}</span></p>
            {p.education?.length || p.certifications?.length ? <ExpertCredentials e={p} showPrivate /> : <p className="whitespace-pre-wrap">{p.qualifications}</p>}
            {p.declared_at && <p className="text-xs text-gray-500">Declared true on {p.declared_at.slice(0, 10)}</p>}
            <p className="text-xs text-gray-500">{p.expertise.map(label).join(", ")} · crops: {p.crops.join(", ") || "any"} · states: {p.service_states.join(", ") || "any"}</p>
            <div className="mt-2 space-x-1">
              {p.status !== "verified" && <Button onClick={() => decide(p, "verified")}>Verify</Button>}
              {p.status === "pending" && <Button variant="secondary" onClick={() => decide(p, "rejected")}>Reject</Button>}
              {p.status === "verified" && <Button variant="secondary" onClick={() => decide(p, "suspended")}>Suspend</Button>}
            </div>
          </li>
        ))}</ul>
      )}
    </Card>
  );
}

function CasesAdmin() {
  const [esc, setEsc] = useState("");
  const q = useQuery({ queryKey: ["admin-cases", esc], queryFn: () => api("/admin/cases", { query: { escalation: esc } }) });
  return (
    <div className="space-y-4">
      <TriageQueue />
      <Card title="All cases">
        <Select label="Escalation" value={esc} onChange={(e) => setEsc(e.target.value)} placeholder="Any" options={["none", "recommended", "requested", "assigned", "completed"].map((s) => ({ value: s, label: label(s) }))} />
        {q.isLoading ? <Spinner /> : (
          <ul className="mt-3 divide-y text-sm">{q.data.items.map((c: any) => (
            <li key={c.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <Link to={`/expert/cases/${c.id}`} className="font-medium hover:underline">{c.case_number} · {c.crop_name ?? "?"} · {[c.district, c.state].filter(Boolean).join(", ")}</Link>
              <span className="space-x-1"><Badge tone={statusTone(c.status)}>{label(c.status)}</Badge><Badge tone={statusTone(c.escalation_status)}>{label(c.escalation_status)}</Badge></span>
            </li>
          ))}</ul>
        )}
      </Card>
    </div>
  );
}

function PlansAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-plans"], queryFn: () => api("/admin/plans") });
  const [editing, setEditing] = useState<any>(null);
  const { busy, error, run } = useAction();
  if (q.isLoading) return <Spinner />;
  return (
    <div className="space-y-4">
      <Notice tone="info">Prices and limits are illustrative and should be validated with customer research. Limits set to empty mean unlimited. Changes apply immediately to all users on the plan.</Notice>
      {q.data.items.map((p: any) => editing?.id === p.id ? (
        <Card key={p.id} title={`Edit ${p.name}`}>
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={async (e) => { e.preventDefault(); const reason = await askReason(`update plan ${p.code}`); if (!reason) return; run(async () => {
            await api(`/admin/plans/${p.id}`, { method: "PATCH", body: { reason, name: editing.name, description: editing.description, price_paise: Math.round(Number(editing.price_inr) * 100),
              features: editing.features.split(",").map((s: string) => s.trim()).filter(Boolean), limits: JSON.parse(editing.limits), active: editing.active, is_public: editing.is_public } });
            setEditing(null); qc.invalidateQueries({ queryKey: ["admin-plans"] });
          }); }}>
            <Input label="Name" value={editing.name} onChange={(e) => setEditing({ ...editing, name: e.target.value })} />
            <Input label="Price (₹, GST inclusive)" type="number" min="0" step="0.01" value={editing.price_inr} onChange={(e) => setEditing({ ...editing, price_inr: e.target.value })} />
            <div className="sm:col-span-2"><Textarea label="Description" value={editing.description ?? ""} onChange={(e) => setEditing({ ...editing, description: e.target.value })} /></div>
            <div className="sm:col-span-2"><Textarea label="Features (comma separated)" value={editing.features} onChange={(e) => setEditing({ ...editing, features: e.target.value })} /></div>
            <div className="sm:col-span-2"><Textarea label="Limits (JSON; null = unlimited)" className="font-mono" value={editing.limits} onChange={(e) => setEditing({ ...editing, limits: e.target.value })} /></div>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={editing.active} onChange={(e) => setEditing({ ...editing, active: e.target.checked })} />Active</label>
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={editing.is_public} onChange={(e) => setEditing({ ...editing, is_public: e.target.checked })} />Shown publicly</label>
            <div className="sm:col-span-2"><ErrorNotice error={error} /></div>
            <div className="flex gap-2"><Button type="submit" busy={busy}>Save</Button><Button type="button" variant="ghost" onClick={() => setEditing(null)}>Cancel</Button></div>
          </form>
        </Card>
      ) : (
        <Card key={p.id} title={<>{p.name} <span className="text-sm font-normal text-gray-500">({p.code} · {p.audience})</span></>}
          actions={<Button variant="secondary" onClick={() => setEditing({ ...p, features: p.features.join(", "), limits: JSON.stringify(p.limits, null, 1) })}>Edit</Button>}>
          <p className="text-sm">{p.contact_sales ? "Contact sales" : fmtINR(p.price_inr)} / {p.interval} · {p.active ? "active" : "inactive"} · {p.is_public ? "public" : "hidden"}</p>
          <p className="mt-1 text-xs text-gray-600">Features: {p.features.join(", ")}</p>
          <p className="text-xs text-gray-600">Limits: {Object.entries(p.limits).map(([k, v]) => `${k}=${v ?? "∞"}`).join(", ")}</p>
        </Card>
      ))}
    </div>
  );
}

function PaymentsAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-payments"], queryFn: () => api("/admin/payments") });
  const { error, run } = useAction();
  const refund = async (p: any) => { const reason = await askReason(`refund ${fmtINR(p.amount_inr - p.refunded_inr)} on ${p.provider_order_id}`); if (reason) run(async () => { await api(`/admin/payments/${p.id}/refund`, { body: { reason } }); qc.invalidateQueries({ queryKey: ["admin-payments"] }); }); };
  return (
    <Card>
      <ErrorNotice error={error} />
      {q.isLoading ? <Spinner /> : !q.data.items.length ? <p className="text-sm text-gray-600">No payments yet.</p> : (
        <ul className="divide-y text-sm">{q.data.items.map((p: any) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <div><p className="font-medium">{fmtINR(p.amount_inr)} · {p.provider} · {p.provider_order_id}</p><p className="text-xs text-gray-500">{p.owner_type} · {fmtDate(p.created_at, true)}{p.refunded_inr ? ` · refunded ${fmtINR(p.refunded_inr)}` : ""}{p.failure_reason ? ` · ${p.failure_reason}` : ""}</p></div>
            <span className="flex items-center gap-2"><Badge tone={statusTone(p.status)}>{label(p.status)}</Badge>{["captured", "partially_refunded"].includes(p.status) && <Button variant="ghost" onClick={() => refund(p)}>Refund</Button>}</span>
          </li>
        ))}</ul>
      )}
    </Card>
  );
}

function AiAdmin() {
  const qc = useQueryClient();
  const models = useQuery({ queryKey: ["admin-models"], queryFn: () => api("/admin/model-versions") });
  const knowledge = useQuery({ queryKey: ["admin-knowledge"], queryFn: () => api("/admin/knowledge-sources") });
  const feedback = useQuery({ queryKey: ["admin-feedback"], queryFn: () => api("/admin/model-feedback") });
  const [src, setSrc] = useState({ title: "", publisher: "", url: "", published_on: "", licence: "" });
  const [g, setG] = useState({ source_id: "", crop_code: "", issue_label: "", content: "" });
  const { busy, error, run } = useAction();
  const refresh = () => ["admin-models", "admin-knowledge", "admin-feedback"].forEach((k) => qc.invalidateQueries({ queryKey: [k] }));
  const withReason = async (what: string, fn: (reason: string) => Promise<unknown>) => { const reason = await askReason(what); if (reason) run(async () => { await fn(reason); refresh(); }); };
  return (
    <div className="space-y-4">
      <ErrorNotice error={error} />
      <Card title="Crop-vision model versions">
        <p className="mb-2 text-xs text-gray-500">Activating an older version rolls back. A model that names diseases must be registered with its evaluation results (release gate).</p>
        {models.isLoading ? <Spinner /> : (
          <ul className="divide-y text-sm">{models.data.items.map((m: any) => (
            <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <div><p className="font-medium">{m.name} {m.version} <Badge tone={m.status === "active" ? "green" : "gray"}>{m.status}</Badge></p>
                <p className="text-xs text-gray-500">{m.provider} · released {fmtDate(m.released_at)} · validated crops: {Object.keys(m.supported_scope.crops ?? {}).join(", ") || "none (no disease labels)"}</p></div>
              {m.status !== "active" && <Button variant="ghost" onClick={() => withReason(`activate ${m.name} ${m.version}`, (reason) => api(`/admin/model-versions/${m.id}/activate`, { body: { reason } }))}>Activate</Button>}
            </li>
          ))}</ul>
        )}
      </Card>
      <Card title="Feedback awaiting review">
        <p className="mb-2 text-xs text-gray-500">User feedback is never used as ground truth automatically. Training use also requires the farmer's model-training consent.</p>
        {!feedback.data?.items?.length ? <p className="text-sm text-gray-600">Nothing pending.</p> : (
          <ul className="divide-y text-sm">{feedback.data.items.map((f: any) => (
            <li key={f.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
              <span><Link to={`/expert/cases/${f.case_id}`} className="font-medium underline">{f.case_number}</Link> · {f.source} · <Badge tone={statusTone(f.kind)}>{f.kind}</Badge> {f.comment} {!f.training_consent && <Badge>no training consent</Badge>}</span>
              <span className="space-x-1"><Button variant="ghost" onClick={() => withReason("accept feedback", (reason) => api(`/admin/model-feedback/${f.id}/review`, { body: { accept: true, reason } }))}>Accept</Button>
                <Button variant="ghost" onClick={() => withReason("reject feedback", (reason) => api(`/admin/model-feedback/${f.id}/review`, { body: { accept: false, reason } }))}>Reject</Button></span>
            </li>
          ))}</ul>
        )}
      </Card>
      <Card title="Approved knowledge sources">
        <form className="mb-4 grid gap-2 sm:grid-cols-5" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/admin/knowledge-sources", { body: { ...src, url: src.url || null, published_on: src.published_on || null, licence: src.licence || null } }); setSrc({ title: "", publisher: "", url: "", published_on: "", licence: "" }); refresh(); }); }}>
          <Input label="Title" required value={src.title} onChange={(e) => setSrc({ ...src, title: e.target.value })} />
          <Input label="Publisher" required value={src.publisher} onChange={(e) => setSrc({ ...src, publisher: e.target.value })} />
          <Input label="URL" value={src.url} onChange={(e) => setSrc({ ...src, url: e.target.value })} />
          <Input label="Published" value={src.published_on} onChange={(e) => setSrc({ ...src, published_on: e.target.value })} placeholder="2025-06" />
          <div className="flex items-end"><Button type="submit" busy={busy}>Add source</Button></div>
        </form>
        <ul className="divide-y text-sm">{(knowledge.data?.items ?? []).map((s: any) => (
          <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2"><span>{s.title} — {s.publisher} {s.approved ? <Badge tone="green">approved</Badge> : <Badge tone="amber">pending</Badge>}</span>
            {!s.approved && <Button variant="ghost" onClick={() => withReason(`approve source ${s.title}`, (reason) => api(`/admin/knowledge-sources/${s.id}/approve`, { body: { reason } }))}>Approve</Button>}</li>
        ))}</ul>
      </Card>
      <Card title="Guidance entries (shown only for preliminary results matching the issue)">
        <form className="mb-4 grid gap-2 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/admin/guidance", { body: g }); setG({ source_id: "", crop_code: "", issue_label: "", content: "" }); refresh(); }); }}>
          <Select label="Source" required value={g.source_id} onChange={(e) => setG({ ...g, source_id: e.target.value })} placeholder="Choose" options={(knowledge.data?.items ?? []).filter((s: any) => s.approved).map((s: any) => ({ value: s.id, label: s.title }))} />
          <Input label="Crop code" required value={g.crop_code} onChange={(e) => setG({ ...g, crop_code: e.target.value })} />
          <Input label="Issue label (must match model label)" required value={g.issue_label} onChange={(e) => setG({ ...g, issue_label: e.target.value })} />
          <div className="sm:col-span-3"><Textarea label="Guidance text" required value={g.content} onChange={(e) => setG({ ...g, content: e.target.value })} /></div>
          <div><Button type="submit" busy={busy}>Add guidance</Button></div>
        </form>
        <ul className="divide-y text-sm">{(knowledge.data?.guidance ?? []).map((x: any) => (
          <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2"><span>{x.crop_code} · {x.issue_label}: {x.content.slice(0, 100)} {x.approved ? <Badge tone="green">approved</Badge> : <Badge tone="amber">pending</Badge>}</span>
            {!x.approved && <Button variant="ghost" onClick={() => withReason("approve guidance", (reason) => api(`/admin/guidance/${x.id}/approve`, { body: { reason } }))}>Approve</Button>}</li>
        ))}</ul>
      </Card>
    </div>
  );
}

function PrivacyAdmin() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-privacy"], queryFn: () => api("/admin/privacy-requests") });
  const { error, run } = useAction();
  return (
    <Card>
      <ErrorNotice error={error} />
      {q.isLoading ? <Spinner /> : !q.data.items.length ? <p className="text-sm text-gray-600">No requests.</p> : (
        <ul className="divide-y text-sm">{q.data.items.map((r: any) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <span>{label(r.kind)} · {r.user_email ?? "(deleted)"} · {fmtDate(r.created_at, true)} <Badge tone={statusTone(r.status)}>{r.status}</Badge></span>
            {r.status === "open" && <Button variant={r.kind === "deletion" ? "danger" : "secondary"} onClick={async () => {
              const reason = await askReason(`complete ${r.kind} request for ${r.user_email}${r.kind === "deletion" ? " — THIS PERMANENTLY DELETES PERSONAL DATA" : ""}`);
              if (reason) run(async () => { await api(`/admin/privacy-requests/${r.id}/complete`, { body: { reason } }); qc.invalidateQueries({ queryKey: ["admin-privacy"] }); });
            }}>{r.kind === "deletion" ? "Delete data now" : "Mark complete"}</Button>}
          </li>
        ))}</ul>
      )}
    </Card>
  );
}

function SupportAdmin() {
  const [status, setStatus] = useState("open");
  const q = useQuery({ queryKey: ["staff-tickets", status], queryFn: () => api("/support/staff/tickets", { query: { status } }) });
  return (
    <Card>
      <Select label="Status" value={status} onChange={(e) => setStatus(e.target.value)} placeholder="All" options={["open", "pending_user", "resolved", "closed"].map((s) => ({ value: s, label: label(s) }))} />
      {q.isLoading ? <Spinner /> : !q.data.items.length ? <p className="mt-3 text-sm text-gray-600">No tickets.</p> : (
        <ul className="mt-3 divide-y text-sm">{q.data.items.map((t: any) => (
          <li key={t.id} className="py-2"><Link to={`/admin/tickets/${t.id}`} className="font-medium hover:underline">{t.subject}</Link>
            <p className="text-xs text-gray-500">{label(t.category)} · {t.customer?.email} · {fmtDate(t.updated_at, true)} · {label(t.status)}</p></li>
        ))}</ul>
      )}
    </Card>
  );
}

function AuditAdmin() {
  const [action, setAction] = useState("");
  const [actor, setActor] = useState("");
  const q = useQuery({ queryKey: ["admin-audit", action, actor], queryFn: () => api("/admin/audit", { query: { action, actor } }) });
  const verify = useQuery({ queryKey: ["admin-audit-verify"], queryFn: () => api("/admin/audit/verify") });
  return (
    <Card>
      {verify.data && <div className="mb-3"><Notice tone={verify.data.valid ? "success" : "error"}>{verify.data.valid ? `Audit chain intact (${verify.data.checked} records checked).` : `Audit chain BROKEN at record ${verify.data.broken_at_id}. Investigate immediately.`}</Notice></div>}
      <div className="grid gap-3 sm:grid-cols-2">
        <Input label="Action contains" value={action} onChange={(e) => setAction(e.target.value)} placeholder="e.g. admin. or auth.login" />
        <Input label="Actor contains" value={actor} onChange={(e) => setActor(e.target.value)} />
      </div>
      {q.isLoading ? <Spinner /> : (
        <div className="mt-3 overflow-x-auto"><table className="min-w-full text-xs">
          <thead><tr className="text-left text-gray-500"><th className="py-1 pr-2">#</th><th className="pr-2">Time</th><th className="pr-2">Actor</th><th className="pr-2">Action</th><th className="pr-2">Target</th><th className="pr-2">Reason</th><th>Hash</th></tr></thead>
          <tbody>{q.data.items.map((r: any) => (
            <tr key={r.id} className="border-t align-top"><td className="py-1 pr-2">{r.id}</td><td className="whitespace-nowrap pr-2">{fmtDate(r.created_at, true)}</td><td className="pr-2">{r.actor ?? "system"}</td>
              <td className="pr-2 font-mono">{r.action}</td><td className="pr-2">{r.target_type} {r.target_id?.slice(0, 8)}</td><td className="pr-2">{r.reason}</td><td className="font-mono text-gray-400">{r.hash}</td></tr>
          ))}</tbody>
        </table></div>
      )}
    </Card>
  );
}

const KIND_LABEL: Record<string, string> = {
  crop_recommendation: "Crop advice", assistant_question: "Assistant", plant_case: "Plant case", support_ticket: "Ticket", sign_in: "Sign-in",
};
const KIND_TONE: Record<string, "green" | "blue" | "amber" | "gray" | "red"> = {
  crop_recommendation: "green", assistant_question: "blue", plant_case: "amber", support_ticket: "red", sign_in: "gray",
};

/** Read-only monitoring: every account with its plan, usage and open issues; click a row for the full history. */
function ActivityMonitor() {
  const [q, setQ] = useState("");
  const [search, setSearch] = useState("");
  const [selected, setSelected] = useState<string | null>(null);
  const [staff, setStaff] = useState(false);
  const qc = useQueryClient();
  const { error: actError, run } = useAction();
  const list = useQuery<any>({ queryKey: ["admin-monitor", search, staff], queryFn: () => api("/admin/monitor/users", { query: { q: search || undefined, include_staff: staff || undefined } }) });
  const setStatus = async (u: any, status: string) => {
    const reason = await askReason(`${status === "suspended" ? "suspend" : "reactivate"} ${u.email ?? u.phone}`);
    if (reason) run(async () => { await api(`/admin/users/${u.id}/status`, { body: { status, reason } }); qc.invalidateQueries({ queryKey: ["admin-monitor"] }); });
  };
  if (selected) return <UserActivityDetail id={selected} onBack={() => setSelected(null)} />;
  const t = list.data?.totals;
  return (
    <div className="space-y-4">
      {t && (
        <div className="grid grid-cols-2 gap-3 md:grid-cols-5">
          <Stat label="Accounts" value={t.users} /><Stat label="Active in last 7 days" value={t.active_last_7_days} />
          <Stat label="On a paid plan" value={t.paid_plans} /><Stat label="Crop advice requests" value={t.crop_recommendations} />
          <Stat label="Open tickets" value={t.open_tickets} />
        </div>
      )}
      <Card title="All users" actions={
        <form className="flex gap-2" onSubmit={(e) => { e.preventDefault(); setSearch(q.trim()); }}>
          <input aria-label="Search users" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Name, email or phone" className="rounded-lg border-gray-300 text-sm" />
          <Button type="submit" variant="secondary">Search</Button>
        </form>}>
        <label className="mb-2 flex items-center gap-2 text-xs text-gray-600"><input type="checkbox" checked={staff} onChange={(e) => setStaff(e.target.checked)} /> Also show staff accounts (admins, support agents)</label>
        <ErrorNotice error={actError} />
        {list.isLoading && <Spinner />}
        {list.error && <ErrorNotice error={list.error} />}
        {list.data && (
          <div className="overflow-x-auto"><table className="min-w-full text-sm">
            <thead><tr className="border-b text-left text-xs text-gray-500">
              <th className="py-2 pr-3">User</th><th className="pr-3">Plan</th><th className="pr-3">Place</th><th className="pr-3 text-right">Farms</th>
              <th className="pr-3 text-right">Crop advice</th><th className="pr-3 text-right">Assistant</th><th className="pr-3 text-right">Plant cases</th>
              <th className="pr-3 text-right">Open tickets</th><th className="pr-3">Last active</th><th className="pr-3">Status</th><th>Controls</th>
            </tr></thead>
            <tbody>{list.data.items.map((u: any) => (
              <tr key={u.id} className="cursor-pointer border-b border-gray-100 hover:bg-leaf-50" onClick={() => setSelected(u.id)}>
                <td className="py-2 pr-3"><p className="font-medium">{u.display_name || "—"}</p><p className="text-xs text-gray-500">{u.email || u.phone}</p>
                  {u.roles.length > 0 && <div className="mt-0.5 flex gap-1">{u.roles.map((r: string) => <Badge key={r} tone="blue">{label(r)}</Badge>)}</div>}</td>
                <td className="pr-3"><p>{u.plan.name}</p><p className="text-xs text-gray-500">{u.plan.status}</p></td>
                <td className="pr-3 text-xs">{[u.district, u.state].filter(Boolean).join(", ") || "—"}</td>
                <td className="pr-3 text-right">{u.farms}</td><td className="pr-3 text-right">{u.crop_recommendations}</td>
                <td className="pr-3 text-right">{u.assistant_questions}</td><td className="pr-3 text-right">{u.plant_cases}</td>
                <td className="pr-3 text-right">{u.open_tickets > 0 ? <Badge tone="red">{u.open_tickets}</Badge> : 0}</td>
                <td className="pr-3 text-xs">{u.last_active_at ? fmtDate(u.last_active_at) : "never"}</td>
                <td className="pr-3"><Badge tone={statusTone(u.status)}>{u.status}</Badge>{u.locked && <Badge tone="red">locked</Badge>}</td>
                <td className="whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                  <Button variant="ghost" onClick={() => setSelected(u.id)}>Manage</Button>
                  {u.status === "active" ? <Button variant="ghost" onClick={() => setStatus(u, "suspended")}>Suspend</Button>
                    : u.status === "suspended" ? <Button variant="ghost" onClick={() => setStatus(u, "active")}>Reactivate</Button> : null}
                </td>
              </tr>
            ))}</tbody>
          </table>
          {list.data.items.length === 0 && <p className="py-4 text-sm text-gray-500">No users match.</p>}</div>
        )}
        <p className="mt-2 text-xs text-gray-500">Read-only monitoring. Opening a user's details is recorded in the audit log.</p>
      </Card>
    </div>
  );
}

type Section = "timeline" | "crops" | "assistant" | "cases" | "tickets" | "billing" | "signins";

function UserActivityDetail({ id, onBack }: { id: string; onBack: () => void }) {
  const q = useQuery<any>({ queryKey: ["admin-monitor-user", id], queryFn: () => api(`/admin/monitor/users/${id}`) });
  const [section, setSection] = useState<Section>("timeline");
  const qc = useQueryClient();
  const { busy, error: actError, run } = useAction();
  const plans = useQuery<any>({ queryKey: ["admin-monitor-plans"], queryFn: () => api("/admin/monitor/plans") });
  const [planCode, setPlanCode] = useState("");
  const [months, setMonths] = useState("1");
  const act = async (what: string, path: string, body: Record<string, unknown> = {}) => {
    const reason = await askReason(what);
    if (reason) run(async () => {
      await api(`/admin/users/${id}/${path}`, { body: { ...body, reason } });
      qc.invalidateQueries({ queryKey: ["admin-monitor-user", id] });
      qc.invalidateQueries({ queryKey: ["admin-monitor"] });
    });
  };
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;
  const d = q.data;
  const u = d.user;
  const sections: [Section, string, number][] = [
    ["timeline", "Timeline", d.timeline.length], ["crops", "Crop advice", d.crop_recommendations.length], ["assistant", "Assistant questions", d.assistant_questions.length],
    ["cases", "Plant cases", d.plant_cases.length], ["tickets", "Issues raised", d.tickets.length], ["billing", "Plan & payments", d.payments.length], ["signins", "Sign-ins", d.sign_ins.length],
  ];
  const empty = (what: string) => <p className="text-sm text-gray-500">No {what} yet.</p>;
  return (
    <div className="space-y-4">
      <Button variant="ghost" onClick={onBack}>← All users</Button>
      <Card title={u.display_name || u.email || u.phone} actions={<div className="flex flex-wrap gap-1"><Badge tone={statusTone(u.status)}>{u.status}</Badge>{u.verified && <Badge tone="green">verified</Badge>}{u.mfa_enabled && <Badge tone="blue">2FA</Badge>}</div>}>
        <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
          <div><dt className="text-xs text-gray-500">Contact</dt><dd>{u.email || "—"}<br />{u.phone || ""}</dd></div>
          <div><dt className="text-xs text-gray-500">Plan</dt><dd className="font-medium">{d.plan.name} <span className="font-normal text-gray-500">({d.plan.status})</span></dd>
            {d.plan.renews_or_ends && <dd className="text-xs text-gray-500">Period ends {fmtDate(d.plan.renews_or_ends)}</dd>}</div>
          <div><dt className="text-xs text-gray-500">Place</dt><dd>{[u.district, u.state].filter(Boolean).join(", ") || "—"}</dd></div>
          <div><dt className="text-xs text-gray-500">Joined / last sign-in</dt><dd>{fmtDate(u.created_at)} / {u.last_login_at ? fmtDate(u.last_login_at) : "never"}</dd></div>
        </dl>
        {d.farms.length > 0 && (
          <div className="mt-3"><p className="text-xs font-semibold text-gray-500">Farms</p>
            <ul className="mt-1 flex flex-wrap gap-2 text-sm">{d.farms.map((f: any) => (
              <li key={f.id} className="rounded-lg bg-gray-50 px-2 py-1">{f.name} <span className="text-xs text-gray-500">({[f.district, f.state].filter(Boolean).join(", ") || "no place"}{f.area ? `, ${f.area}` : ""}; {f.role})</span></li>
            ))}</ul></div>
        )}
      </Card>
      <Card title="Account controls">
        <ErrorNotice error={actError} />
        {u.status_reason && u.status !== "active" && <p className="mb-2 text-sm text-amber-800">Reason recorded: {u.status_reason}</p>}
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-2">
            <p className="text-xs font-semibold text-gray-500">Access</p>
            <div className="flex flex-wrap gap-2">
              {u.status === "active"
                ? <Button variant="secondary" busy={busy} onClick={() => act(`suspend ${u.email ?? u.phone}`, "status", { status: "suspended" })}>Suspend account</Button>
                : u.status === "suspended" ? <Button busy={busy} onClick={() => act(`reactivate ${u.email ?? u.phone}`, "status", { status: "active" })}>Reactivate account</Button> : null}
              <Button variant="secondary" busy={busy} onClick={() => act(`sign ${u.email ?? u.phone} out of all devices`, "sign-out-everywhere")}>Sign out of all devices</Button>
              {u.locked && <Button variant="secondary" busy={busy} onClick={() => act(`unlock ${u.email ?? u.phone}`, "unlock")}>Unlock (too many failed sign-ins)</Button>}
            </div>
            <p className="text-xs text-gray-500">Suspending also signs the user out everywhere. Every action asks for a reason and is written to the audit log.</p>
          </div>
          <div className="space-y-2">
            <p className="text-xs font-semibold text-gray-500">Plan (currently {d.plan.name})</p>
            <div className="flex flex-wrap items-end gap-2">
              <select aria-label="New plan" value={planCode} onChange={(e) => setPlanCode(e.target.value)} className="rounded-lg border-gray-300 text-sm">
                <option value="">Choose a plan…</option>
                {plans.data?.items.map((p: any) => <option key={p.code} value={p.code}>{p.name}</option>)}
              </select>
              {planCode && planCode !== "free" && (
                <select aria-label="Duration" value={months} onChange={(e) => setMonths(e.target.value)} className="rounded-lg border-gray-300 text-sm">
                  {["1", "3", "6", "12"].map((m) => <option key={m} value={m}>{m} month{m === "1" ? "" : "s"}</option>)}
                </select>
              )}
              <Button busy={busy} disabled={!planCode} onClick={() => act(`move ${u.email ?? u.phone} to plan ${planCode}`, "plan", { plan_code: planCode, months: Number(months) })}>Change plan</Button>
            </div>
            <p className="text-xs text-gray-500">Gives the plan without payment (for example a complimentary upgrade). Choosing Free ends the current subscription.</p>
          </div>
        </div>
      </Card>
      <div className="flex flex-wrap gap-1" role="tablist">{sections.map(([k, t, n]) => (
        <button key={k} type="button" role="tab" aria-selected={section === k} onClick={() => setSection(k)}
          className={`rounded-full px-3 py-1.5 text-sm ${section === k ? "bg-leaf-700 text-white" : "bg-gray-100 text-gray-700 hover:bg-gray-200"}`}>{t} <span className="opacity-70">{n}</span></button>
      ))}</div>
      <Card>
        {section === "timeline" && (d.timeline.length ? <ul className="space-y-2 text-sm">{d.timeline.map((e: any, i: number) => (
          <li key={i} className="flex flex-wrap gap-3"><span className="w-36 shrink-0 text-xs text-gray-500">{new Date(e.at).toLocaleString()}</span>
            <Badge tone={KIND_TONE[e.kind] ?? "gray"}>{KIND_LABEL[e.kind] ?? e.kind}</Badge><span className="flex-1">{e.text}</span></li>
        ))}</ul> : empty("activity"))}
        {section === "crops" && (d.crop_recommendations.length ? <ul className="space-y-3 text-sm">{d.crop_recommendations.map((r: any, i: number) => (
          <li key={i} className="rounded-lg border border-gray-100 p-3">
            <p className="font-medium">{r.place} <span className="text-xs font-normal text-gray-500">· {new Date(r.at).toLocaleString()}</span></p>
            <p className="text-xs text-gray-500">Soil: {r.soil_type || "auto"} · Irrigation: {r.irrigation || "not given"}{r.cross_check_pct != null ? ` · ${r.cross_check_pct}% on state crop list` : ""}</p>
            <div className="mt-1 flex flex-wrap gap-1">{(r.top_crops || []).map((c: any) => <Badge key={c.name} tone={c.score >= 70 ? "green" : "amber"}>{c.name} {c.score}%</Badge>)}</div>
          </li>
        ))}</ul> : empty("crop advice requests"))}
        {section === "assistant" && (d.assistant_questions.length ? <ul className="space-y-2 text-sm">{d.assistant_questions.map((a: any, i: number) => (
          <li key={i} className="flex flex-wrap gap-3"><span className="w-36 shrink-0 text-xs text-gray-500">{new Date(a.at).toLocaleString()}</span><span className="flex-1">{a.question}</span>
            <Badge tone={a.mode === "ai" ? "blue" : "gray"}>{a.mode === "ai" ? "AI" : "basic"}</Badge></li>
        ))}</ul> : empty("assistant questions"))}
        {section === "cases" && (d.plant_cases.length ? <ul className="space-y-2 text-sm">{d.plant_cases.map((c: any) => (
          <li key={c.id} className="rounded-lg border border-gray-100 p-2"><p className="flex flex-wrap items-center gap-1 font-medium">{c.case_number} · {c.crop || "crop not given"} <Badge tone={statusTone(c.status)}>{label(c.status)}</Badge>
            {c.escalation !== "none" && <Badge tone="amber">expert: {c.escalation}</Badge>}</p>
            <p className="text-xs text-gray-500">{fmtDate(c.created_at)}{c.district ? ` · ${c.district}` : ""}</p>{c.symptoms && <p className="mt-1 text-gray-700">{c.symptoms}</p>}</li>
        ))}</ul> : empty("plant cases"))}
        {section === "tickets" && (d.tickets.length ? <ul className="space-y-2 text-sm">{d.tickets.map((t: any) => (
          <li key={t.id} className="flex flex-wrap items-center gap-2"><Link to={`/admin/tickets/${t.id}`} className="font-medium underline">{t.subject}</Link>
            <Badge tone="gray">{label(t.category)}</Badge><Badge tone={statusTone(t.status)}>{label(t.status)}</Badge><span className="text-xs text-gray-500">opened {fmtDate(t.created_at)}</span></li>
        ))}</ul> : empty("issues"))}
        {section === "billing" && (
          <div className="space-y-3 text-sm">
            {d.subscriptions.length ? <ul className="space-y-1">{d.subscriptions.map((s: any, i: number) => (
              <li key={i}>{s.plan} — <Badge tone={statusTone(s.status)}>{s.status}</Badge> {s.start && `${fmtDate(s.start)} → ${s.end ? fmtDate(s.end) : "…"}`}</li>
            ))}</ul> : <p className="text-gray-500">On the free plan (no subscriptions).</p>}
            {d.payments.length > 0 && <ul className="space-y-1">{d.payments.map((p: any) => (
              <li key={p.id}>{fmtINR(p.amount_inr)} · <Badge tone={statusTone(p.status)}>{p.status}</Badge> · {fmtDate(p.created_at)}{p.refunded_inr ? ` · refunded ${fmtINR(p.refunded_inr)}` : ""}</li>
            ))}</ul>}
          </div>
        )}
        {section === "signins" && (d.sign_ins.length ? <ul className="space-y-1 text-sm">{d.sign_ins.map((s: any, i: number) => (
          <li key={i} className="flex flex-wrap gap-2"><span className="w-36 text-xs text-gray-500">{new Date(s.at).toLocaleString()}</span><Badge tone="gray">{s.method}</Badge>
            <span className="text-xs text-gray-600">{s.ip || ""} {s.device}</span>{s.revoked && <Badge tone="gray">ended</Badge>}</li>
        ))}</ul> : empty("sign-ins"))}
      </Card>
    </div>
  );
}

function ShopAdmin() {
  const qc = useQueryClient();
  const act = useAction();
  const shop = useQuery({ queryKey: ["admin-shop"], queryFn: () => api("/admin/shop") });
  const send = async (title: string, path: string, extra: Record<string, string> = {}) => {
    const reason = await promptToast({ title, description: "A reason is required and is recorded.", confirmLabel: "Confirm" });
    if (!reason || reason.trim().length < 3) return;
    act.run(async () => { await api(path, { body: { ...extra, reason: reason.trim() } }); qc.invalidateQueries({ queryKey: ["admin-shop"] }); });
  };
  if (shop.isLoading) return <Spinner />;
  return (
    <div className="space-y-4">
      <ErrorNotice error={act.error || shop.error} />
      <Card title="Sellers">
        {!shop.data?.sellers.length && <p className="text-sm text-gray-600">No seller applications.</p>}
        <ul className="divide-y divide-gray-100">{shop.data?.sellers.map((x: any) => (
          <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span><strong>{x.business_name}</strong> <Badge tone={statusTone(x.status === "approved" ? "active" : x.status)}>{x.status}</Badge>
              <span className="block text-xs text-gray-500">{x.address}, {x.district}, {x.state} · {x.phone} · licence {x.licence_no || "not given"} · GST {x.gst_no || "not given"}</span></span>
            <span className="flex gap-2">
              {x.status !== "approved" && <Button onClick={() => send(`Approve ${x.business_name}?`, `/admin/shop/sellers/${x.id}`, { status: "approved" })}>Approve</Button>}
              {x.status === "pending" && <Button variant="secondary" onClick={() => send(`Reject ${x.business_name}?`, `/admin/shop/sellers/${x.id}`, { status: "rejected" })}>Reject</Button>}
              {x.status === "approved" && <Button variant="secondary" onClick={() => send(`Suspend ${x.business_name}?`, `/admin/shop/sellers/${x.id}`, { status: "suspended" })}>Suspend</Button>}
            </span>
          </li>
        ))}</ul>
      </Card>
      <Card title="Reported listings">
        {!shop.data?.reports.length && <p className="text-sm text-gray-600">No open reports.</p>}
        <ul className="divide-y divide-gray-100">{shop.data?.reports.map((r: any) => (
          <li key={r.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span><strong>{r.title}</strong><span className="block text-xs text-gray-500">{r.comment} · {r.date}</span></span>
            <span className="flex gap-2">
              <Button variant="danger" onClick={() => send(`Remove ${r.title}?`, `/admin/shop/products/${r.product_id}/remove`)}>Remove listing</Button>
              <Button variant="secondary" onClick={() => send("Dismiss this report?", `/admin/shop/reports/${r.id}/dismiss`)}>Dismiss</Button>
            </span>
          </li>
        ))}</ul>
      </Card>
      <Card title="Listings">
        {!shop.data?.products.length && <p className="text-sm text-gray-600">No listings yet.</p>}
        <ul className="divide-y divide-gray-100">{shop.data?.products.map((x: any) => (
          <li key={x.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span><strong>{x.title}</strong> · {x.seller.business_name}<span className="block text-xs text-gray-500">{x.category_label} · {x.description.slice(0, 160)}</span>
              {x.removed_reason && <span className="block text-xs text-red-700">Removed: {x.removed_reason}</span>}</span>
            {!x.removed_reason && <Button variant="ghost" onClick={() => send(`Remove ${x.title}?`, `/admin/shop/products/${x.id}/remove`)}>Remove</Button>}
          </li>
        ))}</ul>
      </Card>
    </div>
  );
}
