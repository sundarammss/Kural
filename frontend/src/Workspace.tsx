import { Voice } from "./Voice";
import { useState, useEffect } from "react";
import {
  QueryClient,
  QueryClientProvider,
  useMutation,
} from "@tanstack/react-query";
import { Link, useNavigate, useRouterState } from "@tanstack/react-router";
import {
  BookOpen,
  Store,
  Mic,
  LayoutGrid,
  Boxes,
  ChartNoAxesCombined,
  Users,
  ShieldCheck,
  LogOut,
  Clock3,
} from "lucide-react";
import { Button } from "./components/ui/button";
import { Brand, Modal, Problem } from "./shared";
import { api, useSession, type Session } from "./lib/api";
import { Counter } from "./Counter";
import { Records } from "./Records";

const links = [
  ["/", "Counter", LayoutGrid],
  ["/voice", "Voice", Mic],
  ["/inventory", "Inventory", Boxes],
  ["/credit", "Credit", BookOpen],
  ["/sales", "Sales", ChartNoAxesCombined],
  ["/employees", "Employees", Users],
  ["/audit", "Audit", ShieldCheck],
] as const;

function Workspace({ user, cache }: { user: Session; cache: QueryClient }) {
  const path = useRouterState({ select: (s) => s.location.pathname });
  const navigate = useNavigate();
  const [shift, setShift] = useState(false);
  const [setup, setSetup] = useState(false);
  const [exit, setExit] = useState<"end" | "logout" | null>(null);
  const emp = user.employee;
  const action = useMutation({
    mutationFn: (op: "start" | "end" | "logout") =>
      api(
        op === "start"
          ? "/shifts"
          : op === "end"
            ? "/shifts/current/end"
            : "/auth/logout",
        "POST",
      ),
    onSuccess: (_, op) => {
      setExit(null);
      if (op === "start") {
        setShift(true);
        return;
      }
      cache.clear();
      setShift(false);
      void navigate({ to: "/" });
      if (op === "logout") useSession.setState({ user: null });
    },
  });
  useEffect(() => {
    const t = setTimeout(
      () => useSession.setState({ user: null, expired: true }),
      Math.max(0, Date.parse(user.expires_at) - Date.now()),
    );
    return () => clearTimeout(t);
  }, [user]);
  if (!shift && setup)
    return (
      <main className="gate">
        <div>
          <Button variant="outline" onClick={() => setSetup(false)}>
            Back to check-in
          </Button>
          <Voice employee={emp.id} shift={false} />
        </div>
      </main>
    );
  if (!shift)
    return (
      <main className="gate">
        <section className="login stack">
          <Brand />
          <small>SHIFT CHECK-IN</small>
          <h1>Hello, {emp.username}</h1>
          <p className="row">
            <Store />
            {user.shop_name} · {emp.role.toLowerCase()}
          </p>
          <Problem error={action.error} />
          {!shift && (
            <Button variant="outline" onClick={() => setSetup(true)}>
              Voice profile
            </Button>
          )}
          <Button
            disabled={action.isPending}
            onClick={() => action.mutate("start")}
          >
            <Clock3 />
            Start shift
          </Button>
          <Button
            variant="outline"
            disabled={action.isPending}
            onClick={() => action.mutate("logout")}
          >
            Sign out
          </Button>
        </section>
      </main>
    );
  return (
    <>
      <header>
        <div className="top">
          <Brand />
          <span className="shop">
            <Store size={18} />
            {user.shop_name}
          </span>
          <nav>
            {links
              .filter(([to]) =>
                to === "/credit"
                  ? emp.role !== "CASHIER"
                  : emp.role === "OWNER" ||
                    !["/employees", "/audit"].includes(to),
              )
              .map(([to, label, Icon]) => (
                <Link
                  key={to}
                  to={to}
                  aria-current={path === to ? "page" : undefined}
                >
                  <Icon size={18} />
                  {label}
                </Link>
              ))}
          </nav>
          <button className="shift" onClick={() => setExit("end")}>
            <i />
            End shift
          </button>
          <button
            className="profile"
            aria-label="Sign out"
            onClick={() => setExit("logout")}
          >
            <b>{emp.username[0].toUpperCase()}</b>
            <span>
              {emp.username}
              <small>{emp.role.toLowerCase()}</small>
            </span>
            <LogOut size={17} />
          </button>
        </div>
      </header>
      <main className="workspace">
        <div hidden={path !== "/"}>
          <Counter active={path === "/"} canCredit={emp.role !== "CASHIER"} />
        </div>
        {path === "/voice" ? (
          <Voice employee={emp.id} shift />
        ) : (
          path !== "/" && <Records key={path} path={path} user={user} />
        )}
      </main>
      {exit && (
        <Modal
          title={exit === "end" ? "End shift?" : "Sign out?"}
          close={() => setExit(null)}
          locked={action.isPending}
        >
          <p>
            This closes your shift. Any unfinished bill will be left unpaid.
          </p>
          <Problem error={action.error} />
          <Button
            disabled={action.isPending}
            onClick={() => action.mutate(exit)}
          >
            Confirm {exit === "end" ? "end shift" : "sign out"}
          </Button>
        </Modal>
      )}
    </>
  );
}
export default function SignedIn({ user }: { user: Session }) {
  const [cache] = useState(
    () =>
      new QueryClient({
        defaultOptions: {
          queries: { retry: false, staleTime: 10000 },
          mutations: { retry: false },
        },
      }),
  );
  return (
    <QueryClientProvider client={cache}>
      <Workspace user={user} cache={cache} />
    </QueryClientProvider>
  );
}
