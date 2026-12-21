import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { InvoiceForm } from "../../web/src/components/InvoiceForm";

const customer = { id: 7, name: "Acme", email: "ap@acme.test", region: "US-CA", tax_exempt: false, terms_days: 30 };

describe("InvoiceForm", () => {
  it("shows live totals with tax", async () => {
    render(<InvoiceForm onSubmit={() => {}} initialCustomer={customer} today="2026-03-01" />);
    await userEvent.type(screen.getByLabelText("Description 1"), "Design");
    await userEvent.clear(screen.getByLabelText("Quantity 1"));
    await userEvent.type(screen.getByLabelText("Quantity 1"), "2");
    await userEvent.type(screen.getByLabelText("Price 1"), "100");
    expect(screen.getByTestId("total").textContent).toBe("$214.50");
  });

  it("submits cents, not dollars", async () => {
    const onSubmit = vi.fn();
    render(<InvoiceForm onSubmit={onSubmit} initialCustomer={customer} today="2026-03-01" />);
    await userEvent.type(screen.getByLabelText("Description 1"), "Hosting");
    await userEvent.type(screen.getByLabelText("Price 1"), "12.5");
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({
        customer_id: 7,
        issue_date: "2026-03-01",
        lines: [{ description: "Hosting", quantity: 1, unit_price_cents: 1250, tax_code: "standard" }],
      }),
    );
  });

  it("explains what is missing", async () => {
    render(<InvoiceForm onSubmit={() => {}} initialCustomer={customer} />);
    await userEvent.click(screen.getByRole("button", { name: "Save draft" }));
    expect(screen.getByRole("alert").textContent).toMatch(/description/);
  });
});
