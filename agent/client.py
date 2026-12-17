import time
from typing import Any
import requests


class StoreAPIClient:
    """Thin wrapper around the Mock Store API with automatic HTTP 429 retry/backoff."""

    def __init__(self, base_url: str = "http://127.0.0.1:8100", max_retries: int = 4) -> None:
        self.base_url = base_url.rstrip("/")
        self.max_retries = max_retries
        self.session = requests.Session()

    def _request(self, method: str, path: str, **kwargs: Any) -> Any:
        url = f"{self.base_url}{path}"

        for attempt in range(self.max_retries + 1):
            response = self.session.request(method, url, timeout=10, **kwargs)

            # Handle rate limiting (HTTP 429) with Retry-After or exponential backoff
            if response.status_code == 429:
                if attempt == self.max_retries:
                    response.raise_for_status()
                retry_after = response.headers.get("Retry-After")
                sleep_seconds = float(retry_after) if retry_after else (0.5 * (2 ** attempt))
                time.sleep(sleep_seconds)
                continue

            response.raise_for_status()
            return response.json()

        raise RuntimeError(f"Request failed after {self.max_retries} retries: {method} {path}")

    # ---------------- Read Endpoints ----------------
    def get_products(self, category: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        params = {}
        if category:
            params["category"] = category
        if status:
            params["status"] = status
        return self._request("GET", "/products", params=params)

    def get_product(self, product_id: str) -> dict[str, Any]:
        return self._request("GET", f"/products/{product_id}")

    def get_metrics(
        self,
        product_id: str | None = None,
        category: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        params = {}
        if product_id:
            params["product_id"] = product_id
        if category:
            params["category"] = category
        if start_date:
            params["start_date"] = start_date
        if end_date:
            params["end_date"] = end_date
        return self._request("GET", "/metrics", params=params)

    def get_change_history(self, product_id: str | None = None, since: str | None = None) -> list[dict[str, Any]]:
        params = {}
        if product_id:
            params["product_id"] = product_id
        if since:
            params["since"] = since
        return self._request("GET", "/change-history", params=params)

    def get_restock_orders(self, product_id: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
        params = {}
        if product_id:
            params["product_id"] = product_id
        if status:
            params["status"] = status
        return self._request("GET", "/restock-orders", params=params)

    # ---------------- Write Endpoints ----------------
    def update_price(self, product_id: str, price: float, reason: str) -> dict[str, Any]:
        return self._request(
            "PATCH",
            f"/products/{product_id}/price",
            json={"price": round(float(price), 2), "reason": reason},
        )

    def update_status(self, product_id: str, status: str, reason: str) -> dict[str, Any]:
        return self._request(
            "PATCH",
            f"/products/{product_id}/status",
            json={"status": status, "reason": reason},
        )

    def create_restock_order(self, product_id: str, quantity: int, reason: str) -> dict[str, Any]:
        return self._request(
            "POST",
            "/restock-orders",
            json={"product_id": product_id, "quantity": int(quantity), "reason": reason},
        )

    # ---------------- Admin Endpoints (for tests/evals) ----------------
    def admin_reset(self) -> dict[str, Any]:
        return self._request("POST", "/admin/reset")

    def get_faults(self) -> dict[str, Any]:
        return self._request("GET", "/admin/faults")

    def set_faults(self, **kwargs: Any) -> dict[str, Any]:
        return self._request("POST", "/admin/faults", json=kwargs)