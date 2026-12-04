# Finance for an autonomous company: what VibeMind needs

Status 2026-12-01: plan for decision. Nothing here is built. Assumes a small company based in
Germany; the tax and filing parts change with legal form and country (see open questions).

## Principle

Agents prepare, check and report. A human releases money and signs filings. No agent ever holds
payment credentials. Every booking is traceable to a document, and nothing is deleted or
overwritten after the fact.

## The nine building blocks

### 1. Ledger (the foundation)
- Chart of accounts (a standard one such as SKR 03 or SKR 04, so the tax advisor can take it over).
- Double-entry journal: every booking has date, amount, accounts, tax code and a link to its document.
- Document store: every invoice and receipt as a file, with hash and upload time.
- Immutable history: corrections are new bookings, never edits (the German GoBD rule).

### 2. Money in
- Customers, offers, invoices with consecutive numbers.
- E-invoices (XRechnung or ZUGFeRD): receiving them has been mandatory in Germany since 2025,
  sending them is being phased in.
- Open items, payment matching, reminders in stages.
- Recurring revenue if there are subscriptions: plan, renewal, churn.

### 3. Money out
- Incoming invoices: capture, read out (supplier, amount, tax, due date), check against an order.
- Approval before payment, with limits by amount.
- Payment proposals (a list for the human to release in the bank, not a transfer by an agent).
- Recurring costs: software subscriptions, hosting, and the model and API costs of every agent
  and every Space. This is the largest variable cost of an autonomous company.

### 4. Bank and cash
- Read-only bank feed (account statements), no write access.
- Reconciliation: each bank line matched to a booking or flagged as open.
- Cash position today, liquidity forecast for the next 13 weeks, runway in months.

### 5. Tax and compliance
- VAT: tax code on every booking, the periodic advance return prepared as a draft.
- Export for the tax advisor (DATEV format) and the year-end handover.
- Retention of documents and bookings for the legal period, and a short written description of
  the process (Verfahrensdokumentation).
- Cross-border sales, if any: reverse charge, EC sales list, OSS.

### 6. Payroll and people
- Usually outsourced. Finance only needs the results: salary bookings, taxes and social
  contributions due, and the payment dates.

### 7. Planning and control
- Budget per Space and per agent, compared with actuals every month.
- Profit and loss per Space, cost per task, margin per product.
- Alerts: budget exceeded, unusual booking, invoice overdue, runway below a threshold.

### 8. Governance for autonomy
- Roles: who may book, who may approve, who may release payments.
- Limits by amount, a second person above a threshold.
- Audit log of every action by an agent, with the document it relied on.
- An independent check after every write: was the booking really stored, does the sum still balance.
- A stop switch that puts finance into read-only mode.

### 9. Reporting
- Monthly close as a checklist (bank reconciled, open items reviewed, accruals booked, VAT draft ready).
- One page for the owner: cash, runway, revenue, costs by Space, open receivables and payables.
- Quarterly and yearly reports for the tax advisor, bank or investors.

## Order of building

| Phase | Content | Autonomy |
|---|---|---|
| 0 | Costs and documents: capture receipts, categories, monthly totals, model costs per Space | Agents record and report, nothing leaves the system. |
| 1 | Ledger and bank (read-only): journal, chart of accounts, reconciliation, cash position | Agents book drafts, a human confirms. |
| 2 | Money in: customers, invoices, e-invoice, open items, reminders | Agents write invoices, a human sends them. |
| 3 | Money out: incoming invoices, approvals, payment proposals | Agents propose, a human releases in the bank. |
| 4 | Tax: VAT draft, export for the tax advisor, retention | Agents prepare, the tax advisor files. |
| 5 | Planning: budgets, forecast, runway, alerts, monthly close | Agents run the close and escalate deviations. |

## What fits the trial run of the Custom Space

Stage 1 of the Custom Space can build a self-contained app with a page and routes under `/api/`.
It has no database, no bank access and no secrets yet. Phase 0 fits exactly:

**Space "Belege und Kosten" (documents and costs)**
- Record a document: date, supplier, amount, tax rate, category, note.
- List and filter by month and category.
- Monthly total per category, and total VAT.
- Mark a document as checked.
- Export a month as CSV.

It is useful from the first day, needs nothing external, and its data model (document, category,
tax code) is the one the ledger of phase 1 builds on.

## Open questions

1. Legal form and country of the company, and whether it charges VAT.
2. Is there a tax advisor, and does the handover run through DATEV?
3. Which bank, and does it offer a read-only interface?
4. How many invoices go out and come in per month?
5. Are there employees, or only the owner?
6. Should finance cover only the company, or also the costs of VibeMind itself (agents, hosting) as a first-class view?
