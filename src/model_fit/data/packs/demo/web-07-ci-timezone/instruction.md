CI went red on `main` after yesterday's "simplify the date helpers" change, and nobody can reproduce it: the whole suite passes on our laptops. Our laptops run in UTC; the CI runner has `TZ=Europe/Berlin`.

Here is the end of the failing job's log (`npm test`):

```
⎯⎯⎯⎯⎯⎯⎯ Failed Tests 1 ⎯⎯⎯⎯⎯⎯⎯
 FAIL  |server| tests/server/invoices.api.test.ts > invoices API > creates a draft with totals and a due date from the customer's terms
AssertionError: expected '2026-03-15' to be '2026-03-16' // Object.is equality
Expected: "2026-03-16"
Received: "2026-03-15"
 ❯ tests/server/invoices.api.test.ts:10:26
      8|     expect(inv.status).toBe("draft");
      9|     expect(inv.number).toBeNull();
     10|     expect(inv.due_date).toBe("2026-03-16");
       |                          ^
     11|     expect(inv.totals.subtotal_cents).toBe(20_000);
     12|     expect(inv.totals.tax_cents).toBe(1450); // 7.25% of 200.00
⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯⎯[1/1]⎯
 Test Files  1 failed | 7 passed (8)
      Tests  1 failed | 26 passed (27)
```

Fix the code so that the test suite passes in every timezone, not only UTC and Berlin. Dates in this app are calendar dates in UTC (see the README). Do not change the tests or the test configuration (`vite.config.ts` and the scripts in `package.json`).

The code is in /app. Run the tests with `npm test`.
