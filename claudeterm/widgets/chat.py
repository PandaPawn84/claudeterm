"""Chat widgets: the backdrop-painted log, message bubbles, tool cards, approval card."""

from __future__ import annotations

import difflib
import json
import os
import random
import time
from typing import Any

from rich.console import Group, RenderableType
from rich.syntax import Syntax
from rich.text import Text
from textual import events, on
from textual.app import ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.reactive import reactive
from textual.widget import Widget
from textual.widgets import Button, Collapsible, Label, Markdown, Static

from claudeterm.backdrops import EFFECTS, Effect, NoFx, Palette, render_frame

# ---------------------------------------------------------------------------
# The log, with a live backdrop painted in the gaps between bubbles
# ---------------------------------------------------------------------------


class ChatLog(VerticalScroll):
    DEFAULT_CSS = """
    ChatLog {
        padding: 1 2 0 2; scrollbar-size-vertical: 1;
        scrollbar-background: $background; scrollbar-background-hover: $background; scrollbar-background-active: $background;
        scrollbar-color: $primary 25%; scrollbar-color-hover: $primary 50%; scrollbar-color-active: $primary;
    }
    """

    def __init__(self, **kw: Any) -> None:
        super().__init__(**kw)
        self.effect: Effect = NoFx()
        self.palette: Palette | None = None
        self._frame = Text("")
        self._last = time.monotonic()
        self._timer = None

    def set_backdrop(self, name: str, palette: Palette, fps: int = 8) -> None:
        self.effect = EFFECTS.get(name, NoFx)()
        self.palette = palette
        if self._timer:
            self._timer.stop()
            self._timer = None
        if self.effect.name != "none" and fps > 0:
            self._timer = self.set_interval(1 / fps, self._tick)
        self._tick()

    def _tick(self) -> None:
        now = time.monotonic()
        dt = min(0.5, now - self._last)
        self._last = now
        w, h = self.size.width, self.size.height
        if not self.palette or w <= 0 or h <= 0:
            self._frame = Text("")
        else:
            self.effect.resize(w, h)
            self._frame = render_frame(self.effect.step(dt, self.palette), w, h)
        self.refresh()

    def render(self) -> RenderableType:
        return self._frame

    def at_bottom(self) -> bool:
        return self.scroll_y >= self.max_scroll_y - 2

    def add(self, widget: Widget):
        """Mount at the end; keeps following the bottom if we were there. Awaitable."""
        stick = self.at_bottom()
        if not isinstance(widget, Welcome):
            for w in self.query(Welcome):
                w.remove()
        awaitable = self.mount(widget)
        if stick:
            self.call_after_refresh(self.scroll_end, animate=False)
        return awaitable

    def follow(self) -> None:
        if self.at_bottom():
            self.scroll_end(animate=False)


# ---------------------------------------------------------------------------
# Bubbles
# ---------------------------------------------------------------------------

LOGO = r"""
   ✻  ┏━╸╻  ┏━┓╻ ╻╺┳┓┏━╸╺┳╸┏━╸┏━┓┏┳┓
      ┃  ┃  ┣━┫┃ ┃ ┃┃┣╸  ┃ ┣╸ ┣┳┛┃┃┃
      ┗━╸┗━╸╹ ╹┗━┛╺┻┛┗━╸ ╹ ┗━╸╹┗╸╹ ╹
"""


class Welcome(Vertical):
    DEFAULT_CSS = """
    Welcome { width: 100%; height: auto; align: center top; margin: 2 0; }
    Welcome #hero { width: auto; height: auto; }
    Welcome #hero-bot { margin-right: 2; }
    Welcome #logo { width: auto; color: $primary; text-style: bold; margin-top: 1; }
    Welcome #tag { width: auto; color: $text-muted; margin-bottom: 1; }
    Welcome #tips { width: 64; max-width: 100%; height: auto; padding: 1 2; background: $surface; border: tall $primary 40%; }
    """

    def __init__(self, cwd: str, theme_blurb: str) -> None:
        super().__init__()
        self.cwd = cwd
        self.blurb = theme_blurb

    def compose(self) -> ComposeResult:
        from claudeterm.widgets.mascot import Mascot

        with Horizontal(id="hero"):
            yield Mascot(scale=2, id="hero-bot")
            yield Static(LOGO.replace("✻", " "), id="logo")
        yield Static(f"Claude Code, cozy.  {self.blurb}", id="tag")
        yield Static(self.tips_text(), id="tips")

    def tips_text(self) -> Text:
        return Text.from_markup(
            f"[b]Project[/b]  {self.cwd}\n\n"
            "[b]Enter[/b] send   [b]Ctrl+J[/b] newline   [b]Esc[/b] interrupt\n"
            "[b]!cmd[/b] run a shell command as a block\n"
            "[b]/[/b] slash commands   [b]Ctrl+P[/b] command palette\n"
            "[b]Shift+Tab[/b] permission mode   [b]Ctrl+T[/b] shell pane\n"
            "[b]F2[/b] next theme   [b]F3[/b] next backdrop   [b]Ctrl+B[/b] sessions"
        )

    def set_blurb(self, blurb: str) -> None:
        self.blurb = blurb
        self.query_one("#tag", Static).update(f"Claude Code, cozy.  {blurb}")


class UserBubble(Horizontal):
    DEFAULT_CSS = """
    UserBubble { height: auto; width: 100%; align: right top; margin: 1 1 0 0; }
    UserBubble Static {
        width: auto; max-width: 75%; height: auto; padding: 0 1;
        background: $primary 20%; border: tall $primary 20%; color: $foreground;
    }
    """

    def __init__(self, text: str) -> None:
        super().__init__()
        self.text = text

    def compose(self) -> ComposeResult:
        yield Static(Text(self.text))


class AssistantBubble(Vertical):
    DEFAULT_CSS = """
    AssistantBubble { height: auto; width: 1fr; margin: 1 8 0 0; padding: 0 1; background: $surface 90%; border-left: thick $primary; }
    AssistantBubble.subagent { margin-left: 4; border-left: thick $secondary; background: $surface 70%; }
    AssistantBubble Markdown { margin: 0; padding: 0; background: transparent; }
    AssistantBubble .who { color: $primary; text-style: bold; height: 1; }
    """

    def __init__(self, text: str = "", subagent: bool = False) -> None:
        super().__init__(classes="subagent" if subagent else "")
        self._initial = text
        self._sub = subagent
        self._stream = None

    def compose(self) -> ComposeResult:
        yield Label("↳ subagent" if self._sub else "✻ Claude", classes="who")
        yield Markdown(self._initial)

    @property
    def md(self) -> Markdown:
        return self.query_one(Markdown)

    async def append(self, chunk: str) -> None:
        if self._stream is None:
            self._stream = Markdown.get_stream(self.md)
        await self._stream.write(chunk)

    async def finish(self) -> None:
        if self._stream is not None:
            await self._stream.stop()
            self._stream = None


class ThinkingCard(Collapsible):
    DEFAULT_CSS = """
    ThinkingCard { margin: 1 8 0 0; background: $surface 60%; border: none; padding: 0; }
    ThinkingCard Static { color: $text-muted; text-style: italic; }
    """

    def __init__(self, text: str) -> None:
        super().__init__(Static(Text(text)), title="✻ thinking", collapsed=True)


class Notice(Static):
    DEFAULT_CSS = """
    Notice { margin: 1 8 0 0; padding: 0 1; width: auto; max-width: 100%; height: auto; background: $panel 90%; color: $text-muted; }
    Notice.error { color: $error; border-left: thick $error; }
    Notice.ok { color: $success; }
    """


class ResultFooter(Static):
    DEFAULT_CSS = """
    ResultFooter { width: auto; height: 1; margin: 1 0 0 1; color: $text-muted; background: $background 70%; }
    """


# ---------------------------------------------------------------------------
# Tool calls
# ---------------------------------------------------------------------------

TOOL_ICONS = {
    "Bash": "❯",
    "Read": "◧",
    "Write": "✎",
    "Edit": "✎",
    "MultiEdit": "✎",
    "NotebookEdit": "✎",
    "Glob": "⌕",
    "Grep": "⌕",
    "WebFetch": "◍",
    "WebSearch": "◍",
    "Task": "⧉",
    "Agent": "⧉",
    "TodoWrite": "☑",
}


def _rel(path: str) -> str:
    try:
        rel = os.path.relpath(path)
        return rel if not rel.startswith("../..") else path
    except ValueError:
        return path


def summarize_tool(name: str, inp: dict[str, Any]) -> str:
    if name == "Bash":
        return inp.get("description") or inp.get("command", "")
    if "file_path" in inp:
        return _rel(inp["file_path"])
    if "notebook_path" in inp:
        return _rel(inp["notebook_path"])
    for key in ("pattern", "url", "query", "description", "prompt"):
        if key in inp:
            return str(inp[key])
    if name == "TodoWrite":
        todos = inp.get("todos", [])
        done = sum(1 for t in todos if t.get("status") == "completed")
        return f"{done}/{len(todos)} done"
    return json.dumps(inp)[:80]


def tool_detail(name: str, inp: dict[str, Any]) -> RenderableType:
    if name == "Bash":
        return Syntax(inp.get("command", ""), "bash", theme="ansi_dark", word_wrap=True, background_color="default")
    if name in ("Edit", "MultiEdit"):
        edits = inp.get("edits") or [{"old_string": inp.get("old_string", ""), "new_string": inp.get("new_string", "")}]
        diff_lines: list[str] = []
        for e in edits:
            diff_lines += difflib.unified_diff(
                str(e.get("old_string", "")).splitlines(),
                str(e.get("new_string", "")).splitlines(),
                fromfile=_rel(inp.get("file_path", "")),
                tofile=_rel(inp.get("file_path", "")),
                lineterm="",
            )
        return Syntax("\n".join(diff_lines) or "(no change)", "diff", theme="ansi_dark", background_color="default")
    if name == "Write":
        content = str(inp.get("content", ""))
        lexer = Syntax.guess_lexer(inp.get("file_path", ""), content)
        shown = "\n".join(content.splitlines()[:40])
        more = len(content.splitlines()) - 40
        return Group(
            Syntax(shown, lexer, theme="ansi_dark", background_color="default", line_numbers=True),
            Text(f"… {more} more lines", style="dim") if more > 0 else Text(""),
        )
    if name == "TodoWrite":
        t = Text()
        for todo in inp.get("todos", []):
            mark = {"completed": "☑", "in_progress": "◐"}.get(todo.get("status"), "☐")
            style = "dim strike" if todo.get("status") == "completed" else ("bold" if todo.get("status") == "in_progress" else "")
            t.append(f"{mark} {todo.get('content', '')}\n", style=style)
        return t
    return Syntax(json.dumps(inp, indent=2), "json", theme="ansi_dark", background_color="default", word_wrap=True)


def result_text(content: Any) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    parts = []
    for c in content:
        if isinstance(c, dict) and c.get("type") == "text":
            parts.append(c.get("text", ""))
        elif isinstance(c, dict):
            parts.append(f"[{c.get('type', 'content')}]")
    return "\n".join(parts)


class ToolCard(Collapsible):
    DEFAULT_CSS = """
    ToolCard { margin: 1 8 0 2; background: $panel 90%; border: none; padding: 0; }
    ToolCard.error CollapsibleTitle { color: $error; }
    ToolCard.done CollapsibleTitle { color: $text; }
    ToolCard .result { color: $text-muted; margin-top: 1; }
    ToolCard .result.error { color: $error; }
    """

    def __init__(self, tool_id: str, name: str, inp: dict[str, Any], subagent: bool = False) -> None:
        self.tool_id = tool_id
        self.tool_name = name
        self.inp = inp
        self.started = time.monotonic()
        self.detail = Static(tool_detail(name, inp))
        self.result = Static("", classes="result")
        icon = TOOL_ICONS.get(name, "⚙")
        self.base_title = f"{icon} {name}  {summarize_tool(name, inp)}"
        super().__init__(
            self.detail,
            self.result,
            title=f"◌ {self.base_title}"[:160],
            collapsed=name not in ("TodoWrite",),
        )
        if subagent:
            self.styles.margin = (1, 8, 0, 6)

    def complete(self, content: Any, is_error: bool) -> None:
        text = result_text(content).rstrip()
        lines = text.splitlines()
        shown = "\n".join(lines[:60])
        if len(lines) > 60:
            shown += f"\n… {len(lines) - 60} more lines"
        self.result.update(Text(shown or "(no output)"))
        if is_error:
            self.result.add_class("error")
        secs = time.monotonic() - self.started
        mark = "✗" if is_error else "✓"
        self.title = f"{mark} {self.base_title}"[:150] + f"  · {secs:.1f}s"
        self.add_class("error" if is_error else "done")


# ---------------------------------------------------------------------------
# Warp-style command blocks for `!cmd`
# ---------------------------------------------------------------------------


class ShellBlock(Vertical):
    DEFAULT_CSS = """
    ShellBlock { height: auto; margin: 1 8 0 0; background: $panel; border: tall $secondary 60%; padding: 0 1; }
    ShellBlock .cmd { color: $secondary; text-style: bold; }
    ShellBlock .out { max-height: 24; overflow-y: auto; }
    ShellBlock .meta { color: $text-muted; width: 1fr; }
    ShellBlock Horizontal { height: 1; }
    ShellBlock #ask { width: auto; height: 1; background: $primary 35%; color: $text; text-style: bold; }
    ShellBlock #ask:hover { background: $primary 70%; }
    """

    class AskClaude(Message):
        def __init__(self, block: "ShellBlock") -> None:
            super().__init__()
            self.block = block

    def __init__(self, command: str, cwd: str) -> None:
        super().__init__()
        self.command = command
        self.cwd = cwd
        self.output = ""
        self.exit_code: int | None = None

    def compose(self) -> ComposeResult:
        yield Static(Text(f"❯ {self.command}"), classes="cmd")
        yield Static("", classes="out")
        with Horizontal():
            yield Static("running…", classes="meta")
            yield ClickableLabel(" ✻ ask Claude about this ", id="ask")

    def set_output(self, out: str) -> None:
        self.output = out
        self.query_one(".out", Static).update(Text.from_ansi(out.rstrip() or "(no output)"))

    def finish(self, code: int, secs: float) -> None:
        self.exit_code = code
        meta = self.query_one(".meta", Static)
        meta.update(Text(f"{'✓' if code == 0 else '✗'} exit {code} · {secs:.2f}s · {self.cwd}", style="" if code == 0 else "bold"))

    def on_clickable_label_clicked(self, event: "ClickableLabel.Clicked") -> None:
        event.stop()
        self.post_message(self.AskClaude(self))


# ---------------------------------------------------------------------------
# Pinned approval card: never scrolls away
# ---------------------------------------------------------------------------


class ApprovalCard(Vertical, can_focus=True):
    DEFAULT_CSS = """
    ApprovalCard { height: auto; margin: 0 2; padding: 0 1; background: $surface; border: tall $warning; }
    ApprovalCard:focus { border: tall $accent; }
    ApprovalCard .title { color: $warning; text-style: bold; }
    ApprovalCard .detail { height: auto; max-height: 16; overflow-y: auto; margin: 0 0 1 0; }
    ApprovalCard Horizontal { height: 3; }
    ApprovalCard Button { margin-right: 1; }
    """
    BINDINGS = [
        Binding("y", "decide('allow')", "Allow"),
        Binding("a", "decide('always')", "Always"),
        Binding("n", "decide('deny')", "Deny"),
        Binding("escape", "decide('deny')", "Deny", show=False),
    ]

    class Decided(Message):
        def __init__(self, card: "ApprovalCard", choice: str) -> None:
            super().__init__()
            self.card = card
            self.choice = choice

    def __init__(self, tool: str, inp: dict[str, Any], reason: str | None, can_always: bool) -> None:
        super().__init__()
        self.tool = tool
        self.inp = inp
        self.reason = reason
        self.can_always = can_always

    def compose(self) -> ComposeResult:
        icon = TOOL_ICONS.get(self.tool, "⚙")
        yield Static(Text(f"⚠  Claude wants to use {icon} {self.tool}: {summarize_tool(self.tool, self.inp)}"[:200]), classes="title")
        if self.reason:
            yield Static(Text(self.reason, style="dim"))
        yield Static(tool_detail(self.tool, self.inp), classes="detail")
        with Horizontal():
            yield Button("Allow (y)", id="allow", variant="success")
            if self.can_always:
                yield Button("Always this session (a)", id="always", variant="primary")
            yield Button("Deny (n)", id="deny", variant="error")

    def on_mount(self) -> None:
        self.focus()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.action_decide(event.button.id or "deny")

    def action_decide(self, choice: str) -> None:
        if choice == "always" and not self.can_always:
            choice = "allow"
        self.post_message(self.Decided(self, choice))


# ---------------------------------------------------------------------------
# Working indicator
# ---------------------------------------------------------------------------

VERBS = [
    "Pondering", "Noodling", "Tinkering", "Percolating", "Brewing", "Sketching", "Untangling",
    "Spelunking", "Weaving", "Mulling", "Distilling", "Composing", "Wrangling", "Simmering",
    "Calibrating", "Puzzling", "Conjuring", "Whittling", "Tidying", "Charting",
]
SPIN = "✶✸✹✺✹✸"


class WorkingLine(Static):
    DEFAULT_CSS = """
    WorkingLine { height: 1; padding: 0 3; color: $primary; background: $background; display: none; }
    WorkingLine.on { display: block; }
    WorkingLine.on.via-buddy { display: none; }
    """
    status: reactive[str] = reactive("")

    def on_mount(self) -> None:
        self._i = 0
        self._start = time.monotonic()
        self._verb = random.choice(VERBS)
        self.set_interval(0.15, self._spin)

    buddy = None  # a BuddyBar, when shown, takes over the display

    def _use_buddy(self) -> bool:
        return self.buddy is not None and not self.buddy.has_class("hidden")

    def start(self) -> None:
        self._start = time.monotonic()
        self._verb = random.choice(VERBS)
        self.status = ""
        self.add_class("on")
        if self.buddy is not None:
            self.buddy.set_mood("walk")
        self.set_class(self._use_buddy(), "via-buddy")

    def stop(self, outcome: str = "") -> None:
        self.remove_class("on")
        if self.buddy is not None:
            self.buddy.status = ""
            if outcome == "ok":
                self.buddy.set_mood("cheer", 2.5)
                self.buddy.status = random.choice(["[b]done![/b]", "[b]ta-da![/b]", "[b]all set[/b]", "[b]finished[/b]"])
                self.set_timer(2.5, lambda: setattr(self.buddy, "status", ""))
            elif outcome == "error":
                self.buddy.set_mood("sad", 3.0)
            else:
                self.buddy.set_mood("idle")

    def _spin(self) -> None:
        if not self.has_class("on"):
            return
        self._i += 1
        if self._i % 40 == 0:
            self._verb = random.choice(VERBS)
        secs = int(time.monotonic() - self._start)
        extra = f" · {self.status}" if self.status else ""
        line = f"{SPIN[self._i % len(SPIN)]} [b]{self._verb}…[/b] [dim]({secs}s{extra} · esc to interrupt)[/dim]"
        self.set_class(self._use_buddy(), "via-buddy")
        if self.buddy is not None and self.buddy.mood in ("walk", "think"):
            self.buddy.status = line
        self.update(Text.from_markup(line))


class ClickableLabel(Label):
    class Clicked(Message):
        def __init__(self, label: "ClickableLabel") -> None:
            super().__init__()
            self.label = label

    def on_click(self, event: events.Click) -> None:
        self.post_message(self.Clicked(self))
