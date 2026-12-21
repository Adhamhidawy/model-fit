import { useCallback, useEffect, useState } from "react";
import { api } from "../api";
import { STATUS_LABELS, formatCents, toCents } from "../lib/format";

interface Props {
  id: number;
  onBack: () => void;
}

export function InvoiceDetail({ id, onBack }: Props) {
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const [inv, setInv] = useState<any>(null);
  const [amount, setAmount] = useState("");
  const [paidOn, setPaidOn] = useState(new Date().toISOString().slice(0, 10));
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(() => api.getInvoice(id).then(setInv).catch((e) => setError(String(e))), [id]);

  useEffect(() => {
    reload();
  }, [reload]);

  async function act(fn: () => Promise<unknown>) {
    setError(null);
    try {
      await fn();
      await reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  if (!inv) return <p>Loading…</p>;

  return (
    <section>
      <button onClick={onBack}>← All invoices</button>
      <h2>
        {inv.number ?? "Draft invoice"} <small>{STATUS_LABELS[inv.status]}</small>
      </h2>
      <p>
        {inv.customer_name} · issued {inv.issue_date} · due {inv.due_date}
      </p>
      <table>
        <tbody>
          {inv.lines.map((l: { id: number; description: string; quantity: number; unit_price_cents: number }) => (
            <tr key={l.id}>
              <td>{l.description}</td>
              <td className="num">{l.quantity}</td>
              <td className="num">{formatCents(l.unit_price_cents)}</td>
              <td className="num">{formatCents(l.quantity * l.unit_price_cents)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <dl className="totals">
        <dt>Subtotal</dt><dd>{formatCents(inv.totals.subtotal_cents)}</dd>
        <dt>Discount</dt><dd>-{formatCents(inv.totals.discount_cents)}</dd>
        <dt>Tax</dt><dd>{formatCents(inv.totals.tax_cents)}</dd>
        <dt>Total</dt><dd>{formatCents(inv.totals.total_cents)}</dd>
        <dt>Paid</dt><dd>{formatCents(inv.paid_cents)}</dd>
        <dt>Balance</dt><dd>{formatCents(inv.balance_cents)}</dd>
      </dl>
      {error && <p role="alert">{error}</p>}
      {inv.status === "draft" && <button onClick={() => act(() => api.sendInvoice(id))}>Send</button>}
      {(inv.status === "draft" || inv.status === "sent") && inv.payments.length === 0 && (
        <button onClick={() => act(() => api.voidInvoice(id))}>Void</button>
      )}
      {(inv.status === "sent" || inv.status === "partially_paid") && (
        <form
          onSubmit={(e) => {
            e.preventDefault();
            const cents = toCents(amount);
            if (cents === null) return setError("Enter an amount like 120.50");
            act(() => api.recordPayment(id, { amount_cents: cents, paid_on: paidOn, method: "bank_transfer" }));
          }}
        >
          <input aria-label="Payment amount" value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="Amount" />
          <input aria-label="Payment date" type="date" value={paidOn} onChange={(e) => setPaidOn(e.target.value)} />
          <button type="submit">Record payment</button>
        </form>
      )}
      <h3>Payments</h3>
      {inv.payments.length === 0 ? (
        <p>None yet.</p>
      ) : (
        <ul>
          {inv.payments.map((p: { id: number; paid_on: string; amount_cents: number; method: string }) => (
            <li key={p.id}>
              {p.paid_on}: {formatCents(p.amount_cents)} ({p.method})
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
