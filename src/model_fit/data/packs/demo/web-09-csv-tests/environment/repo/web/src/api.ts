import type { Discount, TaxCode } from "./lib/totals";

export interface Customer {
  id: number;
  name: string;
  email: string;
  region: string;
  tax_exempt: boolean;
  terms_days: number;
}

export interface InvoiceSummary {
  id: number;
  number: string | null;
  status: string;
  customer_id: number;
  customer_name: string;
  issue_date: string;
  due_date: string;
  total_cents: number;
  balance_cents: number;
}

export interface Page<T> {
  items: T[];
  page: number;
  pageSize: number;
  total: number;
}

export interface DraftLine {
  description: string;
  quantity: number;
  unit_price_cents: number;
  tax_code: TaxCode;
}

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new ApiError(res.status, body.error ?? res.statusText);
  }
  return res.json() as Promise<T>;
}

const qs = (params: Record<string, string | number | undefined>) => {
  const entries = Object.entries(params).filter(([, v]) => v !== undefined && v !== "");
  return entries.length ? `?${new URLSearchParams(entries.map(([k, v]) => [k, String(v)]))}` : "";
};

export const api = {
  searchCustomers: (q: string, page = 1) => call<Page<Customer>>(`/customers${qs({ q, page, pageSize: 10 })}`),
  listInvoices: (filter: { status?: string; page?: number }) =>
    call<Page<InvoiceSummary>>(`/invoices${qs({ status: filter.status, page: filter.page ?? 1 })}`),
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  getInvoice: (id: number) => call<any>(`/invoices/${id}`),
  createInvoice: (body: { customer_id: number; issue_date: string; lines: DraftLine[]; discount: Discount; notes?: string }) =>
    call<{ id: number }>("/invoices", { method: "POST", body: JSON.stringify(body) }),
  sendInvoice: (id: number) => call(`/invoices/${id}/send`, { method: "POST" }),
  voidInvoice: (id: number) => call(`/invoices/${id}/void`, { method: "POST" }),
  recordPayment: (id: number, body: { amount_cents: number; paid_on: string; method: string }) =>
    call(`/invoices/${id}/payments`, { method: "POST", body: JSON.stringify(body) }),
  aging: (asOf?: string) =>
    call<{ as_of: string; buckets: { label: string; count: number; balance_cents: number }[] }>(`/reports/aging${qs({ as_of: asOf })}`),
};
