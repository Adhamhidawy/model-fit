Bug report from accounts receivable:

Invoices never switch to "Paid". A customer paid INV-2026-0042 in full with one bank transfer, and the invoice still shows "Partly paid" with a $0.00 balance. The same happens when the last of several payments clears the balance.

Expected behavior, per our payment rules: when a recorded payment brings the open balance to exactly zero, the invoice status becomes `paid`. While any balance remains after a payment, the status is `partially_paid`. Once an invoice is `paid`, recording another payment on it is refused with HTTP 409.

Payments are recorded with `POST /api/invoices/:id/payments`; the response is the updated invoice.

The code is in /app. Run the tests with `npm test`.
