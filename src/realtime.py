"""Real time: every open tablet keeps a WebSocket connection. When the board changes we ping them all."""
from typing import Set

from fastapi import WebSocket


class Hub:
    def __init__(self) -> None:
        self.connections: Set[WebSocket] = set()

    async def connect(self, websocket: WebSocket) -> None:
        await websocket.accept()
        self.connections.add(websocket)

    def disconnect(self, websocket: WebSocket) -> None:
        self.connections.discard(websocket)

    async def broadcast(self, message: dict) -> None:
        """Send a message to every tablet. A tablet that went away is simply forgotten."""
        dead = []
        for websocket in list(self.connections):
            try:
                await websocket.send_json(message)
            except Exception:
                dead.append(websocket)
        for websocket in dead:
            self.disconnect(websocket)


hub = Hub()
