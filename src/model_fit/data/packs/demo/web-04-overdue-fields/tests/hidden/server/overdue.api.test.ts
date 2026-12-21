// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { makeCustomer, makeInvoice, setup } from "../helpers";

type Api = ReturnType<typeof setup>["api"];
type Status = "draft" | "sent" | "partially_paid" | "paid" | "void";

interface ListItem {
  id: number;
  number: string | null;
  status: string;
  customer_id: number;
  customer_name: string;
  issue_date: string;
  due_date: string;
  total_cents: number;
  balance_cents: number;
  overdue?: unknown;
  days_overdue?: unknown;
}

// Customers are in US-OR (no sales tax), so every invoice made here totals 200.00 (20_000 cents).
async function customer(api: Api, terms_days: 15 | 30 | 60 = 15, name = "Acme") {
  return makeCustomer(api, { name, region: "US-OR", terms_days });
}

// Creates an invoice and walks it to the requested status. Returns its id.
async function invoiceIn(api: Api, customerId: number, issue_date: string, status: Status): Promise<number> {
  const inv = await makeInvoice(api, customerId, { issue_date });
  const id = inv.id as number;
  if (status === "draft") return id;
  await api.post(`/api/invoices/${id}/send`).expect(200);
  if (status === "partially_paid") {
    await api.post(`/api/invoices/${id}/payments`).send({ amount_cents: 5_000, paid_on: issue_date }).expect(201);
  } else if (status === "paid") {
    await api.post(`/api/invoices/${id}/payments`).send({ amount_cents: 20_000, paid_on: issue_date }).expect(201);
  } else if (status === "void") {
    await api.post(`/api/invoices/${id}/void`).expect(200);
  }
  const check = await api.get(`/api/invoices/${id}`).expect(200);
  expect(check.body.status).toBe(status);
  return id;
}

async function list(api: Api, query = ""): Promise<ListItem[]> {
  const res = await api.get(`/api/invoices?pageSize=100${query ? `&${query}` : ""}`).expect(200);
  return res.body.items as ListItem[];
}

function flags(items: ListItem[], id: number) {
  const item = items.find((i) => i.id === id);
  expect(item, `invoice ${id} missing from the list`).toBeDefined();
  return { overdue: item!.overdue, days_overdue: item!.days_overdue };
}

function shiftDays(date: string, days: number): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

// Dates in this app are UTC calendar dates, and the server may run in any timezone. Run `fn` with
// the process timezone switched (Node applies a TZ change at once), then restore it.
async function inTimeZone<T>(tz: string, fn: () => Promise<T>): Promise<T> {
  const saved = process.env.TZ;
  process.env.TZ = tz;
  try {
    return await fn();
  } finally {
    if (saved === undefined) delete process.env.TZ;
    else process.env.TZ = saved;
  }
}

const ZONES = ["UTC", "Europe/Berlin", "America/Los_Angeles", "Pacific/Kiritimati"];

describe("invoice list: overdue and days_overdue", () => {
  // checks: "add two fields to every item:"
  it("adds a boolean overdue and an integer days_overdue to every item, with and without as_of", async () => {
    const { api } = setup();
    const c = await customer(api);
    for (const s of ["draft", "sent", "partially_paid", "paid", "void"] as const) {
      await invoiceIn(api, c.id, "2026-03-01", s); // due 2026-03-16
      await invoiceIn(api, c.id, "2026-03-25", s); // due 2026-04-09
    }
    for (const query of ["as_of=2026-04-01", ""]) {
      const items = await list(api, query);
      expect(items).toHaveLength(10);
      for (const item of items) {
        expect(typeof item.overdue).toBe("boolean");
        expect(Number.isInteger(item.days_overdue)).toBe(true);
        expect((item.days_overdue as number) > 0).toBe(item.overdue);
      }
    }
  });

  // checks: "On the due date itself the invoice is not yet overdue."
  it("does not count a sent invoice as overdue when as_of equals its due date", async () => {
    const { api } = setup();
    const c = await customer(api, 15);
    const id = await invoiceIn(api, c.id, "2026-03-01", "sent"); // due 2026-03-16
    const items = await list(api, "as_of=2026-03-16");
    expect(flags(items, id)).toEqual({ overdue: false, days_overdue: 0 });
  });

  // checks: "(one day after the due date is 1)"
  it("marks a sent invoice overdue by 1 day on the day after its due date", async () => {
    const { api } = setup();
    const c = await customer(api, 15);
    const id = await invoiceIn(api, c.id, "2026-03-01", "sent"); // due 2026-03-16
    const items = await list(api, "as_of=2026-03-17");
    expect(flags(items, id)).toEqual({ overdue: true, days_overdue: 1 });
  });

  // checks: "Then `days_overdue` is the number of days from the due date to `as_of`"
  it("counts calendar days from the due date to as_of, across months, a leap day, and a year end", async () => {
    const { api } = setup();
    const c15 = await customer(api, 15);
    const c60 = await customer(api, 60, "Globex");
    const march = await invoiceIn(api, c15.id, "2026-03-01", "sent"); // due 2026-03-16
    const jan = await invoiceIn(api, c60.id, "2026-01-01", "sent"); // due 2026-03-02
    const leap = await invoiceIn(api, c15.id, "2028-02-13", "sent"); // due 2028-02-28
    const december = await invoiceIn(api, c15.id, "2026-12-10", "sent"); // due 2026-12-25

    // The March/April spans cross the US and EU daylight-saving changes; the count must not depend on them.
    for (const tz of ZONES) {
      await inTimeZone(tz, async () => {
        let items = await list(api, "as_of=2026-04-25");
        expect(flags(items, march), tz).toEqual({ overdue: true, days_overdue: 40 });
        expect(flags(items, jan), tz).toEqual({ overdue: true, days_overdue: 54 });
        expect(flags(items, leap), tz).toEqual({ overdue: false, days_overdue: 0 });
        expect(flags(items, december), tz).toEqual({ overdue: false, days_overdue: 0 });

        items = await list(api, "as_of=2028-03-01");
        expect(flags(items, leap), tz).toEqual({ overdue: true, days_overdue: 2 });

        items = await list(api, "as_of=2027-01-05");
        expect(flags(items, december), tz).toEqual({ overdue: true, days_overdue: 11 });
      });
    }
  });

  // checks: "An invoice is overdue when its status is `sent` or `partially_paid` and `as_of` is later than its due date."
  it("treats a partially paid invoice like a sent one: overdue only after its due date", async () => {
    const { api } = setup();
    const c = await customer(api, 15);
    const id = await invoiceIn(api, c.id, "2026-03-01", "partially_paid"); // due 2026-03-16, 150.00 still open
    expect(flags(await list(api, "as_of=2026-03-16"), id)).toEqual({ overdue: false, days_overdue: 0 });
    expect(flags(await list(api, "as_of=2026-03-17"), id)).toEqual({ overdue: true, days_overdue: 1 });
    expect(flags(await list(api, "as_of=2026-04-01"), id)).toEqual({ overdue: true, days_overdue: 16 });
  });

  // checks: "Invoices that are not overdue, including every `draft`, `paid`, and `void` invoice, have `overdue: false` and `days_overdue: 0`."
  it("never marks draft, paid, or void invoices overdue, and gives not-yet-due invoices 0 days", async () => {
    const { api } = setup();
    const c = await customer(api, 15);
    const draft = await invoiceIn(api, c.id, "2026-03-01", "draft"); // all due 2026-03-16
    const paid = await invoiceIn(api, c.id, "2026-03-01", "paid");
    const voidedAfterSend = await invoiceIn(api, c.id, "2026-03-01", "void");
    const voidedDraft = await makeInvoice(api, c.id, { issue_date: "2026-03-01" });
    await api.post(`/api/invoices/${voidedDraft.id}/void`).expect(200);
    const lateSent = await invoiceIn(api, c.id, "2026-03-01", "sent"); // control: past due
    const notYetDue = await invoiceIn(api, c.id, "2026-05-25", "sent"); // due 2026-06-09
    const notYetDuePartial = await invoiceIn(api, c.id, "2026-05-25", "partially_paid"); // due 2026-06-09

    const items = await list(api, "as_of=2026-06-01");
    const notOverdue = { overdue: false, days_overdue: 0 };
    expect(flags(items, draft)).toEqual(notOverdue);
    expect(flags(items, paid)).toEqual(notOverdue);
    expect(flags(items, voidedAfterSend)).toEqual(notOverdue);
    expect(flags(items, voidedDraft.id)).toEqual(notOverdue);
    expect(flags(items, notYetDue)).toEqual(notOverdue);
    expect(flags(items, notYetDuePartial)).toEqual(notOverdue);
    expect(flags(items, lateSent)).toEqual({ overdue: true, days_overdue: 77 });
  });

  // checks: "An invalid `as_of` is rejected with HTTP 400."
  it("rejects an invalid as_of with 400", async () => {
    const { api } = setup();
    const c = await customer(api, 15);
    await invoiceIn(api, c.id, "2026-03-01", "sent");
    for (const bad of ["2026-02-30", "2026-13-01", "2026-4-1", "04/01/2026", "soon"]) {
      const res = await api.get(`/api/invoices?as_of=${encodeURIComponent(bad)}`);
      expect(res.status, `as_of=${bad}`).toBe(400);
    }
    // Rejected even when the filters match no invoices.
    await api.get("/api/invoices?status=paid&as_of=2026-02-30").expect(400);
  });

  // checks: "When `as_of` is not given, use today's date in UTC."
  it("uses today's UTC date when as_of is omitted", async () => {
    // Pin the clock to two instants (early and late in the day, UTC) on today's real UTC date, so an
    // implementation that reads the date from SQLite's clock agrees with the pinned one. In the
    // non-UTC zones one of the two instants falls on a different local date.
    const today = new Date().toISOString().slice(0, 10);
    const { api } = setup();
    const c = await customer(api, 15);
    const dueYesterday = await invoiceIn(api, c.id, shiftDays(today, -16), "sent");
    const dueToday = await invoiceIn(api, c.id, shiftDays(today, -15), "sent");
    const dueMonthAgo = await invoiceIn(api, c.id, shiftDays(today, -45), "partially_paid");

    vi.useFakeTimers({ toFake: ["Date"] });
    try {
      for (const tz of ZONES) {
        for (const instant of [`${today}T00:30:00.000Z`, `${today}T23:30:00.000Z`]) {
          await inTimeZone(tz, async () => {
            vi.setSystemTime(new Date(instant));
            const items = await list(api);
            const at = `${instant} in ${tz}`;
            expect(flags(items, dueYesterday), at).toEqual({ overdue: true, days_overdue: 1 });
            expect(flags(items, dueToday), at).toEqual({ overdue: false, days_overdue: 0 });
            expect(flags(items, dueMonthAgo), at).toEqual({ overdue: true, days_overdue: 30 });
            expect(items, at).toEqual(await list(api, `as_of=${today}`));
          });
        }
      }
    } finally {
      vi.useRealTimers();
    }
  });

  // checks: "All existing fields, filters, and paging stay as they are."
  it("keeps existing fields, filters, and paging unchanged when as_of is given", async () => {
    const { api } = setup();
    const acme = await customer(api, 15, "Acme");
    const globex = await customer(api, 30, "Globex");
    const a1 = await invoiceIn(api, acme.id, "2026-01-05", "sent"); // INV-2026-0001, due 2026-01-20
    const a2 = await invoiceIn(api, acme.id, "2026-02-05", "partially_paid"); // INV-2026-0002, due 2026-02-20
    const a3 = await invoiceIn(api, acme.id, "2026-03-05", "sent"); // INV-2026-0003, due 2026-03-20
    await invoiceIn(api, acme.id, "2026-03-06", "draft");
    await invoiceIn(api, globex.id, "2026-02-10", "sent");
    await invoiceIn(api, acme.id, "2026-04-05", "sent");

    const strip = (items: ListItem[]) => items.map(({ overdue: _o, days_overdue: _d, ...rest }) => rest);

    // Paging and ordering (newest first) with as_of.
    const page1 = await api.get("/api/invoices?as_of=2026-05-01&pageSize=4&page=1").expect(200);
    const page2 = await api.get("/api/invoices?as_of=2026-05-01&pageSize=4&page=2").expect(200);
    expect(page1.body).toMatchObject({ page: 1, pageSize: 4, total: 6 });
    expect(page2.body).toMatchObject({ page: 2, pageSize: 4, total: 6 });
    expect(page1.body.items.map((i: ListItem) => i.issue_date)).toEqual(["2026-04-05", "2026-03-06", "2026-03-05", "2026-02-10"]);
    expect(page2.body.items.map((i: ListItem) => i.issue_date)).toEqual(["2026-02-05", "2026-01-05"]);

    // Filters combined with as_of: Acme's sent invoices issued Jan..Mar.
    const filtered = await api
      .get(`/api/invoices?as_of=2026-03-25&status=sent&customerId=${acme.id}&from=2026-01-01&to=2026-03-31`)
      .expect(200);
    expect(filtered.body.total).toBe(2);
    expect(filtered.body.items).toMatchObject([
      {
        id: a3,
        number: "INV-2026-0003",
        status: "sent",
        customer_id: acme.id,
        customer_name: "Acme",
        issue_date: "2026-03-05",
        due_date: "2026-03-20",
        total_cents: 20_000,
        balance_cents: 20_000,
      },
      {
        id: a1,
        number: "INV-2026-0001",
        status: "sent",
        customer_id: acme.id,
        customer_name: "Acme",
        issue_date: "2026-01-05",
        due_date: "2026-01-20",
        total_cents: 20_000,
        balance_cents: 20_000,
      },
    ]);

    const partial = await api.get("/api/invoices?as_of=2026-03-25&status=partially_paid").expect(200);
    expect(partial.body.total).toBe(1);
    expect(partial.body.items[0]).toMatchObject({ id: a2, status: "partially_paid", total_cents: 20_000, balance_cents: 15_000 });

    // as_of only adds the two fields: the same query with and without it lists the same invoices.
    for (const query of ["", "status=sent", `customerId=${globex.id}`, "from=2026-02-01&to=2026-03-31", "pageSize=2&page=3"]) {
      const without = await api.get(`/api/invoices${query ? `?${query}` : ""}`).expect(200);
      const withAsOf = await api.get(`/api/invoices?as_of=2026-05-01${query ? `&${query}` : ""}`).expect(200);
      expect(withAsOf.body.total, query).toBe(without.body.total);
      expect(withAsOf.body.page, query).toBe(without.body.page);
      expect(withAsOf.body.pageSize, query).toBe(without.body.pageSize);
      expect(strip(withAsOf.body.items), query).toEqual(strip(without.body.items));
    }
  });
});
