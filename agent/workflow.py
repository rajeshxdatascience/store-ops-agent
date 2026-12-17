import json
import os
import time
from typing import Any

from dotenv import load_dotenv
from google import genai
from google.genai import types

from agent.analysis import analyze_store_data
from agent.client import StoreAPIClient
from agent.policy import check_price_update_policy, check_restock_policy
from agent.tools import (
    execute_price_update,
    execute_restock_order,
    execute_status_update,
)
from agent.tracer import RunTracer

load_dotenv()


def gather_and_analyze(client: StoreAPIClient, tracer: RunTracer) -> dict[str, Any]:
    """Fetch store data via read endpoints and compute grounded diagnostics in pandas."""
    t0 = time.monotonic()
    products = client.get_products()
    tracer.log_event("read_tool", "get_products", outputs={"count": len(products)}, latency_ms=(time.monotonic() - t0) * 1000)

    t0 = time.monotonic()
    metrics = client.get_metrics()
    tracer.log_event("read_tool", "get_metrics", outputs={"count": len(metrics)}, latency_ms=(time.monotonic() - t0) * 1000)

    t0 = time.monotonic()
    change_history = client.get_change_history()
    tracer.log_event("read_tool", "get_change_history", outputs={"count": len(change_history)}, latency_ms=(time.monotonic() - t0) * 1000)

    t0 = time.monotonic()
    restock_orders = client.get_restock_orders()
    tracer.log_event("read_tool", "get_restock_orders", outputs={"count": len(restock_orders)}, latency_ms=(time.monotonic() - t0) * 1000)

    t0 = time.monotonic()
    analysis = analyze_store_data(products, metrics, change_history, restock_orders)
    tracer.log_event("analysis", "analyze_store_data", outputs=analysis, latency_ms=(time.monotonic() - t0) * 1000)
    return analysis


def _build_fallback_plan(analysis: dict[str, Any]) -> dict[str, Any]:
    """Deterministic fallback proposal if GEMINI_API_KEY is missing or rate-limited."""
    actions: list[dict[str, Any]] = []
    for item in analysis["flagged_issues"]:
        sku = item["product_id"]
        flags = item["flags"]

        # Revert sharp price hike if change history shows a recent jump
        if "SHARP_REVENUE_DROP" in flags and item["change_history"]:
            price_changes = [c for c in item["change_history"] if c["field"] == "price"]
            if price_changes:
                old_price = float(price_changes[-1]["old_value"])
                actions.append(
                    {
                        "action": "update_price",
                        "product_id": sku,
                        "value": old_price,
                        "reason": f"Revert price hike from ${item['price']:.2f} back to ${old_price:.2f} to recover conversion.",
                    }
                )

        # Unhide active-stock products
        if "HIDDEN_PRODUCT" in flags and item["stock"] > 0:
            actions.append(
                {
                    "action": "update_status",
                    "product_id": sku,
                    "value": "active",
                    "reason": f"Restore visibility for {sku}; currently hidden with {item['stock']} units in stock.",
                }
            )

        # Place restock order only for urgent stockout risks without an open order
        if "URGENT_STOCKOUT_RISK" in flags and not item["has_open_restock_order"]:
            qty = min(300, int(item["supplier_max_restock"]))
            actions.append(
                {
                    "action": "create_restock_order",
                    "product_id": sku,
                    "value": qty,
                    "reason": f"Only {item['days_of_stock_remaining']} days of stock remaining ({item['stock']} units).",
                }
            )

    return {
        "diagnosis_summary": "Deterministic fallback diagnosis generated from pandas analysis.",
        "root_causes": [
            f"{i['product_id']} ({i['name']}): flags={i['flags']}, daily_rev_delta=${i['daily_revenue_delta']}"
            for i in analysis["flagged_issues"]
        ],
        "proposed_actions": actions,
    }


def generate_diagnosis_and_plan(
    user_query: str, analysis: dict[str, Any], tracer: RunTracer
) -> dict[str, Any]:
    """Use Gemini to turn grounded pandas metrics into a diagnosis and structured action plan."""
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        plan = _build_fallback_plan(analysis)
        tracer.log_event("llm_plan", "fallback_no_api_key", outputs=plan)
        return plan

    prompt = f"""
You are a Store Operations AI Agent.
Store manager question: "{user_query}"

Here is the verified pandas analysis of the last 30 days (do NOT invent numbers; cite only these numbers):
{json.dumps(analysis, indent=2)}

Return a valid JSON object with EXACTLY this schema:
{{
  "diagnosis_summary": "Short 2-3 sentence summary citing exact revenue % drop, views % change, and main root causes.",
  "root_causes": [
    "Bullet citing exact SKU ID, issue, change history actor/event if any, and exact numbers."
  ],
  "proposed_actions": [
    {{
      "action": "update_price" | "update_status" | "create_restock_order",
      "product_id": "SKU-XXX",
      "value": 99.0 or "active" or 300,
      "reason": "Short grounded reason"
    }}
  ]
}}

Rules:
- Do NOT propose duplicate restock orders if has_open_restock_order is true.
- Do NOT discount out-of-stock products (stock == 0).
- Only include actions needed to fix the diagnosed root causes and urgent risks.
"""

    t0 = time.monotonic()
    try:
        llm_client = genai.Client(api_key=api_key)
        response = llm_client.models.generate_content(
            model="gemini-3.5-flash-lite",
            contents=prompt,
            config=types.GenerateContentConfig(
                response_mime_type="application/json",
                temperature=0.0,
            ),
        )
        plan = json.loads(response.text)
        usage = getattr(response, "usage_metadata", None)
        tracer.metadata["llm_model"] = "gemini-3.5-flash-lite"
        if usage is not None:
            tracer.metadata["token_usage"] = {
                "prompt_tokens": getattr(usage, "prompt_token_count", None),
                "output_tokens": getattr(usage, "candidates_token_count", None),
                "total_tokens": getattr(usage, "total_token_count", None),
            }
        tracer.log_event(
            "llm_plan",
            "gemini_diagnosis_and_plan",
            inputs={"query": user_query},
            outputs=plan,
            latency_ms=(time.monotonic() - t0) * 1000,
        )
        return plan
    except Exception as exc:
        plan = _build_fallback_plan(analysis)
        tracer.log_event(
            "llm_plan",
            "gemini_error_fallback",
            outputs={"error": str(exc), "fallback_plan": plan},
            latency_ms=(time.monotonic() - t0) * 1000,
        )
        return plan


def preview_policy_checks(
    client: StoreAPIClient, proposed_actions: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Attach deterministic policy status to each proposed action before asking the human."""
    enriched = []
    for action in proposed_actions:
        product = client.get_product(action["product_id"])
        act_type = action["action"]

        if act_type == "update_price":
            decision = check_price_update_policy(product, float(action["value"]))
            enriched.append({**action, "policy_allowed": decision.allowed, "policy_reason": decision.reason})
        elif act_type == "create_restock_order":
            decision = check_restock_policy(product, int(action["value"]))
            enriched.append({**action, "policy_allowed": decision.allowed, "policy_reason": decision.reason})
        elif act_type == "update_status":
            enriched.append({**action, "policy_allowed": True, "policy_reason": "Status toggle permitted."})
        else:
            enriched.append({**action, "policy_allowed": False, "policy_reason": f"Unknown action: {act_type}"})
    return enriched


def execute_approved_actions(
    client: StoreAPIClient,
    tracer: RunTracer,
    actions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Execute each approved action with read-back verification."""
    results = []
    for item in actions:
        act = item["action"]
        sku = item["product_id"]
        reason = item.get("reason", "Approved store ops fix")

        if act == "update_price":
            results.append(execute_price_update(client, tracer, sku, float(item["value"]), reason))
        elif act == "update_status":
            results.append(execute_status_update(client, tracer, sku, str(item["value"]), reason))
        elif act == "create_restock_order":
            results.append(execute_restock_order(client, tracer, sku, int(item["value"]), reason))
    return results