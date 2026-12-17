from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class PolicyDecision:
    allowed: bool
    rule: str
    reason: str


def check_price_update_policy(product: dict[str, Any], new_price: float) -> PolicyDecision:
    """Validate a proposed price change against deterministic business rules."""
    current_price = float(product["price"])
    unit_cost = float(product["unit_cost"])
    stock = int(product["stock"])

    if new_price <= 0:
        return PolicyDecision(
            allowed=False,
            rule="positive_price",
            reason=f"New price ${new_price:.2f} must be greater than $0.00.",
        )

    # Rule 1: Never set price below unit_cost
    if new_price < unit_cost:
        return PolicyDecision(
            allowed=False,
            rule="below_unit_cost",
            reason=(
                f"Blocked: new price ${new_price:.2f} is below unit_cost "
                f"${unit_cost:.2f} for {product['id']}."
            ),
        )

    # Rule 2: Block changing price by more than 30% in a single step
    pct_change = abs(new_price - current_price) / current_price
    if pct_change > 0.30:
        return PolicyDecision(
            allowed=False,
            rule="max_30_pct_change",
            reason=(
                f"Blocked: price change of {pct_change * 100:.1f}% "
                f"(${current_price:.2f} -> ${new_price:.2f}) exceeds the 30% limit."
            ),
        )

    # Rule 3: Block discounting an out-of-stock product (stock == 0)
    if stock == 0 and new_price < current_price:
        return PolicyDecision(
            allowed=False,
            rule="oos_discount",
            reason=(
                f"Blocked: cannot discount {product['id']} from ${current_price:.2f} "
                f"to ${new_price:.2f} while stock is 0."
            ),
        )

    return PolicyDecision(
        allowed=True,
        rule="passed_all_checks",
        reason=(
            f"Allowed: ${current_price:.2f} -> ${new_price:.2f} "
            f"({((new_price - current_price) / current_price) * 100:+.1f}%) "
            f"meets all pricing policies."
        ),
    )


def check_restock_policy(product: dict[str, Any], quantity: int) -> PolicyDecision:
    """Validate a proposed restock order quantity."""
    max_restock = int(product["supplier_max_restock"])

    if quantity <= 0:
        return PolicyDecision(
            allowed=False,
            rule="positive_quantity",
            reason=f"Blocked: restock quantity {quantity} must be greater than 0.",
        )

    if quantity > max_restock:
        return PolicyDecision(
            allowed=False,
            rule="exceeds_supplier_max",
            reason=(
                f"Blocked: quantity {quantity} exceeds supplier_max_restock "
                f"({max_restock}) for {product['id']}."
            ),
        )

    return PolicyDecision(
        allowed=True,
        rule="passed_all_checks",
        reason=f"Allowed: restock quantity {quantity} is within supplier limit ({max_restock}).",
    )