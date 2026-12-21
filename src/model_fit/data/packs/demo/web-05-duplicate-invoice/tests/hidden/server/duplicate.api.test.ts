// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { makeCustomer, makeInvoice, setup } from "../helpers";

type Api = ReturnType<typeof setup>["api"];

interface LineBody {
  description: string;
  quantity: number;
  unit_price_cents: number;
  tax_code: string;
}

interface InvoiceBody {
  id: number;
  customer_id: number;
  customer_name: string;
  number: string | null;
  status: string;
  issue_date: string;
  due_date: string;
  discount_type: string;
  discount_value: number;
  notes: string | null;
  lines: LineBody[];
  payments: unknown[];
  totals: { total_cents: number };
  paid_cents: number;
  balance_cents: number;
}

// Mixed order on purpose: not sorted by description, price, quantity, or tax code.
const MIXED_LINES = [
  { description: "Retainer - May", quantity: 1, unit_price_cents: 250_000, tax_code: "standard" },
  { description: "Translation, reduced rate", quantity: 3, unit_price_cents: 4_150, tax_code: "reduced" },
  { description: "Hosting pass-through", quantity: 12, unit_price_cents: 999, tax_code: "exempt" },
  { description: "Ad-hoc support hours", quantity: 7, unit_price_cents: 12_500, tax_code: "standard" },
];

/** Line contents by value only: never line ids or positions. */
const lineValues = (inv: InvoiceBody) =>
  inv.lines.map(({ description, quantity, unit_price_cents, tax_code }) => ({
    description,
    quantity,
    unit_price_cents,
    tax_code,
  }));

async function fetchInvoice(api: Api, id: number): Promise<InvoiceBody> {
  return (await api.get(`/api/invoices/${id}`).expect(200)).body;
}

async function duplicate(api: Api, id: number, issueDate: string): Promise<InvoiceBody> {
  return (await api.post(`/api/invoices/${id}/duplicate`).send({ issue_date: issueDate }).expect(201)).body;
}

function expectCopiedFrom(copy: InvoiceBody, source: InvoiceBody) {
  expect(copy.id).not.toBe(source.id);
  expect(copy.customer_id).toBe(source.customer_id);
  expect(copy.customer_name).toBe(source.customer_name);
  expect(lineValues(copy)).toEqual(lineValues(source));
  expect(copy.discount_type).toBe(source.discount_type);
  expect(copy.discount_value).toBe(source.discount_value);
  expect(copy.notes).toBe(source.notes);
}

function expectFreshDraft(copy: InvoiceBody) {
  expect(copy.status).toBe("draft");
  expect(copy.number).toBeNull();
  expect(copy.payments).toEqual([]);
  expect(copy.paid_cents).toBe(0);
  expect(copy.balance_cents).toBe(copy.totals.total_cents);
}

describe("POST /api/invoices/:id/duplicate", () => {
  // checks: "Copied from the source: the customer, the lines (same order, descriptions, quantities, unit prices, and tax codes), the discount, and the notes."
  it("copies the customer, the lines in order, a percent discount, and the notes", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { name: "Bergmann GmbH", region: "EU-DE", terms_days: 30 });
    const created = await makeInvoice(api, c.id, {
      issue_date: "2026-05-01",
      lines: MIXED_LINES,
      discount: { type: "percent", basis_points: 1250 },
      notes: "Monthly retainer, PO 7781",
    });
    const source = await fetchInvoice(api, created.id);

    const copy = await duplicate(api, source.id, "2026-06-01");

    expectCopiedFrom(copy, source);
    expect(copy.customer_id).toBe(c.id);
    expect(copy.customer_name).toBe("Bergmann GmbH");
    expect(lineValues(copy)).toEqual(MIXED_LINES);
    expect(copy.discount_type).toBe("percent");
    expect(copy.discount_value).toBe(1250);
    expect(copy.notes).toBe("Monthly retainer, PO 7781");
    // Same customer, lines, and discount: the money comes out the same.
    expect(copy.totals).toEqual(source.totals);
  });

  // checks: "The new invoice is a `draft` with no number and no payments."
  it("makes a numberless draft without payments from a sent invoice that has a number and payments", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "EU-FR" });
    const created = await makeInvoice(api, c.id, {
      issue_date: "2026-02-10",
      lines: MIXED_LINES,
      discount: { type: "fixed", amount_cents: 5_000 },
    });
    const sent = (await api.post(`/api/invoices/${created.id}/send`).expect(200)).body as InvoiceBody;
    expect(sent.number).toMatch(/^INV-2026-\d{4}$/);
    await api.post(`/api/invoices/${created.id}/payments`).send({ amount_cents: 10_000, paid_on: "2026-02-20" }).expect(201);
    const source = await fetchInvoice(api, created.id);
    expect(source.status).toBe("partially_paid");
    expect(source.payments).toHaveLength(1);

    const copy = await duplicate(api, source.id, "2026-03-10");

    expectFreshDraft(copy);
    expect(copy.balance_cents).toBe(source.totals.total_cents);
    // Fixed discount and absent notes are copied as they are.
    expectCopiedFrom(copy, source);
    expect(copy.discount_type).toBe("fixed");
    expect(copy.discount_value).toBe(5_000);
    expect(copy.notes).toBeNull();
  });

  // checks: "An invoice in any status can be duplicated, including `void` ones."
  it("duplicates invoices in every status, including void ones with and without a number", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "US-OR" }); // no sales tax: each invoice totals 200.00
    const lines = [
      { description: "Consulting", quantity: 2, unit_price_cents: 10_000, tax_code: "standard" },
    ];
    const fresh = async () => (await makeInvoice(api, c.id, { lines })).id as number;

    const draftId = await fresh();

    const sentId = await fresh();
    await api.post(`/api/invoices/${sentId}/send`).expect(200);

    const partId = await fresh();
    await api.post(`/api/invoices/${partId}/send`).expect(200);
    await api.post(`/api/invoices/${partId}/payments`).send({ amount_cents: 5_000, paid_on: "2026-03-05" }).expect(201);

    const paidId = await fresh();
    await api.post(`/api/invoices/${paidId}/send`).expect(200);
    await api.post(`/api/invoices/${paidId}/payments`).send({ amount_cents: 20_000, paid_on: "2026-03-06" }).expect(201);

    const voidDraftId = await fresh();
    await api.post(`/api/invoices/${voidDraftId}/void`).expect(200);

    const voidSentId = await fresh();
    await api.post(`/api/invoices/${voidSentId}/send`).expect(200);
    await api.post(`/api/invoices/${voidSentId}/void`).expect(200);

    const expected: [number, string][] = [
      [draftId, "draft"],
      [sentId, "sent"],
      [partId, "partially_paid"],
      [paidId, "paid"],
      [voidDraftId, "void"],
      [voidSentId, "void"],
    ];
    for (const [id, status] of expected) {
      const source = await fetchInvoice(api, id);
      expect(source.status).toBe(status);

      const copy = await duplicate(api, id, "2026-04-01");

      expectFreshDraft(copy);
      expectCopiedFrom(copy, source);
      expect(copy.issue_date).toBe("2026-04-01");
      expect(copy.totals.total_cents).toBe(20_000);
    }
  });

  // checks: "Its issue date is the `issue_date` from the request, and its due date follows the customer's payment terms as they are now (issue date plus the customer's current `terms_days`)."
  it("takes the issue date from the request and the due date from the customer's current terms", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { terms_days: 15 });
    const created = await makeInvoice(api, c.id, { issue_date: "2026-03-01" });
    expect(created.due_date).toBe("2026-03-16");
    await api.post(`/api/invoices/${created.id}/send`).expect(200);

    await api.patch(`/api/customers/${c.id}`).send({ terms_days: 60 }).expect(200);
    const first = await duplicate(api, created.id, "2026-12-15");
    expect(first.issue_date).toBe("2026-12-15");
    expect(first.due_date).toBe("2027-02-13"); // 2026-12-15 + 60 days

    await api.patch(`/api/customers/${c.id}`).send({ terms_days: 30 }).expect(200);
    const second = await duplicate(api, created.id, "2027-01-31");
    expect(second.issue_date).toBe("2027-01-31");
    expect(second.due_date).toBe("2027-03-02"); // 2027-01-31 + 30 days

    // The stored copies keep those dates.
    expect((await fetchInvoice(api, first.id)).due_date).toBe("2027-02-13");
    expect((await fetchInvoice(api, second.id)).due_date).toBe("2027-03-02");
  });

  // checks: "The source invoice is not changed in any way."
  it("leaves the source invoice exactly as it was, even after the copy is edited", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "EU-DE", terms_days: 15 });

    const draft = await makeInvoice(api, c.id, {
      issue_date: "2026-01-05",
      lines: MIXED_LINES,
      discount: { type: "percent", basis_points: 500 },
      notes: "Keep me",
    });

    const paid = await makeInvoice(api, c.id, { issue_date: "2026-01-06", lines: MIXED_LINES, notes: "Sent one" });
    await api.post(`/api/invoices/${paid.id}/send`).expect(200);
    await api.post(`/api/invoices/${paid.id}/payments`).send({ amount_cents: 1_234, paid_on: "2026-01-07" }).expect(201);

    const voided = await makeInvoice(api, c.id, { issue_date: "2026-01-07" });
    await api.post(`/api/invoices/${voided.id}/send`).expect(200);
    await api.post(`/api/invoices/${voided.id}/void`).expect(200);

    const ids = [draft.id as number, paid.id as number, voided.id as number];
    const before = await Promise.all(ids.map((id) => fetchInvoice(api, id)));

    // Terms change after the sources were issued; the sources keep their due dates.
    await api.patch(`/api/customers/${c.id}`).send({ terms_days: 60 }).expect(200);
    const copies: InvoiceBody[] = [];
    for (const id of ids) copies.push(await duplicate(api, id, "2026-02-01"));
    copies.push(await duplicate(api, draft.id, "2026-03-01")); // a second copy of the same source

    // Editing a copy must not reach back into its source.
    for (const copy of copies) {
      await api
        .patch(`/api/invoices/${copy.id}`)
        .send({ notes: "edited copy", lines: [{ description: "Replaced", quantity: 1, unit_price_cents: 1 }] })
        .expect(200);
    }

    const after = await Promise.all(ids.map((id) => fetchInvoice(api, id)));
    expect(after).toEqual(before);
    expect(after.map((s) => s.status)).toEqual(["draft", "partially_paid", "void"]);
  });

  // checks: "The response is HTTP 201 with the new invoice, in the same shape as `GET /api/invoices/:id`."
  it("answers 201 with the new invoice, shaped like GET /api/invoices/:id", async () => {
    const { api } = setup();
    const c = await makeCustomer(api, { region: "US-NY" });
    const created = await makeInvoice(api, c.id, {
      lines: MIXED_LINES,
      discount: { type: "fixed", amount_cents: 2_500 },
      notes: "Shape check",
    });
    await api.post(`/api/invoices/${created.id}/send`).expect(200);
    const source = await fetchInvoice(api, created.id);

    const res = await api.post(`/api/invoices/${created.id}/duplicate`).send({ issue_date: "2026-04-15" });

    expect(res.status).toBe(201);
    expect(res.body.id).not.toBe(created.id);
    const stored = await fetchInvoice(api, res.body.id);
    expect(res.body).toEqual(stored);
    expect(Object.keys(res.body).sort()).toEqual(Object.keys(source).sort());

    // It is a new invoice alongside the source.
    const list = await api.get("/api/invoices").expect(200);
    expect(list.body.total).toBe(2);
    expect(list.body.items.map((i: { id: number }) => i.id).sort()).toEqual([created.id, res.body.id].sort());
  });

  // checks: "An unknown id gets HTTP 404."
  it("answers 404 for an unknown invoice id", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const inv = await makeInvoice(api, c.id);
    // The route exists: a known id is duplicated.
    const copy = await duplicate(api, inv.id, "2026-04-01");

    await api.post("/api/invoices/999999/duplicate").send({ issue_date: "2026-04-01" }).expect(404);
    await api.post(`/api/invoices/${copy.id + 1}/duplicate`).send({ issue_date: "2026-04-01" }).expect(404);
  });

  // checks: "A missing or invalid `issue_date` gets HTTP 400."
  it("answers 400 when issue_date is missing or invalid", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const inv = await makeInvoice(api, c.id);
    const url = `/api/invoices/${inv.id}/duplicate`;

    const badBodies: Record<string, unknown>[] = [
      {},
      { issue_date: "" },
      { issue_date: null },
      { issue_date: 20260401 },
      { issue_date: "2026-02-30" },
      { issue_date: "2026-13-01" },
      { issue_date: "2026-4-1" },
      { issue_date: "04/01/2026" },
      { issue_date: "2026-04-01T00:00:00Z" },
      { issue_date: "next month" },
    ];
    for (const body of badBodies) {
      const res = await api.post(url).send(body);
      expect({ body, status: res.status }).toEqual({ body, status: 400 });
    }

    // The same source with a valid date is accepted.
    await api.post(url).send({ issue_date: "2026-04-01" }).expect(201);
  });
});
