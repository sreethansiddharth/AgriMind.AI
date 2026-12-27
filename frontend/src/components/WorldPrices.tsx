import { useQuery } from "@tanstack/react-query";
import { useMemo } from "react";
import { api } from "../lib/api";
import { useKept } from "../lib/kept";
import { Card, ErrorNotice, Input, Select, Spinner } from "./ui";

type Item = { id: string; name: string; kind: "crop" | "fertiliser"; usd_per_tonne: (number | null)[]; latest: number; change_1y_pct: number | null; low_5y: number; high_5y: number };
type World = { source: string; source_url: string; updated: string; months: string[]; unit: string; note: string; items: Item[] };
const UNITS: Record<string, { label: string; perTonne: number }> = {
  tonne: { label: "tonne", perTonne: 1 }, quintal: { label: "quintal (100 kg)", perTonne: 10 }, kg: { label: "kg", perTonne: 1000 },
};
const usd = (n: number) => new Intl.NumberFormat(undefined, { style: "currency", currency: "USD", maximumFractionDigits: n < 20 ? 2 : 0 }).format(n);

function Spark({ values }: { values: (number | null)[] }) {
  const v = values.filter((x): x is number => x != null);
  const lo = Math.min(...v), span = Math.max(...v) - lo || 1;
  return (
    <svg viewBox="0 0 120 32" className="h-8 w-28" aria-hidden="true">
      <polyline fill="none" stroke="#2f855a" strokeWidth="2" points={v.map((x, i) => `${2 + (i / (v.length - 1 || 1)) * 116},${30 - ((x - lo) / span) * 28}`).join(" ")} />
    </svg>
  );
}

/** International benchmark prices (World Bank), for farmers anywhere. Shows the direction of the world market, not a local price. */
export default function WorldPrices() {
  const q = useQuery<World>({ queryKey: ["market-world"], queryFn: () => api("/market/world"), staleTime: 3_600_000 });
  const [unit, setUnit] = useKept("market.worldUnit", "tonne");
  const [find, setFind] = useKept("market.worldFind", "");
  const items = useMemo(() => (q.data?.items ?? []).filter((x) => x.name.toLowerCase().includes(find.trim().toLowerCase())), [q.data, find]);
  if (q.isLoading) return <Spinner />;
  if (!q.data) return <ErrorNotice error={q.error} />;
  const d = q.data;
  const k = UNITS[unit]?.perTonne ?? 1;
  return (
    <Card title="World benchmark prices">
      <div className="mb-3 grid gap-3 sm:grid-cols-2">
        <Input label="Find a crop or fertiliser" value={find} onChange={(e) => setFind(e.target.value)} placeholder="e.g. maize" />
        <Select label="Show price per" value={unit} onChange={(e) => setUnit(e.target.value)} options={Object.entries(UNITS).map(([value, u]) => ({ value, label: u.label }))} />
      </div>
      {!items.length ? <p className="text-sm text-gray-600">Nothing matches that name.</p> : (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead><tr className="text-xs uppercase text-gray-500"><th className="py-2 pr-3">Commodity</th><th className="pr-3">{d.months[d.months.length - 1]}</th><th className="pr-3">In a year</th><th className="pr-3">5-year range</th><th>5 years</th></tr></thead>
            <tbody>{items.map((x) => (
              <tr key={x.id} className="border-t border-gray-100">
                <td className="py-2 pr-3 font-medium">{x.name}{x.kind === "fertiliser" && <span className="block text-xs font-normal text-gray-500">Fertiliser</span>}</td>
                <td className="pr-3 font-semibold">{usd(x.latest / k)}</td>
                <td className="pr-3">{x.change_1y_pct == null ? "—" : `${x.change_1y_pct > 0 ? "+" : ""}${x.change_1y_pct}%`}</td>
                <td className="pr-3 text-gray-600">{usd(x.low_5y / k)} – {usd(x.high_5y / k)}</td>
                <td><Spark values={x.usd_per_tonne} /></td>
              </tr>
            ))}</tbody>
          </table>
        </div>
      )}
      <p className="mt-3 text-xs text-gray-500">{d.note} Source: <a className="underline" href={d.source_url} target="_blank" rel="noreferrer">{d.source}</a>, updated {d.updated}.</p>
    </Card>
  );
}
