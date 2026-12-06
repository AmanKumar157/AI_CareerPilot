import asyncio
import json
import os
from typing import Dict, Any, List, Optional
from datetime import datetime, timezone

_SESSION_STORE_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(__file__))),
    "data",
    "session_store.json",
)


class SessionStateManager:
    """Thread-safe session state and agent event pub/sub manager with disk persistence for live sessions."""

    def __init__(self):
        self._sessions: Dict[str, Dict[str, Any]] = {}
        self._event_queues: Dict[str, List[asyncio.Queue]] = {}
        self._lock: Optional[asyncio.Lock] = None
        self._load_persisted_sessions()

    def _is_persistent_session(self, session_id: str) -> bool:
        return bool(session_id) and not session_id.startswith("test-") and not os.environ.get("PYTEST_CURRENT_TEST")

    def _load_persisted_sessions(self) -> None:
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            if os.path.exists(_SESSION_STORE_PATH):
                with open(_SESSION_STORE_PATH, "r", encoding="utf-8") as f:
                    raw = json.load(f)
                if isinstance(raw, dict):
                    self._sessions.update(raw)
        except Exception:
            pass

    def _persist_sessions(self) -> None:
        if os.environ.get("PYTEST_CURRENT_TEST"):
            return
        try:
            os.makedirs(os.path.dirname(_SESSION_STORE_PATH), exist_ok=True)
            to_save = {
                sid: {
                    k: v for k, v in data.items() if k != "agent_events"
                }
                for sid, data in self._sessions.items()
                if self._is_persistent_session(sid) and data.get("resume_data") is not None
            }
            if to_save:
                with open(_SESSION_STORE_PATH, "w", encoding="utf-8") as f:
                    json.dump(to_save, f)
        except Exception:
            pass

    @property
    def lock(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    def get_session(self, session_id: str) -> Dict[str, Any]:
        if session_id not in self._sessions:
            self._sessions[session_id] = {
                "session_id": session_id,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "resume_data": None,
                "target_job": None,
                "analysis_results": None,
                "matched_jobs": [],
                "cover_letters": [],
                "interview_session": None,
                "agent_events": [],
            }
        return self._sessions[session_id]

    def update_session(self, session_id: str, key: str, value: Any) -> None:
        session = self.get_session(session_id)
        session[key] = value
        if self._is_persistent_session(session_id) and key in {
            "resume_data",
            "analysis_results",
            "target_job",
            "validation",
            "layout_info",
            "interview_session",
        }:
            self._persist_sessions()

    async def broadcast_event(self, session_id: str, event_type: str, message: str, data: Optional[Dict[str, Any]] = None):
        """Record event and push to active SSE listeners."""
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "session_id": session_id,
            "event_type": event_type,
            "message": message,
            "data": data or {},
        }

        session = self.get_session(session_id)
        session.setdefault("agent_events", []).append(event)

        if session_id in self._event_queues:
            for queue in self._event_queues[session_id]:
                await queue.put(event)

    def subscribe(self, session_id: str) -> asyncio.Queue:
        """Subscribe an SSE client to session events."""
        if session_id not in self._event_queues:
            self._event_queues[session_id] = []
        queue = asyncio.Queue()
        self._event_queues[session_id].append(queue)
        return queue

    def unsubscribe(self, session_id: str, queue: asyncio.Queue):
        """Unsubscribe an SSE client."""
        if session_id in self._event_queues and queue in self._event_queues[session_id]:
            self._event_queues[session_id].remove(queue)


session_manager = SessionStateManager()
