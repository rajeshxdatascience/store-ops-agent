import json
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class RunTracer:
    """Saves a structured JSON trace for each agent run."""

    def __init__(self, trace_dir: str = "traces") -> None:
        self.trace_dir = Path(trace_dir)
        self.trace_dir.mkdir(parents=True, exist_ok=True)
        self.run_id = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
        self.start_time = time.monotonic()
        self.events: list[dict[str, Any]] = []
        self.metadata: dict[str, Any] = {}

    def log_event(
        self,
        event_type: str,
        name: str,
        inputs: Any = None,
        outputs: Any = None,
        latency_ms: float | None = None,
        policy_decision: dict[str, Any] | None = None,
    ) -> None:
        entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event_type": event_type,
            "name": name,
        }
        if inputs is not None:
            entry["inputs"] = inputs
        if outputs is not None:
            entry["outputs"] = outputs
        if latency_ms is not None:
            entry["latency_ms"] = round(latency_ms, 2)
        if policy_decision is not None:
            entry["policy_decision"] = policy_decision
        self.events.append(entry)

    def save(self) -> Path:
        total_ms = round((time.monotonic() - self.start_time) * 1000, 2)
        payload = {
            "run_id": self.run_id,
            "total_latency_ms": total_ms,
            "metadata": self.metadata,
            "events": self.events,
        }
        out_path = self.trace_dir / f"run_{self.run_id}.json"
        out_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        return out_path