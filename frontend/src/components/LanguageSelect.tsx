import { useI18n } from "../lib/i18n";

/** Every language is listed under its own name (and English name), and is never itself translated. */
export default function LanguageSelect({ className }: { className: string }) {
  const { lang, setLang, languages, state } = useI18n();
  return (
    <div>
      <select aria-label="Language" translate="no" value={lang} onChange={(e) => setLang(e.target.value)} className={className}>
        {languages.map((l) => <option key={l.code} value={l.code}>{l.native === l.name ? l.name : `${l.native} (${l.name})`}</option>)}
      </select>
      {lang !== "en" && state.busy && <p role="status" className="mt-1 text-[11px] opacity-70">Translating…</p>}
      {lang !== "en" && !state.busy && state.missing && <p role="status" className="mt-1 text-[11px] opacity-70">Some text is still in English.</p>}
    </div>
  );
}
