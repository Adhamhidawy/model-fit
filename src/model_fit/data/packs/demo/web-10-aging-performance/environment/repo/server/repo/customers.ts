import type { Db } from "../db";
import { conflict, notFound } from "../lib/errors";

export interface Customer {
  id: number;
  name: string;
  email: string;
  region: string;
  tax_exempt: boolean;
  terms_days: number;
  created_at: string;
}

type Row = Omit<Customer, "tax_exempt"> & { tax_exempt: number };

const fromRow = (r: Row): Customer => ({ ...r, tax_exempt: r.tax_exempt === 1 });

export function getCustomer(db: Db, id: number): Customer {
  const row = db.prepare("SELECT * FROM customers WHERE id = ?").get(id) as Row | undefined;
  if (!row) throw notFound("customer");
  return fromRow(row);
}

export function createCustomer(
  db: Db,
  c: { name: string; email: string; region: string; tax_exempt: boolean; terms_days: number },
): Customer {
  try {
    const info = db
      .prepare(
        "INSERT INTO customers (name, email, region, tax_exempt, terms_days) VALUES (?, ?, ?, ?, ?)",
      )
      .run(c.name, c.email.toLowerCase(), c.region, c.tax_exempt ? 1 : 0, c.terms_days);
    return getCustomer(db, Number(info.lastInsertRowid));
  } catch (e) {
    if (String(e).includes("UNIQUE")) throw conflict("a customer with this email already exists");
    throw e;
  }
}

export function updateCustomer(db: Db, id: number, patch: Partial<Omit<Customer, "id" | "created_at">>): Customer {
  const current = getCustomer(db, id);
  const next = { ...current, ...patch };
  db.prepare(
    "UPDATE customers SET name = ?, email = ?, region = ?, tax_exempt = ?, terms_days = ? WHERE id = ?",
  ).run(next.name, next.email.toLowerCase(), next.region, next.tax_exempt ? 1 : 0, next.terms_days, id);
  return getCustomer(db, id);
}

/** Case-insensitive search on name or email. Results ordered by name, then id. */
export function searchCustomers(db: Db, q: string, page: number, pageSize: number) {
  const like = `%${q.toLowerCase()}%`;
  const where = q ? "WHERE lower(name) LIKE ? OR lower(email) LIKE ?" : "";
  const params = q ? [like, like] : [];
  const total = (db.prepare(`SELECT COUNT(*) AS n FROM customers ${where}`).get(...params) as { n: number }).n;
  const rows = db
    .prepare(`SELECT * FROM customers ${where} ORDER BY name COLLATE NOCASE, id LIMIT ? OFFSET ?`)
    .all(...params, pageSize, (page - 1) * pageSize) as Row[];
  return { items: rows.map(fromRow), page, pageSize, total };
}
