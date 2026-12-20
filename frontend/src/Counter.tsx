import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  Mic,
  Banknote,
  CreditCard,
  QrCode,
  Minus,
  Plus,
  Search,
  Trash2,
  ReceiptText,
  ShoppingBasket,
  ArrowRight,
  CheckCircle2,
  RefreshCw,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { useIsMobile } from "./hooks/use-mobile";
import {
  api,
  ApiError,
  money,
  useData,
  type Bill,
  type Preview,
  type Product,
} from "./lib/api";
import { Modal, Problem, Invoice } from "./shared";
import { VoiceOrder } from "./Voice";
import { Food } from "./Food";

const methods = [
  ["Cash", Banknote],
  ["UPI", QrCode],
  ["Card", CreditCard],
] as const;
type Item = { product_id: string; quantity: number };
type Review = { preview: Preview; key: string };

function Totals({ bill }: { bill: Bill | null }) {
  return (
    <div className="totals">
      <div>
        Subtotal<span>{money(bill?.subtotal_paise ?? 0)}</span>
      </div>
      <div>
        Discount<span>− {money(bill?.discount_paise ?? 0)}</span>
      </div>
      <div>
        Tax<span>{money(bill?.tax_paise ?? 0)}</span>
      </div>
      <div>
        Total<strong>{money(bill?.total_paise ?? 0)}</strong>
      </div>
    </div>
  );
}
export function Counter({ active }: { active: boolean }) {
  const cache = useQueryClient();
  const products = useData<Product[]>("/products");
  const [category, setCategory] = useState("All");
  const [search, setSearch] = useState("");
  const [bill, setBill] = useState<Bill | null>(null);
  const [voice, setVoice] = useState(false);
  const [previous, remember] = useState<string>();
  const [review, setReview] = useState<Review | null>(null);
  const [uncertain, setUncertain] = useState(false);
  const [completed, setCompleted] = useState<Bill | null>(null);
  const [tender, setTender] = useState("Cash");
  const [drawer, setDrawer] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<Error | null>(null);
  const lock = useRef(false);
  const mobile = useIsMobile();
  const discountInput = useRef<HTMLInputElement>(null);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    function shortcut(e: KeyboardEvent) {
      if (
        !active ||
        document.querySelector("dialog[open]") ||
        /INPUT|SELECT|TEXTAREA/.test((e.target as HTMLElement).tagName)
      )
        return;
      if (e.key === "/") {
        e.preventDefault();
        input.current?.focus();
      }
    }
    window.addEventListener("keydown", shortcut);
    return () => window.removeEventListener("keydown", shortcut);
  }, [active]);
  async function run(fn: () => Promise<void>) {
    if (lock.current) return;
    lock.current = true;
    setBusy(true);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e as Error);
    } finally {
      lock.current = false;
      setBusy(false);
    }
  }
  const lines = bill?.items ?? [];
  const count = lines.reduce((n, i) => n + i.quantity, 0);
  function save(items: Item[], discount = bill?.discount_bp ?? 0) {
    return run(async () => {
      if (!items.length && bill) {
        await api("/bills/" + bill.id + "?version=" + bill.version, "DELETE");
        remember(undefined);
        setBill(null);
        setDrawer(false);
        return;
      }
      const body = {
        items: items.map(({ product_id, quantity }) => ({
          product_id,
          quantity,
        })),
        discount_bp: discount,
      };
      setBill(
        bill
          ? await api<Bill>("/bills/" + bill.id, "PATCH", {
              ...body,
              version: bill.version,
            })
          : await api<Bill>("/bills", "POST", body),
      );
      remember(undefined);
    });
  }
  function change(id: string, by: number) {
    const updated = lines
      .map((i) => ({
        product_id: i.product_id,
        quantity: i.quantity + (i.product_id === id ? by : 0),
      }))
      .filter((i) => i.quantity > 0);
    if (!lines.some((i) => i.product_id === id))
      updated.push({ product_id: id, quantity: 1 });
    void save(updated);
  }
  function preview() {
    if (!bill) return;
    void run(async () => {
      const p = await api<Preview>("/bills/" + bill.id + "/preview", "POST", {
        version: bill.version,
        tender,
      });
      setReview({ preview: p, key: crypto.randomUUID() });
    });
  }
  function confirm(order: Review) {
    void run(async () => {
      try {
        const result = await api<Bill>(
          "/actions/" + order.preview.action_id + "/confirm",
          "POST",
          { confirm: true },
          order.key,
        );
        setCompleted(result);
        remember(undefined);
        setBill(null);
        setReview(null);
        setDrawer(false);
        setTender("Cash");
        setUncertain(false);
        void cache.invalidateQueries();
      } catch (e) {
        if (e instanceof ApiError && e.status < 500) {
          setReview(null);
          setUncertain(false);
        } else setUncertain(true);
        throw e;
      }
    });
  }
  const list = products.data ?? [];
  const choices = ["All", ...new Set(list.map((i) => i.category))];
  const filtered = list.filter(
    (i) =>
      (category === "All" || category === i.category) &&
      [i.name, ...i.aliases].some((s) =>
        s.toLowerCase().includes(search.trim().toLowerCase()),
      ),
  );
  const panel = (
    <div className="bill">
      <div className="row spread billhead">
        <h2 className="row">
          <ReceiptText />
          Current bill
        </h2>
        <span className="pill">
          {count} {count === 1 ? "item" : "items"}
        </span>
      </div>
      <div className="lines">
        {!count && (
          <div className="empty">
            <ShoppingBasket size={38} />
            <b>Your bill is empty</b>
            <p>Select a product to add it here.</p>
          </div>
        )}
        {lines.map((i) => (
          <div className="line" key={i.product_id}>
            <div>
              <b>{i.name}</b>
              <p>{money(i.price_paise)} each</p>
            </div>
            <div className="step">
              <button
                disabled={busy}
                aria-label={"Decrease " + i.name}
                onClick={() => change(i.product_id, -1)}
              >
                {i.quantity === 1 ? <Trash2 /> : <Minus />}
              </button>
              <span>{i.quantity}</span>
              <button
                disabled={busy}
                aria-label={"Increase " + i.name}
                onClick={() => change(i.product_id, 1)}
              >
                <Plus />
              </button>
            </div>
            <b>{money(i.line_paise)}</b>
          </div>
        ))}
      </div>
      <div className="billfoot stack">
        {error && !review && (
          <>
            <Problem error={error} />
            {bill && (
              <Button
                variant="outline"
                disabled={busy}
                onClick={() =>
                  void run(async () => {
                    const fresh = await api<Bill>("/bills/" + bill.id);
                    setBill(fresh.status === "DRAFT" ? fresh : null);
                    void products.refetch();
                  })
                }
              >
                <RefreshCw />
                Reload bill
              </Button>
            )}
          </>
        )}
        {bill && (
          <div className="row spread">
            <label htmlFor="discount">Discount %</label>
            <div className="row">
              <input
                key={bill.version}
                id="discount"
                ref={discountInput}
                type="number"
                min="0"
                max="15"
                step="0.01"
                defaultValue={bill.discount_bp / 100}
                form="discount-form"
                required
              />
              <form
                id="discount-form"
                onSubmit={(e) => {
                  e.preventDefault();
                  const field = discountInput.current!;
                  if (
                    !/^(?:[0-9]+(?:\.[0-9]{0,2})?|\.[0-9]{1,2})$/.test(
                      field.value,
                    )
                  ) {
                    setError(
                      new Error(
                        "Enter a discount with up to two decimal places.",
                      ),
                    );
                    return;
                  }
                  const [whole, decimal = ""] = field.value.split(".");
                  field.value = String(bill.discount_bp / 100);
                  void save(
                    lines,
                    Number(whole) * 100 + Number(decimal.padEnd(2, "0")),
                  );
                }}
              >
                <Button type="submit" variant="outline" disabled={busy}>
                  Apply
                </Button>
              </form>
            </div>
          </div>
        )}
        <Totals bill={bill} />
        <div className="methods">
          {methods.map(([name, Icon]) => (
            <button
              key={name}
              aria-pressed={tender === name}
              onClick={() => setTender(name)}
            >
              <Icon size={18} />
              {name}
            </button>
          ))}
        </div>
        <Button className="pay" disabled={!count || busy} onClick={preview}>
          Review bill <ArrowRight />
        </Button>
      </div>
    </div>
  );
  return (
    <div className="counter">
      <section className="menu">
        <div className="row spread heading">
          <h1>Point of sale</h1>
          <span role="status">
            {busy
              ? "Updating…"
              : count
                ? count +
                  (count === 1 ? " item · " : " items · ") +
                  money(bill!.total_paise)
                : "New order"}
          </span>
        </div>
        <div className="order-tools">
          <label className="search">
            <Search size={20} />
            <input
              ref={input}
              placeholder="Search products or aliases"
              aria-label="Search products"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Escape") setSearch("");
              }}
            />
            <kbd>/</kbd>
          </label>
          <Button
            disabled={busy}
            onClick={() => setVoice(true)}
            aria-label="Voice order"
          >
            <Mic />
            Speak
          </Button>
        </div>
        {voice && (
          <VoiceOrder
            bill={bill}
            previous={previous}
            accept={(draft, command) => {
              setBill(draft);
              remember(command);
              setError(null);
            }}
            close={() => {
              setVoice(false);
              if (mobile && bill) setDrawer(true);
            }}
          />
        )}
        <div className="categories">
          {choices.map((c) => (
            <button
              key={c}
              aria-pressed={category === c}
              onClick={() => setCategory(c)}
            >
              {c}
            </button>
          ))}
        </div>
        {products.isPending && <p>Loading products…</p>}
        <Problem error={products.error} />
        {products.error && (
          <Button onClick={() => void products.refetch()}>Retry</Button>
        )}
        {!products.isPending && !products.error && !filtered.length && (
          <p>No matching products.</p>
        )}
        <div className="products">
          {filtered.map((p) => {
            const qty = lines.find((i) => i.product_id === p.id)?.quantity;
            return (
              <button
                className="product"
                aria-label={"Add " + p.name}
                key={p.id}
                disabled={!p.available || busy}
                onClick={() => change(p.id, 1)}
              >
                <Food name={p.name} />
                {qty && <span className="quantity">{qty}</span>}
                <strong>{p.name}</strong>
                <div className="row spread">
                  <span>
                    {p.available ? money(p.price_paise) : "Unavailable"}
                  </span>
                  <Plus size={19} />
                </div>
              </button>
            );
          })}
        </div>
      </section>
      {!mobile ? (
        <aside>{panel}</aside>
      ) : (
        <>
          {error && !drawer && <Problem error={error} />}
          <Button className="mobile-total" onClick={() => setDrawer(true)}>
            View bill · {count} <span>{money(bill?.total_paise ?? 0)}</span>
          </Button>
          {drawer && !review && (
            <Modal title="Order" close={() => setDrawer(false)}>
              {panel}
            </Modal>
          )}
        </>
      )}
      {review && (
        <Modal
          title="Review payment"
          locked={busy || uncertain}
          close={() => setReview(null)}
        >
          <p>
            Record as <b>{review.preview.tender}</b> after collecting payment.
          </p>
          {review.preview.items.map((i) => (
            <div className="row spread" key={i.product_id}>
              {i.quantity} × {i.name}
              <b>{money(i.line_paise)}</b>
            </div>
          ))}
          <Totals bill={review.preview} />
          <Problem error={error} />
          {uncertain && (
            <p>
              Payment record uncertain. Retry this same request without
              collecting payment again.
            </p>
          )}
          <Button disabled={busy} onClick={() => confirm(review)}>
            {busy
              ? "Confirming…"
              : uncertain
                ? "Retry confirmation"
                : "Confirm bill"}
          </Button>
        </Modal>
      )}
      {completed && (
        <Modal title="Sale recorded" close={() => setCompleted(null)}>
          <CheckCircle2 color="teal" size={42} />
          <h1>
            {money(completed.total_paise)} · {completed.tender}
          </h1>
          <Invoice id={completed.id} />
          <Button onClick={() => setCompleted(null)}>New order</Button>
        </Modal>
      )}
    </div>
  );
}
