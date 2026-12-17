from typing import Any
import pandas as pd


def analyze_store_data(
    products: list[dict[str, Any]],
    metrics: list[dict[str, Any]],
    change_history: list[dict[str, Any]],
    restock_orders: list[dict[str, Any]],
    recent_days: int = 10,
) -> dict[str, Any]:
    """Compute grounded store diagnostics using pandas (no LLM arithmetic)."""
    df_products = pd.DataFrame(products)
    df_metrics = pd.DataFrame(metrics)

    # Split 30-day window into baseline (first 20 days) and recent (last 10 days)
    all_dates = sorted(df_metrics["date"].unique())
    cutoff_date = all_dates[-recent_days]
    recent_dates = set(all_dates[-recent_days:])
    baseline_dates = set(all_dates[:-recent_days])

    df_metrics["period"] = df_metrics["date"].apply(
        lambda d: "recent" if d in recent_dates else "baseline"
    )

    # 1. Store-wide summary (avg per day so 20 vs 10 days is apples-to-apples)
    store_by_period = (
        df_metrics.groupby("period")[["page_views", "add_to_carts", "orders", "revenue"]]
        .sum()
        .reset_index()
    )
    days_map = {"baseline": len(baseline_dates), "recent": len(recent_dates)}
    store_by_period["days"] = store_by_period["period"].map(days_map)
    store_by_period["avg_daily_revenue"] = store_by_period["revenue"] / store_by_period["days"]
    store_by_period["avg_daily_views"] = store_by_period["page_views"] / store_by_period["days"]
    store_by_period["avg_daily_orders"] = store_by_period["orders"] / store_by_period["days"]
    store_by_period["conv_rate"] = (
        store_by_period["orders"] / store_by_period["page_views"].replace(0, pd.NA)
    )

    base_row = store_by_period[store_by_period["period"] == "baseline"].iloc[0]
    rec_row = store_by_period[store_by_period["period"] == "recent"].iloc[0]

    revenue_change_pct = (
        (rec_row["avg_daily_revenue"] - base_row["avg_daily_revenue"])
        / base_row["avg_daily_revenue"]
        * 100
    )
    views_change_pct = (
        (rec_row["avg_daily_views"] - base_row["avg_daily_views"])
        / base_row["avg_daily_views"]
        * 100
    )

    # 2. Product-level comparison
    prod_period = (
        df_metrics.groupby(["product_id", "period"])[["page_views", "add_to_carts", "orders", "revenue"]]
        .sum()
        .unstack(fill_value=0)
    )
    product_issues = []
    open_restocks_by_sku = {
        o["product_id"]: o for o in restock_orders if o.get("status") == "open"
    }

    for _, p in df_products.iterrows():
        sku = p["id"]
        base_rev = float(prod_period.loc[sku, ("revenue", "baseline")]) / len(baseline_dates)
        rec_rev = float(prod_period.loc[sku, ("revenue", "recent")]) / len(recent_dates)
        base_views = float(prod_period.loc[sku, ("page_views", "baseline")]) / len(baseline_dates)
        rec_views = float(prod_period.loc[sku, ("page_views", "recent")]) / len(recent_dates)
        rec_orders = float(prod_period.loc[sku, ("orders", "recent")]) / len(recent_dates)
        base_orders = float(prod_period.loc[sku, ("orders", "baseline")]) / len(baseline_dates)

        rev_delta_daily = rec_rev - base_rev
        rev_delta_pct = (rev_delta_daily / base_rev * 100) if base_rev > 0 else 0.0
        base_conv = (base_orders / base_views) if base_views > 0 else 0.0
        rec_conv = (rec_orders / rec_views) if rec_views > 0 else 0.0
        days_of_stock = round(p["stock"] / rec_orders, 1) if rec_orders > 0 else None

        sku_changes = [c for c in change_history if c["product_id"] == sku]
        open_ro = open_restocks_by_sku.get(sku)

        flags = []
        if p["status"] == "hidden":
            flags.append("HIDDEN_PRODUCT")
        if p["stock"] == 0:
            flags.append("OUT_OF_STOCK")
        elif days_of_stock is not None and days_of_stock <= 7.0:
            flags.append("URGENT_STOCKOUT_RISK")
        if rev_delta_pct <= -25.0 and base_rev > 50:
            flags.append("SHARP_REVENUE_DROP")

        if flags:
            product_issues.append(
                {
                    "product_id": sku,
                    "name": p["name"],
                    "status": p["status"],
                    "price": float(p["price"]),
                    "unit_cost": float(p["unit_cost"]),
                    "stock": int(p["stock"]),
                    "supplier_max_restock": int(p["supplier_max_restock"]),
                    "flags": flags,
                    "baseline_daily_revenue": round(base_rev, 2),
                    "recent_daily_revenue": round(rec_rev, 2),
                    "daily_revenue_delta": round(rev_delta_daily, 2),
                    "revenue_change_pct": round(rev_delta_pct, 2),
                    "baseline_conv_rate_pct": round(base_conv * 100, 2),
                    "recent_conv_rate_pct": round(rec_conv * 100, 2),
                    "recent_avg_daily_orders": round(rec_orders, 1),
                    "days_of_stock_remaining": days_of_stock,
                    "has_open_restock_order": open_ro is not None,
                    "open_restock_order": open_ro,
                    "change_history": sku_changes,
                }
            )

    # Sort by biggest daily revenue drop first
    product_issues.sort(key=lambda x: x["daily_revenue_delta"])

    return {
        "window": {
            "baseline_range": f"{min(baseline_dates)} to {max(baseline_dates)}",
            "recent_range": f"{cutoff_date} to {max(recent_dates)}",
        },
        "store_summary": {
            "baseline_avg_daily_revenue": round(float(base_row["avg_daily_revenue"]), 2),
            "recent_avg_daily_revenue": round(float(rec_row["avg_daily_revenue"]), 2),
            "revenue_change_pct": round(float(revenue_change_pct), 2),
            "baseline_avg_daily_views": round(float(base_row["avg_daily_views"]), 1),
            "recent_avg_daily_views": round(float(rec_row["avg_daily_views"]), 1),
            "views_change_pct": round(float(views_change_pct), 2),
        },
        "flagged_issues": product_issues,
    }