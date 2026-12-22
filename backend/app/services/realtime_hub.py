import asyncio
import json
import time
from collections import defaultdict
from datetime import datetime, timezone
from typing import Any


class RealtimeCollaborationHub:
    """
    Lightweight, zero-dependency async pub/sub & presence hub for LakeModel AI.
    - Streams Server-Sent Events (SSE) per project_id to all connected architects.
    - Broadcasts UI edits, Co-Architect edits, Erwin imports, governance changes, AND MCP IDE tool calls
      so every open canvas updates in real time without manual refresh.
    - Tracks live viewer/editor presence with automatic TTL expiration.
    """

    def __init__(self, presence_ttl_seconds: float = 45.0):
        # project_id -> set of (queue, event_loop) pairs for thread-safe wakeups from sync FastAPI routes
        self._subscribers: dict[str, set[tuple[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop | None]]] = defaultdict(set)
        self._queue_to_pair: dict[int, tuple[asyncio.Queue[dict[str, Any]], asyncio.AbstractEventLoop | None]] = {}
        # project_id -> client_id -> presence metadata
        self._presence: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
        self._presence_ttl = presence_ttl_seconds
        self._recent_events: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def _prune_presence(self, project_id: str) -> None:
        now = time.time()
        peers = self._presence.get(project_id)
        if not peers:
            return
        expired = [cid for cid, info in peers.items() if now - info.get("_ts", 0) > self._presence_ttl]
        for cid in expired:
            peers.pop(cid, None)

    def get_presence(self, project_id: str) -> list[dict[str, Any]]:
        self._prune_presence(project_id)
        peers = self._presence.get(project_id, {})
        return [
            {
                "client_id": cid,
                "user_name": info["user_name"],
                "role": info.get("role", "Data Architect"),
                "source": info.get("source", "studio"),
                "active_entity_id": info.get("active_entity_id"),
                "last_seen": info["last_seen"],
            }
            for cid, info in peers.items()
        ]

    def heartbeat_presence(
        self,
        project_id: str,
        client_id: str,
        user_name: str,
        role: str = "Data Architect",
        source: str = "studio",
        active_entity_id: str | None = None,
    ) -> list[dict[str, Any]]:
        self._presence[project_id][client_id] = {
            "user_name": user_name,
            "role": role,
            "source": source,
            "active_entity_id": active_entity_id,
            "last_seen": datetime.now(timezone.utc).isoformat(),
            "_ts": time.time(),
        }
        peers = self.get_presence(project_id)
        self.publish(
            project_id,
            event_type="presence",
            actor=user_name,
            source=source,
            summary=f"{user_name} active in model",
            payload={"peers": peers},
        )
        return peers

    def remove_presence(self, project_id: str, client_id: str) -> None:
        if project_id in self._presence and client_id in self._presence[project_id]:
            user_name = self._presence[project_id][client_id].get("user_name", "Architect")
            self._presence[project_id].pop(client_id, None)
            peers = self.get_presence(project_id)
            self.publish(
                project_id,
                event_type="presence",
                actor=user_name,
                source="studio",
                summary=f"{user_name} left model",
                payload={"peers": peers},
            )

    def subscribe(self, project_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            loop = None
        pair = (q, loop)
        self._subscribers[project_id].add(pair)
        self._queue_to_pair[id(q)] = pair
        return q

    def unsubscribe(self, project_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(project_id)
        pair = self._queue_to_pair.pop(id(q), None)
        if subs and pair and pair in subs:
            subs.discard(pair)

    @staticmethod
    def _safe_put(q: asyncio.Queue[dict[str, Any]], evt: dict[str, Any]) -> None:
        try:
            q.put_nowait(evt)
        except asyncio.QueueFull:
            try:
                q.get_nowait()
                q.put_nowait(evt)
            except Exception:
                pass

    def publish(
        self,
        project_id: str,
        event_type: str,
        actor: str,
        source: str = "studio",
        summary: str = "",
        revision: int | None = None,
        payload: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        evt = {
            "project_id": project_id,
            "event_type": event_type,  # model_updated | lock_changed | status_changed | snapshot_created | presence
            "actor": actor,
            "source": source,  # studio | co_architect | mcp | system
            "summary": summary,
            "revision": revision,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "payload": payload or {},
        }
        if event_type != "presence":
            hist = self._recent_events[project_id]
            hist.append(evt)
            if len(hist) > 30:
                del hist[:-30]

        subs = list(self._subscribers.get(project_id, set()))
        for q, loop in subs:
            if loop is not None and not loop.is_closed():
                try:
                    loop.call_soon_threadsafe(self._safe_put, q, evt)
                    continue
                except Exception:
                    pass
            self._safe_put(q, evt)
        return evt

    def get_recent_events(self, project_id: str, limit: int = 15) -> list[dict[str, Any]]:
        return list(reversed(self._recent_events.get(project_id, [])[-limit:]))

    @staticmethod
    def format_sse(evt: dict[str, Any]) -> str:
        return f"event: {evt.get('event_type', 'message')}\ndata: {json.dumps(evt, default=str)}\n\n"


realtime_hub = RealtimeCollaborationHub()
