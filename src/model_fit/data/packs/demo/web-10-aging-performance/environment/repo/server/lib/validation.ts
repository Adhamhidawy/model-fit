import { z } from "zod";
import { isIsoDate } from "./dates";

export const isoDate = z.string().refine(isIsoDate, { message: "expected a YYYY-MM-DD date" });

export const REGIONS = ["US-CA", "US-NY", "US-OR", "US-TX", "EU-DE", "EU-FR"] as const;

export const customerInput = z.object({
  name: z.string().trim().min(1).max(120),
  email: z.email(),
  region: z.enum(REGIONS),
  tax_exempt: z.boolean().default(false),
  terms_days: z.union([z.literal(15), z.literal(30), z.literal(60)]).default(30),
});

export const customerPatch = customerInput.partial();

export const lineInput = z.object({
  description: z.string().trim().min(1).max(200),
  quantity: z.number().int().min(1).max(100_000),
  unit_price_cents: z.number().int().min(0),
  tax_code: z.enum(["standard", "reduced", "exempt"]).default("standard"),
});

export const discountInput = z
  .discriminatedUnion("type", [
    z.object({ type: z.literal("none") }),
    z.object({ type: z.literal("percent"), basis_points: z.number().int().min(0).max(10_000) }),
    z.object({ type: z.literal("fixed"), amount_cents: z.number().int().min(0) }),
  ])
  .default({ type: "none" });

export const invoiceInput = z.object({
  customer_id: z.number().int().positive(),
  issue_date: isoDate,
  lines: z.array(lineInput).min(1).max(200),
  discount: discountInput,
  notes: z.string().max(2000).optional(),
});

export const invoicePatch = invoiceInput.omit({ customer_id: true }).partial();

export const paymentInput = z.object({
  amount_cents: z.number().int().positive(),
  paid_on: isoDate,
  method: z.enum(["card", "bank_transfer", "cash", "check"]).default("bank_transfer"),
  reference: z.string().max(100).optional(),
});

export const pageQuery = z.object({
  page: z.coerce.number().int().min(1).default(1),
  pageSize: z.coerce.number().int().min(1).max(100).default(20),
});
