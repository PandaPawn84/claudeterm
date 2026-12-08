"""A thin async wrapper around the Claude Agent SDK (which drives Claude Code).

It uses the user's existing Claude Code login, so no API key is needed.
"""

from __future__ import annotations

import asyncio
import os
from typing import Any, Awaitable, Callable

from claude_agent_sdk import (
    ClaudeAgentOptions,
    HookMatcher,
    ClaudeSDKClient,
    PermissionResultAllow,
    PermissionResultDeny,
    ToolPermissionContext,
)

PermissionHandler = Callable[[str, dict[str, Any], ToolPermissionContext], Awaitable[PermissionResultAllow | PermissionResultDeny]]
MessageHandler = Callable[[Any], None]

# "auto" is Claude Code's auto mode: its safety classifier approves routine actions (running
# the project's code, git, tests, edits inside the project) and only stops or asks about risky
# ones, like the Desktop app does. It's the default; "default" asks before every command or edit.
PERMISSION_MODES = ["auto", "default", "acceptEdits", "plan", "bypassPermissions"]
MODE_LABELS = {
    "auto": "auto (asks only when risky)",
    "default": "ask before acting",
    "acceptEdits": "auto-accept edits",
    "plan": "plan mode",
    "bypassPermissions": "yolo (no prompts)",
}

CLIENT_APP = "claudeterm/0.1"


class AgentSession:
    def __init__(
        self,
        cwd: str,
        on_message: MessageHandler,
        on_permission: PermissionHandler,
        on_error: Callable[[str], None],
        model: str | None = None,
        permission_mode: str = "auto",
        on_cwd: Callable[[str], None] | None = None,
    ) -> None:
        self.on_cwd = on_cwd
        self.cwd = cwd
        self.on_message = on_message
        self.on_permission = on_permission
        self.on_error = on_error
        self.model = model
        self.permission_mode = permission_mode
        self.session_id: str | None = None
        self.client: ClaudeSDKClient | None = None
        self._reader: asyncio.Task | None = None
        self.busy = False
        self.total_cost = 0.0

    def _options(self, resume: str | None) -> ClaudeAgentOptions:
        return ClaudeAgentOptions(
            cwd=self.cwd,
            resume=resume,
            model=self.model,
            permission_mode=self.permission_mode,  # type: ignore[arg-type]
            can_use_tool=self.on_permission,
            include_partial_messages=True,
            setting_sources=["user", "project", "local"],
            system_prompt={
                "type": "preset",
                "preset": "claude_code",
                "append": (
                    "You are running inside claudeterm, a terminal UI that renders your replies "
                    "as Markdown with syntax-highlighted code blocks."
                ),
            },
            client_app=CLIENT_APP,
            hooks={
                event: [HookMatcher(hooks=[self._cwd_hook])]
                for event in ("PostToolUse", "UserPromptSubmit", "Stop")
            },
            stderr=lambda line: None,
            env={"CLAUDE_CODE_ENTRYPOINT": "sdk-py-claudeterm", "PWD": self.cwd},
        )

    async def _cwd_hook(self, inp: Any, tool_use_id: str | None, ctx: Any) -> dict:
        """Every hook input carries Claude Code's current working directory."""
        cwd = inp.get("cwd") if isinstance(inp, dict) else None
        if cwd and self.on_cwd:
            try:
                self.on_cwd(cwd)
            except Exception:
                pass
        return {}

    async def connect(self, resume: str | None = None) -> None:
        await self.disconnect()
        self.session_id = resume
        self.client = ClaudeSDKClient(options=self._options(resume))
        await self.client.connect()
        self._reader = asyncio.create_task(self._read_loop())

    async def _read_loop(self) -> None:
        assert self.client is not None
        try:
            async for msg in self.client.receive_messages():
                sid = getattr(msg, "session_id", None)
                if sid:
                    self.session_id = sid
                if type(msg).__name__ == "ResultMessage":
                    self.busy = False
                    if getattr(msg, "total_cost_usd", None):
                        self.total_cost += msg.total_cost_usd
                self.on_message(msg)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # surface, don't crash the UI
            self.busy = False
            self.on_error(f"{type(exc).__name__}: {exc}")

    async def send(self, prompt: str) -> None:
        if self.client is None:
            await self.connect(self.session_id)
        assert self.client is not None
        self.busy = True
        await self.client.query(prompt)

    async def interrupt(self) -> None:
        if self.client and self.busy:
            try:
                await self.client.interrupt()
            except Exception as exc:
                self.on_error(f"interrupt failed: {exc}")

    async def set_mode(self, mode: str) -> None:
        self.permission_mode = mode
        if self.client:
            try:
                await self.client.set_permission_mode(mode)  # type: ignore[arg-type]
            except Exception as exc:
                self.on_error(f"could not switch mode: {exc}")

    async def set_model(self, model: str | None) -> None:
        self.model = model
        if self.client:
            try:
                await self.client.set_model(model)
            except Exception as exc:
                self.on_error(f"could not switch model: {exc}")

    async def context_usage(self) -> Any:
        if self.client:
            try:
                return await self.client.get_context_usage()
            except Exception:
                return None
        return None

    async def disconnect(self) -> None:
        if self._reader:
            self._reader.cancel()
            self._reader = None
        if self.client:
            try:
                await self.client.disconnect()
            except Exception:
                pass
            self.client = None
        self.busy = False


def project_dir() -> str:
    return os.environ.get("CLAUDETERM_CWD") or os.getcwd()
