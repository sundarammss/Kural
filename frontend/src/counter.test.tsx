import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import App from "./App";
import { Counter } from "./Counter";
import { money, useSession } from "./lib/api";

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({
    matches: false,
    addEventListener() {},
    removeEventListener() {},
  }));
  HTMLDialogElement.prototype.showModal = function () {
    this.open = true;
  };
  HTMLDialogElement.prototype.close = function () {
    this.open = false;
  };
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  useSession.setState({ user: null, expired: false });
});
it("formats integer paise without dropping precision", () => {
  expect(money(1)).toBe("₹0.01");
  expect(money(7400)).toBe("₹74");
  expect(money(12345678)).toBe("₹1,23,456.78");
});
it("keeps sign-in visible and reports rejected credentials", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      Response.json({ message: "Invalid credentials" }, { status: 401 }),
    ),
  );
  const user = userEvent.setup();
  render(<App />);
  await user.type(screen.getByLabelText("Employee username"), "bad");
  await user.type(screen.getByLabelText("Password"), "wrong-password");
  await user.click(screen.getByText("Sign in"));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Invalid credentials",
  );
  expect(useSession.getState().user).toBeNull();
});
it("updates a basket, keeps the denied draft and retries a lost response with the same key", async () => {
  const user = userEvent.setup();
  const keys: string[] = [];
  const product = {
    id: "p",
    price_paise: 1200,
    name: "Tea",
    category: "Drinks",
    aliases: ["chai"],
    available: true,
  };
  const bill = (quantity: number) => ({
    id: "bill",
    version: quantity,
    items: [
      { ...product, product_id: "p", quantity, line_paise: quantity * 1200 },
    ],
    discount_bp: 0,
    discount_paise: 0,
    tax_paise: 0,
    total_paise: quantity * 1200,
    subtotal_paise: quantity * 1200,
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (path: string, options: RequestInit) => {
      if (path.endsWith("/products")) return Response.json([product]);
      if (path.endsWith("/bills")) return Response.json(bill(1));
      if (path.endsWith("/bill")) {
        const update = JSON.parse(String(options.body));
        if (update.discount_bp > 500)
          return Response.json({ message: "Access denied" }, { status: 403 });
        return Response.json(bill(update.items[0].quantity));
      }
      if (path.endsWith("/preview"))
        return Response.json({
          ...bill(2),
          action_id: "action",
          tender: "Cash",
        });
      if (path.endsWith("/confirm")) {
        keys.push(new Headers(options.headers).get("Idempotency-Key")!);
        if (keys.length === 1) throw new Error("Offline");
        return Response.json({
          ...bill(2),
          tender: "Cash",
          status: "CONFIRMED",
        });
      }
      throw new Error(path);
    }),
  );
  const cache = new QueryClient();
  cache.setQueryData(["/inventory"], []);
  render(
    <QueryClientProvider client={cache}>
      <Counter active />
    </QueryClientProvider>,
  );
  await user.click(await screen.findByLabelText("Add Tea"));
  await user.click(await screen.findByLabelText("Increase Tea"));
  await screen.findByText("₹24", { selector: "strong" });
  const input = screen.getByLabelText("Discount %");
  await user.clear(input);
  await user.type(input, "7");
  await user.click(screen.getByText("Apply"));
  expect((await screen.findByRole("alert")).textContent).toContain(
    "Access denied",
  );
  await user.click(screen.getByText("Review bill"));
  expect(keys).toHaveLength(0);
  await user.click(await screen.findByText("Confirm bill"));
  await user.click(await screen.findByText("Retry confirmation"));
  await screen.findByText("Sale recorded");
  expect(keys[0]).toBeTruthy();
  expect(keys[0]).toBe(keys[1]);
  await waitFor(() =>
    expect(cache.getQueryState(["/inventory"])?.isInvalidated).toBe(true),
  );
});
