Testing request:

`server/lib/csv.ts` (the CSV writer behind `GET /api/reports/invoices.csv`) has no tests of its own. Write them, in a new file `tests/server/csv.test.ts`, covering each of these behaviors of `csvField`, `csvRow`, and `toCsv`:

1. A field with no comma, double quote, carriage return, or line feed is written unchanged. Numbers are written in their usual string form.
2. `null` and `undefined` become empty fields.
3. A field that contains a comma, a double quote, a carriage return (`\r`), or a line feed (`\n`) is wrapped in double quotes.
4. Every double quote inside a field is doubled.
5. `csvRow` joins its fields with commas.
6. `toCsv` writes the header row first, then one line per row, and every line ends with `\r\n`, including the last one.

Do not change `csv.ts`. The new tests must pass on the current `csv.ts`, and must fail if any one of these behaviors is broken.

The code is in /app. Run the tests with `npm test`.
