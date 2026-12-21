Bug report from the finance team:

Our first invoice dated 2027 was numbered INV-2027-0418. It continued last year's count instead of starting over.

The numbering rule: an invoice gets its number when it is sent, in the form `INV-<year>-<sequence>`, where `<year>` is the year of the invoice's issue date and `<sequence>` is four digits. The sequence restarts at `0001` for each issue year. An invoice dated in 2026 that is sent after some 2027 invoices continues the 2026 sequence (for example, `INV-2026-0003` after `INV-2026-0002`), and does not affect the 2027 sequence.

Invoices are sent with `POST /api/invoices/:id/send`; the response includes the assigned `number`.

The code is in /app. Run the tests with `npm test`.
