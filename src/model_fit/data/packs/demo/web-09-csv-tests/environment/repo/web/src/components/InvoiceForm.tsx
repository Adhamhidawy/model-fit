import { useMemo, useState } from "react";
import type { Customer, DraftLine } from "../api";
import { computeTotals, type Discount, type RateTable } from "../lib/totals";
import { formatCents, toCents } from "../lib/format";
import { CustomerPicker } from "./CustomerPicker";

// Rates mirror the server's tax_rates table; used only for the live preview.
export const PREVIEW_RATES: Record<string, RateTable> = {
  "US-CA": { standard: 725, reduced: 0, exempt: 0 },
  "US-NY": { standard: 400, reduced: 0, exempt: 0 },
  "US-OR": { standard: 0, reduced: 0, exempt: 0 },
  "US-TX": { standard: 625, reduced: 0, exempt: 0 },
  "EU-DE": { standard: 1900, reduced: 700, exempt: 0 },
  "EU-FR": { standard: 2000, reduced: 550, exempt: 0 },
};

interface EditLine {
  description: string;
  quantity: string;
  price: string;
  tax_code: DraftLine["tax_code"];
}

const emptyLine = (): EditLine => ({ description: "", quantity: "1", price: "", tax_code: "standard" });

export interface InvoiceDraft {
  customer_id: number;
  issue_date: string;
  lines: DraftLine[];
  discount: Discount;
  notes?: string;
}

interface Props {
  onSubmit: (draft: InvoiceDraft) => Promise<void> | void;
  initialCustomer?: Customer | null;
  today?: string;
  searchCustomers?: (q: string) => Promise<{ items: Customer[] }>;
}

export function InvoiceForm({ onSubmit, initialCustomer = null, today = new Date().toISOString().slice(0, 10), searchCustomers }: Props) {
  const [customer, setCustomer] = useState<Customer | null>(initialCustomer);
  const [issueDate, setIssueDate] = useState(today);
  const [lines, setLines] = useState<EditLine[]>([emptyLine()]);
  const [discountPct, setDiscountPct] = useState("");
  const [notes, setNotes] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const parsed = lines.map((l) => ({
    description: l.description.trim(),
    quantity: Number.parseInt(l.quantity, 10),
    unit_price_cents: toCents(l.price),
    tax_code: l.tax_code,
  }));
  const valid = parsed.every((l) => l.description && Number.isInteger(l.quantity) && l.quantity > 0 && l.unit_price_cents !== null);

  const discount: Discount = useMemo(() => {
    const pct = Number.parseFloat(discountPct);
    return Number.isFinite(pct) && pct > 0 ? { type: "percent", basis_points: Math.round(pct * 100) } : { type: "none" };
  }, [discountPct]);

  const totals = useMemo(() => {
    if (!customer || !valid) return null;
    const rates = PREVIEW_RATES[customer.region] ?? { standard: 0, reduced: 0, exempt: 0 };
    return computeTotals(
      parsed.map((l) => ({ quantity: l.quantity, unit_price_cents: l.unit_price_cents as number, tax_code: l.tax_code })),
      discount,
      rates,
      customer.tax_exempt,
    );
    // parsed is derived from lines on every render
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [customer, lines, discount, valid]);

  const update = (i: number, patch: Partial<EditLine>) =>
    setLines((ls) => ls.map((l, j) => (j === i ? { ...l, ...patch } : l)));

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!customer) return setError("Choose a customer.");
    if (!valid) return setError("Every line needs a description, a whole quantity, and a price.");
    setError(null);
    setSaving(true);
    try {
      await onSubmit({
        customer_id: customer.id,
        issue_date: issueDate,
        lines: parsed.map((l) => ({ ...l, unit_price_cents: l.unit_price_cents as number })),
        discount,
        notes: notes.trim() || undefined,
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSaving(false);
    }
  }

  return (
    <form onSubmit={submit} className="invoice-form">
      <h2>New invoice</h2>
      <CustomerPicker value={customer} onChange={setCustomer} search={searchCustomers} />
      <label>
        Issue date <input type="date" value={issueDate} onChange={(e) => setIssueDate(e.target.value)} />
      </label>
      <table>
        <thead>
          <tr><th>Description</th><th>Qty</th><th>Unit price</th><th>Tax</th><th /></tr>
        </thead>
        <tbody>
          {lines.map((l, i) => (
            <tr key={i}>
              <td><input aria-label={`Description ${i + 1}`} value={l.description} onChange={(e) => update(i, { description: e.target.value })} /></td>
              <td><input aria-label={`Quantity ${i + 1}`} value={l.quantity} onChange={(e) => update(i, { quantity: e.target.value })} size={4} /></td>
              <td><input aria-label={`Price ${i + 1}`} value={l.price} onChange={(e) => update(i, { price: e.target.value })} size={8} /></td>
              <td>
                <select aria-label={`Tax ${i + 1}`} value={l.tax_code} onChange={(e) => update(i, { tax_code: e.target.value as EditLine["tax_code"] })}>
                  <option value="standard">Standard</option>
                  <option value="reduced">Reduced</option>
                  <option value="exempt">Exempt</option>
                </select>
              </td>
              <td>
                {lines.length > 1 && (
                  <button type="button" aria-label={`Remove line ${i + 1}`} onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}>
                    ×
                  </button>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      <button type="button" onClick={() => setLines((ls) => [...ls, emptyLine()])}>Add line</button>
      <label>
        Discount % <input aria-label="Discount percent" value={discountPct} onChange={(e) => setDiscountPct(e.target.value)} size={5} />
      </label>
      <label>
        Notes <textarea value={notes} onChange={(e) => setNotes(e.target.value)} />
      </label>
      {totals && (
        <dl className="totals" aria-label="Totals">
          <dt>Subtotal</dt><dd>{formatCents(totals.subtotal_cents)}</dd>
          {totals.discount_cents > 0 && (<><dt>Discount</dt><dd>-{formatCents(totals.discount_cents)}</dd></>)}
          <dt>Tax</dt><dd>{formatCents(totals.tax_cents)}</dd>
          <dt>Total</dt><dd data-testid="total">{formatCents(totals.total_cents)}</dd>
        </dl>
      )}
      {error && <p role="alert">{error}</p>}
      <button type="submit" disabled={saving}>{saving ? "Saving…" : "Save draft"}</button>
    </form>
  );
}
