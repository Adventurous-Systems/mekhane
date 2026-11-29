"""The live step stream: one WebSocket holds a compiled diagram and its state for the connection.

Messages are in docs/BUILD_PLAN.md section 9. The stateless endpoints stay; this only saves resending
the diagram and state on every step while playing.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any

from fastapi import WebSocket, WebSocketDisconnect

from mekhane.schema import DiagramError, State
from mekhane.semantics import CompiledDiagram, InputError, compile_diagram, initial_state, step
from mekhane.trace import make_header

MAX_STEPS = 10_000
MAX_INTERVAL_MS = 10_000


class _Session:
    def __init__(self, socket: WebSocket) -> None:
        self.socket = socket
        self.compiled: CompiledDiagram | None = None
        self.state: State | None = None
        self.player: asyncio.Task[None] | None = None
        self.send_lock = asyncio.Lock()

    async def send(self, message: dict[str, Any]) -> None:
        async with self.send_lock:
            await self.socket.send_json(message)

    async def error(self, msg: str, loc: str = "message") -> None:
        await self.send({"type": "error", "errors": [{"loc": loc, "msg": msg}]})

    def playing(self) -> bool:
        return self.player is not None and not self.player.done()

    async def stop_player(self) -> bool:
        """Cancel a running play; True if one was running."""
        if not self.playing():
            return False
        assert self.player is not None
        self.player.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await self.player
        return True

    async def start(self, msg: dict[str, Any]) -> None:
        await self.stop_player()
        seed = msg.get("seed", 0)
        params = msg.get("params") or None
        if not isinstance(seed, int) or isinstance(seed, bool):
            await self.error("seed must be an integer", "seed")
            return
        items = msg.get("items")
        if items not in (None, "tracked", "counted"):
            await self.error("items is 'tracked' or 'counted'", "items")
            return
        try:
            self.compiled = compile_diagram(msg.get("diagram") or {}, params, items)
        except DiagramError as e:
            await self.send({"type": "error", "errors": [i.to_json() for i in e.issues]})
            return
        self.state, events = initial_state(self.compiled, seed)
        header = make_header(
            self.compiled.diagram,
            seed=seed,
            params=self.compiled.params,
            backend="native",
            items=self.compiled.items_mode,
        )
        await self.send(
            {"type": "started", "header": header, "state": self.state.to_json(), "events": events}
        )

    async def advance(self, inputs: list[Any]) -> bool:
        """Apply one step and send it; False when the run has ended."""
        assert self.compiled is not None and self.state is not None
        if self.state.ended:
            await self.send({"type": "ended"})
            return False
        self.state, events = step(self.compiled, self.state, inputs)
        await self.send({"type": "step", "state": self.state.to_json(), "events": events})
        if self.state.ended:
            await self.send({"type": "ended"})
            return False
        return True

    async def play(self, steps: int, interval_ms: int) -> None:
        for i in range(steps):
            if not await self.advance([]):
                return
            if i < steps - 1:
                await asyncio.sleep(interval_ms / 1000)
        await self.send({"type": "paused"})


async def live(socket: WebSocket) -> None:
    await socket.accept()
    session = _Session(socket)
    try:
        while True:
            msg = await socket.receive_json()
            op = msg.get("op") if isinstance(msg, dict) else None
            if op == "start":
                await session.start(msg)
            elif session.compiled is None:
                await session.error("send 'start' first", "op")
            elif op == "step":
                if session.playing():
                    await session.error("pause before stepping by hand", "op")
                    continue
                inputs = msg.get("inputs", [])
                if not isinstance(inputs, list):
                    await session.error("inputs must be a list", "inputs")
                    continue
                try:
                    await session.advance(inputs)
                except InputError as e:
                    await session.error(str(e), "inputs")
            elif op == "play":
                steps, interval = msg.get("steps"), msg.get("interval_ms", 0)
                ok = (
                    isinstance(steps, int)
                    and isinstance(interval, int)
                    and 1 <= steps <= MAX_STEPS
                    and 0 <= interval <= MAX_INTERVAL_MS
                )
                if not ok:
                    await session.error(
                        f"play needs steps 1..{MAX_STEPS} and interval_ms 0..{MAX_INTERVAL_MS}",
                        "op",
                    )
                    continue
                await session.stop_player()
                session.player = asyncio.create_task(session.play(steps, interval))
            elif op == "pause":
                if await session.stop_player():
                    await session.send({"type": "paused"})
            else:
                await session.error(f"unknown op {op!r}", "op")
    except WebSocketDisconnect:
        pass
    finally:
        await session.stop_player()
