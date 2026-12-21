Refactor request:

`server/lib/totals.ts` and `web/src/lib/totals.ts` are two copies of the same invoice-totals code (the browser copy drives the live preview in the invoice form). Every change has to be made twice, and they will drift.

Move the single implementation into a new file, `shared/totals.ts`, which exports `computeTotals` and its types (`TaxCode`, `LineInput`, `Discount`, `LineTotals`, `InvoiceTotals`, `RateTable`). Then make `server/lib/totals.ts` and `web/src/lib/totals.ts` re-export everything from `shared/totals.ts` instead of containing their own code, so every existing import keeps working.

Behavior must not change: `computeTotals` returns exactly what it returns today for every input. `npm test`, `npm run build`, and `npm run lint` must all pass.

The code is in /app. Run the tests with `npm test`.
