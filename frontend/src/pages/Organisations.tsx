import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2 } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Stat, Tabs, useAction } from "../components/ui";
import { WriteHint } from "../components/SavedNote";
import { api, ApiError } from "../lib/api";
import { confirmToast } from "../lib/toast";
import { INDIAN_STATES, fmtDate, label } from "../lib/util";
// import { PlanCards } from "./Billing"; // Plan & billing commented out for now
import { TriageQueue } from "./Expert";

const ROLES = [
  { value: "member", label: "Member (farmer)" }, { value: "field_officer", label: "Field officer" },
  { value: "fpo_admin", label: "FPO admin" }, { value: "org_admin", label: "Organisation admin" },
];

function MfaHint({ error }: { error: unknown }) {
  if (error instanceof ApiError && error.code === "mfa_required") {
    return <Notice tone="warn">{error.message}. <Link to="/account?tab=security" className="font-semibold underline">Set up two-factor authentication</Link></Notice>;
  }
  return <ErrorNotice error={error} />;
}

export default function Organisations() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["orgs"], queryFn: () => api("/organisations") });
  const [f, setF] = useState({ name: "", kind: "fpo", state: "", district: "" });
  const [creating, setCreating] = useState(false);
  const create = useAction();
  const respond = useAction();
  const refresh = () => { qc.invalidateQueries({ queryKey: ["orgs"] }); qc.invalidateQueries({ queryKey: ["me"] }); };
  return (
    <>
      <WriteHint />
      <PageHeader title="Organisations" subtitle="FPOs, cooperatives and companies you belong to."
        actions={!creating && <Button needsSignal onClick={() => setCreating(true)}>Create organisation</Button>} />
      {creating && (
        <Card title="New organisation" className="mb-4">
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); create.run(async () => {
            await api("/organisations", { body: { ...f, state: f.state || null, district: f.district || null } }); setCreating(false); refresh();
          }); }}>
            <Input label="Name" required value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
            <Select label="Type" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}
              options={["fpo", "cooperative", "company", "dairy", "enterprise", "ngo"].map((k) => ({ value: k, label: k.toUpperCase() === "FPO" ? "FPO" : label(k) }))} />
            <Select label="State" value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} options={INDIAN_STATES} placeholder="—" />
            <Input label="District" value={f.district} onChange={(e) => setF({ ...f, district: e.target.value })} />
            <div className="sm:col-span-2"><ErrorNotice error={create.error} /></div>
            <div className="flex gap-2"><Button needsSignal type="submit" busy={create.busy}>Create</Button><Button type="button" variant="ghost" onClick={() => setCreating(false)}>Cancel</Button></div>
          </form>
        </Card>
      )}
      <ErrorNotice error={respond.error} />
      {q.isLoading ? <Spinner /> : !q.data?.items.length ? <Empty title="You're not in any organisation" icon={<Building2 className="h-10 w-10" />}>If your FPO uses AgriMind, ask them to invite your email address.</Empty> : (
        <div className="grid gap-3 sm:grid-cols-2">{q.data.items.map((o: any) => (
          <Card key={o.id}>
            <div className="flex items-start justify-between gap-2"><p className="text-lg font-semibold">{o.name}</p><Badge tone={o.my_status === "invited" ? "amber" : "green"}>{o.my_status === "invited" ? "Invitation" : label(o.my_role)}</Badge></div>
            <p className="text-sm text-gray-600">{label(o.kind)} · {[o.district, o.state].filter(Boolean).join(", ")}</p>
            {o.my_status === "invited" ? (
              <div className="mt-3 space-y-2">
                <p className="text-sm">You've been invited as <strong>{label(o.my_role)}</strong>. Joining does not share your farms; you choose which farms to share later.</p>
                <div className="flex gap-2">
                  <Button needsSignal busy={respond.busy} onClick={() => respond.run(async () => { await api(`/organisations/${o.id}/invitation`, { body: { accept: true } }); refresh(); })}>Accept</Button>
                  <Button needsSignal variant="secondary" busy={respond.busy} onClick={() => respond.run(async () => { await api(`/organisations/${o.id}/invitation`, { body: { accept: false } }); refresh(); })}>Decline</Button>
                </div>
              </div>
            ) : <Link to={`/organisations/${o.id}`} className="mt-3 inline-block"><Button variant="secondary">Open</Button></Link>}
          </Card>
        ))}</div>
      )}
    </>
  );
}

export function OrgDetail() {
  const { orgId } = useParams();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["org", orgId], queryFn: () => api(`/organisations/${orgId}`) });
  const [tab, setTab] = useState<"dashboard" | "members" | "cases" | "billing">("dashboard");
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;
  const o = q.data;
  const isAdmin = ["org_admin", "fpo_admin"].includes(o.my_role);
  const canReport = ["org_admin", "fpo_admin", "field_officer"].includes(o.my_role);
  const tabs = [
    ...(canReport ? [{ id: "dashboard" as const, label: "Dashboard" }] : []),
    ...(isAdmin ? [{ id: "members" as const, label: "Members" }, { id: "cases" as const, label: "Case triage" }] : []),
    // Plan and billing commented out for now:
    // ...(o.my_role === "org_admin" ? [{ id: "billing" as const, label: "Plan" }] : []),
  ];
  return (
    <>
      <WriteHint />
      <PageHeader title={o.name} subtitle={<>{label(o.kind)} · {o.linked_farms} shared farm(s)</>} />
      {tabs.length === 0 ? <Notice>You are a member. Share a farm with this organisation from the farm's Settings tab so its staff can support you.</Notice> : (
        <>
          <Tabs tabs={tabs} value={tabs.some((t) => t.id === tab) ? tab : tabs[0].id} onChange={setTab} />
          {tab === "dashboard" && canReport && <OrgDashboard orgId={o.id} />}
          {tab === "members" && isAdmin && <OrgMembers org={o} onChange={() => qc.invalidateQueries({ queryKey: ["org", orgId] })} />}
          {tab === "cases" && isAdmin && <TriageQueue title="Cases on member farms waiting for an expert" />}
          {/* Plan & billing commented out for now:
          {tab === "billing" && <PlanCards organisationId={o.id} currentCode={o.plan.code} />} */}
        </>
      )}
    </>
  );
}

function OrgDashboard({ orgId }: { orgId: string }) {
  const q = useQuery({ queryKey: ["org-dash", orgId], queryFn: () => api(`/organisations/${orgId}/dashboard`) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;
  const d = q.data;
  const maxTrend = Math.max(1, ...d.case_trend.map((t: any) => t.cases));
  return (
    <div className="space-y-4">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Shared farms" value={d.farms} />
        <Stat label="Active members" value={d.members_active} />
        <Stat label="Open plant cases" value={d.open_cases} />
        <Stat label="Overdue tasks" value={d.tasks_overdue} />
      </div>
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Crops being grown">
          {d.crops.length === 0 ? <p className="text-sm text-gray-600">No active crops recorded.</p> : (
            <ul className="space-y-2">{d.crops.map((c: any) => (
              <li key={c.crop_code} className="text-sm"><div className="flex justify-between"><span>{c.crop_name}</span><span>{c.active_cycles}</span></div>
                <div className="h-2 rounded bg-leaf-100"><div className="h-2 rounded bg-leaf-600" style={{ width: `${(100 * c.active_cycles) / d.crops[0].active_cycles}%` }} /></div></li>
            ))}</ul>
          )}
          {Object.keys(d.acreage_by_unit).length > 0 && <p className="mt-3 text-xs text-gray-500">Total area: {Object.entries(d.acreage_by_unit).map(([u, v]) => `${Number(v).toFixed(1)} ${u}`).join(", ")}</p>}
        </Card>
        <Card title="New plant cases per week">
          <div className="flex h-32 items-end gap-2">{d.case_trend.map((t: any) => (
            <div key={t.week_start} className="flex flex-1 flex-col items-center gap-1">
              <span className="text-xs">{t.cases}</span>
              <div className="w-full rounded-t bg-amber-500" style={{ height: `${(100 * t.cases) / maxTrend}%`, minHeight: 2 }} />
              <span className="text-[10px] text-gray-500">{fmtDate(t.week_start).slice(0, 6)}</span>
            </div>
          ))}</div>
          <p className="mt-2 text-xs text-gray-500">Cases by status: {Object.entries(d.cases_by_status).map(([k, v]) => `${label(k)} ${v}`).join(" · ") || "none"}</p>
        </Card>
      </div>
      <Notice tone="info">{d.note}</Notice>
    </div>
  );
}

function OrgMembers({ org, onChange }: { org: any; onChange: () => void }) {
  const [f, setF] = useState({ email: "", role: "member" });
  const [msg, setMsg] = useState<string | null>(null);
  const invite = useAction();
  const act = useAction();
  return (
    <div className="space-y-4">
      <Card title="Invite someone">
        <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); invite.run(async () => {
          const r = await api(`/organisations/${org.id}/members`, { body: f }); setMsg(r.message); setF({ email: "", role: "member" }); onChange();
        }); }}>
          <Input label="Email" type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <Select label="Role" value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })} options={ROLES} />
          <div className="flex items-end"><Button needsSignal type="submit" busy={invite.busy}>Invite</Button></div>
          <div className="sm:col-span-3">{msg && <Notice tone="success">{msg}</Notice>}<MfaHint error={invite.error} /></div>
        </form>
        <p className="text-xs text-gray-500">Farmers must accept the invitation, and then choose which of their farms to share.</p>
      </Card>
      <Card title="Members">
        <MfaHint error={act.error} />
        <ul className="divide-y">{(org.members ?? []).map((m: any) => (
          <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-2">
            <div translate="no"><p className="font-medium">{m.display_name}</p><p className="text-xs text-gray-500">{m.email}</p></div>
            <div className="flex items-center gap-2">
              {m.status === "invited" && <Badge tone="amber">Invited</Badge>}
              <select aria-label="Role" className="rounded-lg border-gray-300 text-sm" value={m.role}
                onChange={(e) => act.run(async () => { await api(`/organisations/${org.id}/members/${m.id}`, { method: "PATCH", body: { role: e.target.value } }); onChange(); })}>
                {ROLES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
              </select>
              <Button needsSignal variant="ghost" onClick={async () => (await confirmToast({ title: `Remove ${m.display_name}?`, description: "They will lose access to this organisation.", confirmLabel: "Remove", danger: true })) && act.run(async () => { await api(`/organisations/${org.id}/members/${m.id}`, { method: "DELETE" }); onChange(); })}>Remove</Button>
            </div>
          </li>
        ))}</ul>
      </Card>
    </div>
  );
}
