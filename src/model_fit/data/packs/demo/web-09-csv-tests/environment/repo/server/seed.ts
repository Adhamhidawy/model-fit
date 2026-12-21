// Fills a database with demo data. Deterministic: the same seed gives the same data.
// Usage: npm run seed -- [path] [invoiceCount]
import { mkdirSync } from "node:fs";
import { openDb, type Db } from "./db";
import { createCustomer } from "./repo/customers";
import { createInvoice, sendInvoice } from "./repo/invoices";
import { recordPayment } from "./repo/payments";
import { REGIONS } from "./lib/validation";
import { addDays } from "./lib/dates";

function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s * 1664525 + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

export function seed(db: Db, invoiceCount = 200, seedValue = 42) {
  const rand = rng(seedValue);
  const pick = <T>(xs: readonly T[]) => xs[Math.floor(rand() * xs.length)];
  const customers = Array.from({ length: Math.max(5, Math.ceil(invoiceCount / 20)) }, (_, i) =>
    createCustomer(db, {
      name: `${pick(["Acme", "Globex", "Initech", "Umbrella", "Hooli", "Vandelay", "Wonka"])} ${i + 1}`,
      email: `billing${i + 1}@example.com`,
      region: pick(REGIONS),
      tax_exempt: rand() < 0.1,
      terms_days: pick([15, 30, 60] as const),
    }),
  );
  for (let i = 0; i < invoiceCount; i++) {
    const c = pick(customers);
    const issue = addDays("2026-01-05", Math.floor(rand() * 300));
    const inv = createInvoice(db, {
      customer_id: c.id,
      issue_date: issue,
      lines: Array.from({ length: 1 + Math.floor(rand() * 4) }, (_, j) => ({
        description: `Service ${j + 1}`,
        quantity: 1 + Math.floor(rand() * 10),
        unit_price_cents: 500 + Math.floor(rand() * 50_000),
        tax_code: pick(["standard", "standard", "reduced", "exempt"] as const),
      })),
      discount: rand() < 0.2 ? { type: "percent", basis_points: pick([500, 1000, 1500]) } : { type: "none" },
    });
    if (rand() < 0.8) {
      const sent = sendInvoice(db, inv.id);
      const r = rand();
      if (r < 0.4) recordPayment(db, sent.id, { amount_cents: sent.balance_cents, paid_on: addDays(issue, 10), method: "card" });
      else if (r < 0.6) recordPayment(db, sent.id, { amount_cents: Math.floor(sent.balance_cents / 2), paid_on: addDays(issue, 20), method: "bank_transfer" });
    }
  }
}

if (import.meta.url === `file://${process.argv[1]}`) {
  const path = process.argv[2] ?? "data/ledgerly.db";
  if (path !== ":memory:") mkdirSync("data", { recursive: true });
  seed(openDb(path), Number(process.argv[3] ?? 200));
  console.log(`seeded ${path}`);
}
