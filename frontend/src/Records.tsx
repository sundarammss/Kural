import { useState, type FormEvent } from "react";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { tableFeatures, useTable } from "@tanstack/react-table";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Problem, Invoice, Modal } from "./shared";
import {
  api,
  money,
  when,
  useData,
  type Session,
  type Stock,
  type Employee,
  type Bill,
  type Audit,
} from "./lib/api";
import { Credit } from "./Credit";
import { Diagnostics, type Summary } from "./Diagnostics";
const features = tableFeatures({});
const columns = [
  { accessorKey: "name" },
  { accessorKey: "balance" },
  { accessorKey: "minimum" },
];
function Inventory() {
  const [term, setTerm] = useState("");
  const [low, setLow] = useState(false);
  const data = useData<Stock[]>("/inventory");
  const rows =
    data.data?.filter(
      (i) =>
        i.name.toLowerCase().includes(term.toLowerCase()) && (!low || i.low),
    ) ?? [];
  const table = useTable({ features, columns, data: rows });
  return (
    <>
      <h1>Inventory</h1>
      <div className="row">
        <Input
          aria-label="Search ingredients"
          placeholder="Search ingredients"
          value={term}
          onChange={(e) => setTerm(e.target.value)}
        />
        <Button
          variant="outline"
          aria-pressed={low}
          onClick={() => setLow(!low)}
        >
          Low stock
        </Button>
      </div>
      <Problem error={data.error} />
      {data.isPending ? (
        "Loading stock…"
      ) : (
        <table>
          <thead>
            <tr>
              <th>Ingredient</th>
              <th>Available</th>
              <th>Minimum</th>
            </tr>
          </thead>
          <tbody>
            {table.getRowModel().rows.map(({ original: i }) => (
              <tr key={i.id}>
                <td>
                  {i.name} {i.low && <small className="warn">Low</small>}
                </td>
                <td>
                  {i.balance} {i.unit}
                </td>
                <td>
                  {i.minimum} {i.unit}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {data.data && !rows.length && <p>No matching ingredients.</p>}
    </>
  );
}
function Employees() {
  const cache = useQueryClient();
  const data = useData<Employee[]>("/employees");
  const [open, setOpen] = useState(false);
  const add = useMutation({
    gcTime: 0,
    mutationFn: (body: Record<string, FormDataEntryValue>) =>
      api("/employees", "POST", { ...body, confirm: true }),
    onSuccess: () => {
      setOpen(false);
      void cache.invalidateQueries();
    },
  });
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    add.mutate(Object.fromEntries(new FormData(e.currentTarget)));
  }
  return (
    <>
      <div className="row spread">
        <h1>Employees</h1>
        <Button
          onClick={() => {
            setOpen(true);
            add.reset();
          }}
        >
          Add employee
        </Button>
      </div>
      <Problem error={data.error} />
      {data.isPending && "Loading employees…"}
      {data.data?.map((e) => (
        <article key={e.id}>
          <b>{e.username}</b>
          <span>
            {e.role} · {e.active ? "Active" : "Inactive"}
          </span>
        </article>
      ))}
      {open && (
        <Modal
          title="Add employee"
          close={() => setOpen(false)}
          locked={add.isPending}
        >
          <form onSubmit={submit} className="stack">
            <label>
              Username
              <Input
                required
                minLength={2}
                name="username"
                pattern={String.raw`[A-Za-z0-9_\-]{2,48}`}
              />
            </label>
            <label>
              Password
              <Input
                type="password"
                required
                minLength={10}
                maxLength={128}
                autoComplete="new-password"
                name="password"
              />
            </label>
            <label>
              Role
              <select name="role">
                <option>CASHIER</option>
                <option>MANAGER</option>
                <option>OWNER</option>
              </select>
            </label>
            <Problem error={add.error} />
            <Button disabled={add.isPending} type="submit">
              Confirm employee
            </Button>
          </form>
        </Modal>
      )}
    </>
  );
}
function Sales({ user }: { user: Session }) {
  const report = useData<Summary>("/reports/sales");
  const data = useData<Bill[]>("/bills");
  return (
    <>
      <h1>Sales</h1>
      <Problem error={report.error || data.error} />
      {report.isPending && "Loading sales…"}
      {report.data && (
        <section className="summary">
          <p>
            Today ·{" "}
            {
              { OWNER: "Whole shop", MANAGER: "Branch", CASHIER: "My shift" }[
                user.employee.role
              ]
            }
          </p>
          <h1>{money(report.data.total_paise)}</h1>
          {report.data.bill_count} bills
        </section>
      )}
      {report.data && <Diagnostics data={report.data} />}
      <h2>Recent receipts</h2>
      {data.data?.length === 0 && "No confirmed bills."}
      {data.data?.map((b) => (
        <article key={b.id}>
          <div>
            <b>
              {money(b.total_paise)} · {b.tender}
            </b>
            <p>{when(b.confirmed_at!)}</p>
          </div>
          <Invoice id={b.id} />
        </article>
      ))}
    </>
  );
}
function AuditLog() {
  const data = useData<Audit[]>("/audit");
  const employees = useData<Employee[]>("/employees", !!data.data);
  return (
    <>
      <h1>Audit log</h1>
      <Problem error={data.error} />
      {data.isPending && "Loading decisions…"}
      {data.data?.map((r) => (
        <article key={r.id}>
          <div>
            <b>{r.action}</b> ·{" "}
            {employees.data?.find((e) => e.id === r.employee_id)?.username ??
              r.employee_id.slice(0, 8)}
            <p>
              {r.resource_type} #{r.resource_id.slice(0, 8)} · {r.channel} ·{" "}
              {when(r.timestamp)}
            </p>
            <p>{r.reason}</p>
          </div>
          <small className={r.outcome === "ALLOW" ? "pill" : "warn"}>
            {r.outcome}
          </small>
        </article>
      ))}
    </>
  );
}
export function Records({ path, user }: { path: string; user: Session }) {
  return (
    <section className="records stack">
      {path === "/inventory" ? (
        <Inventory />
      ) : path === "/credit" ? (
        <Credit />
      ) : path === "/sales" ? (
        <Sales user={user} />
      ) : path === "/employees" ? (
        <Employees />
      ) : path === "/audit" ? (
        <AuditLog />
      ) : (
        "Page unavailable"
      )}
    </section>
  );
}
