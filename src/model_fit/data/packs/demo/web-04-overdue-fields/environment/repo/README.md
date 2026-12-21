# Ledgerly

A small invoicing app: customers, invoices with line items, payments, and two reports.
Express + SQLite (better-sqlite3) on the server, React + Vite in the browser.

## Run it

```sh
npm ci
npm run seed            # optional: demo data in data/ledgerly.db
npm run dev:server      # API on http://localhost:4000
npm run dev:web         # UI on http://localhost:5173 (proxies /api)
```

Checks: `npm test`, `npm run lint`, `npm run build`.

## Layout

- `server/` — `app.ts` wires the routes; `db.ts` holds the schema migrations; `repo/` is the data
  layer; `lib/` holds money, tax, dates, numbering, CSV, and validation helpers.
- `web/src/` — React UI. `lib/totals.ts` is a copy of the server's totals code for the live preview.
- `tests/server`, `tests/web` — Vitest suites (node and jsdom).

## Rules the code follows

- **Money** is integer cents everywhere. Rates are basis points (1% = 100). Rounding is half up.
- **Totals:** subtotal = sum of quantity × unit price. A discount (percent or fixed, never more than the
  subtotal) comes off before tax and is spread across lines in proportion to their gross amounts; the
  last line absorbs the rounding remainder. Tax is per line on the discounted amount, by the
  customer's region and the line's tax code. Tax-exempt customers pay no tax.
- **Statuses:** `draft` → `sent` → `partially_paid` → `paid`. Only drafts can be edited. Drafts and
  sent invoices without payments can be voided.
- **Numbers** (`INV-YYYY-NNNN`) are assigned when an invoice is sent and restart each year, by the
  year of the issue date.
- **Due date** = issue date + the customer's terms (15, 30, or 60 days). Dates are `YYYY-MM-DD`, in UTC.
- **Payments** must be positive, on or after the issue date, and no more than the open balance.
- **Schema changes** go in a new entry at the end of `MIGRATIONS` in `server/db.ts`.

## API

| Method | Path | Notes |
|---|---|---|
| GET | `/api/customers?q=&page=&pageSize=` | search by name or email |
| POST | `/api/customers` | `name`, `email`, `region`, `tax_exempt?`, `terms_days?` |
| GET/PATCH | `/api/customers/:id` | |
| GET | `/api/invoices?status=&customerId=&from=&to=&page=&pageSize=` | newest first |
| POST | `/api/invoices` | `customer_id`, `issue_date`, `lines[]`, `discount?`, `notes?` |
| GET/PATCH | `/api/invoices/:id` | PATCH only on drafts |
| POST | `/api/invoices/:id/send`, `/void`, `/payments` | |
| GET | `/api/reports/aging?as_of=` | open balance by days past due |
| GET | `/api/reports/revenue?year=` | payments per month |
| GET | `/api/reports/invoices.csv?status=` | |
