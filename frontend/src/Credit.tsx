import { useState } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Problem, Modal } from "./shared";
import { api, money, useData, when } from "./lib/api";

export type Account = { customer: string; due_paise: number };
export type Charge = Account & { amount_paise: number };
type Entry = {
  id: string;
  at: string;
  bill_id: string | null;
  delta_paise: number;
};
type Change = {
  customer: string;
  kind: "charge" | "repayment";
  amount_paise: number;
};

export function CreditReview({
  change,
  close,
  complete,
  continueVoice = false,
}: {
  continueVoice?: boolean;
  change: Change;
  close: () => void;
  complete: (balance: Account) => void;
}) {
  const [key] = useState(() => crypto.randomUUID());
  const cache = useQueryClient();
  const post = useMutation({
    mutationFn: () =>
      api<Account>("/credit", "POST", { ...change, confirm: true }, key),
    onSuccess: (account) => {
      void cache.invalidateQueries();
      complete(account);
    },
  });
  return (
    <Modal title="Verify ledger entry" locked={post.isPending} close={close}>
      <h2>{change.customer}</h2>
      <p>
        {change.kind === "charge" ? "Add to amount due" : "Record repayment"} ·{" "}
        <b>{money(change.amount_paise)}</b>
      </p>
      <p>
        This entry only changes the balance. For an itemized sale, choose Credit
        at checkout.
      </p>
      <Problem error={post.error} />
      <Button disabled={post.isPending} onClick={() => post.mutate()}>
        {post.isPending
          ? "Saving…"
          : continueVoice
            ? "Confirm & speak next"
            : "Confirm entry"}
      </Button>
    </Modal>
  );
}

export function Credit() {
  const [term, search] = useState("");
  const [customer, choose] = useState("");
  const [amount, setAmount] = useState("");
  const [change, review] = useState<Change | null>(null);
  const accounts = useData<{ accounts: Account[] }>("/credit");
  const details = useData<Account & { entries: Entry[] }>(
    "/credit?customer=" + encodeURIComponent(customer),
    !!customer,
  );
  const list = accounts.data?.accounts ?? [];
  const matches = list.filter((a) =>
    a.customer.toLowerCase().includes(term.trim().toLowerCase()),
  );
  function open(name: string) {
    choose(name);
    setAmount("");
    search("");
  }
  const valid = /^[0-9]{1,7}([.][0-9]{1,2})?$/.test(amount);
  const [whole, fraction = ""] = amount.split(".");
  const paise = valid
    ? Number(whole) * 100 + Number(fraction.padEnd(2, "0"))
    : 0;
  const due = details.data?.due_paise ?? 0;
  return (
    <>
      <div className="row spread">
        <h1>Credit ledger</h1>
        {customer && (
          <Button variant="outline" onClick={() => open("")}>
            All customers
          </Button>
        )}
      </div>
      <Problem error={accounts.error || details.error} />
      {!customer ? (
        <>
          <section className="summary">
            <p>Branch outstanding</p>
            <h1>{money(list.reduce((sum, a) => sum + a.due_paise, 0))}</h1>
            {list.filter((a) => a.due_paise > 0).length} customers with dues
          </section>
          <Input
            aria-label="Find customer"
            placeholder="Search or enter a new customer name"
            value={term}
            maxLength={80}
            onChange={(e) => search(e.target.value)}
          />
          {term.trim() &&
            !list.some(
              (a) => a.customer.toLowerCase() === term.trim().toLowerCase(),
            ) && (
              <Button variant="outline" onClick={() => open(term.trim())}>
                Open account for {term.trim()}
              </Button>
            )}
          {accounts.isPending
            ? "Loading accounts…"
            : !matches.length && (
                <p>
                  No matching accounts. Use a distinct label for customers who
                  share a name.
                </p>
              )}
          {matches.map((a) => (
            <article key={a.customer}>
              <b>{a.customer}</b>
              <div className="row">
                {money(a.due_paise)} due
                <Button variant="outline" onClick={() => open(a.customer)}>
                  View ledger
                </Button>
              </div>
            </article>
          ))}
        </>
      ) : (
        <>
          <section className="summary">
            <p>{customer} · Amount due</p>
            <h1>{details.data ? money(due) : "…"}</h1>
          </section>
          <label>
            Amount in rupees
            <Input
              inputMode="decimal"
              placeholder="0.00"
              value={amount}
              onChange={(e) => setAmount(e.target.value)}
            />
          </label>
          <div className="row">
            {(["repayment", "charge"] as const).map((kind) => (
              <Button
                key={kind}
                disabled={
                  !details.data ||
                  !paise ||
                  paise > 100000000 ||
                  (kind === "repayment" && paise > due)
                }
                variant={kind === "charge" ? "outline" : "default"}
                onClick={() => review({ customer, amount_paise: paise, kind })}
              >
                {kind === "charge" ? "Add charge" : "Record repayment"}
              </Button>
            ))}
          </div>
          {paise > due && (
            <small>Repayments cannot exceed the outstanding balance.</small>
          )}
          <h2>Ledger history</h2>
          {details.data?.entries.map((r) => (
            <article key={r.id}>
              <div>
                <b>
                  {r.bill_id
                    ? "Bill #" + r.bill_id.slice(0, 8)
                    : r.delta_paise > 0
                      ? "Charge"
                      : "Repayment"}
                </b>
                <p>{when(r.at)}</p>
              </div>
              <b>
                {r.delta_paise > 0 ? "+" : "−"}
                {money(Math.abs(r.delta_paise))}
              </b>
            </article>
          ))}
          {change && (
            <CreditReview
              change={change}
              close={() => review(null)}
              complete={() => {
                setAmount("");
                review(null);
              }}
            />
          )}
        </>
      )}
    </>
  );
}
