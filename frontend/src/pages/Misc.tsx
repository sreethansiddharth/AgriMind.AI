import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, LifeBuoy } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { Badge, Button, Card, Empty, ErrorNotice, Input, PageHeader, Select, Spinner, Textarea, statusTone, useAction } from "../components/ui";
import { WriteHint } from "../components/SavedNote";
import { api } from "../lib/api";
import { fmtDate, label } from "../lib/util";

export function Notifications() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["notifications"], queryFn: () => api("/notifications") });
  const markAll = async () => { await api("/notifications/read-all", { method: "POST" }); qc.invalidateQueries({ queryKey: ["notifications"] }); };
  const open = async (id: string) => { await api(`/notifications/${id}/read`, { method: "POST" }); qc.invalidateQueries({ queryKey: ["notifications"] }); };
  return (
    <>
      <WriteHint />
      <PageHeader title="Notifications" actions={q.data?.unread > 0 && <Button needsSignal variant="secondary" onClick={markAll}>Mark all as read</Button>} />
      {q.isLoading ? <Spinner /> : !q.data.items.length ? <Empty title="No notifications" icon={<Bell className="h-10 w-10" />} /> : (
        <Card>
          <ul className="divide-y">{q.data.items.map((n: any) => (
            <li key={n.id} className={`py-3 ${n.read_at ? "opacity-70" : ""}`}>
              <div className="flex items-start gap-2">
                {!n.read_at && <span className="mt-2 h-2 w-2 shrink-0 rounded-full bg-leaf-600" aria-label="Unread" />}
                <div className="flex-1">
                  <p className="font-medium">{n.link ? <Link to={n.link} onClick={() => open(n.id)} className="hover:underline">{n.title}</Link> : n.title}</p>
                  <p className="text-sm text-gray-700">{n.body}</p>
                  <p className="text-xs text-gray-500">{label(n.category)} · {fmtDate(n.created_at, true)}</p>
                </div>
              </div>
            </li>
          ))}</ul>
        </Card>
      )}
    </>
  );
}

const CATEGORIES = ["account", "payment", "app", "data", "wrong_recommendation", "directory", "other"];

export function Support() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["tickets"], queryFn: () => api("/support/tickets") });
  const [f, setF] = useState({ category: "app", subject: "", body: "" });
  const { busy, error, run } = useAction();
  return (
    <>
      <WriteHint />
      <PageHeader title="Support" subtitle="Questions about your account, payments or the app. For crop problems, open a plant case and ask an expert." />
      <div className="grid gap-4 lg:grid-cols-2">
        <Card title="Contact us">
          <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); run(async () => { await api("/support/tickets", { body: f }); setF({ category: "app", subject: "", body: "" }); qc.invalidateQueries({ queryKey: ["tickets"] }); }); }}>
            <Select label="Topic" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} options={CATEGORIES.map((c) => ({ value: c, label: label(c) }))} />
            <Input label="Subject" required minLength={3} value={f.subject} onChange={(e) => setF({ ...f, subject: e.target.value })} />
            <Textarea label="Message" required minLength={3} rows={5} value={f.body} onChange={(e) => setF({ ...f, body: e.target.value })} />
            <ErrorNotice error={error} />
            <Button needsSignal type="submit" busy={busy}>Send</Button>
          </form>
        </Card>
        <Card title="Your requests">
          {q.isLoading ? <Spinner /> : !q.data.items.length ? <Empty title="No requests" icon={<LifeBuoy className="h-8 w-8" />} /> : (
            <ul className="divide-y">{q.data.items.map((t: any) => (
              <li key={t.id} className="py-2"><Link to={`/support/${t.id}`} className="flex items-center justify-between gap-2 hover:underline">
                <span>{t.subject}</span><Badge tone={statusTone(t.status)}>{label(t.status)}</Badge></Link>
                <p className="text-xs text-gray-500">{label(t.category)} · {fmtDate(t.updated_at, true)}</p></li>
            ))}</ul>
          )}
        </Card>
      </div>
    </>
  );
}

export function TicketView({ staff = false }: { staff?: boolean }) {
  const { ticketId } = useParams();
  const qc = useQueryClient();
  const base = staff ? `/support/staff/tickets/${ticketId}` : `/support/tickets/${ticketId}`;
  const q = useQuery({ queryKey: ["ticket", ticketId, staff], queryFn: () => api(base) });
  const [body, setBody] = useState("");
  const [status, setStatus] = useState("pending_user");
  const { busy, error, run } = useAction();
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorNotice error={q.error} />;
  const t = q.data;
  return (
    <>
      <WriteHint />
      <PageHeader title={t.subject} subtitle={<>{label(t.category)} · <Badge tone={statusTone(t.status)}>{label(t.status)}</Badge>{t.related_ref ? ` · ${t.related_ref}` : ""}</>} />
      {staff && t.customer && <Card className="mb-4"><p className="text-sm" translate="no">Customer: {t.customer.display_name} · {t.customer.email} · account {t.customer.status}</p></Card>}
      <Card>
        <ul className="space-y-2">{t.messages.map((m: any) => (
          <li key={m.id} className={`rounded-lg p-3 text-sm ${m.is_staff ? "mr-8 bg-leaf-50" : "ml-8 bg-gray-50"}`}>
            <p className="text-xs text-gray-500">{m.is_staff ? "AgriMind support" : staff ? "Customer" : "You"} · {fmtDate(m.created_at, true)}</p>
            <p className="whitespace-pre-wrap" translate="no">{m.body}</p></li>
        ))}</ul>
        <form className="mt-4 space-y-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
          await api(`${base}/messages`, { body: staff ? { body, status } : { body } }); setBody(""); qc.invalidateQueries({ queryKey: ["ticket", ticketId, staff] });
        }); }}>
          <Textarea label="Reply" required value={body} onChange={(e) => setBody(e.target.value)} />
          {staff && <Select label="Set status" value={status} onChange={(e) => setStatus(e.target.value)} options={["open", "pending_user", "resolved", "closed"].map((s) => ({ value: s, label: label(s) }))} />}
          <ErrorNotice error={error} />
          <Button needsSignal type="submit" busy={busy}>Send reply</Button>
        </form>
      </Card>
    </>
  );
}
