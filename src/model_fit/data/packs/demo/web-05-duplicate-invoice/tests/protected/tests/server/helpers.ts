import request from "supertest";
import { createApp } from "../../server/app";
import { openDb, type Db } from "../../server/db";

export function setup() {
  const db: Db = openDb(":memory:");
  const app = createApp(db);
  return { db, api: request(app) };
}

export async function makeCustomer(
  api: ReturnType<typeof request>,
  overrides: Partial<{ name: string; email: string; region: string; tax_exempt: boolean; terms_days: number }> = {},
) {
  const res = await api
    .post("/api/customers")
    .send({ name: "Acme", email: `ap-${Math.random().toString(36).slice(2)}@acme.test`, region: "US-CA", ...overrides })
    .expect(201);
  return res.body as { id: number; region: string; terms_days: number };
}

export async function makeInvoice(
  api: ReturnType<typeof request>,
  customerId: number,
  overrides: Record<string, unknown> = {},
) {
  const res = await api
    .post("/api/invoices")
    .send({
      customer_id: customerId,
      issue_date: "2026-03-01",
      lines: [{ description: "Consulting", quantity: 2, unit_price_cents: 10_000 }],
      ...overrides,
    })
    .expect(201);
  return res.body;
}
