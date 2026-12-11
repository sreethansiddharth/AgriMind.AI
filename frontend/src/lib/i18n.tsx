import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { api } from "./api";
import { startTranslating } from "./translator";

// Core UI strings. Add more languages by adding a dictionary; untranslated keys fall back to English.
const en = {
  dashboard: "Home",
  farms: "Farms",
  plant_doctor: "Plant Doctor",
  experts: "Help & Experts",
  billing: "Plan & Billing",
  organisations: "Organisations",
  account: "Account",
  notifications: "Notifications",
  support: "Support",
  admin: "Admin",
  expert_workspace: "Expert work",
  sign_out: "Sign out",
  sign_in: "Sign in",
  register: "Create account",
  new_case: "Check a sick plant",
  weather: "Weather",
  irrigation: "Irrigation",
  soil: "Soil",
  tasks: "Tasks",
  calendar: "Calendar",
  finance: "Money",
  timeline: "Timeline",
  members: "People",
  fields: "Fields",
  crops: "Crops",
  save: "Save",
  cancel: "Cancel",
  loading: "Loading…",
  ai_disclaimer: "AI suggestions can be wrong. Confirm important decisions with an expert.",
};
type Key = keyof typeof en;

const hi: Partial<Record<Key, string>> = {
  dashboard: "होम",
  farms: "खेत",
  plant_doctor: "पौधा डॉक्टर",
  experts: "मदद और विशेषज्ञ",
  billing: "प्लान और भुगतान",
  organisations: "संगठन",
  account: "खाता",
  notifications: "सूचनाएँ",
  support: "सहायता",
  admin: "एडमिन",
  expert_workspace: "विशेषज्ञ कार्य",
  sign_out: "साइन आउट",
  sign_in: "साइन इन",
  register: "खाता बनाएँ",
  new_case: "बीमार पौधे की जाँच",
  weather: "मौसम",
  irrigation: "सिंचाई",
  soil: "मिट्टी",
  tasks: "काम",
  calendar: "कैलेंडर",
  finance: "पैसा",
  timeline: "समयरेखा",
  members: "लोग",
  fields: "खेत के हिस्से",
  crops: "फसलें",
  save: "सहेजें",
  cancel: "रद्द करें",
  loading: "लोड हो रहा है…",
  ai_disclaimer: "AI सुझाव गलत हो सकते हैं। ज़रूरी फ़ैसलों की पुष्टि विशेषज्ञ से करें।",
};

const dictionaries: Record<string, Partial<Record<Key, string>>> = { en, hi };
export type Language = { code: string; name: string; native: string; rtl: boolean };
// Used until the server's full list arrives (and if it cannot be reached).
const BASIC: Language[] = [
  { code: "en", name: "English", native: "English", rtl: false },
  { code: "hi", name: "Hindi", native: "हिन्दी", rtl: false },
];

type State = { busy: boolean; missing: boolean };
const I18nContext = createContext<{ lang: string; setLang: (l: string) => void; t: (k: Key) => string; languages: Language[]; state: State }>({
  lang: "en",
  setLang: () => {},
  languages: BASIC,
  state: { busy: false, missing: false },
  t: (k) => en[k],
});

function storedLang(): string {
  try {
    return localStorage.getItem("am_lang") || "en";
  } catch {
    return "en";
  }
}

export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState(storedLang);
  const [languages, setLanguages] = useState<Language[]>(BASIC);
  const [state, setState] = useState<State>({ busy: false, missing: false });
  useEffect(() => {
    api<{ items: Language[] }>("/i18n/languages", { toast: false }).then((r) => setLanguages(r.items)).catch(() => {});
  }, []);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = languages.find((l) => l.code === lang)?.rtl ? "rtl" : "ltr";
  }, [lang, languages]);
  useEffect(() => {
    setState({ busy: false, missing: false });
    return lang === "en" ? undefined : startTranslating(lang, setState);
  }, [lang]);
  const setLang = (l: string) => {
    setLangState(l);
    try {
      localStorage.setItem("am_lang", l);
    } catch {
      /* storage unavailable */
    }
  };
  const t = (k: Key) => dictionaries[lang]?.[k] ?? en[k];
  return <I18nContext.Provider value={{ lang, setLang, t, languages, state }}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);
