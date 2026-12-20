import { useEffect, useRef, useState } from "react";
import { useQueryClient } from "@tanstack/react-query";
import {
  BookOpen,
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
import { VoiceOrder, SpokenReply } from "./Voice";
import { Dictation } from "./Dictation";
import { Food } from "./Food";

const methods = [
  ["Cash", Banknote],
  ["UPI", QrCode],
  ["Card", CreditCard],
] as const;
type Item = { product_id: string; quantity: number };
type Review = { preview: Preview; key: string; transcript?: string };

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
export function Counter({
  active,
  canCredit = false,
}: {
  active: boolean;
  canCredit?: boolean;
}) {
  const [customer, setCustomer] = useState("");
  const cache = useQueryClient();
  const products = useData<Product[]>("/products");
  const [category, setCategory] = useState("All");
  const [search, setSearch] = useState("");
  const [bill, setBill] = useState<Bill | null>(null);
  const [free, setFree] = useState(false);
  const VoicePanel = free ? Dictation : VoiceOrder;
  const speechProfile = useData<{ tts: boolean; max_seconds: number; stt_provider: string; tts_provider: string }>(
    "/me/voice-profile",
  );
  const [speak, setSpeak] = useState(false);
  const [voice, setVoice] = useState(false);
  const [turn, advance] = useState(0);
  const [notice, notify] = useState("");
  function nextCommand(message = "") {
    notify(message);
    advance((n) => n + 1);
    setVoice(true);
  }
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
        setCustomer("");
        setTender("Cash");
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
  function preview(
    draft: Bill,
    method: string,
    transcript?: string,
    account = customer,
  ) {
    void run(async () => {
      const p = await api<Preview>("/bills/" + draft.id + "/preview", "POST", {
        version: draft.version,
        tender: method,
        ...(method === "Credit" ? { customer: account.trim() } : {}),
      });
      setTender(method);
      setReview({ preview: p, key: crypto.randomUUID(), transcript });
    });
  }
  function confirm(order: Review, again = false) {
    void run(async () => {
      try {
        const result = await api<Bill>(
          "/actions/" + order.preview.action_id + "/confirm",
          "POST",
          { confirm: true },
          order.key,
        );
        if (again)
          nextCommand(
            "Sale recorded · " +
              money(result.total_paise) +
              " · " +
              result.tender,
          );
        else setCompleted(result);
        remember(undefined);
        setBill(null);
        setReview(null);
        setDrawer(false);
        setTender("Cash");
        setCustomer("");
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
        {canCredit && tender === "Credit" && (
          <label>
            Credit customer
            <input
              className="credit-name"
              placeholder="Unique customer name"
              maxLength={80}
              value={customer}
              onChange={(e) => setCustomer(e.target.value)}
            />
          </label>
        )}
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
          {canCredit && (
            <button
              aria-pressed={tender === "Credit"}
              onClick={() => setTender("Credit")}
            >
              <BookOpen size={18} />
              Credit
            </button>
          )}
        </div>
        <Button
          className="pay"
          disabled={!count || busy || (tender === "Credit" && !customer.trim())}
          onClick={() => bill && preview(bill, tender)}
        >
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
        <label
          style={{
            display: "flex",
            gap: 8,
            alignItems: "center",
            cursor: "pointer",
            minHeight: 40,
          }}
        >
          <input
            type="checkbox"
            role="switch"
            checked={free}
            onChange={(e) => setFree(e.target.checked)}
            style={{ accentColor: "#087766", width: 20, height: 20 }}
          />
          <b>Free mode</b> · Agent without speaker checks
        </label>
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
            onClick={() => nextCommand()}
            aria-label={free ? "Free mode voice order" : "Voice order"}
          >
            <Mic />
            Speak
          </Button>
        </div>
        <small>
          {free
            ? `Anyone near the mic can request actions with your permissions. Speak sends audio to ${speechProfile.data?.stt_provider ?? "the transcription service"} and the transcript to OpenRouter. Get consent first.`
            : `Speak starts the microphone and sends after a pause. Get consent for pyannoteAI, ${speechProfile.data?.stt_provider ?? "the transcription service"} and OpenRouter before starting.`}
        </small>
        {speechProfile.data?.tts && (
          <label style={{ display: "block", fontSize: "0.875rem" }}>
            <input
              type="checkbox"
              checked={speak}
              onChange={(e) => setSpeak(e.target.checked)}
            />{" "}
            Read replies aloud · Share result summaries with {speechProfile.data.tts_provider}
          </label>
        )}
        {voice && (
          <VoicePanel
            key={turn}
            next={nextCommand}
            notice={notice}
            seconds={speechProfile.data?.max_seconds ?? 20}
            speak={speak}
            bill={bill}
            previous={previous}
            accept={(draft, command, transcript, account) => {
              setBill(draft);
              remember(command);
              setVoice(false);
              if (mobile) setDrawer(true);
              if (account) {
                setCustomer(account);
                setTender("Credit");
                preview(draft, "Credit", transcript, account);
              } else if (tender !== "Credit" || customer.trim())
                preview(draft, tender, transcript);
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
          title={review.transcript ? "Verify voice bill" : "Review payment"}
          locked={busy || uncertain}
          close={() => setReview(null)}
        >
          {review.transcript && (
            <>
              <p>
                {free
                  ? "Free mode · Authorized · Speaker unchecked"
                  : "Verified · Authorized"}
              </p>
              {speak && previous && (
                <SpokenReply key={previous} command={previous} />
              )}
              <blockquote>{review.transcript}</blockquote>
              <p>Check the items and quantities before confirming.</p>
            </>
          )}
          {review.preview.customer ? (
            <p>
              Add <b>{money(review.preview.total_paise)}</b> to{" "}
              <b>{review.preview.customer}</b>’s credit ledger. Payment is due
              later.
            </p>
          ) : (
            <p>
              Record as <b>{review.preview.tender}</b> after collecting payment.
            </p>
          )}
          {review.preview.items.map((i) => (
            <div className="row spread" key={i.product_id}>
              {i.quantity} × {i.name}
              <b>{money(i.line_paise)}</b>
            </div>
          ))}
          <Totals bill={review.preview} />
          {review.transcript && bill && !uncertain && (
            <div className="methods">
              {methods.map(([name, Icon]) => (
                <button
                  key={name}
                  disabled={busy}
                  aria-pressed={review.preview.tender === name}
                  onClick={() => {
                    if (name !== review.preview.tender)
                      preview(bill, name, review.transcript);
                  }}
                >
                  <Icon size={18} />
                  {name}
                </button>
              ))}
            </div>
          )}
          <Problem error={error} />
          {uncertain && (
            <p>
              Payment record uncertain. Retry this same request without
              collecting payment again.
            </p>
          )}
          {review.transcript && !uncertain && (
            <Button disabled={busy} onClick={() => confirm(review, true)}>
              Confirm &amp; speak next
            </Button>
          )}
          <Button
            variant={review.transcript ? "outline" : "default"}
            disabled={busy}
            onClick={() => confirm(review)}
          >
            {busy
              ? "Confirming…"
              : uncertain
                ? "Retry confirmation"
                : review.preview.customer
                  ? "Confirm credit sale"
                  : "Confirm bill"}
          </Button>
          {review.transcript && !uncertain && (
            <Button
              variant="outline"
              disabled={busy}
              onClick={() => setReview(null)}
            >
              Edit bill
            </Button>
          )}
        </Modal>
      )}
      {completed && (
        <Modal title="Sale recorded" close={() => setCompleted(null)}>
          <CheckCircle2 color="teal" size={42} />
          <h1>
            {money(completed.total_paise)} · {completed.tender}
          </h1>
          {completed.customer && <p>Added to {completed.customer}’s ledger</p>}
          <Invoice id={completed.id} />
          <Button onClick={() => setCompleted(null)}>New order</Button>
        </Modal>
      )}
    </div>
  );
}
