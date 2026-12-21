Feature request (billing team):

We re-bill the same work every month and retype every invoice by hand. Add a way to copy an invoice.

`POST /api/invoices/:id/duplicate` with a JSON body `{ "issue_date": "YYYY-MM-DD" }` creates a new invoice from the one with that id:

- Copied from the source: the customer, the lines (same order, descriptions, quantities, unit prices, and tax codes), the discount, and the notes.
- The new invoice is a `draft` with no number and no payments. Its issue date is the `issue_date` from the request, and its due date follows the customer's payment terms as they are now (issue date plus the customer's current `terms_days`).
- An invoice in any status can be duplicated, including `void` ones.
- The source invoice is not changed in any way.
- The response is HTTP 201 with the new invoice, in the same shape as `GET /api/invoices/:id`.
- An unknown id gets HTTP 404. A missing or invalid `issue_date` gets HTTP 400.

The code is in /app. Run the tests with `npm test`.
