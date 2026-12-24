"""The structured event log every fact step writes, and the one place model calls are made.

``EventLog`` appends one JSON object per line (``t`` is UTC time, ``s`` seconds since the log
opened). ``Caller`` wraps ``LLMClient.complete``: it logs each call's model, tokens and cost,
keeps a running total, refuses a call once the total reaches its hard cap, and turns an HTTP 402
(the key is out of credit) into ``OutOfCredit`` so a run stops at once instead of retrying.
"""

from __future__ import annotations

import json
import threading
import time
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from llm import LLMClient
from llm.errors import LLMError


class OutOfCredit(Exception):
    """The provider said the key has no credit left (HTTP 402). Stop; the owner reloads it."""


class SpendCapReached(Exception):
    pass


class EventLog:
    def __init__(self, path: Path | None) -> None:
        self.path = path
        self.events: list[dict[str, Any]] = []
        self._t0 = time.monotonic()
        self._lock = threading.Lock()
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)

    def emit(self, type_: str, **fields: Any) -> dict[str, Any]:
        event = {
            "t": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "s": round(time.monotonic() - self._t0, 3),
            "type": type_,
            **fields,
        }
        with self._lock:
            self.events.append(event)
            if self.path:
                with self.path.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")
        return event


class Caller:
    """Every fact-step model call goes through here, so spend is known after every step."""

    def __init__(
        self, client: LLMClient, log: EventLog, *, cap_usd: float = 3.0, spent_usd: float = 0.0
    ) -> None:
        self.client = client
        self.log = log
        self.cap_usd = cap_usd
        self.spent_usd = spent_usd
        self.by_step: dict[str, float] = defaultdict(float)
        self.by_model: dict[str, float] = defaultdict(float)
        self.calls = 0
        self._lock = threading.Lock()

    def complete(
        self,
        task: str,
        messages: list[dict[str, Any]],
        *,
        step: str,
        model: str | None = None,
        max_tokens: int | None = None,
        temperature: float | None = None,
        extra_body: dict[str, Any] | None = None,
        response_format: dict[str, Any] | None = None,
        usage: Any = None,
        **log_fields: Any,
    ):
        with self._lock:
            if self.spent_usd >= self.cap_usd:
                raise SpendCapReached(f"spent ${self.spent_usd:.4f} of the ${self.cap_usd:.2f} cap")
        t0 = time.monotonic()
        try:
            res = self.client.complete(
                task,
                messages,
                model=model,
                max_tokens=max_tokens,
                temperature=temperature,
                extra_body=extra_body,
                response_format=response_format,
                usage=usage,
            )
        except LLMError as exc:
            self.log.emit(
                "llm_error",
                step=step,
                task=task,
                model=model or self.client.config(task).model,
                error=f"{type(exc).__name__}: {str(exc)[:300]}",
                **log_fields,
            )
            if "HTTP 402" in str(exc):
                raise OutOfCredit(str(exc)[:200]) from exc
            raise
        cost = res.usage.cost_usd or 0.0
        with self._lock:
            self.spent_usd += cost
            self.by_step[step] += cost
            self.by_model[res.model] += cost
            self.calls += 1
        self.log.emit(
            "llm_call",
            step=step,
            task=task,
            model=res.model,
            prompt_tokens=res.usage.prompt_tokens,
            completion_tokens=res.usage.completion_tokens,
            cost_usd=round(cost, 7),
            wall_s=round(time.monotonic() - t0, 2),
            finish=res.finish_reason,
            total_usd=round(self.spent_usd, 6),
            **log_fields,
        )
        return res

    def record_external(self, step: str, model: str, cost: float, **fields: Any) -> None:
        """Count spend made outside this caller (the author pipeline's own calls)."""
        with self._lock:
            self.spent_usd += cost
            self.by_step[step] += cost
            self.by_model[model] += cost
        self.log.emit(
            "spend",
            step=step,
            model=model,
            cost_usd=round(cost, 6),
            total_usd=self.spent_usd,
            **fields,
        )

    def spend(self) -> dict[str, Any]:
        return {
            "total_usd": round(self.spent_usd, 6),
            "by_step": {k: round(v, 6) for k, v in self.by_step.items()},
            "by_model": {k: round(v, 6) for k, v in self.by_model.items()},
            "calls": self.calls,
        }
