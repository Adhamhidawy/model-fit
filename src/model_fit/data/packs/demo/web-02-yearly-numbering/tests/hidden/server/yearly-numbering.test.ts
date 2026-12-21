// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
import { makeCustomer, makeInvoice, setup } from "../helpers";

type Api = ReturnType<typeof setup>["api"];

async function draft(api: Api, customerId: number, issueDate: string): Promise<number> {
  const inv = await makeInvoice(api, customerId, { issue_date: issueDate });
  return inv.id as number;
}

async function send(api: Api, id: number): Promise<string> {
  const res = await api.post(`/api/invoices/${id}/send`).expect(200);
  return res.body.number as string;
}

async function sendNew(api: Api, customerId: number, issueDate: string): Promise<string> {
  return send(api, await draft(api, customerId, issueDate));
}

describe("invoice numbering restarts per issue year", () => {
  // checks: "The sequence restarts at `0001` for each issue year."
  it("gives the first invoice dated in a new year INV-<year>-0001, not a continuation of last year's count", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const numbers2026: string[] = [];
    for (let m = 1; m <= 11; m++) {
      numbers2026.push(await sendNew(api, c.id, `2026-${String(m).padStart(2, "0")}-15`));
    }
    expect(numbers2026[10]).toBe("INV-2026-0011");

    expect(await sendNew(api, c.id, "2027-01-04")).toBe("INV-2027-0001");
    expect(await sendNew(api, c.id, "2027-01-05")).toBe("INV-2027-0002");
  });

  // checks: "in the form `INV-<year>-<sequence>`, where `<year>` is the year of the invoice's issue date and `<sequence>` is four digits"
  it("takes the year from the issue date, whatever year it is, and pads the sequence to four digits", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const n2028 = await sendNew(api, c.id, "2028-07-01");
    const n2025a = await sendNew(api, c.id, "2025-02-01");
    const n2025b = await sendNew(api, c.id, "2025-03-01");
    expect(n2028).toBe("INV-2028-0001");
    expect(n2025a).toBe("INV-2025-0001");
    expect(n2025b).toBe("INV-2025-0002");
    for (const n of [n2028, n2025a, n2025b]) expect(n).toMatch(/^INV-\d{4}-\d{4}$/);
  });

  // checks: "An invoice dated in 2026 that is sent after some 2027 invoices continues the 2026 sequence (for example, `INV-2026-0003` after `INV-2026-0002`), and does not affect the 2027 sequence."
  it("continues the 2026 sequence for a 2026 invoice sent after 2027 invoices, without touching the 2027 sequence", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    expect(await sendNew(api, c.id, "2026-11-02")).toBe("INV-2026-0001");
    expect(await sendNew(api, c.id, "2026-12-01")).toBe("INV-2026-0002");
    expect(await sendNew(api, c.id, "2027-01-03")).toBe("INV-2027-0001");
    expect(await sendNew(api, c.id, "2027-01-10")).toBe("INV-2027-0002");
    expect(await sendNew(api, c.id, "2027-02-01")).toBe("INV-2027-0003");

    // Late 2026 invoice, sent after the 2027 ones.
    expect(await sendNew(api, c.id, "2026-12-20")).toBe("INV-2026-0003");

    // The 2027 sequence carries on where it was.
    expect(await sendNew(api, c.id, "2027-02-15")).toBe("INV-2027-0004");
    expect(await sendNew(api, c.id, "2026-12-28")).toBe("INV-2026-0004");
  });

  // checks: "`<year>` is the year of the invoice's issue date"
  it("puts Dec 31 in the old year and Jan 1 in the new year, in any server timezone", async () => {
    const originalTz = process.env.TZ;
    try {
      for (const tz of ["UTC", "America/Los_Angeles", "Pacific/Auckland"]) {
        process.env.TZ = tz;
        const { api } = setup();
        // 60-day terms push the due date of a Dec 31 invoice into the next year.
        const c = await makeCustomer(api, { terms_days: 60 });
        const jan1a = await draft(api, c.id, "2027-01-01");
        const dec31a = await draft(api, c.id, "2026-12-31");
        const jan1b = await draft(api, c.id, "2027-01-01");
        const dec31b = await draft(api, c.id, "2026-12-31");

        expect({ tz, n: await send(api, jan1a) }).toEqual({ tz, n: "INV-2027-0001" });
        expect({ tz, n: await send(api, dec31a) }).toEqual({ tz, n: "INV-2026-0001" });
        expect({ tz, n: await send(api, dec31b) }).toEqual({ tz, n: "INV-2026-0002" });
        expect({ tz, n: await send(api, jan1b) }).toEqual({ tz, n: "INV-2027-0002" });
      }
    } finally {
      if (originalTz === undefined) delete process.env.TZ;
      else process.env.TZ = originalTz;
    }
  });

  // checks: "an invoice gets its number when it is sent"
  it("numbers invoices in the order they are sent; unsent drafts get no number and use none up", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    const a = await draft(api, c.id, "2027-01-10");
    const b = await draft(api, c.id, "2027-02-10");
    const d = await draft(api, c.id, "2027-03-10");

    expect(await send(api, d)).toBe("INV-2027-0001");
    expect(await send(api, a)).toBe("INV-2027-0002");

    expect((await api.get(`/api/invoices/${d}`).expect(200)).body.number).toBe("INV-2027-0001");
    expect((await api.get(`/api/invoices/${a}`).expect(200)).body.number).toBe("INV-2027-0002");
    expect((await api.get(`/api/invoices/${b}`).expect(200)).body.number).toBeNull();

    expect(await send(api, b)).toBe("INV-2027-0003");
  });

  // checks: "an invoice gets its number when it is sent, in the form `INV-<year>-<sequence>`, where `<year>` is the year of the invoice's issue date"
  it("uses the issue date the invoice has when it is sent, after a draft's date was moved into the new year", async () => {
    const { api } = setup();
    const c = await makeCustomer(api);
    expect(await sendNew(api, c.id, "2026-10-01")).toBe("INV-2026-0001");
    expect(await sendNew(api, c.id, "2026-11-01")).toBe("INV-2026-0002");

    const moved = await draft(api, c.id, "2026-12-15");
    await api.patch(`/api/invoices/${moved}`).send({ issue_date: "2027-01-05" }).expect(200);
    expect(await send(api, moved)).toBe("INV-2027-0001");

    expect(await sendNew(api, c.id, "2026-12-30")).toBe("INV-2026-0003");
  });
});
