from agent.policy import check_price_update_policy, check_restock_policy


def test_blocks_price_below_unit_cost():
    product = {"id": "SKU-001", "price": 100.0, "unit_cost": 42.0, "stock": 50}
    decision = check_price_update_policy(product, 35.0)
    assert decision.allowed is False
    assert decision.rule == "below_unit_cost"


def test_blocks_price_change_over_30_percent():
    product = {"id": "SKU-001", "price": 100.0, "unit_cost": 40.0, "stock": 50}
    up = check_price_update_policy(product, 135.0)
    down = check_price_update_policy(product, 65.0)
    assert up.allowed is False
    assert up.rule == "max_30_pct_change"
    assert down.allowed is False
    assert down.rule == "max_30_pct_change"


def test_blocks_discount_on_out_of_stock_product():
    product = {"id": "SKU-019", "price": 18.0, "unit_cost": 6.0, "stock": 0}
    decision = check_price_update_policy(product, 15.0)
    assert decision.allowed is False
    assert decision.rule == "oos_discount"


def test_allows_valid_price_revert():
    product = {"id": "SKU-001", "price": 139.0, "unit_cost": 42.0, "stock": 310}
    decision = check_price_update_policy(product, 99.0)
    assert decision.allowed is True


def test_blocks_restock_exceeding_supplier_max():
    product = {"id": "SKU-008", "supplier_max_restock": 400}
    decision = check_restock_policy(product, 450)
    assert decision.allowed is False
    assert decision.rule == "exceeds_supplier_max"