import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Minus, Plus, ShoppingCart, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useKept } from "../lib/kept";
import { WriteHint } from "../components/SavedNote";
import { useOnline } from "../lib/offline/status";
import { Badge, Button, Card, Empty, ErrorNotice, Input, Notice, PageHeader, Select, Spinner, Tabs, Textarea, statusTone, useAction } from "../components/ui";
import { ApiError, api } from "../lib/api";
import { useMe } from "../lib/auth";
import { confirmToast, promptToast } from "../lib/toast";
import { INDIAN_STATES, fmtDate, fmtINR, label } from "../lib/util";

const money = (paise: number) => fmtINR(paise / 100);
type CartLine = { id: string; title: string; unit: string; price_paise: number; seller: string; quantity: number; stock: number };
type TabId = "browse" | "cart" | "orders" | "selling";

/** The cart lives on this device, separately for each account. */
function useCart(userId: string) {
  const key = `am_cart_${userId}`;
  const [lines, setLines] = useState<CartLine[]>(() => {
    try { return JSON.parse(localStorage.getItem(key) || "[]"); } catch { return []; }
  });
  useEffect(() => { try { localStorage.setItem(key, JSON.stringify(lines)); } catch { /* storage unavailable */ } }, [key, lines]);
  const add = (p: any) => setLines((ls) => ls.some((l) => l.id === p.id)
    ? ls.map((l) => (l.id === p.id ? { ...l, price_paise: p.price_paise, stock: p.stock, quantity: Math.min(l.quantity + 1, p.stock) } : l))
    : [...ls, { id: p.id, title: p.title, unit: p.unit, price_paise: p.price_paise, seller: p.seller.business_name, quantity: 1, stock: p.stock }]);
  const change = (id: string, patch: Partial<CartLine>) => setLines((ls) => ls.map((l) => (l.id === id ? { ...l, ...patch } : l)));
  const remove = (id: string) => setLines((ls) => ls.filter((l) => l.id !== id));
  return { lines, add, change, remove, clear: () => setLines([]) };
}
type Cart = ReturnType<typeof useCart>;

function Browse({ cart }: { cart: Cart }) {
  const [q, setQ] = useKept("shop.q", "");
  const [category, setCategory] = useKept("shop.category", "");
  const [state, setState] = useKept("shop.state", "");
  const [sort, setSort] = useKept("shop.sort", "newest");
  const [page, setPage] = useKept("shop.page", 1);
  const [open, setOpen] = useState<string | null>(null);
  const products = useQuery({ queryKey: ["products", q, category, state, sort, page], queryFn: () => api("/shop/products", { query: { q, category, state, sort, page } }) });
  const detail = useQuery({ queryKey: ["product", open], queryFn: () => api(`/shop/products/${open}`), enabled: !!open });
  const online = useOnline();
  const report = async (p: any) => {
    const comment = await promptToast({ title: "What is wrong with this listing?", placeholder: "e.g. wrong price, fake brand", confirmLabel: "Report" });
    if (comment && comment.trim().length >= 3) await api(`/shop/products/${p.id}/report`, { body: { comment: comment.trim() }, toast: { title: "Reported. An admin will check it." } }).catch(() => {});
  };
  const reset = <T,>(set: (v: T) => void) => (v: T) => { set(v); setPage(1); };
  return (
    <>
      <Card className="mb-4">
        <div className="grid gap-3 sm:grid-cols-4">
          <Input label="Search" value={q} onChange={(e) => reset(setQ)(e.target.value)} placeholder="seed, pipe, compost…" />
          <Select label="Category" value={category} onChange={(e) => reset(setCategory)(e.target.value)} placeholder="All"
            options={Object.entries(products.data?.categories ?? {}).map(([value, l]) => ({ value, label: l as string }))} />
          <Select label="Seller's state" value={state} onChange={(e) => reset(setState)(e.target.value)} options={INDIAN_STATES} placeholder="All states" />
          <Select label="Sort by" value={sort} onChange={(e) => reset(setSort)(e.target.value)}
            options={[{ value: "newest", label: "Newest" }, { value: "price_low", label: "Price: low to high" }, { value: "price_high", label: "Price: high to low" }]} />
        </div>
      </Card>
      <ErrorNotice error={products.error} />
      {products.isLoading ? <Spinner /> : !products.data?.items.length ? (
        <Empty title="No products found">Only approved sellers' products are shown here. Change the search, or ask a local dealer to start selling on AgriMind.</Empty>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {products.data.items.map((p: any) => {
            const inCart = cart.lines.find((l) => l.id === p.id)?.quantity ?? 0;
            return (
              <Card key={p.id}>
                {p.photo_url && <img src={p.photo_url} alt={p.title} className="mb-3 h-40 w-full rounded-2xl object-cover" loading="lazy" />}
                <div className="flex items-start justify-between gap-2"><h3 className="font-semibold text-[#14304a]">{p.title}</h3><Badge tone="blue">{p.category_label}</Badge></div>
                <p className="mt-1 text-lg font-bold">{money(p.price_paise)} <span className="text-sm font-normal text-gray-500">per {p.unit}</span></p>
                <p className="text-xs text-gray-600"><span translate="no">{p.seller.business_name}</span> · {p.seller.district}, {p.seller.state}</p>
                <p className="text-xs text-gray-600">{p.reviews ? `★ ${p.rating} (${p.reviews} ${p.reviews === 1 ? "review" : "reviews"})` : "No reviews yet"} · {p.stock ? `${p.stock} in stock` : "Out of stock"}</p>
                {open === p.id && (
                  <div className="mt-2 text-sm">
                    <p className="whitespace-pre-wrap text-gray-700">{p.description || "No description."}</p>
                    {detail.data?.review_list?.map((r: any, i: number) => <p key={i} className="mt-1 text-xs text-gray-600">★ {r.rating} · <span translate="no">{r.comment}</span></p>)}
                    <button disabled={!online} title={online ? undefined : "Needs a signal"} className="mt-2 text-xs text-gray-500 underline disabled:opacity-50" onClick={() => report(p)}>Report this listing</button>
                  </div>
                )}
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button disabled={!p.stock || inCart >= p.stock} onClick={() => cart.add(p)}><ShoppingCart className="h-4 w-4" />{inCart ? `In cart: ${inCart}` : "Add to cart"}</Button>
                  <Button variant="ghost" onClick={() => setOpen(open === p.id ? null : p.id)}>{open === p.id ? "Hide details" : "Details"}</Button>
                </div>
              </Card>
            );
          })}
        </div>
      )}
      {products.data && products.data.total > products.data.page_size && (
        <div className="mt-4 flex items-center justify-center gap-3 text-sm">
          <Button variant="secondary" disabled={page === 1} onClick={() => setPage(page - 1)}>Previous</Button>
          <span>Page {page} of {Math.ceil(products.data.total / products.data.page_size)}</span>
          <Button variant="secondary" disabled={page * products.data.page_size >= products.data.total} onClick={() => setPage(page + 1)}>Next</Button>
        </div>
      )}
    </>
  );
}

function Checkout({ cart, onDone }: { cart: Cart; onDone: () => void }) {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const act = useAction();
  const [f, setF] = useKept("checkout.f", { name: me?.profile.display_name ?? "", phone: "", address: "", pincode: "" });
  // One key per cart content: a double tap or a retry cannot order twice, a changed cart is a new order.
  const key = useRef({ cart: "", value: "" });
  const total = cart.lines.reduce((s, l) => s + l.price_paise * l.quantity, 0);
  const place = (e: React.FormEvent) => {
    e.preventDefault();
    const fingerprint = JSON.stringify([cart.lines.map((l) => [l.id, l.quantity, l.price_paise]), f]);
    if (key.current.cart !== fingerprint) key.current = { cart: fingerprint, value: crypto.randomUUID().replace(/-/g, "") };
    act.run(async () => {
      try {
        await api("/shop/orders", {
          body: { ...f, items: cart.lines.map((l) => ({ product_id: l.id, quantity: l.quantity, price_paise: l.price_paise })) },
          headers: { "Idempotency-Key": key.current.value }, toast: { title: "Order placed", description: "Pay the seller when it arrives." },
        });
      } catch (err) {
        if (err instanceof ApiError) {
          const id = err.details.product_id as string;
          if (err.code === "price_changed") cart.change(id, { price_paise: err.details.price_paise as number });
          if (err.code === "out_of_stock") (err.details.stock ? cart.change(id, { stock: err.details.stock as number, quantity: err.details.stock as number }) : cart.remove(id));
          if (err.code === "unavailable") cart.remove(id);
        }
        throw err;
      }
      cart.clear();
      qc.invalidateQueries({ queryKey: ["products"] });
      qc.invalidateQueries({ queryKey: ["my-orders"] });
      onDone();
    });
  };
  if (!cart.lines.length) return <><ErrorNotice error={act.error} /><Empty title="Your cart is empty">Add products from the Browse tab.</Empty></>;
  return (
    <div className="grid gap-4 lg:grid-cols-2">
      <Card title="Your cart">
        <ul className="divide-y divide-gray-100">{cart.lines.map((l) => (
          <li key={l.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span><strong>{l.title}</strong><span className="block text-xs text-gray-500">{money(l.price_paise)} per {l.unit} · <span translate="no">{l.seller}</span></span></span>
            <span className="flex items-center gap-1">
              <Button variant="secondary" aria-label={`One less ${l.title}`} disabled={l.quantity <= 1} onClick={() => cart.change(l.id, { quantity: l.quantity - 1 })}><Minus className="h-4 w-4" /></Button>
              <span className="w-8 text-center font-semibold">{l.quantity}</span>
              <Button variant="secondary" aria-label={`One more ${l.title}`} disabled={l.quantity >= l.stock} onClick={() => cart.change(l.id, { quantity: l.quantity + 1 })}><Plus className="h-4 w-4" /></Button>
              <Button variant="ghost" aria-label={`Remove ${l.title}`} onClick={() => cart.remove(l.id)}><Trash2 className="h-4 w-4" /></Button>
            </span>
          </li>
        ))}</ul>
        <p className="mt-3 text-right text-lg font-bold">Total {money(total)}</p>
        <p className="text-xs text-gray-500">Each seller delivers and is paid separately. Delivery charges, if any, are agreed with the seller.</p>
      </Card>
      <Card title="Delivery details">
        <form onSubmit={place} className="space-y-3">
          <Input label="Name" required minLength={2} value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
          <Input label="Mobile number" required type="tel" pattern="\+?[0-9][0-9 \-]{7,17}" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          <Textarea label="Address" required minLength={8} value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} />
          <Input label="PIN code" required minLength={3} maxLength={12} value={f.pincode} onChange={(e) => setF({ ...f, pincode: e.target.value })} />
          <Notice tone="info">Cash on delivery only. AgriMind takes no payment. Your name, number and address are shared with the seller of each product.</Notice>
          <ErrorNotice error={act.error} />
          <Button needsSignal type="submit" busy={act.busy} className="w-full">Place order</Button>
        </form>
      </Card>
    </div>
  );
}

const SELLER_STEPS: Record<string, [string, string][]> = {
  placed: [["accepted", "Accept"], ["rejected", "Reject"]],
  accepted: [["shipped", "Mark sent"], ["cancelled", "Cancel"]],
  shipped: [["delivered", "Mark delivered"], ["cancelled", "Cancel"]],
};

function OrderCard({ o, seller, children }: { o: any; seller?: boolean; children?: React.ReactNode }) {
  return (
    <Card title={`Order ${o.number}`} actions={<Badge tone={o.status === "delivered" ? "green" : statusTone(o.status === "placed" ? "pending" : o.status)}>{label(o.status)}</Badge>}>
      <ul className="text-sm">{o.items.map((i: any) => <li key={i.product_id}>{i.quantity} × {i.title} ({i.unit}) · {money(i.price_paise * i.quantity)}</li>)}</ul>
      <p className="mt-2 font-semibold">Total {money(o.total_paise)} · cash on delivery</p>
      <p className="text-xs text-gray-500">Placed {fmtDate(o.created_at, true)}</p>
      {seller
        ? <p className="mt-1 text-sm" translate="no">{o.delivery.name} · {o.delivery.phone} · {o.delivery.address} - {o.delivery.pincode}</p>
        : <p className="mt-1 text-sm">Seller: <span translate="no">{o.seller.business_name} · {o.seller.phone}</span></p>}
      {o.status_note && <p className="mt-1 text-sm text-gray-700">Note: <span translate="no">{o.status_note}</span></p>}
      {children}
    </Card>
  );
}

function Orders() {
  const qc = useQueryClient();
  const online = useOnline();
  const act = useAction();
  const orders = useQuery({ queryKey: ["my-orders"], queryFn: () => api("/shop/orders"), refetchInterval: 60_000 });
  const refresh = () => qc.invalidateQueries({ queryKey: ["my-orders"] });
  const cancel = async (o: any) => {
    if (await confirmToast({ title: `Cancel order ${o.number}?`, confirmLabel: "Cancel order", cancelLabel: "Keep it", danger: true }))
      act.run(async () => { await api(`/shop/orders/${o.id}/cancel`, { method: "POST", toast: { title: "Order cancelled" } }); refresh(); });
  };
  const review = (o: any, product_id: string, rating: number) => act.run(async () => {
    await api(`/shop/orders/${o.id}/review`, { body: { product_id, rating }, toast: { title: "Thank you for the rating" } });
    refresh();
  });
  if (orders.isLoading) return <Spinner />;
  return (
    <div className="space-y-4">
      <ErrorNotice error={act.error || orders.error} />
      {!orders.data?.items.length ? <Empty title="No orders yet" /> : orders.data.items.map((o: any) => (
        <OrderCard key={o.id} o={o}>
          {["placed", "accepted"].includes(o.status) && <Button needsSignal variant="secondary" className="mt-3" onClick={() => cancel(o)}>Cancel order</Button>}
          {o.status === "delivered" && o.items.filter((i: any) => !i.reviewed).map((i: any) => (
            <div key={i.product_id} className="mt-2 flex flex-wrap items-center gap-1 text-sm">
              <span>Rate {i.title}:</span>
              {[1, 2, 3, 4, 5].map((n) => <button key={n} aria-label={`${n} stars`} className="rounded-lg border border-gray-300 px-2 py-1 hover:bg-amber-50 disabled:opacity-50" disabled={!online} title={online ? undefined : "Needs a signal"} onClick={() => review(o, i.product_id, n)}>{n}★</button>)}
            </div>
          ))}
        </OrderCard>
      ))}
    </div>
  );
}

const EMPTY_PRODUCT = { title: "", category: "seeds", description: "", unit: "", price: "", stock: "", active: true };

function ProductForm({ categories, product, onDone }: { categories: Record<string, string>; product: any | null; onDone: () => void }) {
  const act = useAction();
  const [f, setF] = useState(product ? { title: product.title, category: product.category, description: product.description, unit: product.unit, price: String(product.price_paise / 100), stock: String(product.stock), active: product.active } : EMPTY_PRODUCT);
  const [photo, setPhoto] = useState<File | null>(null);
  const save = (e: React.FormEvent) => {
    e.preventDefault();
    act.run(async () => {
      const body = { title: f.title, category: f.category, description: f.description, unit: f.unit, price_paise: Math.round(Number(f.price) * 100), stock: Number(f.stock), active: f.active };
      const saved = await api(product ? `/shop/seller/products/${product.id}` : "/shop/seller/products", { method: product ? "PUT" : "POST", body, toast: { title: "Product saved" } });
      if (photo) {
        const form = new FormData();
        form.append("file", photo);
        // The product is saved even if the photo is refused; the error message then says why.
        await api(`/shop/seller/products/${saved.id}/photo`, { form, toast: { title: "Photo added" } }).catch(() => {});
      }
      onDone();
    });
  };
  return (
    <Card title={product ? "Edit product" : "Add a product"}>
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-2">
        <Input label="Product name" required minLength={3} value={f.title} onChange={(e) => setF({ ...f, title: e.target.value })} />
        <Select label="Category" value={f.category} onChange={(e) => setF({ ...f, category: e.target.value })} options={Object.entries(categories).map(([value, l]) => ({ value, label: l }))} />
        <Input label="Pack size / unit" required placeholder="5 kg bag" value={f.unit} onChange={(e) => setF({ ...f, unit: e.target.value })} />
        <Input label="Price per pack (₹)" required type="number" min={1} step="0.01" value={f.price} onChange={(e) => setF({ ...f, price: e.target.value })} />
        <Input label="Packs in stock" required type="number" min={0} step={1} value={f.stock} onChange={(e) => setF({ ...f, stock: e.target.value })} />
        <Input label="Photo (optional)" type="file" accept="image/jpeg,image/png,image/webp" onChange={(e) => setPhoto(e.target.files?.[0] ?? null)} />
        <div className="sm:col-span-2"><Textarea label="Description" value={f.description} onChange={(e) => setF({ ...f, description: e.target.value })} /></div>
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} />Show to buyers</label>
        <div className="sm:col-span-2"><ErrorNotice error={act.error} /></div>
        <div className="flex gap-2 sm:col-span-2"><Button needsSignal type="submit" busy={act.busy}>Save product</Button><Button type="button" variant="ghost" onClick={onDone}>Close</Button></div>
      </form>
    </Card>
  );
}

function Selling() {
  const { data: me } = useMe();
  const qc = useQueryClient();
  const act = useAction();
  const info = useQuery({ queryKey: ["seller"], queryFn: () => api("/shop/seller") });
  const seller = info.data?.seller;
  const products = useQuery({ queryKey: ["seller-products"], queryFn: () => api("/shop/seller/products"), enabled: !!seller });
  const orders = useQuery({ queryKey: ["seller-orders"], queryFn: () => api("/shop/seller/orders"), enabled: !!seller, refetchInterval: 60_000 });
  const [editing, setEditing] = useState<any | "new" | null>(null);
  const [details, setDetails] = useState(false);
  const [f, setF] = useState({ business_name: "", phone: "", address: "", state: me?.profile.state ?? "", district: me?.profile.district ?? "", licence_no: "", gst_no: "" });
  useEffect(() => {
    if (seller) setF({ business_name: seller.business_name, phone: seller.phone, address: seller.address, state: seller.state, district: seller.district, licence_no: seller.licence_no ?? "", gst_no: seller.gst_no ?? "" });
  }, [seller?.id]);
  if (info.isLoading) return <Spinner />;
  const apply = (e: React.FormEvent) => {
    e.preventDefault();
    act.run(async () => {
      await api("/shop/seller", { method: "PUT", body: { ...f, licence_no: f.licence_no || null, gst_no: f.gst_no || null }, toast: { title: "Details sent" } });
      setDetails(false);
      qc.invalidateQueries({ queryKey: ["seller"] });
    });
  };
  const step = async (o: any, status: string) => {
    let note: string | null = null;
    if (status === "rejected" || status === "cancelled") {
      note = await promptToast({ title: "Tell the buyer why", confirmLabel: "Send" });
      if (!note?.trim()) return;
    }
    act.run(async () => {
      await api(`/shop/seller/orders/${o.id}/status`, { body: { status, note }, toast: { title: "Order updated" } });
      qc.invalidateQueries({ queryKey: ["seller-orders"] });
      qc.invalidateQueries({ queryKey: ["seller-products"] });
    });
  };
  const form = (
    <Card title={seller ? "Business details" : "Sell your farm inputs"}>
      <p className="mb-3 text-sm text-gray-600">An admin checks every seller before products appear. Seeds, fertilisers, organic inputs, tools and irrigation parts only: pesticides cannot be sold here.{seller ? " Changing these details sends your account for checking again." : ""}</p>
      <form onSubmit={apply} className="grid gap-3 sm:grid-cols-2">
        <Input label="Business name" required minLength={3} value={f.business_name} onChange={(e) => setF({ ...f, business_name: e.target.value })} />
        <Input label="Business phone" required type="tel" value={f.phone} onChange={(e) => setF({ ...f, phone: e.target.value })} />
        <Select label="State" required value={f.state} onChange={(e) => setF({ ...f, state: e.target.value })} options={INDIAN_STATES} placeholder="Choose" />
        <Input label="District" required value={f.district} onChange={(e) => setF({ ...f, district: e.target.value })} />
        <Input label="Seed / fertiliser dealer licence no. (if you have one)" value={f.licence_no} onChange={(e) => setF({ ...f, licence_no: e.target.value })} />
        <Input label="GST number (if registered)" value={f.gst_no} onChange={(e) => setF({ ...f, gst_no: e.target.value })} />
        <div className="sm:col-span-2"><Textarea label="Business address" required minLength={8} value={f.address} onChange={(e) => setF({ ...f, address: e.target.value })} /></div>
        <div className="sm:col-span-2"><ErrorNotice error={act.error} /></div>
        <Button needsSignal type="submit" busy={act.busy}>{seller ? "Save details" : "Apply to sell"}</Button>
      </form>
    </Card>
  );
  if (!seller) return form;
  return (
    <div className="space-y-4">
      {seller.status !== "approved" && (
        <Notice tone="warn" title={seller.status === "pending" ? "Waiting for approval" : `Your seller account is ${seller.status}`}>
          {seller.review_note ?? "An admin will check your details. You can add products once approved."}
        </Notice>
      )}
      <ErrorNotice error={act.error} />
      <h2 className="font-display text-xl text-[#14304a]">Orders to fulfil</h2>
      {!orders.data?.items.length ? <Empty title="No orders yet" /> : orders.data.items.map((o: any) => (
        <OrderCard key={o.id} o={o} seller>
          <div className="mt-3 flex flex-wrap gap-2">{(SELLER_STEPS[o.status] ?? []).map(([status, text]) => (
            <Button needsSignal key={status} variant={status === "rejected" || status === "cancelled" ? "secondary" : "primary"} busy={act.busy} onClick={() => step(o, status)}>{text}</Button>
          ))}</div>
        </OrderCard>
      ))}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="font-display text-xl text-[#14304a]">Your products</h2>
        <div className="flex gap-2">
          <Button variant="secondary" onClick={() => setDetails(!details)}>Business details</Button>
          {seller.status === "approved" && <Button needsSignal onClick={() => setEditing("new")}><Plus className="h-4 w-4" />Add product</Button>}
        </div>
      </div>
      {details && form}
      {editing && <ProductForm key={editing === "new" ? "new" : editing.id} categories={info.data.categories} product={editing === "new" ? null : editing}
        onDone={() => { setEditing(null); qc.invalidateQueries({ queryKey: ["seller-products"] }); }} />}
      {!products.data?.items.length ? <Empty title="No products listed" /> : (
        <Card><ul className="divide-y divide-gray-100">{products.data.items.map((p: any) => (
          <li key={p.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
            <span><strong>{p.title}</strong> · {money(p.price_paise)} per {p.unit} · {p.stock} in stock
              {p.removed_reason ? <span className="block text-xs text-red-700">Removed by admin: {p.removed_reason}</span> : !p.active && <span className="block text-xs text-gray-500">Hidden from buyers</span>}</span>
            {!p.removed_reason && seller.status === "approved" && <Button needsSignal variant="ghost" onClick={() => setEditing(p)}>Edit</Button>}
          </li>
        ))}</ul></Card>
      )}
    </div>
  );
}

export default function Shop() {
  const { data: me } = useMe();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as TabId) || "browse";
  const cart = useCart(me?.id ?? "me");
  const count = cart.lines.reduce((s, l) => s + l.quantity, 0);
  const go = (t: TabId) => setParams({ tab: t });
  return (
    <>
      <WriteHint />
      <PageHeader title="Buy inputs" subtitle="Seeds, fertilisers, tools and irrigation parts from checked sellers. Pay on delivery." />
      <Tabs<TabId> value={tab} onChange={go} tabs={[{ id: "browse", label: "Browse" }, { id: "cart", label: count ? `Cart (${count})` : "Cart" }, { id: "orders", label: "My orders" }, { id: "selling", label: "Sell" }]} />
      {tab === "browse" && <Browse cart={cart} />}
      {tab === "cart" && <Checkout cart={cart} onDone={() => go("orders")} />}
      {tab === "orders" && <Orders />}
      {tab === "selling" && <Selling />}
    </>
  );
}
