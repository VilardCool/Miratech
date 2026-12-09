# Assumptions
1. Odoo 20.0 Community; account codes are shared across all companies including the consolidation company (mapping by code).
2. Group currency is USD; the consolidation company is a bookkeeping shell with no operations.
3. Fiscal year is the calendar year; 2026 is the first year, no opening balances, no prior-year profit.
4. Intercompany invoices, credit notes and payments are denominated in USD; the loan is in USD.
5. Intercompany accounts are flagged by account; the other company is identified by the partner of the line.
6. Monthly intercompany services are fully expensed by Delta US; nothing is capitalised or held in inventory, so there is no unrealised profit to eliminate.
7. The loan bears no interest; no interest income or expense exists.
8. UAH/PLN books revalue open USD intercompany balances at month-end; the exchange difference stays in the standalone P&L and in the group P&L (IAS 21), it is not eliminated.
9. Translation: P&L per line at its date rate, assets/liabilities at closing rate, equity at historical rate; the difference is a cumulative translation adjustment.
10. Rates are monthly (valid from the 1st); the demo rates are invented.
11. Share capital of the subsidiaries equals Delta US's investment (100,000 USD each); no goodwill or minorities.
12. Eliminations are per month on activity, not on open items; reconciliation of invoices to payments is not required.
13. A payment booked by only one side is treated as cash in transit until the other side books it.
14. Credit notes are eliminated like invoices, with the sign reversed.
15. Only posted entries count; draft entries are ignored.
16. Locking an elimination is a manual review step by an accounting manager.
17. The consolidated report is computed on demand and stored as lines; it is a snapshot, rerun after changes.
18. Elimination entries date at month end and are in the consolidation company's currency (USD).
19. Taxes on intercompany invoices are ignored (no taxes in the demo).
20. The admin user can see all four companies; real access rights are out of scope.
