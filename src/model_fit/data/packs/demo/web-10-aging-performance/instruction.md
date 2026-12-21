Performance bug:

`GET /api/reports/aging` takes several seconds once a database has around 20,000 invoices, because it loads every invoice and its lines and payments one at a time.

Make the aging report fast without changing its results:

- For any `as_of` date, the report must return exactly the same buckets (the same counts and open balances) as it does today.
- On a database with 20,000 invoices, `agingReport` must take at most a quarter of its current time, and under one second. (`npm run seed -- data/big.db 20000` builds such a database with the demo seed.)
- Keep the function `agingReport(db, asOf)` in `server/repo/reports.ts` with the same signature, and keep the endpoint's response shape.

The code is in /app. Run the tests with `npm test`.
