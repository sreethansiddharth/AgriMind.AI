import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check } from "lucide-react";
import { useState } from "react";
import { api } from "../lib/api";
import { submitOrQueue, useQueue } from "../lib/offline/queue";
import { useMe } from "../lib/auth";
import { groupTasks, isFinished, localToday } from "../lib/calendar";
import { useOnline } from "../lib/offline/status";
import { confirmToast } from "../lib/toast";
import { fmtDate, label } from "../lib/util";
import { QUEUED_TEXT, SavedNote, WriteHint } from "./SavedNote";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, Select, Spinner, useAction } from "./ui";

const SECTIONS = [["today", "Today"], ["week", "Next 7 days"], ["later", "Later"], ["done", "Done"]] as const;

/** The farm's jobs by when they fall due: the season plan made from each crop's sowing date, plus the farmer's own tasks. */
export default function Calendar({ farm }: { farm: any }) {
  const qc = useQueryClient();
  const tasks = useQuery({ queryKey: ["tasks", farm.id], queryFn: () => api(`/farms/${farm.id}/tasks`) });
  const can = (p: string) => farm.permissions.includes(p);
  const refresh = () => qc.invalidateQueries({ queryKey: ["tasks", farm.id] });
  const todayIso = localToday();
  let body;
  if (!tasks.data) {
    if (tasks.error) body = <ErrorNotice error={tasks.error} />;
    // offline with nothing cached, the query waits for the connection instead of failing
    else if (tasks.fetchStatus === "paused") body = <Notice tone="warn" title="You're offline">Your jobs will show when the connection is back.</Notice>;
    else body = <Spinner />;
  }
  else if (!tasks.data.items.length) {
    body = <Empty title={can("task.manage") ? "No jobs yet. Add a crop with its sowing date to get a season plan." : "No jobs are assigned to you yet."} />;
  } else {
    const groups = groupTasks<any>(tasks.data.items, todayIso);
    // two fields with the same crop have jobs with the same title: add the field so each control has its own name
    const nameOf = (t: any) => {
      const field = farm.fields.find((x: any) => x.id === t.field_id);
      return field && tasks.data.items.some((o: any) => o.title === t.title && o.field_id !== t.field_id) ? `${t.title} (${field.name})` : t.title;
    };
    body = SECTIONS.map(([key, title]) => groups[key].length > 0 && (
      <Card key={key} title={title}>
        <ul className="divide-y">{groups[key].map((t) => <Job key={t.id} farm={farm} task={t} name={nameOf(t)} todayIso={todayIso} refresh={refresh} />)}</ul>
      </Card>
    ));
  }
  return (
    <div className="space-y-4">
      <SavedNote query={tasks} />
      <WriteHint />
      {can("task.manage") && <NewTask farm={farm} refresh={refresh} />}
      {body}
    </div>
  );
}

function Job({ farm, task, name, todayIso, refresh }: { farm: any; task: any; name: string; todayIso: string; refresh: () => Promise<void> }) {
  const { data: me } = useMe();
  const online = useOnline();
  const [draft, setDraft] = useState<string | null>(null);  // an edited, unsaved due date
  const [busy, setBusy] = useState(false);
  const { items: waitingItems } = useQueue();
  const [sendError, setSendError] = useState<string | null>(null);
  // marked done on this phone, not yet on the server
  const waitingDone = waitingItems.some((i) => i.kind === "task_done" && i.status !== "rejected" && (i.payload as { taskId: string }).taskId === task.id);
  const manage = farm.permissions.includes("task.manage");
  const mine = task.assignee_id === me?.id;
  const finished = isFinished(task) || waitingDone;
  const canTick = !finished && (manage || (mine && farm.permissions.includes("task.update_own")));
  const field = farm.fields.find((x: any) => x.id === task.field_id);
  const saved: string = task.due_date ?? "";
  const changed = draft !== null && draft !== saved;

  // The list is reloaded after a failure too: the job may have been removed or moved since it was loaded.
  const send = async (method: "PATCH" | "DELETE", body?: object) => {
    setBusy(true);
    try {
      await api(`/tasks/${task.id}`, { method, body });
    } catch {
      // api() has already shown what went wrong
    }
    await refresh();
    setDraft(null);
    setBusy(false);
  };
  const tickDone = async () => {
    setBusy(true);
    setSendError(null);
    try {
      const out = await submitOrQueue("task_done", { taskId: task.id }, `Task done: ${name}`,
        (key) => api(`/tasks/${task.id}`, { method: "PATCH", body: { status: "done" }, idempotencyKey: key }));
      if (out.queued) { setBusy(false); return; }   // kept on the phone: shown as done with a waiting mark, nothing to reload
    } catch (e) {
      setSendError(e instanceof Error && (e as Error & { plain?: boolean }).plain ? e.message : null);
    }
    await refresh();
    setBusy(false);
  };
  const remove = async () => {
    const ok = await confirmToast({ title: `Remove "${name}"?`, description: task.suggested ? "It will not be suggested again." : "This cannot be undone.", confirmLabel: "Remove", danger: true });
    if (ok) await send("DELETE");
  };

  return (
    <li className="flex items-start gap-3 py-3">
      {canTick ? (
        <button type="button" aria-label={`Mark done: ${name}`} title="Mark done" disabled={busy} onClick={() => void tickDone()}
          className="group inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full border-2 border-leaf-300 text-leaf-700 transition hover:bg-leaf-50 focus:outline-none focus-visible:ring-2 focus-visible:ring-leaf-500 disabled:opacity-50">
          <Check className="h-5 w-5 opacity-25 group-hover:opacity-100" aria-hidden />
        </button>
      ) : (task.status === "done" || waitingDone) && (
        <span className="inline-flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-leaf-100 text-leaf-700"><Check className="h-5 w-5" aria-hidden /></span>
      )}
      <div className="min-w-0 flex-1 space-y-1">
        <p className={`break-words font-medium ${finished ? "text-gray-400 line-through" : ""}`}>{task.title}</p>
        <p className="flex flex-wrap items-center gap-x-2 gap-y-1 text-xs text-gray-500">
          {!finished && task.due_date && task.due_date < todayIso && <Badge tone="red">Overdue</Badge>}
          {waitingDone && <Badge tone="amber">Done, waiting to send</Badge>}
          {task.suggested && <Badge tone="blue">Suggested</Badge>}
          {(task.status === "in_progress" || task.status === "cancelled") && <Badge>{label(task.status)}</Badge>}
          <span>{label(task.kind)}{task.due_date ? ` · due ${fmtDate(task.due_date)}` : ""}{field ? ` · ${field.name}` : ""}{mine ? " · assigned to you" : ""}</span>
        </p>
        {task.description && (
          <details className="text-sm">
            <summary className="cursor-pointer py-1 font-semibold text-leaf-700">Details<span className="sr-only">: {name}</span></summary>
            <p className="whitespace-pre-line break-words text-gray-700">{task.description}</p>
          </details>
        )}
        {waitingDone && <p className="text-xs text-amber-900">{QUEUED_TEXT}</p>}
        {sendError && <p role="alert" className="text-sm text-red-700">{sendError}</p>}
        {manage && !waitingDone && (
          <div className="flex flex-wrap items-end gap-2">
            {!finished && (
              <form className="flex flex-wrap items-end gap-2" onSubmit={(e) => { e.preventDefault(); if (changed && draft) send("PATCH", { due_date: draft }); }}>
                <div className="w-44"><Input label="Due date" aria-label={`Due date for ${name}`} type="date" disabled={!online} title={online ? undefined : "Needs a signal"} value={draft ?? saved} onChange={(e) => setDraft(e.target.value === saved ? null : e.target.value)} /></div>
                {changed && <Button type="submit" variant="secondary" needsSignal busy={busy} disabled={!draft} aria-label={`Save date for ${name}`}>Save date</Button>}
              </form>
            )}
            <Button type="button" variant="ghost" needsSignal disabled={busy} aria-label={`Remove ${name}`} onClick={remove}>Remove</Button>
          </div>
        )}
      </div>
    </li>
  );
}

function NewTask({ farm, refresh }: { farm: any; refresh: () => Promise<void> }) {
  const members = useQuery({ queryKey: ["members", farm.id], queryFn: () => api(`/farms/${farm.id}/members`) });
  const [f, setF] = useState({ title: "", kind: "general", due_date: "", assignee_id: "", field_id: "" });
  const { busy, error, run } = useAction();
  return (
    <Card title="New task">
      <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); run(async () => {
        await api(`/farms/${farm.id}/tasks`, { body: { ...f, due_date: f.due_date || null, assignee_id: f.assignee_id || null, field_id: f.field_id || null } });
        setF({ title: "", kind: "general", due_date: "", assignee_id: "", field_id: "" }); refresh();
      }); }}>
        <Input label="Task" required value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <Select label="Type" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })} options={["general", "planting", "irrigation", "spraying", "fertilising", "harvesting", "scouting"].map((k) => ({ value: k, label: label(k) }))} />
        <Input label="Due date" type="date" value={f.due_date} onChange={(e) => setF({ ...f, due_date: e.target.value })} />
        <Select label="Assign to" value={f.assignee_id} onChange={(e) => setF({ ...f, assignee_id: e.target.value })} placeholder="Nobody"
          options={(members.data?.items ?? []).map((m: any) => ({ value: m.user_id, label: `${m.display_name} (${m.role})` }))} />
        <Select label="Field" value={f.field_id} onChange={(e) => setF({ ...f, field_id: e.target.value })} placeholder="Whole farm" options={farm.fields.map((x: any) => ({ value: x.id, label: x.name }))} />
        <div className="flex items-end"><Button type="submit" needsSignal busy={busy}>Add task</Button></div>
        <div className="sm:col-span-2"><ErrorNotice error={error} /></div>
      </form>
    </Card>
  );
}
