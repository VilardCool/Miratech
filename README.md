# Delta Group Consolidation (Odoo 20.0 Community)

Standalone books for each company in its own currency, plus group results in USD with intercompany
transactions and balances eliminated. Tested: all 9 automated tests pass on Odoo 20.0 (Python 3.12, PostgreSQL 16).

## Run with Docker

You need Docker (Docker Desktop on Windows/macOS, must be running) and this repository. The repository root
contains `docker-compose.yml`, which mounts the module into Odoo.

**1. Install the module with demo data** (creates database `delta`; one line, works in PowerShell and bash):
```
docker compose run --rm odoo odoo -d delta --with-demo -i delta_consolidation --stop-after-init --db_host=db --db_user=odoo --db_password=odoo
```
Odoo 20 loads demo data only with `--with-demo`. If you forgot it, load the data into the existing database with one command:
```
echo "env['delta.demo'].load(); env.cr.commit()" | docker compose run --rm -T odoo odoo shell -d delta --db_host=db --db_user=odoo --db_password=odoo
```
(PowerShell: `"env['delta.demo'].load(); env.cr.commit()" | docker compose run --rm -T odoo odoo shell -d delta --db_host=db --db_user=odoo --db_password=odoo`). It does nothing if the data already exists.

**2. Start Odoo:**
```
docker compose up
```
Open http://localhost:8069, choose database `delta`, log in as `admin` / `admin`.
In the company switcher (top right) switch on all four companies:
Delta US Inc. (USD), Delta Ukraine LLC (UAH), Delta Poland sp. z o.o. (PLN), Delta Group (Consolidation) (USD).

**3. Run the automated tests** (separate throw-away database):
```
docker compose run --rm odoo odoo -d delta_test --with-demo -i delta_consolidation --test-tags /delta_consolidation --stop-after-init --db_host=db --db_user=odoo --db_password=odoo
```
The end of the log must say `0 failed, 0 error(s) of 9 tests`.

**Start over:** `docker compose down -v` removes the containers and all databases.

Troubleshooting: a white page in a normal browser window usually means old cookies from another Odoo version on
localhost; use a private window. In PowerShell do not use `\` to continue lines; keep each command on one line.
Without Docker: Odoo 20.0 source, Python 3.12, PostgreSQL; the same `odoo` commands with `--addons-path` pointing to this folder's parent.

## Standard Odoo used / what was added
Standard: multi-company, currencies and per-company exchange rates, charts of accounts, customer invoices, credit notes,
vendor bills, journal entries and their posting, access rights and record rules (`security/ir.access.csv`), pivot view and its Excel export.
Added: an `intercompany` flag on accounts; consolidation link and in-transit account on companies; `delta.elimination`
(one posted entry per month in the consolidation company); `delta.consol.report` (translation to USD and results, pivot);
`delta.demo` (demo data loader); tests.
The standard accounting data of each company is never touched: eliminations are posted only in the consolidation company.

## Five steps for a controller (no technical help needed)
Menu: **Invoicing → Reporting → Group Consolidation**.
1. Open **Group results → New**. Month **March 2026**, "Year to date", press **Compute**.
2. Read the four figures on the form: *Balance sheet check* = 0, *Intercompany left in group* = 0,
   *Group net profit* ≈ 429,384, *In transit* = 30,000 (payment sent 31 March, received 1 April).
3. Press **Group results (USD)**: income shows only outside-client sales (account 401000, total 795,000); accounts 402000 and 503000 total 0.
4. Press **Standalone results**: each company in its own currency. Delta Ukraine's 402000 is 5,545,000 UAH, Delta Poland's 401000 is 1,210,000 PLN.
   These are the real books: the same figures appear in Journal Items of that company alone.
5. Open **Eliminations → ELIM 2026-03 → the entry**: each line names the company, account and partner removed. Ukraine's 50,000 invoice
   is removed in March; Delta US's booking of it (2 April) is removed in ELIM 2026-04 (compute April to create it); the 30,000 in-transit line reverses in April.

## Known limits
The report reads all posted lines of a company in Python (fine for thousands of lines; larger data needs SQL aggregation).
Demo exchange rates are invented. See `DECISION_NOTE.md` and `ASSUMPTIONS.md`.
