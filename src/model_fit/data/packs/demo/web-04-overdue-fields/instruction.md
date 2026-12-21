Feature request (collections team):

In the invoice list, `GET /api/invoices`, add two fields to every item:

- `overdue` (boolean)
- `days_overdue` (integer)

They are computed as of the date given in a new optional query parameter `as_of` (`YYYY-MM-DD`). When `as_of` is not given, use today's date in UTC. An invalid `as_of` is rejected with HTTP 400.

An invoice is overdue when its status is `sent` or `partially_paid` and `as_of` is later than its due date. Then `days_overdue` is the number of days from the due date to `as_of` (one day after the due date is 1). On the due date itself the invoice is not yet overdue. Invoices that are not overdue, including every `draft`, `paid`, and `void` invoice, have `overdue: false` and `days_overdue: 0`.

All existing fields, filters, and paging stay as they are.

The code is in /app. Run the tests with `npm test`.
