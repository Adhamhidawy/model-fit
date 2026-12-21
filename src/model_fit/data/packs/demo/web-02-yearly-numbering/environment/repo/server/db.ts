import Database from "better-sqlite3";

export type Db = Database.Database;

// Each migration runs once, in order. PRAGMA user_version records the last one applied.
// Append new migrations to the end of this list; never edit one that has shipped.
export const MIGRATIONS: string[] = [
  // 1: core tables
  `CREATE TABLE customers (
     id INTEGER PRIMARY KEY,
     name TEXT NOT NULL,
     email TEXT NOT NULL UNIQUE,
     region TEXT NOT NULL,
     tax_exempt INTEGER NOT NULL DEFAULT 0,
     terms_days INTEGER NOT NULL DEFAULT 30,
     created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
   );
   CREATE TABLE invoices (
     id INTEGER PRIMARY KEY,
     customer_id INTEGER NOT NULL REFERENCES customers(id),
     number TEXT UNIQUE,
     status TEXT NOT NULL DEFAULT 'draft'
       CHECK (status IN ('draft', 'sent', 'partially_paid', 'paid', 'void')),
     issue_date TEXT NOT NULL,
     due_date TEXT NOT NULL,
     discount_type TEXT NOT NULL DEFAULT 'none',
     discount_value INTEGER NOT NULL DEFAULT 0,
     notes TEXT,
     created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
   );
   CREATE TABLE line_items (
     id INTEGER PRIMARY KEY,
     invoice_id INTEGER NOT NULL REFERENCES invoices(id) ON DELETE CASCADE,
     position INTEGER NOT NULL,
     description TEXT NOT NULL,
     quantity INTEGER NOT NULL,
     unit_price_cents INTEGER NOT NULL,
     tax_code TEXT NOT NULL DEFAULT 'standard'
   );
   CREATE TABLE payments (
     id INTEGER PRIMARY KEY,
     invoice_id INTEGER NOT NULL REFERENCES invoices(id),
     amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
     paid_on TEXT NOT NULL,
     method TEXT NOT NULL,
     reference TEXT
   );`,
  // 2: tax rates per region, in basis points
  `CREATE TABLE tax_rates (
     region TEXT NOT NULL,
     tax_code TEXT NOT NULL,
     basis_points INTEGER NOT NULL,
     PRIMARY KEY (region, tax_code)
   );
   INSERT INTO tax_rates VALUES
     ('US-CA','standard',725),('US-CA','reduced',0),('US-CA','exempt',0),
     ('US-NY','standard',400),('US-NY','reduced',0),('US-NY','exempt',0),
     ('US-OR','standard',0),('US-OR','reduced',0),('US-OR','exempt',0),
     ('US-TX','standard',625),('US-TX','reduced',0),('US-TX','exempt',0),
     ('EU-DE','standard',1900),('EU-DE','reduced',700),('EU-DE','exempt',0),
     ('EU-FR','standard',2000),('EU-FR','reduced',550),('EU-FR','exempt',0);`,
  // 3: audit log for status changes
  `CREATE TABLE audit_log (
     id INTEGER PRIMARY KEY,
     invoice_id INTEGER NOT NULL,
     from_status TEXT,
     to_status TEXT NOT NULL,
     at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ', 'now'))
   );
   CREATE INDEX idx_invoices_customer ON invoices(customer_id);
   CREATE INDEX idx_line_items_invoice ON line_items(invoice_id);`,
];

export function migrate(db: Db): void {
  const current = db.pragma("user_version", { simple: true }) as number;
  for (let v = current; v < MIGRATIONS.length; v++) {
    db.transaction(() => {
      db.exec(MIGRATIONS[v]);
      db.pragma(`user_version = ${v + 1}`);
    })();
  }
}

export function openDb(path = ":memory:"): Db {
  const db = new Database(path);
  db.pragma("journal_mode = WAL");
  db.pragma("foreign_keys = ON");
  migrate(db);
  return db;
}
