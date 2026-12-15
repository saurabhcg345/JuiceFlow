# JuiceFlow

JuiceFlow is a local point-of-sale and shop operations app for a single juice shop. It supports quick billing, kitchen/pickup order handling, ingredient inventory, and business reports. It runs on a Windows desktop and stores shop data in a local SQLite database.

## Features

- **Dashboard:** today's accepted sales, cash collected, unpaid order balance, order activity, recent orders, and low-stock alerts.
- **Quick Billing:** searchable and category-filtered menu, cart quantity controls, order token, and immediate Cash or pay-at-pickup choice.
- **Order Queue:** Preparing → Ready → Delivered workflow, eligible unpaid order cancellation, cash settlement, partial payments, and payment/status history.
- **Business Reports:** daily, monthly, and custom-range sales; product quantities and revenue; cash collections; historical payment method breakdown; outstanding orders.
- **Inventory:** ingredient catalog, recipes, supplier purchases, adjustments, wastage, reversals, current stock, and movement history.
- **Shop setup:** shop name, contact information, currency, and business timezone.
- **Catalog:** categories, products, and suppliers.

## Technology

- Python 3.10 or newer
- Streamlit
- SQLite with foreign keys and versioned migrations
- Plotly charts and pandas tables
- Integer paise for money and canonical integer micro-units for inventory

## Windows installation

Open PowerShell in the project folder and create a virtual environment:

```powershell
py -3 -m venv .venv
```

Install dependencies using the environment's Python:

```powershell
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

## Run JuiceFlow

```powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The app opens in a browser. No demo account or login is required; the current release is a single-shop local application without user authentication. Keep the Windows account and device access restricted to shop staff.

## Starter juice menu

To add the editable 20-juice demo menu to the configured database, run:

```powershell
.\.venv\Scripts\python.exe -m juiceflow.services.starter_menu
```

The seed is repeatable: it fills missing categories, products, recipes, and ingredients without replacing existing product prices or recipes. New ingredients receive opening stock through the inventory ledger. A compatible existing ingredient below the starter stock level receives one ledgered top-up; existing balances are never reset, and each ingredient is marked so the top-up cannot repeat. Product prices and recipes can then be edited through Product Management and Recipe Management. Product illustrations are local SVG files in `juiceflow/assets/products` and do not require an internet connection.

## Database and backups

By default, data is stored at `data/juiceflow.sqlite3` under the project directory. Migrations run automatically at startup. To use another database for the current PowerShell session:

```powershell
$env:JUICEFLOW_DB_PATH = 'D:\ShopData\juiceflow.sqlite3'
.\.venv\Scripts\python.exe -m streamlit run app.py
```

The configured database path is local to this machine. For a backup, stop the app and copy the SQLite database file to a protected backup location. Keep backups access-controlled and verify one can be restored before relying on it. Do not commit a database or backup to source control.

## Important business rules

- New payments are Cash-only. Historical non-Cash payment records remain stored and are identified separately in reports.
- Sales are accepted order value and exclude cancelled orders. Collections are successful payment records. Outstanding is the remaining balance on non-cancelled orders.
- Date-filtered collection totals use payment date. Outstanding balances in those reports use the selected order business-date range; these figures have different scopes.
- Daily order tokens use the configured shop timezone. Internal order IDs are separate and persistent.
- POS order acceptance rechecks recipes and stock, then records order snapshots and ingredient deductions atomically.
- Only unpaid Preparing orders can be cancelled. Cancellation records history and reverses sale movements in the append-only stock ledger.
- Product prices are stored in integer paise. Inventory quantities are stored as integer micro-units. Avoid editing the database directly; use the app so validation and history protections apply.
- Historical orders, payment records, and stock movements are retained. Corrections are recorded through supported history/reversal workflows.

## Known limitations

- JuiceFlow is a single-shop local application. It does not provide authentication, cloud synchronization, or multi-device coordination.
- There is no customer management, expense/profit accounting, tax/GST reporting, refunds, or supplier payment tracking.
- Order cancellation is limited to unpaid orders still Preparing. Settled orders require an out-of-app resolution; the app does not issue refunds.
- Reports are operational summaries, not accounting or tax statements. Historical methods remain visible in the report breakdown but cannot be used for new payments.

## Tests and checks

Run the test suite and local checks from the project folder:

```powershell
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m compileall -q app.py juiceflow tests
.\.venv\Scripts\python.exe -m pip check
```

Tests use temporary SQLite databases. To smoke-test Streamlit without touching shop data:

```powershell
$env:JUICEFLOW_DB_PATH = "$env:TEMP\juiceflow-smoke.sqlite3"
.\.venv\Scripts\python.exe -m streamlit run app.py
```

## Project structure

- `app.py` wires Streamlit navigation and page rendering.
- `juiceflow/ui/pages` contains the screens.
- `juiceflow/services` contains business rules and use cases.
- `juiceflow/database` contains repositories, SQLite connection/transaction management, and migrations.
- `juiceflow/utils` contains shared validation, money, quantity, and error helpers.
- `tests` contains isolated database and workflow tests.

Schema migrations are numbered modules under `juiceflow/database/migrations` and recorded in `schema_migrations`. Back up the database before replacing application code or manually changing the schema.
