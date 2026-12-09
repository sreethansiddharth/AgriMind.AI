import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useState } from "react";
import { Badge, Button, Card, ErrorNotice, Notice, PageHeader, Spinner, statusTone, useAction } from "../components/ui";
import { api } from "../lib/api";
import { fmtDate, fmtINR, label } from "../lib/util";

const FEATURE_TEXT: Record<string, string> = {
  crop_scan: "Plant photo checks", expert_escalation: "Expert review (always free)", weather_basic: "Weather for your farm", weather_alerts: "Weather alerts",
  irrigation_basic: "Irrigation yes/no advice", irrigation_advanced: "Irrigation amount estimates", farm_records: "Farm records", tasks: "Tasks",
  finance_records: "Income & expense records", soil_records: "Soil test records", scan_history_full: "Full case history", finance_analytics: "Profit by crop",
  multi_farm_dashboard: "Multi-farm dashboard", org_dashboard: "Organisation dashboard", org_reports: "Organisation reports", api_access: "API access",
};
const LIMIT_TEXT: Record<string, string> = {
  farms: "Farms", fields_per_farm: "Fields per farm", crop_scans_per_month: "Photo checks / month", farm_members: "People per farm", org_members: "Organisation members",
};

export function PlanCards({ organisationId, currentCode }: { organisationId?: string; currentCode?: string }) {
  const qc = useQueryClient();
  const plans = useQuery({ queryKey: ["plans"], queryFn: () => api("/subscriptions/plans") });
  const [pending, setPending] = useState<any>(null);
  const { busy, error, run } = useAction();
  const audience = organisationId ? "organisation" : "individual";
  if (plans.isLoading) return <Spinner />;
  const checkout = (code: string) => run(async () => {
    const r = await api("/subscriptions/checkout", { body: { plan_code: code, organisation_id: organisationId ?? null }, headers: { "Idempotency-Key": crypto.randomUUID() } });
    setPending(r);
  });
  const simulate = (outcome: "success" | "failure") => run(async () => {
    await api("/payments/dev/simulate", { body: { payment_id: pending.payment.id, outcome } });
    setPending(null);
    qc.invalidateQueries();
  });
  return (
    <div className="space-y-4">
      <ErrorNotice error={error} />
      {pending && (
        <Card title={`Pay ${fmtINR(pending.payment.amount_inr)} for ${pending.plan.name}`}>
          {pending.checkout.mode === "dev_simulator" ? (
            <>
              <Notice tone="info">Development payment simulator. In production this opens the payment gateway; the plan is activated only after the gateway's signed server notification is verified — never by this page.</Notice>
              <div className="mt-3 flex gap-2"><Button busy={busy} onClick={() => simulate("success")}>Simulate successful payment</Button><Button variant="secondary" busy={busy} onClick={() => simulate("failure")}>Simulate failure</Button></div>
            </>
          ) : <Notice tone="info">Complete payment in the gateway window. Your plan will update once the payment is confirmed.</Notice>}
        </Card>
      )}
      <div className="grid gap-4 md:grid-cols-2 lg:grid-cols-3">
        {plans.data.items.filter((p: any) => p.audience === audience || (audience === "individual" && p.code === "free")).map((p: any) => (
          <div key={p.code} className={`flex flex-col rounded-xl border bg-white p-5 ${p.code === currentCode ? "border-leaf-500 ring-2 ring-leaf-200" : "border-leaf-100"}`}>
            <p className="text-lg font-bold">{p.name}</p>
            <p className="mt-1 text-2xl font-extrabold">{p.contact_sales ? "Custom" : p.price_inr === 0 ? "Free" : <>{fmtINR(p.price_inr)}<span className="text-sm font-normal text-gray-500"> / {p.interval}</span></>}</p>
            <p className="mt-2 text-sm text-gray-600">{p.description}</p>
            <ul className="mt-3 flex-1 space-y-1 text-sm">
              {Object.entries(p.limits).map(([k, v]) => <li key={k} className="flex gap-2"><Check className="h-4 w-4 text-leaf-600" />{LIMIT_TEXT[k] ?? label(k)}: {v === null ? "Unlimited" : String(v)}</li>)}
              {p.features.map((f: string) => <li key={f} className="flex gap-2"><Check className="h-4 w-4 text-leaf-600" />{FEATURE_TEXT[f] ?? label(f)}</li>)}
            </ul>
            <div className="mt-4">
              {p.code === currentCode ? <Badge tone="green">Current plan</Badge>
                : p.contact_sales ? <a href="mailto:sales@agrimind.example"><Button variant="secondary" className="w-full">Contact us</Button></a>
                : p.price_inr > 0 ? <Button className="w-full" busy={busy} onClick={() => checkout(p.code)}>Choose {p.name}</Button> : null}
            </div>
          </div>
        ))}
      </div>
      <p className="text-xs text-gray-500">{plans.data.tax_note} Prices shown before payment; you are never charged without confirming.</p>
    </div>
  );
}

export default function Billing() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["subscription"], queryFn: () => api("/subscriptions/me") });
  const { busy, error, run } = useAction();
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;
  const d = q.data;
  const sub = d.subscription;
  return (
    <>
      <PageHeader title="Plan & billing" />
      <div className="grid gap-4 lg:grid-cols-3">
        <Card title="Your plan">
          <p className="text-xl font-bold">{d.plan.name}</p>
          {sub && <p className="text-sm text-gray-600">Status: <Badge tone={statusTone(sub.status)}>{label(sub.status)}</Badge>{sub.current_period_end && <> · {sub.cancel_at_period_end ? "ends" : "renews"} {fmtDate(sub.current_period_end)}</>}</p>}
          {sub?.status === "past_due" && <Notice tone="warn">Your last payment failed. Features stay on until {fmtDate(sub.grace_until)}.</Notice>}
          {d.sources.length > 1 && <p className="mt-2 text-xs text-gray-500">Also includes benefits from your organisation's plan.</p>}
          {sub && (
            <div className="mt-3">
              <ErrorNotice error={error} />
              <Button variant="secondary" busy={busy} onClick={() => run(async () => { await api("/subscriptions/cancel", { body: { resume: sub.cancel_at_period_end } }); qc.invalidateQueries({ queryKey: ["subscription"] }); })}>
                {sub.cancel_at_period_end ? "Keep my plan" : "Cancel at end of period"}</Button>
            </div>
          )}
        </Card>
        <Card title={`Usage this month (${d.period})`}>
          <p className="text-sm">Photo checks: <strong>{d.usage.crop_scans ?? 0}</strong> of {d.limits.crop_scans_per_month ?? "unlimited"}</p>
          <div className="mt-2 h-2 rounded bg-leaf-100"><div className="h-2 rounded bg-leaf-600" style={{ width: `${d.limits.crop_scans_per_month ? Math.min(100, (100 * (d.usage.crop_scans ?? 0)) / d.limits.crop_scans_per_month) : 0}%` }} /></div>
          <p className="mt-3 text-xs text-gray-500">Asking an expert is never counted or charged.</p>
        </Card>
        <Card title="Invoices">
          {d.invoices.length === 0 ? <p className="text-sm text-gray-600">No invoices yet.</p> : (
            <ul className="divide-y text-sm">{d.invoices.map((i: any) => (
              <li key={i.id} className="py-2"><p className="font-medium">{i.number} · {fmtINR(i.total_inr)}</p>
                <p className="text-xs text-gray-500">{fmtDate(i.issued_at)} · taxable {fmtINR(i.taxable_inr)} + GST {fmtINR(i.tax_inr)}</p></li>
            ))}</ul>
          )}
        </Card>
      </div>
      <h2 className="mb-3 mt-8 text-lg font-bold">Plans</h2>
      <PlanCards currentCode={d.plan.code} />
    </>
  );
}
