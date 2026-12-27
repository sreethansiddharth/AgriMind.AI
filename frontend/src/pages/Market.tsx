import { useQuery, useQueryClient } from "@tanstack/react-query";
import { BellPlus, RefreshCw, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { useKept } from "../lib/kept";
import { SavedNote, WriteHint } from "../components/SavedNote";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Tabs, useAction } from "../components/ui";
import { api } from "../lib/api";
import WorldPrices from "../components/WorldPrices";
import { useMe } from "../lib/auth";
import { fmtDate, fmtINR } from "../lib/util";

const rupees = (n: number | null) => (n == null ? "—" : fmtINR(n));

/** A plain line chart: price per day, as collected. */
function Trend({ points }: { points: { date: string; modal_price: number }[] }) {
  const w = 600, h = 160, pad = 8;
  const values = points.map((p) => p.modal_price);
  const lo = Math.min(...values), hi = Math.max(...values), span = hi - lo || 1;
  const times = points.map((p) => new Date(p.date).getTime());
  const t0 = times[0], tspan = times[times.length - 1] - t0 || 1;
  const xy = points.map((p, i) => [pad + ((times[i] - t0) / tspan) * (w - 2 * pad), h - pad - ((p.modal_price - lo) / span) * (h - 2 * pad)]);
  return (
    <figure>
      <svg viewBox={`0 0 ${w} ${h}`} className="w-full" role="img" aria-label={`Price from ${rupees(values[0])} to ${rupees(values[values.length - 1])}`}>
        <polyline points={xy.map((p) => p.join(",")).join(" ")} fill="none" stroke="#2f855a" strokeWidth="3" strokeLinejoin="round" />
        {xy.map(([x, y], i) => <circle key={points[i].date} cx={x} cy={y} r="3.5" fill="#14304a"><title>{`${fmtDate(points[i].date)}: ${rupees(values[i])}`}</title></circle>)}
      </svg>
      <figcaption className="flex justify-between text-xs text-gray-500"><span>{fmtDate(points[0].date)}</span><span>Low {rupees(lo)} · High {rupees(hi)}</span><span>{fmtDate(points[points.length - 1].date)}</span></figcaption>
    </figure>
  );
}

/** With one market there is nothing to compare, so say that instead of showing the same figure as lowest, middle and highest. */
function WeekSummary({ summary, items }: { summary: any; items: any[] }) {
  const recent = items.filter((p) => p.days_old <= 7);
  if (new Set(recent.map((p) => `${p.state}|${p.district}|${p.market}`)).size === 1) {
    const newest = recent.reduce((a, b) => (b.date > a.date ? b : a));
    return (
      <p className="text-sm">
        Only one market reported ({newest.market}):{" "}
        <strong>{rupees(summary.lowest)}</strong>
        {summary.highest !== summary.lowest && <> to <strong>{rupees(summary.highest)}</strong></>}
        {" "}per quintal, newest on {fmtDate(newest.date)}.
      </p>
    );
  }
  return <p className="text-sm">Across {summary.markets} market records: lowest <strong>{rupees(summary.lowest)}</strong>, middle <strong>{rupees(summary.median)}</strong>, highest <strong>{rupees(summary.highest)}</strong> per quintal.</p>;
}

/** India: daily market prices. Everywhere: monthly world benchmark prices. A farmer outside India starts on the world tab. */
export default function Market() {
  const { data: me } = useMe();
  const home = (me?.profile.country ?? "IN") === "IN" ? "india" : "world";
  const [tab, setTab] = useKept<"india" | "world" | "">("market.tab", "");
  const shown = tab || home;
  return (
    <>
      <Tabs tabs={[{ id: "india", label: "India (mandi)" }, { id: "world", label: "World" }]} value={shown} onChange={(id) => setTab(id as "india" | "world")} />
      {shown === "world" ? (
        <>
          <PageHeader title="Market prices" subtitle="Monthly world benchmark prices for major crops and fertilisers." />
          <WorldPrices />
        </>
      ) : <IndiaMarket />}
    </>
  );
}

function IndiaMarket() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const farms = useQuery({ queryKey: ["farms"], queryFn: () => api("/farms") });
  const farm = (farms.data?.items ?? []).find((f: any) => f.latitude != null) ?? farms.data?.items?.[0];
  const [state, setState] = useKept("market.state", "");
  const [district, setDistrict] = useKept("market.district", "");
  const [commodity, setCommodity] = useKept("market.commodity", "");
  const [sort, setSort] = useKept("market.sort", "price");
  const [touched, setTouched] = useKept("market.touched", false);
  const filters = useQuery({
    queryKey: ["market-filters", state], queryFn: () => api("/market/filters", { query: { state } }),
    // while nothing has been downloaded yet, keep checking for the first prices
    refetchInterval: (q) => ((q.state.data as any)?.commodities?.length ? false : 15_000),
  });
  const f = filters.data;
  // Start in the farmer's own state when the feed has it.
  useEffect(() => {
    if (touched || state || !f?.states?.length) return;
    const mine = f.states.find((s: string) => s.toLowerCase() === (farm?.state ?? me?.profile.state ?? "").toLowerCase());
    if (mine) setState(mine);
  }, [f?.states, farm?.state, me?.profile.state, state, touched]);
  const prices = useQuery({
    queryKey: ["market-prices", commodity, state, district, sort, farm?.id],
    queryFn: () => api("/market/prices", { query: { commodity, state, district, sort, lat: farm?.latitude, lon: farm?.longitude } }),
    enabled: !!commodity,
  });
  const trend = useQuery({
    queryKey: ["market-trend", commodity, state, district],
    queryFn: () => api("/market/trend", { query: { commodity, state, district } }),
    enabled: !!commodity && !!state,
  });
  const watches = useQuery({ queryKey: ["market-watches"], queryFn: () => api("/market/watches") });
  const [watch, setWatch] = useState({ direction: "above", target: "" });
  const act = useAction();
  const sync = prices.data?.sync ?? f?.sync;

  const addWatch = (e: React.FormEvent) => {
    e.preventDefault();
    act.run(async () => {
      await api("/market/watches", { body: { commodity, state, district: district || null, direction: watch.direction, target_price: Number(watch.target) }, toast: { title: "Price alert set" } });
      setWatch({ ...watch, target: "" });
      qc.invalidateQueries({ queryKey: ["market-watches"] });
    });
  };
  const check = () => act.run(async () => {
    await api("/market/refresh", { method: "POST", toast: { title: "Checking for new prices", description: "This can take a few minutes." } });
    setTimeout(() => qc.invalidateQueries({ queryKey: ["market-filters"] }), 5000);
  });

  return (
    <>
      <WriteHint />
      <PageHeader title="Market prices" subtitle="Daily wholesale (mandi) prices in India, per quintal (100 kg)."
        actions={<Button needsSignal variant="secondary" onClick={check} busy={act.busy}><RefreshCw className="h-4 w-4" />Check for new prices</Button>} />
      <SavedNote query={prices.data ? prices : filters} />
      <ErrorNotice error={act.error || (filters.data ? null : filters.error)} />
      {sync && (sync.status === "failed" || !sync.own_key) && (
        <div className="mb-4 space-y-2">
          {sync.status === "failed" && <Notice tone="warn" title="Could not get new prices">{sync.message} Prices shown below, if any, are the last ones received.</Notice>}
          {!sync.own_key && <Notice tone="info">This server uses the government's sample key, which gives only a small part of the prices. The owner can add a free data.gov.in key to get all markets.</Notice>}
        </div>
      )}
      {filters.isLoading ? <Spinner /> : filters.error && !filters.data ? null : !f?.commodities?.length ? (
        <Empty title="No prices received yet">Prices are downloaded in the background from data.gov.in. This page checks again by itself.</Empty>
      ) : (
        <>
          <Card className="mb-4">
            <div className="grid gap-3 sm:grid-cols-4">
              <Select label="State" value={state} onChange={(e) => { setState(e.target.value); setDistrict(""); setTouched(true); }} options={f.states} placeholder="All states" />
              <Select label="District" value={district} onChange={(e) => setDistrict(e.target.value)} options={f.districts} placeholder="All districts" disabled={!state} />
              <Select label="Crop" value={commodity} onChange={(e) => setCommodity(e.target.value)} options={f.commodities} placeholder="Choose a crop" />
              <Select label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)}
                options={[{ value: "price", label: "Highest price" }, { value: "distance", label: "Nearest" }, { value: "market", label: "Market name" }]} />
            </div>
            {sync?.newest_price_date && <p className="mt-2 text-xs text-gray-500">Newest price: {fmtDate(sync.newest_price_date)}. Source: <a className="underline" href={sync.source_url} target="_blank" rel="noreferrer">{sync.source}</a></p>}
          </Card>

          {!commodity ? <Empty title="Choose a crop to compare markets" /> : prices.isLoading ? <Spinner /> : prices.error && !prices.data ? <ErrorNotice error={prices.error} /> : !prices.data?.items.length ? (
            <Empty title="No prices for this crop here">Try all districts or all states.</Empty>
          ) : (
            <div className="space-y-4">
              {prices.data.summary && (
                <Card title="Last 7 days">
                  <WeekSummary summary={prices.data.summary} items={prices.data.items} />
                </Card>
              )}
              <Card title="Compare markets">
                <div className="overflow-x-auto">
                  <table className="w-full text-left text-sm">
                    <thead><tr className="text-xs uppercase text-gray-500"><th className="py-2 pr-3">Market</th><th className="pr-3">Usual price</th><th className="pr-3">Lowest – highest</th><th className="pr-3">Date</th><th>Distance</th></tr></thead>
                    <tbody>{prices.data.items.map((p: any) => (
                      <tr key={`${p.state}|${p.district}|${p.market}|${p.variety}|${p.grade}`} className="border-t border-gray-100">
                        <td className="py-2 pr-3"><span className="font-medium">{p.market}</span><span className="block text-xs text-gray-500">{p.district}, {p.state}{p.variety ? ` · ${p.variety}` : ""}</span></td>
                        <td className="pr-3 font-semibold">{rupees(p.modal_price)}</td>
                        <td className="pr-3 text-gray-600">{rupees(p.min_price)} – {rupees(p.max_price)}</td>
                        <td className="pr-3">{fmtDate(p.date)} {p.days_old > 7 && <Badge tone="amber">old</Badge>}</td>
                        <td>{p.distance_km == null ? "—" : `about ${p.distance_km} km`}</td>
                      </tr>
                    ))}</tbody>
                  </table>
                </div>
                {prices.data.total > prices.data.items.length && <p className="mt-2 text-xs text-gray-500">Showing {prices.data.items.length} of {prices.data.total}. Choose a state or district to narrow the list.</p>}
              </Card>
              {state && trend.data && (
                <Card title="Price trend">
                  {trend.data.points.length >= 2 ? <Trend points={trend.data.points} /> : <p className="text-sm text-gray-600">{trend.data.note}</p>}
                </Card>
              )}
              <Card title="Tell me when the price changes">
                {!state ? <p className="text-sm text-gray-600">Choose a state first.</p> : (
                  <form onSubmit={addWatch} className="grid items-end gap-3 sm:grid-cols-3">
                    <Select label={`Alert when ${commodity} is`} value={watch.direction} onChange={(e) => setWatch({ ...watch, direction: e.target.value })}
                      options={[{ value: "above", label: "at or above" }, { value: "below", label: "at or below" }]} />
                    <Input label="Price per quintal (₹)" type="number" min={1} required value={watch.target} onChange={(e) => setWatch({ ...watch, target: e.target.value })} />
                    <Button needsSignal type="submit" busy={act.busy}><BellPlus className="h-4 w-4" />Set alert</Button>
                  </form>
                )}
              </Card>
            </div>
          )}
        </>
      )}
      {!!watches.data?.items.length && (
        <Card title="Your price alerts" className="mt-4">
          <ul className="divide-y divide-gray-100">{watches.data.items.map((w: any) => (
            <li key={w.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
              <span><strong>{w.commodity}</strong> {w.direction === "above" ? "at or above" : "at or below"} {rupees(w.target_price)} · {w.district ? `${w.district}, ` : ""}{w.state}
                {w.current && <span className="block text-xs text-gray-500">Now {rupees(w.current.modal_price)} at {w.current.market} ({fmtDate(w.current.date)})</span>}</span>
              <span className="flex items-center gap-2">{w.reached && <Badge tone="green">reached</Badge>}
                <Button needsSignal variant="ghost" aria-label={`Remove alert for ${w.commodity}`} onClick={() => act.run(async () => { await api(`/market/watches/${w.id}`, { method: "DELETE", toast: { title: "Alert removed" } }); qc.invalidateQueries({ queryKey: ["market-watches"] }); })}><Trash2 className="h-4 w-4" /></Button></span>
            </li>
          ))}</ul>
        </Card>
      )}
    </>
  );
}
