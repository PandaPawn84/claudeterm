"""The cloud window: claudeterm's chat, pointed at a Claude Code cloud session.

Claude runs on Anthropic's cloud, not on this Mac, so the shell pane, !blocks, permission
modes and local session list don't apply here. Messages go through the `claude` CLI
(see cloud.py). The CLI can't stream a cloud session's replies back, so each session card
links to claude.ai/code, where they show up live, and offers a teleport to bring the
session onto this Mac.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
import webbrowser
from functools import partial
from typing import Any

from rich.text import Text
from textual import on, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.command import DiscoveryHit, Hit, Hits, Provider
from textual.containers import Horizontal, Vertical
from textual.message import Message
from textual.widgets import Button, ListView, Static

from claudeterm.app import SLASH_COMMANDS, Claudeterm, Composer, SessionItem, ago, git_branch, short_path
from claudeterm.backdrops import EFFECTS
from claudeterm.cloud import CloudError, CloudSession, CloudStore, NeedsTrust, create_session, parse_ref, send_message
from claudeterm.themes import THEMES
from claudeterm.widgets.chat import ChatLog, ClickableLabel, Notice, UserBubble, Welcome, WorkingLine
from claudeterm.widgets.mascot import BuddyBar

CLOUD_SLASH = {
    k: v for k, v in SLASH_COMMANDS.items() if k in ("/help", "/clear", "/theme", "/bg", "/sessions", "/buddy", "/quit")
}
CLOUD_SLASH.update({
    "/new": "start a new cloud session in this window",
    "/attach": "/attach <id or claude.ai/code link>: follow an existing cloud session here",
    "/open": "open this session on claude.ai/code, where Claude's replies show up",
    "/link": "copy this session's claude.ai/code link",
    "/teleport": "bring this session onto this Mac and keep going in Claude Code here",
    "/forget": "remove this session from the list (it keeps running in the cloud)",
})


def when(ts: float) -> str:
    a = ago(int(ts * 1000))
    return "just now" if a == "now" else f"{a} ago"


def teleport(session_id: str, cwd: str) -> None:
    """Replace this process with `claude --teleport <id>` (runs after the TUI has exited)."""
    from claudeterm.cloud import claude_bin

    os.chdir(cwd)
    exe = claude_bin()
    print(f"☁ Bringing cloud session {session_id} to this Mac…", flush=True)
    os.execv(exe, [exe, "--teleport", session_id])


# ---------------------------------------------------------------------------
# Widgets
# ---------------------------------------------------------------------------


class CloudWelcome(Welcome):
    def __init__(self, cwd: str, blurb: str, branch: str | None) -> None:
        super().__init__(cwd, blurb)
        self.branch = branch

    def tips_text(self) -> Text:
        source = f"{self.cwd}" + (f"  ⎇ {self.branch}" if self.branch else "  (not a git repo: the session starts empty)")
        return Text.from_markup(
            "[b]☁ Cloud session[/b]  Claude works on Anthropic's cloud, not on this Mac.\n"
            f"[b]Source[/b]  {source}\n\n"
            "Describe a task and press [b]Enter[/b] to start a session.\n"
            "Replies show up live on [b]claude.ai/code[/b]: press [b]Ctrl+O[/b] to open it.\n\n"
            "[b]Ctrl+N[/b] new session   [b]Ctrl+B[/b] cloud sessions   [b]/attach[/b] <id or link>\n"
            "[b]/teleport[/b] bring a session to this Mac   [b]/[/b] all commands"
        )


class CloudCard(Vertical):
    """Header for the open cloud session: title, link and actions."""

    DEFAULT_CSS = """
    CloudCard { height: auto; margin: 1 8 0 0; padding: 0 1; background: $surface; border: tall $accent 60%; }
    CloudCard .title { color: $accent; text-style: bold; }
    CloudCard .meta { color: $text-muted; }
    CloudCard .note { color: $warning; }
    CloudCard Horizontal { height: 1; margin-top: 1; }
    CloudCard ClickableLabel { width: auto; height: 1; margin-right: 2; background: $accent 30%; color: $text; text-style: bold; }
    CloudCard ClickableLabel:hover { background: $accent 65%; }
    """

    class Action(Message):
        def __init__(self, kind: str) -> None:
            super().__init__()
            self.kind = kind

    def __init__(self, s: CloudSession) -> None:
        super().__init__()
        self.s = s

    def compose(self) -> ComposeResult:
        s = self.s
        yield Static(Text(f"☁ {s.title or s.id}"), classes="title")
        meta = f"{s.link}\n{s.id} · from {short_path(s.cwd) if s.cwd else '?'} · started {when(s.created)}"
        yield Static(Text(meta), classes="meta")
        if s.note:
            yield Static(Text(s.note), classes="note")
        with Horizontal():
            yield ClickableLabel(" ◍ open on claude.ai (⌃O) ", id="open")
            yield ClickableLabel(" ⧉ copy link ", id="copy")
            yield ClickableLabel(" ⇣ teleport to this Mac ", id="teleport")

    def on_clickable_label_clicked(self, event: ClickableLabel.Clicked) -> None:
        event.stop()
        self.post_message(self.Action(event.label.id or "open"))


class SentMark(Static):
    DEFAULT_CSS = """
    SentMark { width: 100%; height: 1; content-align: right middle; padding-right: 2; color: $text-muted; }
    SentMark.error { color: $error; }
    """


class ConfirmCard(Vertical, can_focus=True):
    """A pinned yes/no question (trust a folder, teleport)."""

    DEFAULT_CSS = """
    ConfirmCard { height: auto; margin: 0 2; padding: 0 1; background: $surface; border: tall $warning; }
    ConfirmCard:focus { border: tall $accent; }
    ConfirmCard .title { color: $warning; text-style: bold; }
    ConfirmCard .body { color: $text-muted; margin-bottom: 1; }
    ConfirmCard Horizontal { height: 3; }
    ConfirmCard Button { margin-right: 1; }
    """
    BINDINGS = [
        Binding("y", "decide(True)", "Yes"),
        Binding("n", "decide(False)", "No"),
        Binding("escape", "decide(False)", "No", show=False),
    ]

    class Decided(Message):
        def __init__(self, card: "ConfirmCard", yes: bool) -> None:
            super().__init__()
            self.card = card
            self.yes = yes

    def __init__(self, kind: str, title: str, body: str, yes: str, payload: Any = None) -> None:
        super().__init__()
        self.kind = kind
        self.title_text = title
        self.body = body
        self.yes_label = yes
        self.payload = payload

    def compose(self) -> ComposeResult:
        yield Static(Text(self.title_text), classes="title")
        yield Static(Text(self.body), classes="body")
        with Horizontal():
            yield Button(f"{self.yes_label} (y)", id="yes", variant="warning")
            yield Button("Cancel (n)", id="no")

    def on_mount(self) -> None:
        self.focus()

    @on(Button.Pressed)
    def _pressed(self, event: Button.Pressed) -> None:
        event.stop()
        self.action_decide(event.button.id == "yes")

    def action_decide(self, yes: bool) -> None:
        self.post_message(self.Decided(self, yes))


# ---------------------------------------------------------------------------
# Command palette
# ---------------------------------------------------------------------------


class CloudCommands(Provider):
    def _commands(self) -> list[tuple[str, Any, str]]:
        app: CloudTerm = self.app  # type: ignore[assignment]
        cmds: list[tuple[str, Any, str]] = []
        for name, spec in THEMES.items():
            cmds.append((f"Theme: {name}", partial(app.apply_theme, name), spec.blurb))
        for name, cls in EFFECTS.items():
            cmds.append((f"Backdrop: {cls.label}", partial(app.apply_backdrop, name), f"Animated backdrop '{name}'"))
        cmds.append(("Backdrop: match theme", partial(app.apply_backdrop, "auto"), "Use the theme's own backdrop"))
        cmds += [
            ("New cloud session", app.action_new_chat, "Start fresh (Ctrl+N)"),
            ("Open on claude.ai", app.action_open_web, "See Claude's replies live (Ctrl+O)"),
            ("Copy session link", app.copy_link, "claude.ai/code link for this session"),
            ("Teleport to this Mac", app.ask_teleport, "Continue this session locally in Claude Code"),
            ("Toggle cloud sessions sidebar", app.action_toggle_sidebar, "Ctrl+B"),
        ]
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


class CloudTerm(Claudeterm):
    TITLE = "claudeterm ☁ cloud"
    COMMANDS = App.COMMANDS | {CloudCommands}
    SLASH_COMMANDS = CLOUD_SLASH
    BINDINGS = [Binding("ctrl+o", "open_web", "Open on web", priority=True)]

    def __init__(self, cwd: str, session_ref: str = "") -> None:
        super().__init__(cwd)
        self.store = CloudStore()
        self.cloud: CloudSession | None = None
        self.session_ref = session_ref
        self.cloud_busy = False

    # Local-only features are hidden in a cloud window.
    def check_action(self, action: str, parameters: tuple[object, ...]) -> bool | None:
        if action in ("toggle_shell", "cycle_mode"):
            return False
        return True

    def make_welcome(self) -> Welcome:
        blurb = THEMES[self.theme].blurb if self.theme in THEMES else ""
        return CloudWelcome(short_path(self.cwd), blurb, git_branch(self.cwd))

    async def after_mount(self) -> None:
        try:
            self.query_one("#side-title", Static).update("☁ Cloud sessions")
            self.query_one("#side-foot", Static).update("Enter to open · Ctrl+N new")
            self.query_one(Composer).placeholder = "Describe a task for Claude in the cloud…"
        except Exception:
            pass
        if self.session_ref:
            sid = parse_ref(self.session_ref)
            if sid:
                await self.attach(sid)
            else:
                self.query_one(ChatLog).add(
                    Notice(Text(f"'{self.session_ref}' isn't a cloud session id or claude.ai/code link."), classes="error")
                )

    # -- top bar ---------------------------------------------------------
    def update_topbar(self) -> None:
        try:
            bar = self.query_one("#topbar", Static)
        except Exception:
            return
        t = Text()
        t.append(" ☁ claudeterm cloud ", style="bold")
        t.append("  ·  ", style="dim")
        t.append(short_path(self.cwd))
        br = git_branch(self.cwd)
        if br:
            t.append(f"  ⎇ {br}", style="dim")
        t.append("  ·  ", style="dim")
        if self.cloud:
            t.append(self.cloud.title or self.cloud.id, style="bold")
            t.append("  ·  ", style="dim")
            t.append(self.cloud.link.replace("https://", ""), style="underline")
        else:
            t.append("new session", style="italic")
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
        verb = "send to the cloud" if self.cloud else "start a cloud session"
        left.update(Text.from_markup(f"[b]⏎[/b] {verb} · [b]⌃J[/b] newline · [b]⌃O[/b] see replies on claude.ai", overflow="ellipsis"))
        left.styles.text_wrap = "nowrap"
        right.update(Text("☁ runs in the cloud", style="bold"))

    # -- sessions sidebar --------------------------------------------------
    def refresh_sessions(self) -> None:  # replaces the local-session worker
        try:
            lv = self.query_one("#sessions", ListView)
        except Exception:
            return
        self.store.load()
        lv.clear()
        lv.append(SessionItem(None, "＋ New cloud session", "Ctrl+N"))
        for s in self.store.recent():
            meta = f"{when(s.updated)} · {os.path.basename(s.cwd) or '?'}"
            if self.cloud and s.id == self.cloud.id:
                meta = "● open · " + meta
            lv.append(SessionItem(s.id, (s.title or s.id).replace("\n", " ")[:60], meta))

    async def open_session_item(self, item: SessionItem) -> None:
        if item.session_id is None:
            await self.action_new_chat()
        elif not self.cloud or item.session_id != self.cloud.id:
            await self.attach(item.session_id)

    async def attach(self, session_id: str) -> None:
        s = self.store.get(session_id)
        if s is None:
            s = self.store.upsert(CloudSession(id=session_id, title="", cwd=self.cwd))
        await self.show_session(s)
        if not s.sent:
            self.query_one(ChatLog).add(
                Notice(Text("Following this cloud session. Messages you send here go to it; its replies are on claude.ai/code (⌃O)."))
            )

    async def show_session(self, s: CloudSession) -> None:
        await self._reset_view()
        self.cloud = s
        chat = self.query_one(ChatLog)
        await chat.mount(CloudCard(s))
        for m in s.sent[-100:]:
            await chat.mount(UserBubble(m.get("text", "")))
            await chat.mount(SentMark(Text(f"☁ sent {when(m.get('at', time.time()))}")))
        self.update_topbar()
        self.refresh_sessions()
        chat.call_after_refresh(chat.scroll_end, animate=False)

    async def action_new_chat(self) -> None:
        if self.cloud_busy:
            self.notify("Still talking to the cloud. Esc cancels.", timeout=2)
            return
        self.cloud = None
        await self._reset_view()
        self.query_one(ChatLog).mount(self.make_welcome())
        self.update_topbar()
        self.refresh_sessions()
        self.query_one(Composer).focus()

    # -- sending -----------------------------------------------------------
    async def send_prompt(self, text: str) -> None:
        chat = self.query_one(ChatLog)
        if self.cloud_busy:
            self.query_one(Composer).load_text(text)
            self.notify("Still sending the last message. Esc cancels.", timeout=2)
            return
        for w in chat.query(Welcome):
            await w.remove()
        bubble = UserBubble(text)
        await chat.add(bubble)
        chat.scroll_end(animate=False)
        working = self.query_one(WorkingLine)
        working.start()
        self.cloud_busy = True
        if self.cloud is None:
            working.status = "starting a cloud session"
            self._start_session(text, trust=False)
        else:
            working.status = "sending to the cloud"
            self._send(self.cloud, text)

    @work(exclusive=True, group="cloud")
    async def _start_session(self, text: str, trust: bool) -> None:
        chat = self.query_one(ChatLog)
        working = self.query_one(WorkingLine)
        try:
            s = await create_session(text, self.cwd, trust=trust)
        except NeedsTrust:
            working.stop()
            self.cloud_busy = False
            await self.query_one("#approvals").mount(
                ConfirmCard(
                    "trust",
                    f"⚠  Claude Code asks whether you trust {short_path(self.cwd)}",
                    "Starting a cloud session from a folder sends its git repo to the cloud, so Claude Code "
                    "wants your OK for this folder first (the same question `claude` asks the first time).",
                    "Trust this folder",
                    payload=text,
                )
            )
            self._ask_attention("Claude Code needs your OK for this folder")
            return
        except CloudError as exc:
            self._failed(str(exc))
            return
        except Exception as exc:
            self._failed(f"{type(exc).__name__}: {exc}")
            return
        self.cloud_busy = False
        s.sent.append({"text": text, "at": time.time()})
        s.updated = time.time()
        self.store.upsert(s)
        self.cloud = s
        working.stop("ok")
        await chat.mount(SentMark(Text("☁ sent")))
        await chat.mount(CloudCard(s), before=0)
        chat.add(Notice(Text("☁ Claude is on it in the cloud. Its replies show up live on claude.ai/code (⌃O). Send more here anytime."), classes="ok"))
        self.update_topbar()
        self.refresh_sessions()
        self._done_ping(s)

    @work(exclusive=True, group="cloud")
    async def _send(self, s: CloudSession, text: str) -> None:
        chat = self.query_one(ChatLog)
        working = self.query_one(WorkingLine)
        try:
            url = await send_message(s.id, text, self.cwd)
        except CloudError as exc:
            self._failed(str(exc))
            return
        except Exception as exc:
            self._failed(f"{type(exc).__name__}: {exc}")
            return
        self.cloud_busy = False
        s.url = s.url or url
        s.sent.append({"text": text, "at": time.time()})
        s.updated = time.time()
        self.store.upsert(s)
        working.stop("ok")
        chat.add(SentMark(Text("☁ sent")))
        self.refresh_sessions()
        self._done_ping(s)

    def _failed(self, err: str) -> None:
        self.cloud_busy = False
        self.query_one(WorkingLine).stop("error")
        chat = self.query_one(ChatLog)
        chat.add(SentMark(Text("✗ not sent"), classes="error"))
        hint = ""
        low = err.lower()
        if "not logged in" in low or "login" in low or "auth" in low:
            hint = "\n\nRun `claude` in a terminal and use /login, then try again."
        elif "not enabled" in low:
            hint = "\n\nCloud sessions may not be turned on for this account yet: check claude.ai/code."
        chat.add(Notice(Text(f"☁ {err}{hint}"), classes="error"))

    def _done_ping(self, s: CloudSession) -> None:
        if not self.app_focus:
            from claudeterm.app import notify_desktop

            notify_desktop("claudeterm ☁", f"Sent to {s.title or 'your cloud session'}")

    def _ask_attention(self, why: str) -> None:
        buddy = self.query_one(BuddyBar)
        buddy.set_mood("wave")
        buddy.status = f"[b]psst! {why}[/b]  [dim](y / n)[/dim]"
        self.bell()

    @on(ConfirmCard.Decided)
    async def _confirmed(self, event: ConfirmCard.Decided) -> None:
        card = event.card
        await card.remove()
        buddy = self.query_one(BuddyBar)
        buddy.status = ""
        buddy.set_mood("idle")
        self.query_one(Composer).focus()
        if card.kind == "trust":
            if event.yes:
                self.cloud_busy = True
                working = self.query_one(WorkingLine)
                working.start()
                working.status = "starting a cloud session"
                self._start_session(card.payload, trust=True)
            else:
                self.query_one(ChatLog).add(SentMark(Text("✗ not sent"), classes="error"))
        elif card.kind == "teleport" and event.yes:
            self.exit(("teleport", card.payload, self.cwd))

    async def action_interrupt(self) -> None:
        if self.cloud_busy:
            self.workers.cancel_group(self, "cloud")
            self.cloud_busy = False
            self.query_one(WorkingLine).stop()
            self.query_one(ChatLog).add(Notice(Text("⏹ cancelled (anything already delivered stays in the cloud session)"), classes="error"))

    # -- actions on the open session ----------------------------------------
    def _need_session(self) -> CloudSession | None:
        if self.cloud is None:
            self.notify("No cloud session open yet. Send a task to start one.", timeout=2.5)
        return self.cloud

    def action_open_web(self) -> None:
        s = self._need_session()
        if s:
            try:
                if sys.platform == "darwin":
                    subprocess.Popen(["open", s.link], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                else:
                    webbrowser.open(s.link)
                self.notify("Opened on claude.ai", timeout=1.5)
            except OSError as exc:
                self.notify(f"Couldn't open the browser: {exc}", severity="error")

    def copy_link(self) -> None:
        s = self._need_session()
        if not s:
            return
        self.copy_to_clipboard(s.link)
        if shutil.which("pbcopy"):
            try:
                subprocess.run(["pbcopy"], input=s.link.encode(), timeout=5)
            except (OSError, subprocess.TimeoutExpired):
                pass
        self.notify(s.link, title="Link copied", timeout=2)

    async def ask_teleport(self) -> None:
        s = self._need_session()
        if not s:
            return
        if self.query("ConfirmCard"):
            return
        await self.query_one("#approvals").mount(
            ConfirmCard(
                "teleport",
                f"⇣ Teleport “{s.title or s.id}” to this Mac?",
                f"This window switches to Claude Code running `claude --teleport {s.id}` in {short_path(self.cwd)}. "
                "It brings the conversation here and may check out the session's branch in this repo.",
                "Teleport",
                payload=s.id,
            )
        )

    @on(CloudCard.Action)
    async def _card_action(self, event: CloudCard.Action) -> None:
        if event.kind == "open":
            self.action_open_web()
        elif event.kind == "copy":
            self.copy_link()
        elif event.kind == "teleport":
            await self.ask_teleport()

    # -- slash commands -------------------------------------------------------
    async def run_slash(self, text: str) -> None:
        cmd, _, arg = text.partition(" ")
        arg = arg.strip()
        chat = self.query_one(ChatLog)
        if cmd == "/help":
            lines = "\n".join(f"{k:<10} {v}" for k, v in self.SLASH_COMMANDS.items())
            chat.add(Notice(Text(lines + "\n\nAny other /command is sent to the cloud session as a message.")))
        elif cmd == "/attach":
            sid = parse_ref(arg)
            if sid:
                await self.attach(sid)
            else:
                chat.add(Notice(Text("Usage: /attach session_… or a claude.ai/code link"), classes="error"))
        elif cmd == "/open":
            self.action_open_web()
        elif cmd == "/link":
            self.copy_link()
        elif cmd == "/teleport":
            await self.ask_teleport()
        elif cmd == "/forget":
            s = self._need_session()
            if s:
                self.store.remove(s.id)
                await self.action_new_chat()
                self.notify("Removed from the list. It's still on claude.ai/code.", timeout=2.5)
        elif cmd == "/quit":
            self.exit()
        else:
            await super().run_slash(text)

    # -- local-only features ---------------------------------------------------
    async def run_shell_block(self, command: str) -> None:
        self.query_one(ChatLog).add(
            Notice(Text("!commands run on this Mac, but this window's Claude is in the cloud. Use a regular claudeterm window for local commands."), classes="error")
        )

    async def show_context(self) -> None:
        self.query_one(ChatLog).add(Notice(Text("Context usage for cloud sessions is shown on claude.ai/code.")))

    async def action_quit(self) -> None:
        self.workers.cancel_group(self, "cloud")
        self.exit()
