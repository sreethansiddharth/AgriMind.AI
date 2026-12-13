import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Award, BadgeCheck, BookOpen, Briefcase, Clock, GraduationCap, Inbox, Leaf, MapPin, Plus, Sparkles, Trash2, UserRound } from "lucide-react";
import { useState, type ReactNode } from "react";
import { Link } from "react-router-dom";
import { Badge, Button, Card, Checkbox, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Stat, Textarea, statusTone, useAction } from "../components/ui";
import { api } from "../lib/api";
import { hasRole, useMe } from "../lib/auth";
import { fmtDate, label } from "../lib/util";

export const EXPERTISE = ["plant_pathology", "entomology", "agronomy", "horticulture", "soil_science", "weed_science", "plant_breeding",
  "agricultural_engineering", "organic_farming", "agri_economics", "extension", "livestock"];
const DEGREES = ["Diploma in Agriculture", "B.Sc. (Agriculture)", "B.Sc. (Horticulture)", "B.Tech (Agricultural Engineering)", "B.V.Sc. & A.H.",
  "M.Sc. (Agriculture)", "M.Sc. (Horticulture)", "M.Tech", "MBA (Agri-business)", "Ph.D.", "Other"];
const ISSUERS = [
  { value: "government", label: "Government (central or state department)" },
  { value: "government_supported", label: "Government-supported institution (ICAR, state agri university, KVK, MANAGE…)" },
  { value: "other", label: "Other (private / NGO / online)" },
];
const ISSUER_SHORT: Record<string, string> = { government: "Government", government_supported: "Govt-supported", other: "Other" };

type Edu = { degree: string; subject: string; institution: string; year: string };
type Cert = { name: string; issued_by: string; issuer_type: string; number: string; year: string };
const EMPTY_EDU: Edu = { degree: "", subject: "", institution: "", year: "" };
const EMPTY_CERT: Cert = { name: "", issued_by: "", issuer_type: "government_supported", number: "", year: "" };

function Section({ n, icon, title, hint, children }: { n: number; icon: ReactNode; title: string; hint?: string; children: ReactNode }) {
  return (
    <section className="space-y-3 rounded-2xl border border-leaf-100 bg-white/70 p-4">
      <div className="flex items-start gap-3">
        <span className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-leaf-100 text-leaf-700">{icon}</span>
        <div><p className="font-bold text-gray-900"><span className="mr-1 text-leaf-600">{n}.</span>{title}</p>{hint && <p className="text-xs text-gray-500">{hint}</p>}</div>
      </div>
      {children}
    </section>
  );
}

/** The expert's professional profile: what they are asked at sign-up, and later the details they can keep up to date. */
export function ExpertApply() {
  const qc = useQueryClient();
  const profile = useQuery({ queryKey: ["expert-me"], queryFn: () => api("/experts/me") });
  const p = profile.data?.profile;
  const [f, setF] = useState<any>(null);
  const { busy, error, run } = useAction();
  if (profile.isLoading) return <Spinner />;
  const verified = p?.status === "verified";
  const form = f ?? {
    full_name: p?.full_name ?? "", organisation_name: p?.organisation_name ?? "", designation: p?.designation ?? "", about: p?.about ?? "",
    expertise: p?.expertise ?? [], specialisation: p?.specialisation ?? "",
    crops: (p?.crops ?? []).join(", "), service_states: (p?.service_states ?? []).join(", "), languages: (p?.languages ?? []).join(", "),
    education: (p?.education?.length ? p.education : [EMPTY_EDU]).map((e: any) => ({ ...EMPTY_EDU, ...e, year: e.year?.toString() ?? "", subject: e.subject ?? "" })),
    certifications: (p?.certifications?.length ? p.certifications : [EMPTY_CERT]).map((c: any) => ({ ...EMPTY_CERT, ...c, year: c.year?.toString() ?? "", number: c.number ?? "" })),
    years_experience: p?.years_experience?.toString() ?? "", notable_work: p?.notable_work ?? "", achievements: p?.achievements ?? "",
    proof_url: p?.proof_url ?? "", declaration: false,
  };
  const set = (k: string, v: unknown) => setF({ ...form, [k]: v });
  const setRow = (k: "education" | "certifications", i: number, field: string, v: string) =>
    set(k, form[k].map((r: any, j: number) => (j === i ? { ...r, [field]: v } : r)));
  const list = (s: string) => s.split(",").map((x) => x.trim()).filter(Boolean);
  const num = (s: string) => (s.trim() ? Number(s) : null);
  const hasGovt = form.certifications.some((c: Cert) => c.name.trim() && (c.issuer_type === "government" || c.issuer_type === "government_supported"));

  const submit = () => run(async () => {
    await api("/experts/apply", { body: {
      full_name: form.full_name, organisation_name: form.organisation_name || null, designation: form.designation || null, about: form.about || null,
      expertise: form.expertise, specialisation: form.specialisation || null,
      crops: list(form.crops), service_states: list(form.service_states), languages: list(form.languages),
      education: form.education.filter((e: Edu) => e.degree || e.institution).map((e: Edu) => ({ degree: e.degree, subject: e.subject || null, institution: e.institution, year: num(e.year) })),
      certifications: form.certifications.filter((c: Cert) => c.name || c.issued_by).map((c: Cert) => ({ name: c.name, issued_by: c.issued_by, issuer_type: c.issuer_type, number: c.number || null, year: num(c.year) })),
      years_experience: num(form.years_experience), notable_work: form.notable_work || null, achievements: form.achievements || null,
      proof_url: form.proof_url || null, declaration: verified ? true : form.declaration,
    }, toast: { title: verified ? "Profile updated" : p ? "Application updated" : "Application sent", description: verified ? undefined : "Our team checks your details before you can receive cases." } });
    setF(null); qc.invalidateQueries({ queryKey: ["expert-me"] });
  });

  return (
    <Card title={verified ? "Your expert profile" : "Expert sign-up"}>
      {p && <div className="mb-4"><Notice tone={verified ? "success" : p.status === "rejected" ? "error" : "info"}>
        Status: <strong>{label(p.status)}</strong>{p.verification_notes ? ` — ${p.verification_notes}` : ""}
        {p.status === "pending" ? ". Our team checks your graduation and certificates before you can receive cases (usually within a few working days)." : ""}
      </Notice></div>}
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); submit(); }}>
        <Section n={1} icon={<UserRound className="h-5 w-5" />} title="About you" hint="Shown to farmers when they choose an expert.">
          <div className="grid gap-3 sm:grid-cols-2">
            <Input label="Full name" required value={form.full_name} onChange={(e) => set("full_name", e.target.value)} />
            <Input label="Where you work (e.g. KVK, university, agriculture department)" value={form.organisation_name} onChange={(e) => set("organisation_name", e.target.value)} />
            <Input label="Designation" value={form.designation} onChange={(e) => set("designation", e.target.value)} placeholder="e.g. Subject Matter Specialist" />
            <Input label="Languages you speak" value={form.languages} onChange={(e) => set("languages", e.target.value)} placeholder="e.g. Telugu, Hindi, English" />
            <Input label="States you can help in" value={form.service_states} onChange={(e) => set("service_states", e.target.value)} placeholder="e.g. Telangana, Andhra Pradesh" />
            <Input label="Crops you know best" value={form.crops} onChange={(e) => set("crops", e.target.value)} placeholder="e.g. rice, cotton, chilli" />
            <div className="sm:col-span-2"><Textarea label="A short introduction for farmers" value={form.about} onChange={(e) => set("about", e.target.value)} maxLength={600}
              hint="Two or three lines in simple words, e.g. what problems you help with." /></div>
          </div>
        </Section>

        <Section n={2} icon={<GraduationCap className="h-5 w-5" />} title="Graduation" hint="Your degrees, starting with the highest. Checked by our team.">
          {form.education.map((e: Edu, i: number) => (
            <div key={i} className="grid gap-2 rounded-xl bg-leaf-50/60 p-3 sm:grid-cols-[1.2fr_1fr_1.4fr_.6fr_auto] sm:items-end">
              <Select label="Degree" value={e.degree} onChange={(ev) => setRow("education", i, "degree", ev.target.value)} options={DEGREES} placeholder="Choose" disabled={verified} />
              <Input label="Subject" value={e.subject} onChange={(ev) => setRow("education", i, "subject", ev.target.value)} placeholder="e.g. Plant Pathology" disabled={verified} />
              <Input label="College / university" value={e.institution} onChange={(ev) => setRow("education", i, "institution", ev.target.value)} disabled={verified} />
              <Input label="Year" type="number" min={1950} max={2100} value={e.year} onChange={(ev) => setRow("education", i, "year", ev.target.value)} disabled={verified} />
              {!verified && form.education.length > 1 && <Button type="button" variant="ghost" aria-label="Remove this degree" onClick={() => set("education", form.education.filter((_: Edu, j: number) => j !== i))}><Trash2 className="h-4 w-4" /></Button>}
            </div>
          ))}
          {!verified && form.education.length < 10 && <Button type="button" variant="secondary" onClick={() => set("education", [...form.education, { ...EMPTY_EDU }])}><Plus className="h-4 w-4" />Add another degree</Button>}
        </Section>

        <Section n={3} icon={<BadgeCheck className="h-5 w-5" />} title="Certification" hint="At least one must be from the government or a government-supported institution. Certificate numbers are only seen by our verification team.">
          {form.certifications.map((c: Cert, i: number) => (
            <div key={i} className="grid gap-2 rounded-xl bg-leaf-50/60 p-3 sm:grid-cols-2">
              <Input label="Certificate / registration" value={c.name} onChange={(ev) => setRow("certifications", i, "name", ev.target.value)} placeholder="e.g. Diploma in Agricultural Extension Services (DAESI)" disabled={verified} />
              <Input label="Issued by" value={c.issued_by} onChange={(ev) => setRow("certifications", i, "issued_by", ev.target.value)} placeholder="e.g. MANAGE, ICAR, State Dept. of Agriculture" disabled={verified} />
              <Select label="Type of issuer" value={c.issuer_type} onChange={(ev) => setRow("certifications", i, "issuer_type", ev.target.value)} options={ISSUERS} disabled={verified} />
              <div className="grid grid-cols-[1fr_.6fr_auto] items-end gap-2">
                <Input label="Certificate number" value={c.number} onChange={(ev) => setRow("certifications", i, "number", ev.target.value)} disabled={verified} />
                <Input label="Year" type="number" min={1950} max={2100} value={c.year} onChange={(ev) => setRow("certifications", i, "year", ev.target.value)} disabled={verified} />
                {!verified && form.certifications.length > 1 && <Button type="button" variant="ghost" aria-label="Remove this certificate" onClick={() => set("certifications", form.certifications.filter((_: Cert, j: number) => j !== i))}><Trash2 className="h-4 w-4" /></Button>}
              </div>
            </div>
          ))}
          {!verified && !hasGovt && <p className="text-xs font-medium text-amber-700">Add at least one certificate from the government or a government-supported institution.</p>}
          {!verified && form.certifications.length < 15 && <Button type="button" variant="secondary" onClick={() => set("certifications", [...form.certifications, { ...EMPTY_CERT }])}><Plus className="h-4 w-4" />Add another certificate</Button>}
          {verified && <p className="text-xs text-gray-500">Graduation and certificates are locked after verification. To change them, contact support.</p>}
        </Section>

        <Section n={4} icon={<Briefcase className="h-5 w-5" />} title="Experience">
          <div className="grid gap-3 sm:grid-cols-[.5fr_1fr]">
            <Input label="Years of experience" type="number" min={0} max={70} required value={form.years_experience} onChange={(e) => set("years_experience", e.target.value)} />
            <Input label="Specialisation (optional)" value={form.specialisation} onChange={(e) => set("specialisation", e.target.value)} placeholder="e.g. paddy pests, drip irrigation, mango orchards" />
          </div>
        </Section>

        <Section n={5} icon={<Leaf className="h-5 w-5" />} title="Fields of expertise" hint="Choose all that apply. Farmers can search experts by these.">
          <div className="grid gap-2 sm:grid-cols-3">{EXPERTISE.map((x) => (
            <Checkbox key={x} label={label(x)} checked={form.expertise.includes(x)}
              onChange={(e) => set("expertise", e.target.checked ? [...form.expertise, x] : form.expertise.filter((y: string) => y !== x))} />
          ))}</div>
        </Section>

        <Section n={6} icon={<BookOpen className="h-5 w-5" />} title="Notable work" hint="Research, projects, varieties or practices you developed, training you gave, publications.">
          <Textarea label="Notable work" value={form.notable_work} onChange={(e) => set("notable_work", e.target.value)} rows={3} />
        </Section>

        <Section n={7} icon={<Award className="h-5 w-5" />} title="Achievements" hint="Awards, recognitions, fellowships in your field.">
          <Textarea label="Achievements" value={form.achievements} onChange={(e) => set("achievements", e.target.value)} rows={3} />
        </Section>

        <Section n={8} icon={<Sparkles className="h-5 w-5" />} title="Proof and confirmation" hint="Helps our team verify you faster. Not shown to farmers.">
          <Input label="Link to your official staff page or certificate (optional)" type="url" value={form.proof_url} onChange={(e) => set("proof_url", e.target.value)} placeholder="https://…" />
          {!verified && <Checkbox label="I confirm these details are true. I understand AgriMind checks them and may remove my profile if they are not." checked={form.declaration} onChange={(e) => set("declaration", e.target.checked)} />}
        </Section>

        <ErrorNotice error={error} />
        <Button needsSignal type="submit" busy={busy} disabled={!verified && (!form.declaration || !hasGovt || !form.expertise.length)}>
          {verified ? "Save profile" : p ? "Update application" : "Send application"}
        </Button>
      </form>
    </Card>
  );
}

const FILTERS = [{ id: "all", label: "All" }, { id: "pending", label: "New" }, { id: "accepted", label: "In progress" }, { id: "done", label: "Done" }] as const;
const PART: Record<string, string> = { leaf: "Leaves", stem: "Stem", fruit: "Fruit", root: "Roots", flower: "Flowers", whole_plant: "Whole plant" };
const ONSET: Record<string, string> = { today: "Started today", this_week: "Started this week", "1_2_weeks": "Started 1–2 weeks ago", longer: "Started over 2 weeks ago" };
const SHARE: Record<string, string> = { few_plants: "a few plants", patches: "patches of the field", most_of_field: "most of the field" };

export default function ExpertWorkspace() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const isExpert = hasRole(me, "expert");
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("all");
  const cases = useQuery({ queryKey: ["expert-cases"], queryFn: () => api("/expert-cases"), enabled: isExpert });
  const profile = useQuery({ queryKey: ["expert-me"], queryFn: () => api("/experts/me"), enabled: isExpert });
  const toggle = async (v: boolean) => { await api("/experts/me/availability", { body: { accepting_cases: v }, toast: { title: v ? "You're accepting new cases" : "New cases paused" } }); qc.invalidateQueries({ queryKey: ["expert-me"] }); };
  if (!isExpert) return <><PageHeader title="Become an expert reviewer" subtitle="Agricultural scientists, KVK staff and extension officers can review farmers' cases." /><ExpertApply /></>;
  const items: any[] = cases.data?.items ?? [];
  const counts = cases.data?.counts ?? {};
  const shown = items.filter((c) => filter === "all" || (filter === "done" ? ["completed", "referred"].includes(c.assignment.status) : c.assignment.status === filter));
  return (
    <>
      <PageHeader title="Expert work" subtitle="Farmers who chose you, and cases our team sent you. You only see cases you've been asked to review."
        actions={profile.data?.profile && <Checkbox label="Accepting new cases" checked={profile.data.profile.accepting_cases} onChange={(e) => toggle(e.target.checked)} />} />
      <div className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat icon={<Inbox className="h-5 w-5" />} label="All requests" value={counts.total ?? 0} hint={`${counts.by_farmers ?? 0} chose you themselves`} />
        <Stat icon={<Clock className="h-5 w-5" />} tone="amber" label="Waiting for your reply" value={counts.new ?? 0} />
        <Stat icon={<Leaf className="h-5 w-5" />} tone="lime" label="In progress" value={counts.active ?? 0} />
        <Stat icon={<BadgeCheck className="h-5 w-5" />} tone="blue" label="Done" value={counts.done ?? 0} />
      </div>
      <div className="mb-3 flex flex-wrap gap-2">{FILTERS.map((x) => (
        <button key={x.id} type="button" onClick={() => setFilter(x.id)} aria-pressed={filter === x.id}
          className={`rounded-full px-3 py-1.5 text-sm font-semibold transition ${filter === x.id ? "bg-leaf-600 text-white shadow" : "bg-white text-gray-700 ring-1 ring-gray-200 hover:bg-leaf-50"}`}>{x.label}</button>
      ))}</div>
      {cases.isLoading ? <Spinner /> : !shown.length ? <Empty title={items.length ? "Nothing here" : "No requests yet"}>{items.length ? "Try another filter." : "You'll get a notification and email when a farmer chooses you or a case is sent to you."}</Empty> : (
        <div className="grid gap-3 lg:grid-cols-2">{shown.map((c: any) => (
          <Link key={c.id} to={`/expert/cases/${c.id}`} className="group rounded-3xl border border-white/80 bg-white/85 p-4 shadow-card ring-1 ring-leaf-900/[.04] transition hover:-translate-y-0.5 hover:shadow-lg">
            <div className="flex items-start gap-3">
              {c.thumbnail_url ? <img src={c.thumbnail_url} alt="" className="h-20 w-20 shrink-0 rounded-2xl object-cover" /> : <div className="flex h-20 w-20 shrink-0 items-center justify-center rounded-2xl bg-leaf-100 text-leaf-600"><Leaf className="h-7 w-7" /></div>}
              <div className="min-w-0 flex-1">
                <p className="text-sm text-gray-600">
                  {c.requested_by.kind === "farmer"
                    ? <><strong className="text-gray-900">{c.requested_by.name}</strong> chose you</>
                    : <><strong className="text-gray-900">AgriMind team</strong> sent you <span translate="no">{c.requested_by.farmer_name}</span>'s case</>}
                  {" · "}{fmtDate(c.assignment.requested_at)}
                </p>
                <p className="mt-0.5 font-bold text-gray-900">{c.crop_name ?? "Crop not given"}{c.issue.affected_part ? ` · ${PART[c.issue.affected_part] ?? label(c.issue.affected_part)}` : ""}</p>
                <p className="flex items-center gap-1 text-xs text-gray-500"><MapPin className="h-3.5 w-3.5" />{[c.district, c.state].filter(Boolean).join(", ") || "Place not shared"} · {c.case_number}</p>
              </div>
              <div className="flex flex-col items-end gap-1">
                <Badge tone={statusTone(c.assignment.status)}>{c.assignment.status === "pending" ? "New" : label(c.assignment.status)}</Badge>
                {c.escalation_priority === "high" && <Badge tone="red">Urgent</Badge>}
              </div>
            </div>
            {(c.issue.symptoms || c.assignment.note) && (
              <div className="mt-3 rounded-2xl bg-leaf-50/70 p-3 text-sm">
                {c.issue.symptoms && <p><span className="font-semibold text-gray-800">Problem: </span><span translate="no">{c.issue.symptoms}</span></p>}
                {c.assignment.note && c.assignment.note !== c.issue.symptoms && <p className="mt-1 text-gray-700"><span className="font-semibold text-gray-800">Farmer's note: </span>“{c.assignment.note}”</p>}
              </div>
            )}
            <div className="mt-2 flex flex-wrap gap-1.5 text-xs">
              {c.issue.spreading_fast && <span className="rounded-full bg-rose-100 px-2 py-0.5 font-semibold text-rose-700">Spreading fast</span>}
              {c.issue.affected_share && <span className="rounded-full bg-amber-100 px-2 py-0.5 font-medium text-amber-800">On {SHARE[c.issue.affected_share] ?? label(c.issue.affected_share)}</span>}
              {c.issue.onset && <span className="rounded-full bg-gray-100 px-2 py-0.5 text-gray-700">{ONSET[c.issue.onset] ?? `Started ${label(c.issue.onset).toLowerCase()}`}</span>}
              {c.issue.photo_check_found?.length > 0 && <span className="rounded-full bg-sky-100 px-2 py-0.5 text-sky-800">Photo check: {c.issue.photo_check_found.join("; ")}</span>}
            </div>
          </Link>
        ))}</div>
      )}
      <div className="mt-6"><ExpertApply /></div>
    </>
  );
}

/** Compact credentials block for an expert card (directory, admin review). */
export function ExpertCredentials({ e, showPrivate = false }: { e: any; showPrivate?: boolean }) {
  return (
    <div className="mt-2 space-y-1 text-sm">
      {e.years_experience != null && <p className="flex items-center gap-1.5"><Briefcase className="h-4 w-4 text-leaf-700" />{e.years_experience} years of experience{e.specialisation ? ` · ${e.specialisation}` : ""}</p>}
      {(e.education ?? []).slice(0, 3).map((d: any, i: number) => (
        <p key={i} className="flex items-center gap-1.5"><GraduationCap className="h-4 w-4 text-leaf-700" />{d.degree}{d.subject ? ` (${d.subject})` : ""}, {d.institution}{d.year ? ` · ${d.year}` : ""}</p>
      ))}
      {(e.certifications ?? []).slice(0, 3).map((c: any, i: number) => (
        <p key={i} className="flex items-center gap-1.5"><BadgeCheck className="h-4 w-4 text-leaf-700" />{c.name} — {c.issued_by}
          <span className="rounded-full bg-leaf-100 px-1.5 text-[11px] font-semibold text-leaf-800">{ISSUER_SHORT[c.issuer_type] ?? c.issuer_type}</span>
          {showPrivate && c.number ? <span className="text-xs text-gray-500">no. {c.number}</span> : null}</p>
      ))}
      {e.about && <p className="text-gray-700">{e.about}</p>}
      {e.notable_work && <p className="text-gray-700"><span className="font-semibold">Notable work: </span>{e.notable_work}</p>}
      {e.achievements && <p className="text-gray-700"><span className="font-semibold">Achievements: </span>{e.achievements}</p>}
      {showPrivate && e.proof_url && <p><a href={e.proof_url} target="_blank" rel="noreferrer" className="font-semibold text-leaf-700 underline">Proof link</a></p>}
    </div>
  );
}

export function TriageQueue({ title = "Cases waiting for an expert" }: { title?: string }) {
  const qc = useQueryClient();
  const queue = useQuery({ queryKey: ["queue"], queryFn: () => api("/expert-cases/queue") });
  const experts = useQuery({ queryKey: ["experts-all"], queryFn: () => api("/experts") });
  const [pick, setPick] = useState<Record<string, string>>({});
  const { error, run } = useAction();
  return (
    <Card title={title}>
      <ErrorNotice error={error} />
      {queue.isLoading ? <Spinner /> : !queue.data?.items.length ? <p className="text-sm text-gray-600">Queue is empty.</p> : (
        <ul className="divide-y">{queue.data.items.map((c: any) => (
          <li key={c.id} className="flex flex-wrap items-center gap-3 py-2">
            <div className="min-w-[200px] flex-1"><p className="font-medium">{c.case_number} · {c.crop_name ?? "?"}</p>
              <p className="text-xs text-gray-500">{[c.district, c.state].filter(Boolean).join(", ")} · {label(c.escalation_status)} · {fmtDate(c.updated_at)}</p></div>
            {c.escalation_priority === "high" && <Badge tone="red">Urgent</Badge>}
            <select aria-label="Expert" className="rounded-lg border-gray-300 text-sm" value={pick[c.id] ?? ""} onChange={(e) => setPick({ ...pick, [c.id]: e.target.value })}>
              <option value="">Choose expert</option>
              {(experts.data?.items ?? []).map((x: any) => <option key={x.user_id} value={x.user_id}>{x.full_name}</option>)}
            </select>
            <Button needsSignal variant="secondary" disabled={!pick[c.id]} onClick={() => run(async () => { await api(`/expert-cases/${c.id}/assign`, { body: { expert_user_id: pick[c.id] } }); qc.invalidateQueries({ queryKey: ["queue"] }); })}>Assign</Button>
          </li>
        ))}</ul>
      )}
    </Card>
  );
}
