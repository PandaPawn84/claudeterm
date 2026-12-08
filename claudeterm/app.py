"""claudeterm: a cozy TUI that blends a Claude Desktop-style chat with Claude Code."""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
import time
from functools import partial
from pathlib import Path
from typing import Any

from rich.text import Text
from textual import events, on, work
from textual.app import App, ComposeResult, SystemCommand
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Footer, Label, ListItem, ListView, Static, TextArea

from claudeterm import __version__
from claudeterm.edition import CLOUD, label as edition_label
from claudeterm.agent import MODE_LABELS, PERMISSION_MODES, AgentSession, project_dir
from claudeterm.backdrops import EFFECTS, Palette
from claudeterm.config import Config
from claudeterm.themes import DEFAULT_THEME, THEMES
from claudeterm.widgets.chat import (
    ApprovalCard,
    AssistantBubble,
    ChatLog,
    Notice,
    ResultFooter,
    ShellBlock,
    ThinkingCard,
    ToolCard,
    UserBubble,
    Welcome,
    WorkingLine,
)
from claudeterm.widgets.mascot import BuddyBar
from claudeterm.widgets.shell import ShellPane

SLASH_COMMANDS = {
    "/help": "show keys and commands",
    "/new": "start a fresh conversation",
    "/clear": "clear the screen (keeps the conversation)",
    "/theme": "/theme <name>: switch theme (or list them)",
    "/bg": "/bg <name>: switch backdrop (or list them)",
    "/model": "/model <opus|sonnet|haiku|default>",
    "/mode": "/mode <auto|default|acceptEdits|plan|bypassPermissions>",
    "/cost": "show this session's spend",
    "/context": "show context window usage",
    "/sessions": "toggle the sessions sidebar",
    "/shell": "toggle the shell pane",
    "/buddy": "show or hide the little Claude buddy",
    "/cloud": "/cloud [id or link]: a Claude Code cloud session in a new window (preview)",
    "/quit": "exit claudeterm",
}
if not CLOUD:
    del SLASH_COMMANDS["/cloud"]

MODELS = {"opus": "opus", "sonnet": "sonnet", "haiku": "haiku", "default": None}


def git_branch(cwd: str) -> str | None:
    p = Path(cwd)
    for d in [p, *p.parents]:
        head = d / ".git" / "HEAD"
        if head.is_file():
            ref = head.read_text().strip()
            return ref.rsplit("/", 1)[-1] if ref.startswith("ref:") else ref[:7]
    return None


def short_path(path: str) -> str:
    home = str(Path.home())
    return "~" + path[len(home):] if path.startswith(home) else path


def ago(ms: int) -> str:
    s = max(0, time.time() - ms / 1000)
    for unit, n in (("d", 86400), ("h", 3600), ("m", 60)):
        if s >= n:
            return f"{int(s // n)}{unit}"
    return "now"


def notify_desktop(title: str, body: str) -> None:
    """Best-effort macOS notification (no-op elsewhere)."""
    if sys.platform != "darwin":
        return
    body = body.replace('"', "'")[:180]
    try:
        subprocess.Popen(
            ["osascript", "-e", f'display notification "{body}" with title "{title}"'],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    except OSError:
        pass


# ---------------------------------------------------------------------------
# Composer
# ---------------------------------------------------------------------------


class Composer(TextArea):
    DEFAULT_CSS = """
    Composer {
        height: auto; min-height: 1; max-height: 10; width: 1fr;
        border: none; padding: 0; margin: 0;
        background: transparent;
    }
    Composer:focus { border: none; background: transparent; }
    Composer > .text-area--placeholder { color: $text-muted 70%; text-style: italic; }
    Composer > .text-area--cursor-line { background: transparent; }
    """

    class Submitted(Message):
        def __init__(self, text: str) -> None:
            super().__init__()
            self.text = text

    def __init__(self, **kw: Any) -> None:
        super().__init__(
            soft_wrap=True,
            show_line_numbers=False,
            highlight_cursor_line=False,
            placeholder="Message Claude…",
            **kw,
        )
        self.prompt_history: list[str] = []
        self._hist_i = 0

    async def _on_key(self, event: events.Key) -> None:
        if event.key == "enter":
            event.stop()
            event.prevent_default()
            text = self.text.strip()
            if text:
                self.prompt_history.append(text)
                self._hist_i = len(self.prompt_history)
                self.post_message(self.Submitted(text))
                self.clear()
            return
        if event.key in ("ctrl+j", "shift+enter"):
            event.stop()
            event.prevent_default()
            self.insert("\n")
            return
        if event.key == "up" and self.cursor_location[0] == 0 and self.prompt_history:
            event.stop()
            event.prevent_default()
            self._hist_i = max(0, self._hist_i - 1)
            self.load_text(self.prompt_history[self._hist_i])
            self.move_cursor(self.document.end)
            return
        if event.key == "down" and self.cursor_location[0] == self.document.line_count - 1 and self.prompt_history:
            event.stop()
            event.prevent_default()
            self._hist_i = min(len(self.prompt_history), self._hist_i + 1)
            self.load_text(self.prompt_history[self._hist_i] if self._hist_i < len(self.prompt_history) else "")
            self.move_cursor(self.document.end)
            return
        await super()._on_key(event)


# ---------------------------------------------------------------------------
# Sidebar
# ---------------------------------------------------------------------------


class SessionItem(ListItem):
    def __init__(self, session_id: str | None, title: str, meta: str) -> None:
        super().__init__(Label(Text(title, overflow="ellipsis", no_wrap=True)), Label(Text(meta, style="dim")))
        self.session_id = session_id


class Sidebar(Vertical):
    DEFAULT_CSS = """
    Sidebar { width: 34; background: $surface; border-right: tall $primary 30%; padding: 0 0; }
    Sidebar.hidden { display: none; }
    Sidebar #side-title { padding: 0 1; color: $primary; text-style: bold; height: 1; margin: 1 0 1 0; }
    Sidebar ListView { background: transparent; height: 1fr; }
    Sidebar ListItem { padding: 0 1; height: 2; background: transparent; }
    Sidebar ListItem.-highlight { background: $primary 25%; }
    Sidebar #side-foot { height: auto; padding: 0 1; color: $text-muted; }
    """

    def compose(self) -> ComposeResult:
        yield Static("✻ Sessions", id="side-title")
        yield ListView(id="sessions")
        yield Static("Enter to resume · Ctrl+N new", id="side-foot")


# ---------------------------------------------------------------------------
# Command palette
# ---------------------------------------------------------------------------


class ClaudetermCommands(Provider):
    def _commands(self) -> list[tuple[str, Any, str]]:
        app: Claudeterm = self.app  # type: ignore[assignment]
        cmds: list[tuple[str, Any, str]] = []
        for name, spec in THEMES.items():
            cmds.append((f"Theme: {name}", partial(app.apply_theme, name), spec.blurb))
        for name, cls in EFFECTS.items():
            cmds.append((f"Backdrop: {cls.label}", partial(app.apply_backdrop, name), f"Animated backdrop '{name}'"))
        cmds.append(("Backdrop: match theme", partial(app.apply_backdrop, "auto"), "Use the theme's own backdrop"))
        for mode in PERMISSION_MODES:
            cmds.append((f"Mode: {mode}", partial(app.run_mode, mode), MODE_LABELS[mode]))
        for label, model in MODELS.items():
            cmds.append((f"Model: {label}", partial(app.run_model, model), "Switch Claude model"))
        cmds += [
            ("New conversation", app.action_new_chat, "Start fresh (Ctrl+N)"),
            ("Toggle shell pane", app.action_toggle_shell, "Real shell under the chat (Ctrl+T)"),
            ("Toggle sessions sidebar", app.action_toggle_sidebar, "Browse and resume (Ctrl+B)"),
            ("Show context usage", app.show_context, "How full is the context window"),
        ]
        if CLOUD:
            cmds.append(("New cloud session window", app.open_cloud_window, "Preview: run Claude Code in the cloud, in its own window (/cloud)"))
        return cmds

    async def discover(self) -> Hits:
        for name, cb, help_ in self._commands():
            yield DiscoveryHit(name, cb, help=help_)

    async def search(self, query: str) -> Hits:
        matcher = self.matcher(query)
        for name, cb, help_ in self._commands():
            score = matcher.match(name)
            if score > 0:
                yield Hit(score, matcher.highlight(name), cb, help=help_)


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------


class Claudeterm(App):
    TITLE = "claudeterm"
    COMMANDS = App.COMMANDS | {ClaudetermCommands}
    SLASH_COMMANDS = SLASH_COMMANDS
    CSS = """
    Screen { background: $background; }
    #topbar { height: 1; background: $panel; color: $text; padding: 0 1; }
    #main { height: 1fr; }
    #center { height: 1fr; }
    #chat { height: 1fr; }
    #approvals { height: auto; }
    #shell-wrap { height: 40%; border-top: tall $secondary 60%; display: none; }
    #shell-wrap.open { display: block; }
    #shell-title { height: 1; padding: 0 1; color: $secondary; background: $panel; }
    #dock { height: auto; padding: 0 1 0 1; background: $background; }
    #inputbox {
        height: auto; padding: 0 1;
        background: $surface; border: tall $surface;
    }
    #inputbox:focus-within { border: tall $primary 70%; }
    #prompt-glyph { width: 2; height: 1; color: $primary; text-style: bold; }
    #inputmeta { height: 1; padding: 0 2; }
    #meta-left { width: 1fr; height: 1; color: $text-muted 70%; overflow: hidden; }
    #meta-right { width: auto; color: $text-muted; }
    #hint { height: auto; max-height: 8; margin: 0 1; padding: 0 1; color: $text-muted; background: $surface; border-left: thick $primary 50%; display: none; }
    #hint.on { display: block; }
    Footer { background: $panel; }
    """

    BINDINGS = [
        Binding("ctrl+t", "toggle_shell", "Shell", priority=True),
        Binding("ctrl+b", "toggle_sidebar", "Sessions", priority=True),
        Binding("ctrl+n", "new_chat", "New", priority=True),
        Binding("shift+tab", "cycle_mode", "Mode", priority=True),
        Binding("f2", "next_theme", "Theme", priority=True),
        Binding("f3", "next_backdrop", "Backdrop", priority=True),
        Binding("escape", "interrupt", "Interrupt", show=False),
        Binding("ctrl+l", "clear_screen", "Clear", show=False),
    ]

    def __init__(self, cwd: str, resume: str | None = None, continue_last: bool = False) -> None:
        super().__init__()
        self.cfg = Config()
        self.cwd = cwd  # project root: sessions live here
        self.work_cwd = cwd  # shared working folder: Claude, the shell pane and !blocks
        self.cwd_note: str | None = None  # tell Claude on the next prompt
        self.resume_id = resume
        self.continue_last = continue_last
        self.agent = AgentSession(
            cwd=cwd,
            on_message=self._on_agent_message,
            on_permission=self._on_permission,
            on_error=self._on_agent_error,
            model=self.cfg.get("model"),
            permission_mode=self.cfg.get("permission_mode", "auto"),
            on_cwd=lambda d: self.call_later(self.set_work_cwd, d, "claude"),
        )
        self.queue: asyncio.Queue = asyncio.Queue()
        self.tool_cards: dict[str, ToolCard] = {}
        self.bubble: AssistantBubble | None = None
        self.pending_streamed = 0
        self.turn_started = 0.0
        self.model_name = self.cfg.get("model") or "default"
        self._approvals: dict[ApprovalCard, asyncio.Future] = {}
        for spec in THEMES.values():
            self.register_theme(spec.theme)

    # -- layout ----------------------------------------------------------
    def compose(self) -> ComposeResult:
        yield Static(id="topbar")
        with Horizontal(id="main"):
            yield Sidebar(id="sidebar", classes="" if self.cfg.get("sidebar") else "hidden")
            with Vertical(id="center"):
                yield ChatLog(id="chat")
                yield WorkingLine(id="working")
                yield BuddyBar(id="buddy", classes="" if self.cfg.get("buddy", True) else "hidden")
                yield Vertical(id="approvals")
                with Vertical(id="shell-wrap"):
                    yield Static("❯ shell  ·  Ctrl+T to hide · click chat box to return", id="shell-title")
                    yield ShellPane(self.cwd, id="shell")
                with Vertical(id="dock"):
                    yield Static(id="hint")
                    with Horizontal(id="inputbox"):
                        yield Static(">", id="prompt-glyph")
                        yield Composer(id="composer")
                    with Horizontal(id="inputmeta"):
                        yield Static(id="meta-left")
                        yield Static(id="meta-right")
        yield Footer()

    async def on_mount(self) -> None:
        name = self.cfg.get("theme", DEFAULT_THEME)
        self.apply_theme(name if name in THEMES else DEFAULT_THEME, save=False)
        self.query_one(WorkingLine).buddy = self.query_one(BuddyBar)
        self.set_interval(1.5, self._poll_shell_cwd)
        chat = self.query_one(ChatLog)
        chat.mount(self.make_welcome())
        self.query_one(Composer).focus()
        self.consume_agent_messages()
        self.refresh_sessions()
        self.update_topbar()
        await self.after_mount()

    def make_welcome(self) -> Welcome:
        return Welcome(short_path(self.cwd), THEMES[self.theme].blurb if self.theme in THEMES else "")

    async def after_mount(self) -> None:
        if self.continue_last:
            await self._continue_latest()
        elif self.resume_id:
            await self.resume_session(self.resume_id)

    def get_system_commands(self, screen):  # keep Textual's built-ins minus the theme picker
        for cmd in super().get_system_commands(screen):
            if cmd.title.lower().startswith("theme"):
                continue
            yield cmd

    # -- theming ---------------------------------------------------------
    def apply_theme(self, name: str, save: bool = True) -> None:
        if name not in THEMES:
            return
        self.theme = name
        self.cfg["theme"] = name
        if save:
            self.cfg.save()
        self.apply_backdrop(self.cfg.get("backdrop", "auto"), save=False)
        for w in self.query(Welcome):
            w.set_blurb(THEMES[name].blurb)
        self.update_topbar()

    def _palette(self) -> Palette:
        t = THEMES[self.theme].theme
        colors = [t.primary, t.secondary or t.primary, t.accent or t.primary, t.foreground or "#ffffff"]
        return Palette(t.background or "#000000", colors, strength=0.55 if not t.dark else 0.8)

    def apply_backdrop(self, name: str, save: bool = True) -> None:
        self.cfg["backdrop"] = name
        if save:
            self.cfg.save()
        effect = THEMES[self.theme].backdrop if name == "auto" else name
        self.query_one(ChatLog).set_backdrop(effect, self._palette(), int(self.cfg.get("backdrop_fps", 8)))
        self.update_topbar()

    def action_next_theme(self) -> None:
        names = list(THEMES)
        nxt = names[(names.index(self.theme) + 1) % len(names)] if self.theme in names else names[0]
        self.apply_theme(nxt)
        self.notify(f"{nxt}: {THEMES[nxt].blurb}", title="Theme", timeout=2)

    def action_next_backdrop(self) -> None:
        names = ["auto", *EFFECTS]
        cur = self.cfg.get("backdrop", "auto")
        nxt = names[(names.index(cur) + 1) % len(names)] if cur in names else "auto"
        self.apply_backdrop(nxt)
        label = "match theme" if nxt == "auto" else EFFECTS[nxt].label
        self.notify(label, title="Backdrop", timeout=1.5)

    # -- top bar ---------------------------------------------------------
    def update_topbar(self) -> None:
        try:
            bar = self.query_one("#topbar", Static)
        except Exception:
            return
        t = Text()
        t.append(" ✻ claudeterm ", style="bold")
        t.append("  ·  ", style="dim")
        t.append(short_path(self.work_cwd))
        br = git_branch(self.work_cwd)
        if br:
            t.append(f"  ⎇ {br}", style="dim")
        t.append("  ·  ", style="dim")
        t.append(f"model {self.model_name}")
        t.append("  ·  ", style="dim")
        mode = self.agent.permission_mode
        style = {"bypassPermissions": "bold red", "plan": "bold cyan", "acceptEdits": "bold yellow"}.get(mode, "")
        t.append(f"⏵ {MODE_LABELS.get(mode, mode)}", style=style)
        t.append("  ·  ", style="dim")
        t.append(f"${self.agent.total_cost:.4f}")
        t.append("  ·  ", style="dim")
        t.append(f"{self.theme}", style="italic")
        bar.update(t)
        self.update_meta()

    def update_meta(self) -> None:
        try:
            left = self.query_one("#meta-left", Static)
            right = self.query_one("#meta-right", Static)
        except Exception:
            return
        left.update(Text.from_markup("[b]⏎[/b] send · [b]⌃J[/b] newline · [b]esc[/b] stop", overflow="ellipsis"))
        left.styles.text_wrap = "nowrap"
        mode = self.agent.permission_mode
        style = {"bypassPermissions": "bold red", "plan": "bold cyan", "acceptEdits": "bold yellow"}.get(mode, "")
        r = Text()
        short = {"auto": "auto", "default": "ask first", "acceptEdits": "auto-edit", "plan": "plan", "bypassPermissions": "yolo"}
        r.append(f"⏵⏵ {short.get(mode, mode)}", style=style)
        r.append(" · ", style="dim")
        r.append(self.model_name.replace("claude-", ""))
        right.update(r)

    # -- shared working folder --------------------------------------------
    def set_work_cwd(self, path: str, source: str) -> None:
        """Keep Claude Code, the shell pane and !blocks in the same folder."""
        path = os.path.realpath(path)
        if path == os.path.realpath(self.work_cwd) or not os.path.isdir(path):
            return
        self.work_cwd = path
        self.update_topbar()
        chat = self.query_one(ChatLog)
        shell = self.query_one(ShellPane)
        if source == "claude":
            self.cwd_note = None
            if shell.pid is None:
                shell.cwd = path
                chat.add(Notice(Text(f"📂 Claude is now working in {short_path(path)}")))
            elif shell.cd(path):
                chat.add(Notice(Text(f"📂 Claude moved to {short_path(path)} · your shell followed")))
            else:
                self._pending_shell_cd = path
                chat.add(Notice(Text(f"📂 Claude moved to {short_path(path)} · your shell will follow when its command finishes")))
        else:
            self.cwd_note = path
            chat.add(Notice(Text(f"📂 You're in {short_path(path)} · Claude will work there from your next message")))

    _pending_shell_cd: str | None = None
    _auto_unavailable_noted = False

    @work(thread=True, exclusive=True, group="cwd-poll")
    def _poll_shell_cwd_thread(self) -> None:
        shell = self.query_one(ShellPane)
        if shell.pid is None:
            return
        pending = self._pending_shell_cd
        if pending and shell.is_idle():
            self._pending_shell_cd = None
            self.call_from_thread(shell.cd, pending)
            return
        cwd = shell.current_dir()
        if cwd and os.path.realpath(cwd) != os.path.realpath(self.work_cwd) and not self._pending_shell_cd:
            self.call_from_thread(self.set_work_cwd, cwd, "shell")

    def _poll_shell_cwd(self) -> None:
        self._poll_shell_cwd_thread()

    # -- sessions --------------------------------------------------------
    @work(thread=True, exclusive=True, group="sessions")
    def refresh_sessions(self) -> None:
        try:
            from claude_agent_sdk import list_sessions

            sessions = list_sessions(directory=self.cwd, limit=60)
        except Exception:
            sessions = []
        self.call_from_thread(self._fill_sessions, sessions)

    def _fill_sessions(self, sessions: list[Any]) -> None:
        lv = self.query_one("#sessions", ListView)
        lv.clear()
        lv.append(SessionItem(None, "＋ New conversation", "Ctrl+N"))
        for s in sorted(sessions, key=lambda s: s.last_modified, reverse=True):
            title = s.custom_title or s.summary or s.first_prompt or s.session_id[:8]
            meta = f"{ago(s.last_modified)} ago" + (f" · ⎇ {s.git_branch}" if s.git_branch else "")
            if s.session_id == self.agent.session_id:
                meta = "● current · " + meta
            lv.append(SessionItem(s.session_id, title.replace("\n", " ")[:60], meta))

    @on(ListView.Selected, "#sessions")
    async def _session_selected(self, event: ListView.Selected) -> None:
        if isinstance(event.item, SessionItem):
            await self.open_session_item(event.item)
            self.query_one(Composer).focus()

    async def open_session_item(self, item: SessionItem) -> None:
        if item.session_id is None:
            await self.action_new_chat()
        elif item.session_id != self.agent.session_id:
            await self.resume_session(item.session_id)

    async def _continue_latest(self) -> None:
        try:
            from claude_agent_sdk import list_sessions

            sessions = await asyncio.to_thread(list_sessions, directory=self.cwd, limit=1)
        except Exception:
            sessions = []
        if sessions:
            await self.resume_session(sessions[0].session_id)

    async def resume_session(self, session_id: str) -> None:
        from claude_agent_sdk import get_session_messages

        await self.agent.disconnect()
        await self._reset_view()
        chat = self.query_one(ChatLog)
        try:
            msgs = await asyncio.to_thread(get_session_messages, session_id, directory=self.cwd)
        except Exception as exc:
            msgs = []
            chat.add(Notice(f"Could not load history: {exc}", classes="error"))
        for m in msgs[-200:]:
            await self._render_history(m)
        chat.add(Notice(f"↺ resumed session {session_id[:8]}", classes="ok"))
        self.agent.session_id = session_id
        self.run_worker(self.agent.connect(resume=session_id), exclusive=True, group="connect")
        self.refresh_sessions()
        chat.call_after_refresh(chat.scroll_end, animate=False)

    async def _render_history(self, m: Any) -> None:
        chat = self.query_one(ChatLog)
        msg = m.message if isinstance(m.message, dict) else {}
        content = msg.get("content")
        sub = bool(m.parent_tool_use_id)
        if m.type == "user":
            if isinstance(content, str):
                if not content.startswith("<"):
                    chat.mount(UserBubble(content))
                return
            for b in content or []:
                if b.get("type") == "text" and not b.get("text", "").startswith("<"):
                    chat.mount(UserBubble(b["text"]))
                elif b.get("type") == "tool_result":
                    card = self.tool_cards.get(b.get("tool_use_id", ""))
                    if card:
                        card.complete(b.get("content"), bool(b.get("is_error")))
        else:
            for b in content or []:
                kind = b.get("type")
                if kind == "text" and b.get("text", "").strip():
                    chat.mount(AssistantBubble(b["text"], subagent=sub))
                elif kind == "thinking" and self.cfg.get("show_thinking"):
                    chat.mount(ThinkingCard(b.get("thinking", "")))
                elif kind == "tool_use":
                    card = ToolCard(b.get("id", ""), b.get("name", "?"), b.get("input", {}), subagent=sub)
                    self.tool_cards[card.tool_id] = card
                    chat.mount(card)

    async def _reset_view(self) -> None:
        chat = self.query_one(ChatLog)
        await chat.remove_children()
        self.tool_cards.clear()
        self.bubble = None
        self.pending_streamed = 0
        self.query_one(WorkingLine).stop()
        for card, fut in list(self._approvals.items()):
            if not fut.done():
                fut.set_result("deny")
            await card.remove()
        self._approvals.clear()

    async def action_new_chat(self) -> None:
        await self.agent.disconnect()
        self.agent.session_id = None
        await self._reset_view()
        self.query_one(ChatLog).mount(self.make_welcome())
        self.refresh_sessions()
        self.query_one(Composer).focus()

    # -- input -----------------------------------------------------------
    @on(TextArea.Changed, "#composer")
    def _composer_changed(self, event: TextArea.Changed) -> None:
        hint = self.query_one("#hint", Static)
        text = event.text_area.text
        glyph = self.query_one("#prompt-glyph", Static)
        glyph.update("$" if text.startswith("!") else ("/" if text.startswith("/") else ">"))
        if text.startswith("/") and "\n" not in text:
            word = text.split(" ", 1)[0]
            matches = [(k, v) for k, v in self.SLASH_COMMANDS.items() if k.startswith(word)]
            if " " in text and word == "/theme":
                matches = [(n, s.blurb) for n, s in THEMES.items() if n.startswith(text.split(" ", 1)[1])]
            elif " " in text and word == "/bg":
                matches = [(n, c.label) for n, c in EFFECTS.items() if n.startswith(text.split(" ", 1)[1])]
            if matches:
                t = Text()
                for k, v in matches[:7]:
                    t.append(f"{k:<14}", style="bold")
                    t.append(f"{v}\n", style="dim")
                hint.update(t)
                hint.add_class("on")
                return
            hint.update(Text("(not a claudeterm command: it will be passed to Claude Code)", style="dim"))
            hint.add_class("on")
            return
        if text.startswith("!"):
            hint.update(Text("Runs in your shell as a block. Output stays in the chat.", style="dim"))
            hint.add_class("on")
            return
        hint.remove_class("on")

    @on(Composer.Submitted)
    async def _submitted(self, event: Composer.Submitted) -> None:
        self.query_one("#hint", Static).remove_class("on")
        text = event.text
        if text.startswith("!"):
            await self.run_shell_block(text[1:].strip())
            return
        if text.startswith("/") and text.split(" ", 1)[0] in self.SLASH_COMMANDS:
            await self.run_slash(text)
            return
        await self.send_prompt(text)

    async def send_prompt(self, text: str) -> None:
        chat = self.query_one(ChatLog)
        for w in chat.query(Welcome):
            await w.remove()
        chat.add(UserBubble(text))
        chat.scroll_end(animate=False)
        self.turn_started = time.monotonic()
        self.query_one(WorkingLine).start()
        prompt = text
        if self.cwd_note:
            prompt = (
                f"[claudeterm: the user's terminal moved to {self.cwd_note}. "
                "Treat that as the working directory from now on: cd there before running commands.]\n\n" + text
            )
            self.cwd_note = None
        try:
            await self.agent.send(prompt)
        except Exception as exc:
            self.query_one(WorkingLine).stop()
            chat.add(Notice(self._friendly_error(str(exc)), classes="error"))

    def _friendly_error(self, err: str) -> str:
        if "not found" in err.lower() and "claude" in err.lower():
            return "Claude Code CLI not found. Install it with: npm install -g @anthropic-ai/claude-code, then run `claude` once to log in."
        return f"⚠ {err}"

    async def run_slash(self, text: str) -> None:
        cmd, _, arg = text.partition(" ")
        arg = arg.strip()
        chat = self.query_one(ChatLog)
        if cmd == "/help":
            lines = "\n".join(f"{k:<10} {v}" for k, v in self.SLASH_COMMANDS.items())
            chat.add(Notice(Text(lines + "\n\nAny other /command goes straight to Claude Code (e.g. /compact).")))
        elif cmd == "/new":
            await self.action_new_chat()
        elif cmd == "/clear":
            await self.action_clear_screen()
        elif cmd == "/theme":
            if arg in THEMES:
                self.apply_theme(arg)
            else:
                chat.add(Notice(Text("Themes: " + ", ".join(THEMES))))
        elif cmd == "/bg":
            if arg in EFFECTS or arg == "auto":
                self.apply_backdrop(arg)
            else:
                chat.add(Notice(Text("Backdrops: auto, " + ", ".join(EFFECTS))))
        elif cmd == "/model":
            if arg in MODELS:
                await self.run_model(MODELS[arg])
            else:
                chat.add(Notice(Text("Models: " + ", ".join(MODELS))))
        elif cmd == "/mode":
            if arg in PERMISSION_MODES:
                await self.run_mode(arg)
            else:
                chat.add(Notice(Text("Modes: " + ", ".join(PERMISSION_MODES))))
        elif cmd == "/cost":
            chat.add(Notice(Text(f"Spent this session: ${self.agent.total_cost:.4f}")))
        elif cmd == "/context":
            await self.show_context()
        elif cmd == "/sessions":
            self.action_toggle_sidebar()
        elif cmd == "/shell":
            self.action_toggle_shell()
        elif cmd == "/buddy":
            buddy = self.query_one(BuddyBar)
            buddy.toggle_class("hidden")
            self.cfg["buddy"] = not buddy.has_class("hidden")
            self.cfg.save()
        elif cmd == "/cloud":
            self.open_cloud_window(arg)
        elif cmd == "/quit":
            await self.agent.disconnect()
            self.exit()

    def open_cloud_window(self, ref: str = "") -> None:
        """Open a cloud session (new, or an existing id / claude.ai/code link) in its own window."""
        from claudeterm.cloud import parse_ref

        sid = parse_ref(ref) if ref else None
        if ref and not sid:
            self.query_one(ChatLog).add(
                Notice(Text("That isn't a cloud session id (session_…) or a claude.ai/code link."), classes="error")
            )
            return
        self._open_cloud_window_thread(sid)

    @work(thread=True, group="windows")
    def _open_cloud_window_thread(self, sid: str | None) -> None:
        from claudeterm.windows import open_cloud_window

        where = open_cloud_window(self.work_cwd, sid)
        if where:
            self.call_from_thread(self.notify, f"Opened in {where}.", title="☁ Cloud session", timeout=3)
        else:
            cmd = "claudeterm --cloud" + (f" {sid}" if sid else "")
            self.call_from_thread(
                self.query_one(ChatLog).add,
                Notice(Text(f"Couldn't open a new window here. Run `{cmd}` in another terminal tab."), classes="error"),
            )

    async def run_model(self, model: str | None) -> None:
        self.cfg["model"] = model
        self.cfg.save()
        self.model_name = model or "default"
        await self.agent.set_model(model)
        self.update_topbar()
        self.notify(f"Model: {self.model_name}", timeout=1.5)

    async def run_mode(self, mode: str) -> None:
        await self.agent.set_mode(mode)
        self.cfg["permission_mode"] = mode
        self.cfg.save()
        self.update_topbar()
        self.notify(MODE_LABELS[mode], title="Permission mode", timeout=1.5)

    async def action_cycle_mode(self) -> None:
        if isinstance(self.focused, ShellPane):
            self.focused.write("\x1b[Z")
            return
        cur = self.agent.permission_mode
        nxt = PERMISSION_MODES[(PERMISSION_MODES.index(cur) + 1) % len(PERMISSION_MODES)] if cur in PERMISSION_MODES else "auto"
        await self.run_mode(nxt)

    async def show_context(self) -> None:
        usage = await self.agent.context_usage()
        chat = self.query_one(ChatLog)
        if not usage:
            chat.add(Notice(Text("Context usage is available after the first message.")))
            return
        total = getattr(usage, "total_tokens", None) or (usage.get("totalTokens") if isinstance(usage, dict) else None)
        limit = getattr(usage, "max_tokens", None) or (usage.get("maxTokens") if isinstance(usage, dict) else None)
        if total and limit:
            pct = total / limit
            bar = "█" * int(pct * 30) + "░" * (30 - int(pct * 30))
            chat.add(Notice(Text(f"Context  {bar}  {total:,} / {limit:,} tokens ({pct:.0%})")))
        else:
            chat.add(Notice(Text(f"Context: {usage}")))

    async def action_interrupt(self) -> None:
        if self.agent.busy:
            await self.agent.interrupt()
            self.query_one(ChatLog).add(Notice(Text("⏹ interrupted"), classes="error"))
            self.query_one(WorkingLine).stop()

    async def action_clear_screen(self) -> None:
        chat = self.query_one(ChatLog)
        await chat.remove_children()
        self.bubble = None

    def action_toggle_sidebar(self) -> None:
        sb = self.query_one(Sidebar)
        sb.toggle_class("hidden")
        self.cfg["sidebar"] = not sb.has_class("hidden")
        self.cfg.save()
        if not sb.has_class("hidden"):
            self.refresh_sessions()

    def action_toggle_shell(self) -> None:
        wrap = self.query_one("#shell-wrap")
        shell = self.query_one(ShellPane)
        if wrap.has_class("open") and shell.has_focus:
            wrap.remove_class("open")
            self.query_one(Composer).focus()
        else:
            wrap.add_class("open")
            shell.focus()

    # -- !command blocks -------------------------------------------------
    async def run_shell_block(self, command: str) -> None:
        if not command:
            return
        chat = self.query_one(ChatLog)
        for w in chat.query(Welcome):
            await w.remove()
        block = ShellBlock(command, short_path(self.work_cwd))
        chat.add(block)
        self._run_block(block, command)

    @work(group="blocks")
    async def _run_block(self, block: ShellBlock, command: str) -> None:
        start = time.monotonic()
        shell = os.environ.get("SHELL", "/bin/bash")
        proc = await asyncio.create_subprocess_exec(
            shell,
            "-c",
            command,
            cwd=self.work_cwd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env=dict(os.environ, CLICOLOR_FORCE="1", FORCE_COLOR="1"),
        )
        out = b""
        assert proc.stdout is not None
        while True:
            chunk = await proc.stdout.read(4096)
            if not chunk:
                break
            out += chunk
            if len(out) > 400_000:
                out = out[-400_000:]
            block.set_output(out.decode(errors="replace"))
            self.query_one(ChatLog).follow()
        code = await proc.wait()
        block.finish(code, time.monotonic() - start)

    @on(ShellBlock.AskClaude)
    def _ask_about_block(self, event: ShellBlock.AskClaude) -> None:
        b = event.block
        out = b.output[-6000:]
        composer = self.query_one(Composer)
        composer.load_text(
            f"I ran `{b.command}` (exit {b.exit_code}). Here's the output:\n```\n{out.rstrip()}\n```\n"
        )
        composer.move_cursor(composer.document.end)
        composer.focus()

    # -- agent plumbing --------------------------------------------------
    def _on_agent_message(self, msg: Any) -> None:
        self.queue.put_nowait(msg)

    def _on_agent_error(self, err: str) -> None:
        self.queue.put_nowait(("error", err))

    @work(group="agent-consumer")
    async def consume_agent_messages(self) -> None:
        while True:
            msg = await self.queue.get()
            try:
                await self._handle(msg)
            except Exception as exc:  # never let rendering kill the loop
                self.query_one(ChatLog).add(Notice(Text(f"render error: {exc}"), classes="error"))

    async def _handle(self, msg: Any) -> None:
        chat = self.query_one(ChatLog)
        working = self.query_one(WorkingLine)
        if isinstance(msg, tuple) and msg[0] == "error":
            working.stop("error")
            chat.add(Notice(Text(self._friendly_error(msg[1])), classes="error"))
            return
        kind = type(msg).__name__
        if kind == "StreamEvent":
            if msg.parent_tool_use_id:
                return
            ev = msg.event
            et = ev.get("type")
            if et == "content_block_start" and ev.get("content_block", {}).get("type") == "text":
                self.bubble = AssistantBubble()
                await chat.add(self.bubble)
                self.pending_streamed += 1
            elif et == "content_block_delta" and self.bubble is not None:
                delta = ev.get("delta", {})
                if delta.get("type") == "text_delta":
                    await self.bubble.append(delta.get("text", ""))
                    chat.follow()
            elif et == "content_block_stop" and self.bubble is not None:
                await self.bubble.finish()
                self.bubble = None
            elif et == "message_delta":
                usage = ev.get("usage") or {}
                if usage.get("output_tokens"):
                    working.status = f"↓ {usage['output_tokens']} tokens"
            return
        if kind == "AssistantMessage":
            sub = bool(msg.parent_tool_use_id)
            if msg.error:
                hint = ""
                if msg.error == "authentication_failed":
                    hint = "  Run `claude` in a terminal once and use /login, then try again."
                chat.add(Notice(Text(f"⚠ {msg.error.replace('_', ' ')}.{hint}"), classes="error"))
            for block in msg.content:
                bt = type(block).__name__
                if bt == "TextBlock":
                    if not sub and self.pending_streamed > 0:
                        self.pending_streamed -= 1
                        continue
                    if block.text.strip():
                        chat.add(AssistantBubble(block.text, subagent=sub))
                elif bt == "ThinkingBlock" and self.cfg.get("show_thinking") and block.thinking.strip():
                    chat.add(ThinkingCard(block.thinking))
                elif bt == "ToolUseBlock":
                    card = ToolCard(block.id, block.name, block.input, subagent=sub)
                    self.tool_cards[block.id] = card
                    chat.add(card)
                    working.status = f"{block.name}"
            return
        if kind == "UserMessage":
            if isinstance(msg.content, list):
                for block in msg.content:
                    if type(block).__name__ == "ToolResultBlock":
                        card = self.tool_cards.get(block.tool_use_id)
                        if card:
                            card.complete(block.content, bool(block.is_error))
            return
        if kind == "SystemMessage":
            if msg.subtype == "init":
                model = msg.data.get("model")
                if model:
                    self.model_name = model
                mode = msg.data.get("permissionMode")
                wanted = self.agent.permission_mode
                if wanted == "auto" and mode and mode != "auto" and not self._auto_unavailable_noted:
                    # Auto mode isn't available everywhere (it depends on the plan and model).
                    self._auto_unavailable_noted = True
                    chat.add(Notice(Text(
                        "Auto mode isn't available here, so Claude will ask before running commands or editing. "
                        "Shift+Tab → auto-accept edits cuts down on prompts."
                    )))
                if mode in PERMISSION_MODES:
                    self.agent.permission_mode = mode
                self.update_topbar()
            return
        if kind == "ResultMessage":
            working.stop("error" if msg.is_error else "ok")
            if self.bubble is not None:
                await self.bubble.finish()
                self.bubble = None
            self.pending_streamed = 0
            secs = msg.duration_ms / 1000
            cost = f" · ${msg.total_cost_usd:.4f}" if msg.total_cost_usd else ""
            mark = "✗" if msg.is_error else "✓"
            chat.add(ResultFooter(Text(f"{mark} {msg.num_turns} turn{'s' if msg.num_turns != 1 else ''} · {secs:.1f}s{cost}")))
            if msg.is_error and msg.errors:
                chat.add(Notice(Text("\n".join(msg.errors)), classes="error"))
            self.update_topbar()
            self.refresh_sessions()
            if secs > 30 and not self.app_focus:
                notify_desktop("claudeterm", "Claude finished: " + (msg.result or "done")[:120])
            return

    async def _on_permission(self, tool: str, inp: dict[str, Any], ctx: Any):
        from claude_agent_sdk import PermissionResultAllow, PermissionResultDeny

        fut: asyncio.Future = asyncio.get_running_loop().create_future()
        card = ApprovalCard(tool, inp, getattr(ctx, "decision_reason", None) or getattr(ctx, "description", None), bool(getattr(ctx, "suggestions", None)))
        self._approvals[card] = fut
        await self.query_one("#approvals").mount(card)
        buddy = self.query_one(BuddyBar)
        buddy.set_mood("wave")
        buddy.status = f"[b]psst! I need your OK to use {tool}[/b]  [dim](y / a / n)[/dim]"
        self.bell()
        if not self.app_focus:
            notify_desktop("claudeterm", f"Claude wants to use {tool}")
        choice = await fut
        if choice == "allow":
            return PermissionResultAllow(updated_input=inp)
        if choice == "always":
            return PermissionResultAllow(updated_input=inp, updated_permissions=list(ctx.suggestions))
        return PermissionResultDeny(message="The user declined this action in claudeterm.")

    @on(ApprovalCard.Decided)
    async def _decided(self, event: ApprovalCard.Decided) -> None:
        fut = self._approvals.pop(event.card, None)
        if fut and not fut.done():
            fut.set_result(event.choice)
        icon = {"allow": "✓ allowed", "always": "✓ always allowed", "deny": "✗ denied"}[event.choice]
        self.query_one(ChatLog).add(Notice(Text(f"{icon}: {event.card.tool}"), classes="ok" if event.choice != "deny" else "error"))
        await event.card.remove()
        if not self._approvals:
            buddy = self.query_one(BuddyBar)
            buddy.status = ""
            buddy.set_mood("walk" if self.agent.busy else "idle")
        remaining = list(self._approvals)
        if remaining:
            remaining[0].focus()
        else:
            self.query_one(Composer).focus()

    @on(events.AppFocus)
    def _app_focus(self) -> None:
        self.app_focus = True

    @on(events.AppBlur)
    def _app_blur(self) -> None:
        self.app_focus = False

    app_focus = True

    async def action_quit(self) -> None:
        await self.agent.disconnect()
        self.exit()


def main() -> None:
    parser = argparse.ArgumentParser(prog="claudeterm", description="A cozy TUI for Claude Code.")
    parser.add_argument("path", nargs="?", default=None, help="project folder (default: current directory)")
    parser.add_argument("-r", "--resume", help="resume a session id")
    parser.add_argument("-c", "--continue", dest="cont", action="store_true", help="continue the latest session here")
    if CLOUD:
        parser.add_argument(
            "--cloud", nargs="?", const="", default=None, metavar="ID_OR_LINK",
            help="open a Claude Code cloud session window (new, or an existing session id / claude.ai/code link)",
        )
    else:  # a Cloud Preview Claudeterm.app may still ask for it
        parser.add_argument("--cloud", nargs="?", const="", default=None, help=argparse.SUPPRESS)
    parser.add_argument("--version", action="version", version=f"claudeterm {__version__} ({edition_label()})")
    args = parser.parse_args()
    cloud_ref = args.cloud
    if cloud_ref is not None and not CLOUD:
        print(f"\n  ✻ Cloud sessions aren't in claudeterm {__version__} ({edition_label()}).")
        print("    They're in the Cloud Preview edition: https://github.com/PandaPawn84/claudeterm/releases\n")
        try:
            input("  Press Enter to close.")
        except (EOFError, KeyboardInterrupt):
            pass
        return
    if CLOUD and args.path and cloud_ref is None and args.path.startswith(("session_", "cse_", "https://claude.ai/")):
        parser.error("to open a cloud session, use: claudeterm --cloud " + args.path)
    cwd = os.path.abspath(args.path) if args.path else project_dir()
    os.chdir(cwd)
    if cloud_ref is None:
        Claudeterm(cwd, resume=args.resume, continue_last=args.cont).run()
        return
    from claudeterm.cloud_app import CloudTerm, teleport

    result = CloudTerm(cwd, session_ref=cloud_ref).run()
    if isinstance(result, tuple) and result[0] == "teleport":
        teleport(result[1], result[2])


if __name__ == "__main__":
    main()
