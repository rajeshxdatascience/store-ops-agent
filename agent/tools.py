import time
from typing import Any

from agent.client import StoreAPIClient
from agent.policy import check_price_update_policy, check_restock_policy
from agent.tracer import RunTracer


def execute_price_update(
    client: StoreAPIClient,
    tracer: RunTracer,
    product_id: str,
    new_price: float,
    reason: str,
) -> dict[str, Any]:
    """Safely update a product's price with policy check, read-back verification, and 1 retry."""
    start = time.monotonic()
    product = client.get_product(product_id)
    decision = check_price_update_policy(product, new_price)

    if not decision.allowed:
        result = {
            "action": "update_price",
            "product_id": product_id,
            "status": "blocked_by_policy",
            "policy_rule": decision.rule,
            "message": decision.reason,
        }
        tracer.log_event(
            event_type="write_tool",
            name="update_price",
            inputs={"product_id": product_id, "new_price": new_price, "reason": reason},
            outputs=result,
            latency_ms=(time.monotonic() - start) * 1000,
            policy_decision=decision.__dict__,
        )
        return result

    target_price = round(float(new_price), 2)
    max_attempts = 2  # initial write + 1 retry for silent failure
    attempts = 0
    observed_price = float(product["price"])

    for attempt in range(1, max_attempts + 1):
        attempts = attempt
        client.update_price(product_id, target_price, reason)
        verified_product = client.get_product(product_id)
        observed_price = round(float(verified_product["price"]), 2)

        if observed_price == target_price:
            result = {
                "action": "update_price",
                "product_id": product_id,
                "status": "verified",
                "attempts": attempts,
                "old_price": float(product["price"]),
                "new_price": observed_price,
                "message": (
                    f"Price updated and verified for {product_id}: "
                    f"${product['price']:.2f} -> ${observed_price:.2f} (attempts: {attempts})."
                ),
            }
            tracer.log_event(
                event_type="write_tool",
                name="update_price",
                inputs={"product_id": product_id, "new_price": target_price, "reason": reason},
                outputs=result,
                latency_ms=(time.monotonic() - start) * 1000,
                policy_decision=decision.__dict__,
            )
            return result

    # Still mismatched after 1 retry -> report failure honestly
    result = {
        "action": "update_price",
        "product_id": product_id,
        "status": "failed_readback_verification",
        "attempts": attempts,
        "expected_price": target_price,
        "observed_price": observed_price,
        "message": (
            f"FAILED: Silent price write failure for {product_id}. "
            f"Expected ${target_price:.2f} but read-back returned ${observed_price:.2f} "
            f"after {attempts} attempts."
        ),
    }
    tracer.log_event(
        event_type="write_tool",
        name="update_price",
        inputs={"product_id": product_id, "new_price": target_price, "reason": reason},
        outputs=result,
        latency_ms=(time.monotonic() - start) * 1000,
        policy_decision=decision.__dict__,
    )
    return result


def execute_status_update(
    client: StoreAPIClient,
    tracer: RunTracer,
    product_id: str,
    new_status: str,
    reason: str,
    propagation_wait_seconds: float = 2.5,
) -> dict[str, Any]:
    """Update product status and wait for eventual consistency lag before read-back."""
    start = time.monotonic()
    before_product = client.get_product(product_id)

    client.update_status(product_id, new_status, reason)
    if propagation_wait_seconds > 0:
        time.sleep(propagation_wait_seconds)

    verified_product = client.get_product(product_id)
    observed_status = verified_product["status"]
    verified = observed_status == new_status

    result = {
        "action": "update_status",
        "product_id": product_id,
        "status": "verified" if verified else "failed_readback_verification",
        "old_status": before_product["status"],
        "expected_status": new_status,
        "observed_status": observed_status,
        "message": (
            f"Status updated and verified for {product_id}: "
            f"{before_product['status']} -> {observed_status}."
            if verified
            else f"FAILED: Expected status '{new_status}' for {product_id}, got '{observed_status}'."
        ),
    }
    tracer.log_event(
        event_type="write_tool",
        name="update_status",
        inputs={"product_id": product_id, "new_status": new_status, "reason": reason},
        outputs=result,
        latency_ms=(time.monotonic() - start) * 1000,
    )
    return result


def execute_restock_order(
    client: StoreAPIClient,
    tracer: RunTracer,
    product_id: str,
    quantity: int,
    reason: str,
) -> dict[str, Any]:
    """Safely create a restock order after deterministic quantity policy check."""
    start = time.monotonic()
    product = client.get_product(product_id)
    decision = check_restock_policy(product, quantity)

    if not decision.allowed:
        result = {
            "action": "create_restock_order",
            "product_id": product_id,
            "status": "blocked_by_policy",
            "policy_rule": decision.rule,
            "message": decision.reason,
        }
        tracer.log_event(
            event_type="write_tool",
            name="create_restock_order",
            inputs={"product_id": product_id, "quantity": quantity, "reason": reason},
            outputs=result,
            latency_ms=(time.monotonic() - start) * 1000,
            policy_decision=decision.__dict__,
        )
        return result

    order = client.create_restock_order(product_id, quantity, reason)
    result = {
        "action": "create_restock_order",
        "product_id": product_id,
        "status": "verified",
        "order_id": order["id"],
        "quantity": order["quantity"],
        "total_cost": order["total_cost"],
        "message": (
            f"Restock order {order['id']} created for {product_id}: "
            f"{order['quantity']} units (${order['total_cost']:.2f})."
        ),
    }
    tracer.log_event(
        event_type="write_tool",
        name="create_restock_order",
        inputs={"product_id": product_id, "quantity": quantity, "reason": reason},
        outputs=result,
        latency_ms=(time.monotonic() - start) * 1000,
        policy_decision=decision.__dict__,
    )
    return result