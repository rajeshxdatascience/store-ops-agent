from agent.client import StoreAPIClient
from agent.tracer import RunTracer
from agent.workflow import gather_and_analyze


def test_diagnosis_flags_all_planted_issues(tmp_path):
    client = StoreAPIClient()
    client.admin_reset()
    tracer = RunTracer(trace_dir=str(tmp_path))

    analysis = gather_and_analyze(client, tracer)
    summary = analysis["store_summary"]
    assert summary["revenue_change_pct"] < -15.0
    assert abs(summary["views_change_pct"]) < 10.0

    by_sku = {item["product_id"]: item for item in analysis["flagged_issues"]}

    assert "SKU-001" in by_sku
    assert "SHARP_REVENUE_DROP" in by_sku["SKU-001"]["flags"]
    assert by_sku["SKU-001"]["price"] == 139.0

    assert "SKU-014" in by_sku
    assert "HIDDEN_PRODUCT" in by_sku["SKU-014"]["flags"]
    assert by_sku["SKU-014"]["stock"] == 240

    assert "SKU-019" in by_sku
    assert "OUT_OF_STOCK" in by_sku["SKU-019"]["flags"]
    assert by_sku["SKU-019"]["has_open_restock_order"] is True

    assert "SKU-008" in by_sku
    assert "URGENT_STOCKOUT_RISK" in by_sku["SKU-008"]["flags"]
    assert by_sku["SKU-008"]["has_open_restock_order"] is False
    assert by_sku["SKU-008"]["days_of_stock_remaining"] <= 3.5