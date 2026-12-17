# Store Operations Agent

A reliable, CLI-based AI agent built for the **Express Analytics Store Operations Starter Kit** (`store_api/`). It investigates revenue drops using grounded pandas analysis, proposes fixes with deterministic policy guardrails, requires explicit human approval before executing writes, handles API faults (`429` rate limits, silent price failures, and status propagation lag), saves structured JSON traces, and includes automated `pytest` evaluations[cite: 2, 3].

## Project Structure

```text
store-ops-starter-kit/
├── store_api/                 # Pre-built mock e-commerce API (unchanged)
├── agent/
│   ├── client.py              # Mock API wrapper with HTTP 429 retry/backoff
│   ├── policy.py              # Deterministic safety checks in Python
│   ├── analysis.py            # Pandas-based exact metrics & root cause analysis
│   ├── tools.py               # Safe write tools + read-back verification
│   ├── tracer.py              # Structured JSON trace logger
│   └── workflow.py            # Gemini diagnosis/plan + fallback + policy preview
├── tests/
│   ├── test_store_api.py      # Starter kit tests
│   ├── test_policy.py         # Policy guardrail tests
│   ├── test_write_verification.py # Silent write failure & retry tests
│   └── test_diagnosis.py      # Planted issue & seed metric tests
├── traces/                    # Saved JSON run traces (run_*.json)
├── main.py                    # Human-in-the-loop CLI entry point
└── .env.example               # Template for environment variables
```

## Setup & Installation

Requires **Python 3.11+**[cite: 3].

```powershell
# 1. Create and activate virtual environment
python -m venv .venv
.venv\Scripts\Activate.ps1

# 2. Install starter kit + agent dependencies
pip install -e ".[dev]"
pip install requests pandas python-dotenv google-genai pytest
```

Create a `.env` file in the project root:

```env
GEMINI_API_KEY=your_gemini_api_key_here
STORE_API_URL=[http://127.0.0.1:8100](http://127.0.0.1:8100)
```

## How to Run

### 1. Start the Mock Store API (Terminal 1)

```powershell
store-api
```

The API runs on `http://127.0.0.1:8100` (docs at `http://127.0.0.1:8100/docs`)[cite: 3].

### 2. Run the Agent (Terminal 2)

```powershell
python main.py
```

The agent will:
1. Fetch `/products`, `/metrics`, `/change-history`, and `/restock-orders` with automatic `429` retry/backoff[cite: 2, 3].
2. Compute baseline vs. recent metrics in `pandas` (no LLM arithmetic)[cite: 2].
3. Generate a grounded diagnosis and proposed action plan using **Gemini (`gemini-2.5-flash`)** (with a deterministic fallback if the API key is missing or rate-limited).
4. Run deterministic policy checks on each proposed action and prompt for human approval (`[y/N]`)[cite: 2].
5. Execute approved writes with read-back verification (retrying once on silent price-update failure and waiting for the ~2s status propagation lag)[cite: 2, 3].
6. Save a structured trace JSON file to `traces/run_<timestamp>.json`[cite: 2].

### 3. Run Automated Tests

With `store-api` running in Terminal 1:

```powershell
pytest -v
```

*(Note: `test_write_verification.py` and `test_diagnosis.py` use `POST /admin/reset` and `POST /admin/faults` for deterministic testing[cite: 2, 3].)*

## Example Run Output

```text
=== Store Operations Agent ===
Target API: [http://127.0.0.1:8100](http://127.0.0.1:8100)
Query: Revenue is down about 20% recently even though traffic is roughly flat. Find out why and propose fixes.

1) Fetching store data and running pandas analysis...
2) Generating grounded diagnosis and proposed fixes...

--- Diagnosis ---
Store revenue dropped by 18.24% (from a baseline average of $16,113.10 to $13,173.40 daily) between November 1 and November 30, 2026, while store traffic remained roughly flat with views changing by only -1.5%. The primary root causes are an automated price hike on AeroPod Pro Wireless Earbuds, accidental product hiding for ErgoStand Aluminum Laptop Riser, stockouts in Braided USB-C Cable, and an urgent stockout risk for Luma Desk Lamp Pro.

--- Root Causes & Risks ---
- SKU-001 (AeroPod Pro Wireless Earbuds): flags=['SHARP_REVENUE_DROP'], daily_rev_delta=$-2090.2
- SKU-014 (ErgoStand Aluminum Laptop Riser): flags=['HIDDEN_PRODUCT', 'SHARP_REVENUE_DROP'], daily_rev_delta=$-1577.6
- SKU-019 (Braided USB-C Cable 2m): flags=['OUT_OF_STOCK', 'SHARP_REVENUE_DROP'], daily_rev_delta=$-96.3
- SKU-008 (Luma Desk Lamp Pro): flags=['URGENT_STOCKOUT_RISK'], daily_rev_delta=$25.9

--- Proposed Actions (Policy Checked) ---
  [1] update_price | SKU-001 -> 99.0 | Policy: ALLOWED
      Reason: Revert price hike from $139.00 back to $99.00 to recover conversion.
      Check:  Allowed: $139.00 -> $99.00 (-28.8%) meets all pricing policies.
  [2] update_status | SKU-014 -> active | Policy: ALLOWED
      Reason: Restore visibility for SKU-014; currently hidden with 240 units in stock.
      Check:  Status toggle permitted.
  [3] create_restock_order | SKU-008 -> 300 | Policy: ALLOWED
      Reason: Only 3.0 days of stock remaining (105 units).
      Check:  Allowed: restock quantity 300 is within supplier limit (400).

Approve executing the ALLOWED actions above? [y/N]: y

--- Executing & Verifying Changes ---
  [VERIFIED] Price updated and verified for SKU-001: $139.00 -> $99.00 (attempts: 2).
  [VERIFIED] Status updated and verified for SKU-014: hidden -> active.
  [VERIFIED] Restock order RO-003 created for SKU-008: 300 units ($8400.00).

Trace saved to: traces\run_20261217_180402.json
```

### Test Output

```text
pytest -v
...
14 passed in 1.63s
```

## Design Choices

- **Grounded Math in Code:** All period comparisons, conversion rates, revenue deltas, and days-of-stock calculations are computed in `pandas` (`agent/analysis.py`) rather than asking the LLM to do arithmetic over raw JSON[cite: 2].
- **Deterministic Policy Guardrails:** Business rules (`price >= unit_cost`, max `30%` single-step price change, no discounting when `stock == 0`, and restock quantity within `supplier_max_restock`) are enforced in Python (`agent/policy.py`) before any write tool executes[cite: 2].
- **Human-in-the-Loop Safety:** No write endpoint is called until the user explicitly approves the policy-checked action plan in the CLI[cite: 2].
- **Fault Tolerance & Verification:**
  - `agent/client.py` automatically retries HTTP `429` responses respecting the `Retry-After` header with exponential backoff[cite: 2, 3].
  - `execute_price_update` reads back the product after every write, retries once on silent failure, and reports `failed_readback_verification` honestly if it still fails[cite: 2].
  - `execute_status_update` waits for the ~2s propagation delay before verifying the updated status via read-back[cite: 2, 3].
- **Structured Local Tracing:** Every run writes a timestamped JSON trace (`traces/run_*.json`) capturing tool calls, inputs/outputs, latency, policy decisions, and token usage (when Gemini responds)[cite: 2].

## What I Would Improve With More Time

- **Selective Per-Action Approval:** Allow approving individual items (e.g., `1,3`) instead of all-or-nothing (`y/N`).
- **Rollback Helper:** Add a CLI command to revert recent agent writes using `/change-history`[cite: 3].
- **Transient LLM Retry:** Add retry/backoff for temporary Gemini rate-limit errors before falling back to the deterministic planner.
- **Richer Eval Coverage:** Add a dedicated test verifying HTTP `429` backoff behavior and status propagation lag end-to-end against a live server.