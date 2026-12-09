import { Pause, Play, RotateCcw, SkipBack, SkipForward } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { GROWTH, Scene, STORY_CSS } from "./StoryScene";

type Line = { who: "asha" | "kiran"; text: string };
export type Stage = { key: string; title: string; when: string; scene: string; steps: string[]; watch: string[]; talk: Line[] };
export type Guide = { code: string; name: string; category: string; perennial: boolean; stages: Stage[]; cast: Record<string, { name: string; role: string }> };


export default function CropStory({ guide }: { guide: Guide }) {
  const reduced = typeof window !== "undefined" && window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
  const [s, setS] = useState(0);
  const [l, setL] = useState(0);
  const [chars, setChars] = useState(reduced ? 999 : 0);
  const [playing, setPlaying] = useState(!reduced);
  const [speed, setSpeed] = useState(1);
  const [done, setDone] = useState(false);
  const stage = guide.stages[s];
  const line = stage.talk[Math.min(l, stage.talk.length - 1)];
  const lineRef = useRef(line);
  lineRef.current = line;

  useEffect(() => {
    if (!playing) return;
    const full = chars >= line.text.length;
    const t = setTimeout(() => {
      if (!full) return setChars((c) => c + 1);
      if (l + 1 < stage.talk.length) { setL(l + 1); setChars(0); }
      else if (s + 1 < guide.stages.length) { setS(s + 1); setL(0); setChars(0); }
      else { setPlaying(false); setDone(true); }
    }, full ? 1700 / speed : 28 / speed);
    return () => clearTimeout(t);
  }, [playing, chars, l, s, speed, line.text.length, stage.talk.length, guide.stages.length]);

  const jump = (i: number) => { setS(Math.max(0, Math.min(guide.stages.length - 1, i))); setL(0); setChars(reduced ? 999 : 0); setDone(false); };
  const restart = () => { jump(0); setPlaying(true); };
  const g = useMemo(() => {
    const base = GROWTH[stage.scene] ?? 0.5;
    return stage.scene === "grow" ? 0.6 + 0.35 * ((l + 1) / stage.talk.length) : base;
  }, [stage, l]);
  const ripe = stage.scene === "harvest" || (stage.scene === "grow" && l + 1 >= stage.talk.length);
  const shown = line.text.slice(0, chars);
  const left = line.who === "asha";

  return (
    <div>
      <style>{STORY_CSS}</style>
      <div className="relative overflow-hidden rounded-2xl border border-leaf-100 bg-white shadow-card">
        <Scene stage={stage} guide={guide} g={g} ripe={ripe} speaker={shown.length ? line.who : null} />
        <div className="pointer-events-none absolute top-2 w-[58%] transition-all duration-300" style={{ left: left ? "3%" : "39%" }} aria-live="polite">
          <div className="relative rounded-2xl border border-gray-200 bg-white/95 px-3 py-2 text-sm shadow-lg backdrop-blur">
            <p className="text-[11px] font-semibold uppercase tracking-wide text-leaf-700">{guide.cast[line.who]?.name} · {guide.cast[line.who]?.role}</p>
            <p className="min-h-[2.6em] text-gray-800">{shown}<span className="opacity-40">{chars < line.text.length ? "▍" : ""}</span></p>
            <span className="absolute -bottom-1.5 h-3 w-3 rotate-45 border-b border-r border-gray-200 bg-white" style={{ left: left ? "24%" : "70%" }} />
          </div>
        </div>
        <div className="absolute bottom-3 left-2 rounded-lg bg-white/90 px-2 py-1 text-xs font-medium text-gray-700 shadow">{stage.title}{stage.when ? ` · ${stage.when}` : ""}</div>
        <div className="absolute inset-x-0 bottom-0 h-1.5 bg-black/20" aria-hidden>
          <div className="h-full rounded-r-full bg-gradient-to-r from-leaf-400 to-amber-300 transition-all duration-500" style={{ width: `${((s + Math.min(1, (l + (chars >= line.text.length ? 1 : 0.5)) / stage.talk.length)) / guide.stages.length) * 100}%` }} />
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        <button type="button" className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-gray-300 px-3 text-sm" onClick={() => jump(s - 1)} aria-label="Previous stage"><SkipBack className="h-4 w-4" /></button>
        <button type="button" className="inline-flex min-h-[40px] items-center gap-1 rounded-lg bg-leaf-600 px-4 text-sm font-semibold text-white" onClick={() => (done ? restart() : setPlaying(!playing))}>
          {done ? <><RotateCcw className="h-4 w-4" />Replay</> : playing ? <><Pause className="h-4 w-4" />Pause</> : <><Play className="h-4 w-4" />Play</>}
        </button>
        <button type="button" className="inline-flex min-h-[40px] items-center gap-1 rounded-lg border border-gray-300 px-3 text-sm" onClick={() => jump(s + 1)} aria-label="Next stage"><SkipForward className="h-4 w-4" /></button>
        <label className="ml-auto flex items-center gap-1 text-xs text-gray-600">Speed
          <select className="rounded border border-gray-300 px-1 py-1 text-sm" value={speed} onChange={(e) => setSpeed(Number(e.target.value))}>
            <option value={0.7}>Slow</option><option value={1}>Normal</option><option value={1.6}>Fast</option><option value={2.5}>Very fast</option>
          </select>
        </label>
      </div>

      <ol className="mt-3 flex gap-1 overflow-x-auto pb-1" aria-label="Stages">
        {guide.stages.map((st, i) => (
          <li key={st.key}>
            <button type="button" onClick={() => jump(i)} aria-current={i === s}
              className={`whitespace-nowrap rounded-full border px-3 py-1 text-xs ${i === s ? "border-leaf-600 bg-leaf-50 font-semibold text-leaf-800" : i < s ? "border-leaf-200 bg-white text-gray-600" : "border-gray-200 text-gray-500"}`}>
              {i + 1}. {st.title.split(" and ")[0]}
            </button>
          </li>
        ))}
      </ol>

      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <div className="rounded-lg bg-leaf-50 p-3">
          <p className="text-sm font-semibold">What to do{stage.when ? ` · ${stage.when}` : ""}</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-gray-700">{stage.steps.map((t) => <li key={t}>{t}</li>)}</ul>
        </div>
        <div className="rounded-lg bg-amber-50 p-3">
          <p className="text-sm font-semibold text-amber-900">Watch out for</p>
          <ul className="mt-1 list-disc space-y-1 pl-5 text-sm text-amber-900">{stage.watch.map((t) => <li key={t}>{t}</li>)}</ul>
        </div>
      </div>
    </div>
  );
}
