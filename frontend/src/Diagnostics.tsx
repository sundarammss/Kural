import { money } from "./lib/api";
export type Performance = { name: string; units: number; gross_paise: number };
export type Summary = {
  total_paise: number;
  bill_count: number;
  average_paise: number;
  credit_paise: number;
  products: Performance[];
};
export function Diagnostics({ data }: { data: Summary }) {
  const max = data.products[0]?.units || 1;
  return (
    <div className="stack">
      <div className="metrics">
        <div>
          Average bill<b>{money(data.average_paise)}</b>
        </div>
        <div>
          Paid sales<b>{money(data.total_paise - data.credit_paise)}</b>
        </div>
        <div>
          Sold on credit<b>{money(data.credit_paise)}</b>
        </div>
      </div>
      <h2>Items sold today</h2>
      {!data.products.length ? (
        <p>No sales yet in this scope.</p>
      ) : (
        <small>Ranked by quantity · before discounts and tax</small>
      )}
      {data.products.map((p) => (
        <div key={p.name} className="performance">
          <div className="row spread">
            <b>{p.name}</b>
            <span>
              {p.units} sold · {money(p.gross_paise)}
            </span>
          </div>
          <progress
            aria-label={p.name + " units sold"}
            max={max}
            value={p.units}
          />
        </div>
      ))}
    </div>
  );
}
