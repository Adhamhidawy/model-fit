import express from "express";
import type { Db } from "./db";
import { errorHandler } from "./lib/errors";
import { customerRoutes } from "./routes/customers";
import { invoiceRoutes } from "./routes/invoices";
import { reportRoutes } from "./routes/reports";

export function createApp(db: Db) {
  const app = express();
  app.use(express.json({ limit: "1mb" }));
  app.get("/api/health", (_req, res) => {
    res.json({ ok: true });
  });
  app.use("/api/customers", customerRoutes(db));
  app.use("/api/invoices", invoiceRoutes(db));
  app.use("/api/reports", reportRoutes(db));
  app.use(errorHandler);
  return app;
}
