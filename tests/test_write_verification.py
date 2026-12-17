from agent.client import StoreAPIClient
from agent.tools import execute_price_update
from agent.tracer import RunTracer


def test_price_write_recovers_from_first_silent_failure(tmp_path):
    client = StoreAPIClient()
    client.admin_reset()
    client.set_faults(rate_limit_every=0, silent_price_fail_mode="first_write")
    tracer = RunTracer(trace_dir=str(tmp_path))

    result = execute_price_update(
        client, tracer, "SKU-001", 99.0, "Revert price hike"
    )
    assert result["status"] == "verified"
    assert result["attempts"] == 2
    assert result["new_price"] == 99.0
    assert client.get_product("SKU-001")["price"] == 99.0


def test_price_write_fails_honestly_when_silent_fail_always(tmp_path):
    client = StoreAPIClient()
    client.admin_reset()
    client.set_faults(rate_limit_every=0, silent_price_fail_mode="always")
    tracer = RunTracer(trace_dir=str(tmp_path))

    result = execute_price_update(
        client, tracer, "SKU-001", 99.0, "Should fail readback"
    )
    assert result["status"] == "failed_readback_verification"
    assert result["attempts"] == 2
    assert result["observed_price"] == 139.0
    assert client.get_product("SKU-001")["price"] == 139.0