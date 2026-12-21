import { Router } from "express";
import { z } from "zod";
import type { Db } from "../db";
import { createInvoice, getInvoice, listInvoices, sendInvoice, updateDraft, voidInvoice } from "../repo/invoices";
import { recordPayment } from "../repo/payments";
import { invoiceInput, invoicePatch, isoDate, pageQuery, paymentInput } from "../lib/validation";

const listQuery = pageQuery.extend({
  status: z.enum(["draft", "sent", "partially_paid", "paid", "void"]).optional(),
  customerId: z.coerce.number().int().positive().optional(),
  from: isoDate.optional(),
  to: isoDate.optional(),
});

const idParam = z.coerce.number().int().positive();

export function invoiceRoutes(db: Db): Router {
  const r = Router();

  r.get("/", (req, res) => {
    const q = listQuery.parse(req.query);
    res.json(listInvoices(db, { status: q.status, customer_id: q.customerId, from: q.from, to: q.to }, q.page, q.pageSize));
  });

  r.post("/", (req, res) => {
    res.status(201).json(createInvoice(db, invoiceInput.parse(req.body)));
  });

  r.get("/:id", (req, res) => {
    res.json(getInvoice(db, idParam.parse(req.params.id)));
  });

  r.patch("/:id", (req, res) => {
    res.json(updateDraft(db, idParam.parse(req.params.id), invoicePatch.parse(req.body)));
  });

  r.post("/:id/send", (req, res) => {
    res.json(sendInvoice(db, idParam.parse(req.params.id)));
  });

  r.post("/:id/void", (req, res) => {
    res.json(voidInvoice(db, idParam.parse(req.params.id)));
  });

  r.post("/:id/payments", (req, res) => {
    res.status(201).json(recordPayment(db, idParam.parse(req.params.id), paymentInput.parse(req.body)));
  });

  return r;
}
