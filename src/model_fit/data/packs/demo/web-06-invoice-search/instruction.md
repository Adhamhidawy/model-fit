Feature request: let us find invoices by customer.

1. API: `GET /api/invoices` accepts a new optional query parameter `q`. When `q` is non-empty, only invoices whose customer's name contains `q` are returned, ignoring upper/lower case. `q` is matched literally: a `%` or `_` in it matches only that character. It combines with the existing filters (`status`, `customerId`, `from`, `to`), and `total` counts only the matching invoices.

2. UI: in the invoice list (the `InvoiceList` component in `web/src/components/InvoiceList.tsx`), add a text box labeled "Search customer". When the user types in it, the list reloads through the component's `load` prop with a `q` field holding the trimmed text, once the user has stopped typing for 300 ms, and the list goes back to page 1. Leave `q` out of the `load` call when the box is empty or only spaces. The existing status filter keeps working together with the search.

The code is in /app. Run the tests with `npm test`.
