import os
from dotenv import load_dotenv

from agent.client import StoreAPIClient
from agent.tracer import RunTracer
from agent.workflow import (
    execute_approved_actions,
    gather_and_analyze,
    generate_diagnosis_and_plan,
    preview_policy_checks,
)

load_dotenv()

DEFAULT_QUERY = "Revenue is down about 20% recently even though traffic is roughly flat. Find out why and propose fixes."


def main() -> None:
    base_url = os.getenv("STORE_API_URL", "http://127.0.0.1:8100")
    client = StoreAPIClient(base_url=base_url)
    tracer = RunTracer()

    print("\n=== Store Operations Agent ===")
    print(f"Target API: {base_url}")
    print(f"Query: {DEFAULT_QUERY}\n")

    # 1. Investigate & compute exact metrics in pandas
    print("1) Fetching store data and running pandas analysis...")
    analysis = gather_and_analyze(client, tracer)

    # 2. Generate diagnosis & action plan with Gemini
    print("2) Generating grounded diagnosis and proposed fixes...")
    plan = generate_diagnosis_and_plan(DEFAULT_QUERY, analysis, tracer)

    print("\n--- Diagnosis ---")
    print(plan["diagnosis_summary"])
    print("\n--- Root Causes & Risks ---")
    for rc in plan["root_causes"]:
        print(f"  - {rc}")

    # 3. Deterministic policy check preview
    proposed = preview_policy_checks(client, plan.get("proposed_actions", []))
    print("\n--- Proposed Actions (Policy Checked) ---")
    for idx, act in enumerate(proposed, start=1):
        status = "ALLOWED" if act["policy_allowed"] else "BLOCKED"
        print(
            f"  [{idx}] {act['action']} | {act['product_id']} -> {act['value']} "
            f"| Policy: {status}\n      Reason: {act['reason']}\n      Check:  {act['policy_reason']}"
        )

    allowed_actions = [a for a in proposed if a["policy_allowed"]]
    if not allowed_actions:
        print("\nNo policy-allowed actions to execute.")
        trace_path = tracer.save()
        print(f"Trace saved to: {trace_path}")
        return

    # 4. Explicit Human-in-the-Loop approval
    choice = input("\nApprove executing the ALLOWED actions above? [y/N]: ").strip().lower()
    tracer.log_event("human_approval", "cli_prompt", outputs={"approved": choice == "y"})

    if choice != "y":
        print("Execution cancelled by user. No changes were applied.")
        trace_path = tracer.save()
        print(f"Trace saved to: {trace_path}")
        return

    # 5. Execute writes with read-back verification
    print("\n--- Executing & Verifying Changes ---")
    results = execute_approved_actions(client, tracer, allowed_actions)
    for res in results:
        print(f"  [{res['status'].upper()}] {res['message']}")

    trace_path = tracer.save()
    print(f"\nTrace saved to: {trace_path}")


if __name__ == "__main__":
    main()