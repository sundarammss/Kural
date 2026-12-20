import { lazy, Suspense, useState } from "react";
import { useForm } from "@tanstack/react-form";
import { z } from "zod/mini";
import { ArrowRight } from "lucide-react";
import { Button } from "./components/ui/button";
import { Input } from "./components/ui/input";
import { Brand, Problem } from "./shared";
import { api, useSession, type Session } from "./lib/api";
import { Food } from "./Food";

const SignedIn = lazy(() => import("./Workspace"));

function Login() {
  const expired = useSession((s) => s.expired);
  const [error, setError] = useState<Error | null>(null);
  const form = useForm({
    defaultValues: { shop_code: "kural", username: "", password: "" },
    onSubmit: async ({ value }) => {
      setError(null);
      const result = z
        .object({
          shop_code: z.string().check(z.trim(), z.minLength(2)),
          username: z.string().check(z.trim(), z.minLength(2)),
          password: z.string().check(z.minLength(1)),
        })
        .safeParse(value);
      if (!result.success) {
        setError(
          new Error("Enter your shop code, employee username and password."),
        );
        return;
      }
      try {
        const session = await api<Session>("/auth/login", "POST", result.data);
        useSession.setState({
          user: session,
          expired: false,
        });
      } catch (e) {
        setError(e as Error);
      }
    },
  });
  return (
    <main className="gate">
      <section className="login">
        <Brand />
        <div className="welcome">
          <div>
            <small>SHOP COUNTER</small>
            <h1>Welcome back</h1>
          </div>
          <Food name="Tea" />
        </div>
        {expired && <p role="status">Session ended. Please sign in again.</p>}
        <form
          className="stack"
          onSubmit={(e) => {
            e.preventDefault();
            void form.handleSubmit();
          }}
        >
          {(["shop_code", "username", "password"] as const).map((name) => (
            <form.Field name={name} key={name}>
              {(field) => (
                <label>
                  {
                    {
                      shop_code: "Shop code",
                      username: "Employee username",
                      password: "Password",
                    }[name]
                  }
                  <Input
                    name={name}
                    autoComplete={
                      name === "password"
                        ? "current-password"
                        : name === "username"
                          ? "username"
                          : "organization"
                    }
                    type={name === "password" ? "password" : "text"}
                    value={field.state.value}
                    onChange={(e) => field.handleChange(e.target.value)}
                    required
                  />
                </label>
              )}
            </form.Field>
          ))}
          <Problem error={error} />
          <form.Subscribe selector={(s) => s.isSubmitting}>
            {(busy) => (
              <Button type="submit" disabled={busy}>
                {busy ? "Signing in…" : "Sign in"}
                <ArrowRight />
              </Button>
            )}
          </form.Subscribe>
        </form>
      </section>
    </main>
  );
}
export default function App() {
  const user = useSession((s) => s.user);
  return user ? (
    <Suspense fallback={<p role="status">Opening counter…</p>}>
      <SignedIn key={user.employee.id} user={user} />
    </Suspense>
  ) : (
    <Login />
  );
}
