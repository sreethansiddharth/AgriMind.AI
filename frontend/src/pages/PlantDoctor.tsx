import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Camera, CheckCircle2, ExternalLink, ImagePlus, Mail, MapPin, Phone, ShieldAlert, Stethoscope, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useKept, useKeptFiles } from "../lib/kept";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { QueuedNote, SavedNote, WriteHint } from "../components/SavedNote";
import { enqueue, plantKeys, sendPlantSteps, submitOrQueue, type PlantProgress } from "../lib/offline/queue";
import { useOnline } from "../lib/offline/status";
import { Badge, Button, Card, Checkbox, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Textarea, statusTone, useAction } from "../components/ui";
import { api, ApiError, errorMessage } from "../lib/api";
import { confirmToast } from "../lib/toast";
import { useMe } from "../lib/auth";
import { useI18n } from "../lib/i18n";
import { compressImage, fmtDate, label } from "../lib/util";
import { UpgradeAwareError } from "./Farms";

const STATUS_TEXT: Record<string, string> = {
  draft: "Waiting for photos", analysing: "Analysing photos…", needs_more_info: "Better photos needed", preliminary: "Preliminary AI assessment",
  unclassified: "AI could not identify — expert review advised", needs_review: "Waiting for an expert", expert_assigned: "Expert reviewing",
  resolved: "Resolved", referred: "Referred", lab_confirmation: "Lab test advised",
};

export function CaseList() {
  const { t } = useI18n();
  const q = useQuery({ queryKey: ["cases"], queryFn: () => api("/disease-cases") });
  const scope = useQuery({ queryKey: ["scope"], queryFn: () => api("/crop-health/scope") });
  return (
    <>
      <PageHeader title={t("plant_doctor")} subtitle="Photograph a sick plant. We check the photos, record what is visible, and connect you to an expert."
        actions={<Link to="/cases/new"><Button><Camera className="h-4 w-4" />{t("new_case")}</Button></Link>} />
      {scope.data && (
        <div className="mb-4"><Notice tone="info" title="What the AI can and cannot do">
          <p>{scope.data.what_it_does}</p>
          {scope.data.limitations?.length > 0 && <ul className="mt-1 list-disc pl-5">{scope.data.limitations.map((l: string) => <li key={l}>{l}</li>)}</ul>}
        </Notice></div>
      )}
      <SavedNote query={q} />
      {q.isLoading ? <Spinner /> : q.error && !q.data ? <ErrorNotice error={q.error} /> : q.data.items.length === 0 ? (
        <Empty title="No plant cases yet" icon={<Stethoscope className="h-10 w-10" />}>When a plant looks sick, start a check with 2–3 clear photos.</Empty>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {q.data.items.map((c: any) => <CaseCard key={c.id} c={c} />)}
        </div>
      )}
    </>
  );
}

function CaseCard({ c }: { c: any }) {
  const qc = useQueryClient();
  const online = useOnline();
  const { busy, error, run } = useAction();
  return (
    <div className="relative">
      <Link to={`/cases/${c.id}`} className="flex gap-3 rounded-xl border border-leaf-100 bg-white p-3 pr-12 hover:border-leaf-300">
        {c.thumbnail_url ? <img src={c.thumbnail_url} alt="" className="h-20 w-20 rounded-lg object-cover" loading="lazy" /> : <div className="h-20 w-20 rounded-lg bg-leaf-100" />}
        <div className="min-w-0 flex-1">
          <p className="font-semibold">{c.case_number}</p>
          <p className="text-sm text-gray-600">{c.crop_name ?? "Crop not set"} · {label(c.affected_part)}</p>
          <div className="mt-1 flex flex-wrap gap-1"><Badge tone={statusTone(c.status)}>{STATUS_TEXT[c.status] ?? label(c.status)}</Badge>
            {c.escalation_priority === "high" && <Badge tone="red">Urgent</Badge>}</div>
          <p className="mt-1 text-xs text-gray-500">Updated {fmtDate(c.updated_at)}</p>
        </div>
      </Link>
      <button type="button" disabled={busy || !online} aria-label={`Delete case ${c.case_number}`} title={online ? "Delete this case" : "Needs a signal"}
        className="absolute right-2 top-2 rounded-full p-2 text-red-700 hover:bg-red-50 disabled:opacity-50"
        onClick={async () => {
          if (!(await confirmToast({ title: `Delete case ${c.case_number}?`, description: "All its photos and results will be deleted. This cannot be undone.", confirmLabel: "Delete case", danger: true }))) return;
          run(async () => { await api(`/disease-cases/${c.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["cases"] }); });
        }}><Trash2 className="h-4 w-4" /></button>
      {!!error && <div className="mt-1"><ErrorNotice error={error} /></div>}
    </div>
  );
}

function PhotoPicker({ files, setFiles }: { files: File[]; setFiles: (f: File[]) => void }) {
  const add = (list: FileList | null) => list && setFiles([...files, ...Array.from(list)].slice(0, 6));
  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-2">
        <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2 rounded-lg bg-leaf-600 px-4 text-sm font-semibold text-white hover:bg-leaf-700">
          <Camera className="h-4 w-4" />Take photo
          <input type="file" accept="image/*" capture="environment" className="sr-only" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        </label>
        <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2 rounded-lg border border-leaf-300 bg-white px-4 text-sm font-semibold text-leaf-800 hover:bg-leaf-50">
          <ImagePlus className="h-4 w-4" />Choose from gallery
          <input type="file" accept="image/jpeg,image/png,image/webp" multiple className="sr-only" onChange={(e) => { add(e.target.files); e.target.value = ""; }} />
        </label>
      </div>
      {files.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {files.map((f, i) => (
            <div key={i} className="relative">
              <img src={URL.createObjectURL(f)} alt={`Photo ${i + 1}`} className="h-24 w-24 rounded-lg object-cover" />
              <button type="button" aria-label="Remove photo" onClick={() => setFiles(files.filter((_, j) => j !== i))} className="absolute -right-2 -top-2 rounded-full bg-white p-1 shadow"><X className="h-4 w-4" /></button>
            </div>
          ))}
        </div>
      )}
      <ul className="list-disc pl-5 text-xs text-gray-600">
        <li>Take photos in daylight, without flash. Keep the phone steady.</li>
        <li>One photo of the whole plant, one close-up of the affected part, one of the underside of a leaf.</li>
        <li>Fill the photo with the plant — avoid too much soil or sky.</li>
      </ul>
    </div>
  );
}

async function uploadPhotos(caseId: string, files: File[], followup = false) {
  const form = new FormData();
  for (const f of files) form.append("files", await compressImage(f), f.name.replace(/\.\w+$/, ".jpg"));
  form.append("is_followup", String(followup));
  return api(`/disease-cases/${caseId}/attachments`, { form });
}

const NEW_CASE = { field_id: "", crop_cycle_id: "", crop_code: "", affected_part: "leaf", symptoms: "", onset: "unknown", affected_share: "unknown", spreading_fast: false, share_location: false };

export function NewCase() {
  const online = useOnline();
  const [params] = useSearchParams();
  const nav = useNavigate();
  const qc = useQueryClient();
  const { data: me } = useMe();
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms") });
  const crops = useQuery({ queryKey: ["crops"], queryFn: () => api("/crops"), staleTime: 24 * 60 * 60_000 });
  const [farmId, setFarmId] = useKept("plant.farmId", "");
  const farm = useQuery({ queryKey: ["farm", farmId], queryFn: () => api(`/farms/${farmId}`), enabled: !!farmId });
  const [f, setF] = useKept("plant.form", NEW_CASE);
  const [coords, setCoords] = useKept<{ lat: number; lon: number } | null>("plant.coords", null);
  const [files, setFiles] = useKeptFiles("plant.files");
  const [stage, setStage] = useKept("plant.stage", "", { temporary: true });
  const [sending, setSending] = useKept("plant.sending", false, { temporary: true });
  const { busy, error, run } = useAction();
  const [queued, setQueued] = useState(false);

  // A "check this farm" link wins over the farm left in the unfinished form, once: not again on every refresh.
  const [followed, setFollowed] = useKept("plant.followed", "");
  useEffect(() => {
    const linked = params.get("farm");
    if (linked && linked !== followed) {
      setFollowed(linked);
      setFarmId(linked); setF((x) => ({ ...x, field_id: "", crop_cycle_id: "" })); }
  }, []);

  useEffect(() => {
    if (!farmId && farms.data?.items?.length === 1) setFarmId(farms.data.items[0].id);
  }, [farms.data, farmId]);

  const cycles = (farm.data?.crop_cycles ?? []).filter((c: any) => c.status === "active" && (!f.field_id || c.field_id === f.field_id));
  const askLocation = (on: boolean) => {
    setF((s) => ({ ...s, share_location: on }));
    if (on && navigator.geolocation) navigator.geolocation.getCurrentPosition((p) => setCoords({ lat: p.coords.latitude, lon: p.coords.longitude }), () => setF((s) => ({ ...s, share_location: false })));
  };
  const submit = () => run(async () => {   // offline the case and its photos are kept on the phone; the analysis only runs once they are sent
    setSending(true);
    setQueued(false);
    setStage("Creating case…");
    const photos = await Promise.all(files.map(async (x) => ({ blob: await compressImage(x), name: x.name.replace(/\.\w+$/, ".jpg") })));
    const body: any = { farm_id: farmId, field_id: f.field_id || null, crop_cycle_id: f.crop_cycle_id || null, crop_code: f.crop_code || null,
      affected_part: f.affected_part, symptoms: f.symptoms || null, onset: f.onset, affected_share: f.affected_share, spreading_fast: f.spreading_fast,
      share_location: f.share_location && !!coords, latitude: coords?.lat ?? null, longitude: coords?.lon ?? null };
    const title = `Plant check, ${photos.length} ${photos.length === 1 ? "photo" : "photos"}`;
    const kept = () => { setF(NEW_CASE); setFiles([]); setCoords(null); setSending(false); setQueued(true); };
    let key = "";
    const out = await submitOrQueue("plant_case", { body, photos }, title,
      (k) => { key = k; return api("/disease-cases", { body, idempotencyKey: plantKeys(k).create }); }).catch((e) => { setSending(false); throw e; });
    if (out.queued) { kept(); return; }   // no signal: kept on this phone, never called saved on the server
    const c = out.result;
    let notice: string | undefined;
    let keepPhotos = false;
    // The same steps and keys as the waiting queue, so what is left can be handed to it without sending anything twice.
    const progress: PlantProgress = { step: "photos", caseId: c.id, uploaded: 0 };
    try {
      await sendPlantSteps(key, photos, progress, (change) => Object.assign(progress, change),
        { onStage: (s) => setStage(s === "photos" ? "Uploading photos…" : "Starting analysis…") });
    } catch (e) {
      // The case exists now, so open it — but tell the user what did not happen instead of hiding it.
      notice = `${errorMessage(e)} Your case was saved; you can add photos or run the analysis again below.`;
      if (e instanceof ApiError && e.status === 0) {   // no connection: keep the rest on the phone and finish it later
        try {
          await enqueue("plant_case", { body, photos }, title, { key, resume: progress });
          kept();
          return;
        } catch (notKept) {
          keepPhotos = true;   // they stay in the form: nothing else holds them
          notice = `${errorMessage(notKept)} Your case was saved; add the photos below when you have a signal.`;
        }
      }
    }
    setF(NEW_CASE); if (!keepPhotos) setFiles([]); setCoords(null); setSending(false);  // sent: the next check starts blank
    qc.invalidateQueries({ queryKey: ["cases"] });
    nav(`/cases/${c.id}`, { state: notice ? { notice } : undefined });
  });

  if (farms.isLoading) return <Spinner />;
  if (farms.error && !farms.data) return <ErrorNotice error={farms.error} />;
  if (!farms.data?.items.length) return <Empty title="Add a farm first">Plant cases are linked to a farm so we can use its location, weather and soil information. <Link to="/farms?new=1" className="font-semibold text-leaf-700 underline">Add farm</Link></Empty>;
  const cropOptions = (crops.data?.items ?? []).map((c: any) => ({ value: c.code, label: c.local_names?.hi ? `${c.name} (${c.local_names.hi})` : c.name }));
  return (
    <>
      <PageHeader title="Check a sick plant" subtitle="Tell us what you see and add clear photos." />
      {!me?.verified && <div className="mb-4"><Notice tone="warn">Verify your account to start a plant check.</Notice></div>}
      <div className="space-y-4">
        <Card title="1. Which crop?">
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Farm" value={farmId} onChange={(e) => { setFarmId(e.target.value); setF({ ...f, field_id: "", crop_cycle_id: "" }); }} placeholder="Choose farm"
              options={farms.data.items.map((x: any) => ({ value: x.id, label: x.name }))} />
            <Select label="Field" value={f.field_id} onChange={(e) => setF({ ...f, field_id: e.target.value, crop_cycle_id: "" })} placeholder="Not sure / whole farm"
              options={(farm.data?.fields ?? []).map((x: any) => ({ value: x.id, label: x.name }))} />
            {cycles.length > 0 && <Select label="Crop growing there" value={f.crop_cycle_id} onChange={(e) => setF({ ...f, crop_cycle_id: e.target.value })} placeholder="Choose"
              options={cycles.map((c: any) => ({ value: c.id, label: `${c.crop_name}${c.age_days != null ? ` · ${c.age_days} days` : ""}` }))} />}
            {!f.crop_cycle_id && <Select label="Crop" value={f.crop_code} onChange={(e) => setF({ ...f, crop_code: e.target.value })} placeholder="Choose crop" options={cropOptions} />}
          </div>
        </Card>
        <Card title="2. What do you see?">
          <div className="grid gap-3 sm:grid-cols-2">
            <Select label="Affected part" value={f.affected_part} onChange={(e) => setF({ ...f, affected_part: e.target.value })}
              options={["leaf", "stem", "fruit", "flower", "root", "whole_plant", "unknown"].map((v) => ({ value: v, label: label(v) }))} />
            <Select label="When did it start?" value={f.onset} onChange={(e) => setF({ ...f, onset: e.target.value })}
              options={[["today", "Today"], ["this_week", "This week"], ["1_2_weeks", "1–2 weeks ago"], ["longer", "Longer"], ["unknown", "Not sure"]].map(([v, l]) => ({ value: v, label: l }))} />
            <Select label="How much of the field?" value={f.affected_share} onChange={(e) => setF({ ...f, affected_share: e.target.value })}
              options={[["few_plants", "A few plants"], ["patches", "Patches"], ["most_of_field", "Most of the field"], ["unknown", "Not sure"]].map(([v, l]) => ({ value: v, label: l }))} />
            <div className="flex items-end pb-2"><Checkbox checked={f.spreading_fast} onChange={(e) => setF({ ...f, spreading_fast: e.target.checked })} label="It is spreading quickly" /></div>
          </div>
          <div className="mt-3"><Textarea label="Describe it in your words (optional)" value={f.symptoms} onChange={(e) => setF({ ...f, symptoms: e.target.value })} placeholder="e.g. yellow spots on lower leaves, edges drying, white powder…" /></div>
          <div className="mt-3"><Checkbox checked={f.share_location} onChange={(e) => askLocation(e.target.checked)} label="Share this exact location with the case"
            hint="Optional. Helps find the nearest help centre and spot outbreaks nearby. Your browser will ask permission." /></div>
        </Card>
        <Card title="3. Photos"><PhotoPicker files={files} setFiles={setFiles} /></Card>
        <UpgradeAwareError error={error} />
        {(busy || sending) && <Spinner label={stage} />}
        {!online && <Notice tone="warn" title="No signal.">Your case and photos will be kept on this phone and sent when you have a signal. The photo check starts after they are sent.</Notice>}
        <QueuedNote show={queued} />
        <Button className="w-full sm:w-auto" busy={busy || sending} disabled={!farmId || !files.length || (!f.crop_cycle_id && !f.crop_code) || !me?.verified} onClick={submit}>{online ? "Analyse photos" : "Keep on this phone"}</Button>
        <p className="text-xs text-gray-500">Photos are resized on your phone before upload to save data, and location details inside the photo are removed.</p>
      </div>
    </>
  );
}

export function CaseDetail({ expertView = false }: { expertView?: boolean }) {
  const { caseId } = useParams();
  const navNotice = (useLocation().state as { notice?: string } | null)?.notice;
  const qc = useQueryClient();
  const key = ["case", caseId];
  const q = useQuery({
    queryKey: key,
    queryFn: () => api(expertView ? `/expert-cases/${caseId}` : `/disease-cases/${caseId}`),
    // Keep polling until both the scan and the case reflect the finished analysis (they are separate rows).
    refetchInterval: (query) => {
      const d = query.state.data as any;
      return d?.status === "analysing" || d?.scans?.some((s: any) => ["queued", "processing"].includes(s.status)) ? 2500 : false;
    },
  });
  if (q.isLoading) return <Spinner />;
  if (q.error && !q.data) return <ErrorNotice error={q.error} />;   // a failed refresh keeps showing what is there
  const c = q.data;
  const refresh = () => { qc.invalidateQueries({ queryKey: key }); qc.invalidateQueries({ queryKey: ["cases"] }); };
  const latest = c.scans.find((s: any) => s.status === "completed")?.result;
  const running = c.scans.some((s: any) => ["queued", "processing"].includes(s.status));
  const failed = c.scans[0]?.status === "failed";
  return (
    <>
      <WriteHint />
      <SavedNote query={q} />
      <PageHeader title={`Case ${c.case_number}`}
        subtitle={<>{c.crop_name ?? "Crop not set"} · {label(c.affected_part)} · {c.field_name ?? c.farm.name ?? [c.farm.district, c.farm.state].filter(Boolean).join(", ")} · opened {fmtDate(c.created_at)}</>}
        actions={<div className="flex flex-wrap gap-2"><Badge tone={statusTone(c.status)}>{STATUS_TEXT[c.status] ?? label(c.status)}</Badge>{c.escalation_priority === "high" && <Badge tone="red">Urgent</Badge>}</div>} />
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="space-y-4 lg:col-span-2">
          {navNotice && <Notice tone="warn" title="Something did not finish">{navNotice}</Notice>}
          {running && <Spinner label="Analysing photos… this can take up to a minute." />}
          {failed && <Notice tone="error">The last analysis failed. Please try again.</Notice>}
          {c.assessments.map((a: any) => <ExpertAssessmentCard key={a.id} a={a} />)}
          {latest && <AiResult r={latest} />}
          <Photos c={c} onChange={refresh} />
          <Messages c={c} onChange={refresh} />
          {c.access === "farm" && <Feedback c={c} />}
        </div>
        <div className="space-y-4">
          {c.access === "farm" && <Escalation c={c} onChange={refresh} />}
          {c.access === "farm" && <NearbyHelp centres={c.support_centres} />}
          <Card title="Details">
            <dl className="space-y-1 text-sm">
              <div><dt className="inline text-gray-500">Plant age: </dt><dd className="inline">{c.plant_age_days != null ? `${c.plant_age_days} days` : "—"}</dd></div>
              <div><dt className="inline text-gray-500">Started: </dt><dd className="inline">{label(c.onset)}</dd></div>
              <div><dt className="inline text-gray-500">Affected: </dt><dd className="inline">{label(c.affected_share)}{c.spreading_fast ? " · spreading fast" : ""}</dd></div>
              {c.symptoms && <div><dt className="text-gray-500">Description:</dt><dd translate="no">{c.symptoms}</dd></div>}
              <div><dt className="inline text-gray-500">Location shared: </dt><dd className="inline">{c.location_shared ? "Yes" : "No"}</dd></div>
            </dl>
            {c.access === "farm" && c.can_contribute && !c.expert_involved && (
              <DeleteCase c={c} />
            )}
            {c.access === "farm" && c.can_contribute && c.status !== "resolved" && (
              <Button needsSignal variant="secondary" className="mt-3 w-full" onClick={async () => { await api(`/disease-cases/${c.id}`, { method: "PATCH", body: { status: "resolved" } }); refresh(); }}>
                <CheckCircle2 className="h-4 w-4" />Mark as resolved</Button>
            )}
          </Card>
        </div>
      </div>
      {expertView && <ExpertActions c={c} onChange={refresh} />}
    </>
  );
}

function ExpertAssessmentCard({ a }: { a: any }) {
  return (
    <Card title={<span className="flex items-center gap-2"><CheckCircle2 className="h-5 w-5 text-leaf-600" />Expert assessment</span>}>
      <div className="mb-2 flex flex-wrap gap-2"><Badge tone="green">{a.label}</Badge><Badge tone="blue">Certainty: {a.certainty}</Badge><Badge>{label(a.outcome)}</Badge></div>
      {a.diagnosis && <p className="text-lg font-semibold">{a.diagnosis}</p>}
      <p className="mt-2 whitespace-pre-wrap text-sm">{a.assessment}</p>
      <p className="mt-3 text-sm font-semibold">Recommended next steps</p>
      <p className="whitespace-pre-wrap text-sm">{a.recommended_steps}</p>
      {a.referred_to && <p className="mt-2 text-sm">Referred to: {a.referred_to}</p>}
      <p className="mt-3 text-xs text-gray-500">{a.expert.name}{a.expert.designation ? `, ${a.expert.designation}` : ""}{a.expert.organisation ? ` · ${a.expert.organisation}` : ""} · {fmtDate(a.created_at, true)}</p>
      <p className="mt-1 text-xs text-gray-500">If any product is suggested, use only approved products and follow the label instructions exactly.</p>
    </Card>
  );
}

const LIKELIHOOD_TEXT: Record<string, string> = { likely: "Most likely", possible: "Possible", less_likely_but_rule_out: "Less likely — rule out" };

function AiResult({ r }: { r: any }) {
  const { t } = useI18n();
  return (
    <Card title={<span className="flex items-center gap-2"><Stethoscope className="h-5 w-5 text-leaf-600" />AI photo check{r.ai?.used && <Badge>General-purpose AI · not a lab test</Badge>}</span>}>
      <Notice tone={r.assessment_status === "preliminary" ? "info" : "warn"} title={STATUS_TEXT[r.assessment_status] ?? label(r.assessment_status)}>{r.status_explanation}</Notice>
      {r.ai?.note && <div className="mt-3"><Notice tone="warn">{r.ai.note}</Notice></div>}
      {r.ai?.used && (
        <div className="mt-3 space-y-2 text-sm">
          {r.ai.summary && <p className="text-gray-800">{r.ai.summary}</p>}
          {r.ai.urgency && r.ai.urgency !== "routine" && (
            <Notice tone={r.ai.urgency === "urgent" ? "error" : "warn"} title={r.ai.urgency === "urgent" ? "This looks urgent — contact an expert or your KVK today" : "Please have an expert look at this within a few days"}>
              {r.ai.urgency_reason}
            </Notice>
          )}
        </div>
      )}
      <div className="mt-4 space-y-4 text-sm">
        <div><p className="font-semibold">Crop</p><p>{r.crop_identification.label ?? "Not set"} <span className="text-gray-500">— {r.crop_identification.note}</span></p></div>
        {r.classifier?.used && (
          <p className="rounded-lg bg-gray-50 p-2 text-xs text-gray-600">
            {r.classifier.crop_covered
              ? r.classifier.confident
                ? "A model trained on labelled leaf photos is fairly sure about the top match below. Field photos are harder than lab photos, so it can still be wrong."
                : r.classifier.hint ? "The trained leaf model has only a moderate guess, shown below as a hint with how often that level of confidence was right in testing. It is not a result."
                : `The trained leaf model is not sure about this photo${r.classifier.top_in_crop?.[0] ? ` (best guess: ${String(r.classifier.top_in_crop[0].label).split("__")[1]?.replace(/_/g, " ")}, ${Math.round(r.classifier.top_in_crop[0].p * 100)}%)` : ""}, so it is not used as a result.`
              : "The trained leaf model does not cover this crop."}
            {r.classifier.crop_covered && !r.classifier.healthy_class_available && " It has no examples of healthy leaves for this crop, so it cannot say a leaf is healthy."}
          </p>
        )}
        {r.possible_issues.length > 0 && (
          <div><p className="font-semibold">Possible issues (not confirmed)</p>
            <ul className="mt-1 space-y-2">{r.possible_issues.map((i: any) => (
              <li key={i.label} className="rounded-lg border border-gray-100 p-2">
                <p className="font-medium">{i.label} {i.likelihood ? <Badge tone={i.likelihood === "likely" ? "amber" : "gray"}>{LIKELIHOOD_TEXT[i.likelihood] ?? label(i.likelihood)}</Badge>
                  : i.confidence != null ? <span className="font-normal text-gray-600">— confidence {Math.round(i.confidence * 100)}%</span> : null}
                  {i.kind && <span className="ml-1 text-xs font-normal text-gray-500">{label(i.kind)}</span>}</p>
                {i.note && <p className="text-gray-700">{i.note}</p>}
                {i.how_to_tell && <p className="text-xs text-gray-600">How to check: {i.how_to_tell}</p>}
                {i.about && (
                  <div className="mt-2 space-y-1 rounded-lg bg-gray-50 p-2 text-xs text-gray-700">
                    {i.about.type && <p className="font-semibold text-gray-800">{i.about.type[0].toUpperCase() + i.about.type.slice(1)}</p>}
                    <p><span className="font-medium">What it is:</span> {i.about.what}</p>
                    {i.about.signs && <p><span className="font-medium">What to look for:</span> {i.about.signs}</p>}
                    <p><span className="font-medium">What usually helps:</span> {i.about.manage}</p>
                  </div>
                )}
              </li>
            ))}</ul></div>
        )}
        <div><p className="font-semibold">What is visible in the photos</p>
          {r.visible_symptoms.length ? <ul className="mt-1 list-disc pl-5">{r.visible_symptoms.map((s: any) => <li key={s.feature}>{s.description}</li>)}</ul>
            : r.visible_from_model?.length ? <p className="text-gray-700">The trained model matched this photo to a pattern typical of the issue above: {r.visible_from_model[0].description}</p>
            : <p className="text-gray-600">{r.ai?.used ? "Nothing clearly wrong could be seen in these photos." : "The basic colour check found no clear colour changes. It only measures yellowing and browning, so it can miss small spots."}</p>}
          {r.feature_method && <p className="mt-1 text-xs text-gray-500">{r.feature_method}</p>}
        </div>
        {r.things_to_check?.length > 0 && <div><p className="font-semibold">Things you can check to find the cause</p><ul className="mt-1 list-disc pl-5">{r.things_to_check.map((m: string) => <li key={m}>{m}</li>)}</ul></div>}
        <div><p className="font-semibold">Severity</p><p className="text-gray-700">{r.severity.note}</p></div>
        {r.comparison_with_previous && (
          <div><p className="font-semibold">Compared with earlier photos ({fmtDate(r.comparison_with_previous.previous_scan_at)})</p>
            <p>New: {r.comparison_with_previous.new_features.map(label).join(", ") || "nothing new"} · No longer seen: {r.comparison_with_previous.no_longer_seen.map(label).join(", ") || "—"}</p>
            <p className="text-xs text-gray-500">{r.comparison_with_previous.note}</p></div>
        )}
        <div><p className="font-semibold">Weather around your farm</p><ul className="mt-1 list-disc pl-5">{r.weather_context.map((w: string, i: number) => <li key={i}>{w}</li>)}</ul></div>
        {r.missing_information.length > 0 && <div><p className="font-semibold">To get a better answer</p><ul className="mt-1 list-disc pl-5">{r.missing_information.map((m: string) => <li key={m}>{m}</li>)}</ul></div>}
        <div><p className="font-semibold">What to do now</p>
          <ul className="mt-1 space-y-2">{r.next_steps.map((s: any, i: number) => (
            <li key={i} className="rounded-lg bg-leaf-50 p-2">{s.text}
              {s.source && <p className="mt-1 text-xs text-gray-600">Source: {s.source.title}, {s.source.publisher}{s.source.published_on ? ` (${s.source.published_on})` : ""}</p>}
              {s.warning && <p className="mt-1 text-xs font-medium text-amber-800">{s.warning}</p>}</li>
          ))}</ul>
        </div>
        {r.similar_confirmed_cases.length > 0 && (
          <div><p className="font-semibold">Issues experts confirmed in other cases of this crop</p>
            <ul className="mt-1 list-disc pl-5">{r.similar_confirmed_cases.map((s: any) => <li key={s.label}>{s.label} ({s.expert_reviewed_cases})</li>)}</ul>
            <p className="text-xs text-gray-500">{r.similar_confirmed_cases[0].note}</p></div>
        )}
        {r.nearby_reports && <p className="text-gray-700">{r.nearby_reports.same_crop_cases_last_30_days} other case(s) for this crop in {r.nearby_reports.district} in the last 30 days. <span className="text-xs text-gray-500">{r.nearby_reports.note}</span></p>}
        <p className="border-t pt-3 text-xs text-gray-500">{r.disclaimer} {t("ai_disclaimer")} Model: {r.model.name} {r.model.version} · {fmtDate(r.generated_at, true)}</p>
      </div>
    </Card>
  );
}

function DeleteCase({ c }: { c: any }) {
  const nav = useNavigate();
  const qc = useQueryClient();
  const { busy, error, run } = useAction();
  return (
    <div className="mt-3">
      <Button needsSignal variant="ghost" className="w-full text-red-700" busy={busy} onClick={async () => {
        if (!(await confirmToast({ title: `Delete case ${c.case_number}?`, description: "All its photos and results will be deleted. This cannot be undone.", confirmLabel: "Delete case", danger: true }))) return;
        run(async () => { await api(`/disease-cases/${c.id}`, { method: "DELETE" }); qc.invalidateQueries({ queryKey: ["cases"] }); nav("/cases"); });
      }}><Trash2 className="h-4 w-4" />Delete this case</Button>
      <ErrorNotice error={error} />
    </div>
  );
}

function Photos({ c, onChange }: { c: any; onChange: () => void }) {
  const [files, setFiles] = useState<File[]>([]);
  const { busy, error, run } = useAction();
  const lastScanned = new Set(c.scans.filter((s: any) => s.status !== "failed").flatMap((s: any) => s.result?.image_quality?.map((q: any) => q.attachment_id) ?? []));
  const online = useOnline();
  const unscanned = c.attachments.filter((a: any) => !lastScanned.has(a.id)).length;
  const [removing, setRemoving] = useState<string | null>(null);
  const remove = async (id: string) => {
    if (!(await confirmToast({ title: "Remove this photo?", description: "It will be taken out of this case.", confirmLabel: "Remove", danger: true }))) return;
    setRemoving(id);
    await run(async () => { await api(`/case-attachments/${id}`, { method: "DELETE" }); onChange(); });
    setRemoving(null);
  };
  return (
    <Card title="Photos">
      <div className="grid grid-cols-3 gap-2 sm:grid-cols-4">
        {c.attachments.map((a: any) => (
          <figure key={a.id}>
            <a href={a.url} target="_blank" rel="noreferrer"><img src={a.url} alt="Case photo" className="aspect-square w-full rounded-lg object-cover" loading="lazy" /></a>
            {c.can_contribute && !c.expert_involved && (
              <button type="button" disabled={removing === a.id || !online} onClick={() => remove(a.id)}
                className="mt-1 inline-flex items-center gap-1 text-xs font-medium text-red-700 hover:underline disabled:opacity-50"><Trash2 className="h-3.5 w-3.5" />{removing === a.id ? "Removing…" : "Remove"}</button>
            )}
            <figcaption className="mt-1 text-[11px] text-gray-500">{a.is_followup ? "Follow-up · " : ""}{fmtDate(a.created_at)}{a.quality?.issues?.length ? ` · ${a.quality.issues.map(label).join(", ")}` : ""}</figcaption>
          </figure>
        ))}
      </div>
      {c.can_contribute && c.status !== "resolved" && (
        <div className="mt-4 space-y-3 border-t pt-4">
          <p className="text-sm font-semibold">Add follow-up photos</p>
          <PhotoPicker files={files} setFiles={setFiles} />
          <UpgradeAwareError error={error} />
          <div className="flex flex-wrap gap-2">
            {files.length > 0 && <Button needsSignal busy={busy} onClick={() => run(async () => { await uploadPhotos(c.id, files, c.scans.length > 0); setFiles([]); onChange(); })}>Upload</Button>}
            {unscanned > 0 && <Button variant="secondary" busy={busy} disabled={!online} title={online ? undefined : "This needs a signal."} onClick={() => run(async () => { await api("/crop-scans", { body: { case_id: c.id } }); onChange(); })}>Analyse {unscanned} new photo{unscanned > 1 ? "s" : ""}</Button>}
          </div>
        </div>
      )}
    </Card>
  );
}

function Escalation({ c, onChange }: { c: any; onChange: () => void }) {
  const experts = useQuery({ queryKey: ["experts", c.crop_code, c.state], queryFn: () => api("/experts", { query: { crop: c.crop_code, state: c.state } }), enabled: c.can_request_review });
  const [expert, setExpert] = useState("");
  const [note, setNote] = useState("");
  const { busy, error, run } = useAction();
  return (
    <Card title={<span className="flex items-center gap-2"><ShieldAlert className="h-5 w-5 text-amber-600" />Expert help</span>}>
      {c.assignments.length > 0 && (
        <ul className="mb-3 space-y-1 text-sm">{c.assignments.map((a: any) => <li key={a.id}>{a.expert.name}{a.expert.organisation ? ` (${a.expert.organisation})` : ""} — <Badge tone={statusTone(a.status)}>{label(a.status)}</Badge></li>)}</ul>
      )}
      {c.escalation_status === "requested" && <Notice tone="info">Your case is in the expert queue. You'll get a notification when someone picks it up.</Notice>}
      {c.escalation_status === "completed" && <Notice tone="success">An expert has responded.</Notice>}
      {c.can_request_review ? (
        <div className="space-y-3">
          {c.escalation_status === "recommended" && <Notice tone="warn">We recommend an expert looks at this case.</Notice>}
          <Select label="Choose an expert (optional)" value={expert} onChange={(e) => setExpert(e.target.value)} placeholder="Any available expert"
            options={(experts.data?.items ?? []).filter((x: any) => x.accepting_cases).map((x: any) => ({ value: x.user_id, label: `${x.full_name}${x.organisation_name ? ` · ${x.organisation_name}` : ""}` }))} />
          <Textarea label="Message for the expert (optional)" value={note} onChange={(e) => setNote(e.target.value)} />
          <ErrorNotice error={error} />
          <Button needsSignal className="w-full" busy={busy} onClick={() => run(async () => { await api(`/disease-cases/${c.id}/request-review`, { body: { expert_user_id: expert || null, note: note || null } }); onChange(); })}>Ask an expert</Button>
          <p className="text-xs text-gray-500">Expert review is free on every plan. The expert sees your photos, crop details and district — not your name or farm name unless you write it.</p>
        </div>
      ) : null}
    </Card>
  );
}

export function NearbyHelp({ centres }: { centres: any[] }) {
  return (
    <Card title={<span className="flex items-center gap-2"><MapPin className="h-5 w-5 text-leaf-600" />Help near you</span>}>
      {!centres?.length ? (
        <p className="text-sm text-gray-600">No verified help centres are listed for your area yet. Contact your district agriculture office or call the Kisan Call Centre listed on official government websites. <Link to="/directory" className="text-leaf-700 underline">Search the directory</Link></p>
      ) : (
        <ul className="space-y-3">{centres.slice(0, 5).map((s) => <CentreItem key={s.id} s={s} />)}</ul>
      )}
    </Card>
  );
}

export function CentreItem({ s }: { s: any }) {
  return (
    <li className="rounded-lg border border-gray-100 p-3 text-sm">
      <p className="font-semibold">{s.name}</p>
      <p className="text-xs text-gray-600">{s.centre_type_label}{s.district ? ` · ${s.district}` : ""}{s.distance_km != null ? ` · ${s.distance_km} km` : ""}</p>
      {s.address && <p className="mt-1">{s.address}</p>}
      {s.hours && <p className="text-gray-600">Hours: {s.hours}</p>}
      {(s.phone || s.email) && (
        <div className="mt-2 space-y-1">
          {s.phone && (
            <p className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <Phone className="h-4 w-4 shrink-0 text-leaf-700" />
              {String(s.phone).split(/\s*[,/]\s*/).filter(Boolean).map((n: string) => (
                <a key={n} href={`tel:${n.replace(/[^\d+]/g, "")}`} className="font-semibold text-leaf-800 underline-offset-2 hover:underline">{n}</a>
              ))}
            </p>
          )}
          {s.email && (
            <p className="flex items-center gap-2"><Mail className="h-4 w-4 shrink-0 text-leaf-700" />
              <a href={`mailto:${s.email}`} className="break-all font-medium text-leaf-800 underline-offset-2 hover:underline">{s.email}</a>
            </p>
          )}
        </div>
      )}
      <div className="mt-2 flex flex-wrap gap-2">
        {s.phone && <a href={`tel:${String(s.phone).split(/\s*[,/]\s*/)[0].replace(/[^\d+]/g, "")}`} className="inline-flex min-h-[40px] items-center gap-1 rounded-lg bg-leaf-600 px-3 text-white"><Phone className="h-4 w-4" />Call</a>}
        {s.email && <a href={`mailto:${s.email}`} className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-leaf-300 px-3 text-leaf-800"><Mail className="h-4 w-4" />Email</a>}
        {s.directions_url && <a href={s.directions_url} target="_blank" rel="noreferrer" className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-leaf-300 px-3 text-leaf-800"><MapPin className="h-4 w-4" />Directions</a>}
        {s.website && <a href={s.website} target="_blank" rel="noreferrer" className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-gray-200 px-3"><ExternalLink className="h-4 w-4" />Website</a>}
        {s.source_url && s.source_url !== s.website && /^https?:\/\//.test(s.source_url) && (
          <a href={s.source_url} target="_blank" rel="noreferrer" title="The institution's own up-to-date list of departments and staff"
            className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-gray-200 px-3"><ExternalLink className="h-4 w-4" />All contacts</a>
        )}
      </div>
      <p className="mt-2 text-[11px] text-gray-500">
        {s.verification_status === "verified" ? `Verified ${fmtDate(s.last_verified_at)}` : <span className="text-amber-700">Not yet verified — please confirm before travelling</span>}
        {s.verification_stale && s.verification_status === "verified" ? " (over a year ago)" : ""} · Source: {s.source_name}
      </p>
    </li>
  );
}

function Messages({ c, onChange }: { c: any; onChange: () => void }) {
  const [body, setBody] = useState("");
  const { busy, error, run } = useAction();
  const canPost = c.access !== "farm" || c.can_contribute;
  if (!c.messages.length && !(c.assignments.length && canPost)) return null;
  return (
    <Card title="Messages">
      <ul className="space-y-2">{c.messages.map((m: any) => (
        <li key={m.id} className={`rounded-lg p-2 text-sm ${m.mine ? "ml-8 bg-leaf-50" : "mr-8 bg-gray-50"}`}>
          <p className="text-[11px] text-gray-500">{label(m.author_role)} · {fmtDate(m.created_at, true)}</p><p className="whitespace-pre-wrap" translate="no">{m.body}</p></li>
      ))}</ul>
      {canPost && (
        <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); run(async () => { await api(`/disease-cases/${c.id}/messages`, { body: { body } }); setBody(""); onChange(); }); }}>
          <Textarea label="Write a message" value={body} onChange={(e) => setBody(e.target.value)} required />
          <ErrorNotice error={error} />
          <Button needsSignal type="submit" busy={busy}>Send</Button>
        </form>
      )}
    </Card>
  );
}

function Feedback({ c }: { c: any }) {
  const [sent, setSent] = useState<string | null>(null);
  const [comment, setComment] = useState("");
  const [kind, setKind] = useState<string | null>(null);
  const { busy, error, run } = useAction();
  if (!c.scans.length) return null;
  if (sent) return <Notice tone="success">{sent}</Notice>;
  return (
    <Card title="Was this helpful?">
      <div className="flex flex-wrap gap-2">
        {[["helpful", "Helpful"], ["not_helpful", "Not helpful"], ["wrong", "It looks wrong"], ["harmful", "Report harmful advice"]].map(([k, l]) => (
          <Button key={k} variant={kind === k ? "primary" : "secondary"} onClick={() => setKind(k)}>{k === "harmful" && <AlertTriangle className="h-4 w-4" />}{l}</Button>
        ))}
      </div>
      {kind && (
        <form className="mt-3 space-y-2" onSubmit={(e) => { e.preventDefault(); run(async () => { const r = await api(`/disease-cases/${c.id}/feedback`, { body: { kind, comment: comment || null } }); setSent(r.message); }); }}>
          <Textarea label="Tell us more (optional)" value={comment} onChange={(e) => setComment(e.target.value)} />
          <ErrorNotice error={error} />
          <Button needsSignal type="submit" busy={busy}>Send feedback</Button>
        </form>
      )}
    </Card>
  );
}

function ExpertActions({ c, onChange }: { c: any; onChange: () => void }) {
  const { data: me } = useMe();
  const mine = c.assignments.find((a: any) => a.expert.user_id === me?.id && ["pending", "accepted"].includes(a.status));
  const [f, setF] = useState({ diagnosis: "", certainty: "probable", assessment: "", recommended_steps: "", outcome: "resolved", referred_to: "" });
  const respond = useAction();
  const submit = useAction();
  if (!mine) return null;
  return (
    <div className="mt-4">
      <Card title="Your review">
        {mine.status === "pending" ? (
          <div className="flex flex-wrap gap-2">
            <Button needsSignal busy={respond.busy} onClick={() => respond.run(async () => { await api(`/expert-cases/${c.id}/respond`, { body: { action: "accept" } }); onChange(); })}>Accept case</Button>
            <Button needsSignal variant="secondary" busy={respond.busy} onClick={() => respond.run(async () => { await api(`/expert-cases/${c.id}/respond`, { body: { action: "reject", note: "Outside my expertise" } }); onChange(); })}>Decline</Button>
            <Button needsSignal variant="secondary" busy={respond.busy} onClick={() => respond.run(async () => { await api(`/expert-cases/${c.id}/respond`, { body: { action: "refer", note: "Referred to another specialist" } }); onChange(); })}>Refer</Button>
            <ErrorNotice error={respond.error} />
          </div>
        ) : (
          <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); submit.run(async () => {
            await api(`/expert-cases/${c.id}/assessment`, { body: { ...f, diagnosis: f.diagnosis || null, referred_to: f.referred_to || null } }); onChange();
          }); }}>
            <div className="sm:col-span-2"><Notice tone="info">Your assessment is shown to the farmer as “Expert-reviewed”. For chemical treatments, name only products approved for this crop and remind the farmer to follow the label.</Notice></div>
            <Input label="Diagnosis (if known)" value={f.diagnosis} onChange={(e) => setF({ ...f, diagnosis: e.target.value })} />
            <Select label="Certainty" value={f.certainty} onChange={(e) => setF({ ...f, certainty: e.target.value })} options={["confirmed", "probable", "uncertain"].map((v) => ({ value: v, label: label(v) }))} />
            <div className="sm:col-span-2"><Textarea label="What you see" required value={f.assessment} onChange={(e) => setF({ ...f, assessment: e.target.value })} /></div>
            <div className="sm:col-span-2"><Textarea label="Recommended next steps" required value={f.recommended_steps} onChange={(e) => setF({ ...f, recommended_steps: e.target.value })} /></div>
            <Select label="Outcome" value={f.outcome} onChange={(e) => setF({ ...f, outcome: e.target.value })}
              options={[["resolved", "Resolved — advice given"], ["referred", "Referred elsewhere"], ["lab_confirmation", "Needs lab confirmation"], ["needs_more_info", "Need more information"]].map(([v, l]) => ({ value: v, label: l }))} />
            {f.outcome === "referred" && <Input label="Referred to" value={f.referred_to} onChange={(e) => setF({ ...f, referred_to: e.target.value })} />}
            <div className="sm:col-span-2"><ErrorNotice error={submit.error} /></div>
            <div><Button needsSignal type="submit" busy={submit.busy}>Submit assessment</Button></div>
          </form>
        )}
      </Card>
    </div>
  );
}

