import { create } from "zustand";
import { useQuery } from "@tanstack/react-query";
export type Employee = {
  id: string;
  username: string;
  role: "OWNER" | "MANAGER" | "CASHIER";
  active: boolean;
};
export type Session = {
  access_token: string;
  employee: Employee;
  shop_name: string;
  expires_at: string;
};
export type Product = {
  id: string;
  name: string;
  price_paise: number;
  category: string;
  aliases: string[];
  available: boolean;
};
export type Line = {
  product_id: string;
  quantity: number;
  name: string;
  price_paise: number;
  line_paise: number;
};
export type Bill = {
  id: string;
  items: Line[];
  version: number;
  subtotal_paise: number;
  discount_bp: number;
  discount_paise: number;
  tax_paise: number;
  total_paise: number;
  tender: string | null;
  customer?: string | null;
  confirmed_at: string | null;
  status: string;
};
export type Preview = Bill & { action_id: string; expires_at: string };
export type Stock = {
  id: string;
  name: string;
  unit: string;
  minimum: number;
  balance: number;
  low: boolean;
};
export type Audit = {
  id: string;
  employee_id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  timestamp: string;
  channel: string;
  outcome: string;
  reason: string;
};
export const useSession = create<{ user: Session | null; expired: boolean }>(
  () => ({ user: null, expired: false }),
);
export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}
export function money(value: number) {
  const digits = String(value).padStart(3, "0");
  return (
    "₹" +
    Number(digits.slice(0, -2)).toLocaleString("en-IN") +
    (digits.endsWith("00") ? "" : "." + digits.slice(-2))
  );
}
export const when = (iso: string) =>
  new Date(iso).toLocaleString("en-IN", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "Asia/Kolkata",
  });
export async function api<T>(
  path: string,
  method = "GET",
  body?: unknown,
  key?: string,
  headers?: Record<string, string>,
): Promise<T> {
  const token = useSession.getState().user?.access_token;
  const response = await fetch("/api/v1" + path, {
    method,
    signal: AbortSignal.timeout(body instanceof FormData ? 140000 : 15000),
    headers: {
      ...headers,
      ...(token ? { Authorization: "Bearer " + token } : {}),
      ...(body && !(body instanceof FormData)
        ? { "Content-Type": "application/json" }
        : {}),
      ...(key ? { "Idempotency-Key": key } : {}),
    },
    body:
      body instanceof FormData ? body : body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    if (
      response.status === 401 &&
      path !== "/auth/step-up" &&
      token &&
      token === useSession.getState().user?.access_token
    )
      useSession.setState({ user: null, expired: true });
    const data = await response.json().catch(() => null);
    throw new ApiError(
      data?.message || "Service unavailable. Try again.",
      response.status,
    );
  }
  if (response.status === 204) return undefined as T;
  if (path.endsWith("/reply")) return (await response.blob()) as T;
  if (path.endsWith("/invoice")) return (await response.text()) as T;
  return response.json();
}
export function useData<T>(path: string, enabled = true) {
  return useQuery({ queryKey: [path], queryFn: () => api<T>(path), enabled });
}
