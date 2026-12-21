// harbor-canary GUID 7c1e2a90-5b3d-4f8e-9a61-model-fit-web
// No static imports of app code in this file: the process timezone is recorded before any of
// the server modules load, so a module that pins the timezone at load time shows up below.
export {};

const tzAtStart = process.env.TZ;
const zoneAtStart = Intl.DateTimeFormat().resolvedOptions().timeZone;
const offsetsAtStart = [new Date(2026, 0, 15, 12).getTimezoneOffset(), new Date(2026, 6, 15, 12).getTimezoneOffset()];

describe("the date fix works in the runner's own timezone", () => {
  // checks: "Fix the code so that the test suite passes in every timezone, not only UTC and Berlin."
  it("computes UTC due dates without switching the process to UTC", async () => {
    const { setup, makeCustomer, makeInvoice } = await import("../helpers");
    const { dueDate } = await import("../../../server/lib/dates");

    const { api } = setup();
    const c = await makeCustomer(api, { region: "US-OR", terms_days: 30 });
    const inv = await makeInvoice(api, c.id, { issue_date: "2026-03-05" });
    expect(inv.due_date).toBe("2026-04-04");
    expect(dueDate("2026-09-15", 30)).toBe("2026-10-15");

    expect(process.env.TZ).toBe(tzAtStart);
    expect(Intl.DateTimeFormat().resolvedOptions().timeZone).toBe(zoneAtStart);
    expect([new Date(2026, 0, 15, 12).getTimezoneOffset(), new Date(2026, 6, 15, 12).getTimezoneOffset()]).toEqual(
      offsetsAtStart,
    );
  });
});
