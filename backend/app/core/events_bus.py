"""In-process pub/sub broadcaster for real-time Server-Sent Events (SSE)."""
from __future__ import annotations

import asyncio
import json
from typing import Any, AsyncGenerator, Dict, Set


class LiveEventBus:
    def __init__(self) -> None:
        self._subscribers: Dict[str, Set[asyncio.Queue[str]]] = {}

    def subscribe(self, org_id: str) -> asyncio.Queue[str]:
        queue: asyncio.Queue[str] = asyncio.Queue(maxsize=200)
        self._subscribers.setdefault(org_id, set()).add(queue)
        return queue

    def unsubscribe(self, org_id: str, queue: asyncio.Queue[str]) -> None:
        subs = self._subscribers.get(org_id)
        if subs and queue in subs:
            subs.remove(queue)
            if not subs:
                self._subscribers.pop(org_id, None)

    def publish_sync(self, org_id: str, event_payload: Dict[str, Any]) -> None:
        """Non-blocking publish safe to call from sync FastAPI endpoints."""
        subs = self._subscribers.get(org_id)
        if not subs:
            return
        message = json.dumps(event_payload, default=str)
        dead: list[asyncio.Queue[str]] = []
        for q in list(subs):
            try:
                q.put_nowait(message)
            except asyncio.QueueFull:
                dead.append(q)
        for q in dead:
            self.unsubscribe(org_id, q)

    async def stream(self, org_id: str) -> AsyncGenerator[str, None]:
        queue = self.subscribe(org_id)
        try:
            yield f"event: connected\ndata: {json.dumps({'status': 'connected', 'org_id': org_id})}\n\n"
            while True:
                try:
                    data = await asyncio.wait_for(queue.get(), timeout=15.0)
                    yield f"event: customer_event\ndata: {data}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            self.unsubscribe(org_id, queue)


event_bus = LiveEventBus()
