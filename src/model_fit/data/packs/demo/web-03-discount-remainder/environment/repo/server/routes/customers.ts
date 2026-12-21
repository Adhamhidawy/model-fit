import { Router } from "express";
import { z } from "zod";
import type { Db } from "../db";
import { createCustomer, getCustomer, searchCustomers, updateCustomer } from "../repo/customers";
import { customerInput, customerPatch, pageQuery } from "../lib/validation";

export function customerRoutes(db: Db): Router {
  const r = Router();

  r.get("/", (req, res) => {
    const { page, pageSize } = pageQuery.parse(req.query);
    const q = z.string().default("").parse(req.query.q);
    res.json(searchCustomers(db, q.trim(), page, pageSize));
  });

  r.post("/", (req, res) => {
    res.status(201).json(createCustomer(db, customerInput.parse(req.body)));
  });

  r.get("/:id", (req, res) => {
    res.json(getCustomer(db, z.coerce.number().int().parse(req.params.id)));
  });

  r.patch("/:id", (req, res) => {
    res.json(updateCustomer(db, z.coerce.number().int().parse(req.params.id), customerPatch.parse(req.body)));
  });

  return r;
}
