# ✻ claudeterm

**A cozy, themeable home for Claude Code in your terminal.**

claudeterm puts a Claude Desktop-style chat (Markdown replies, a sessions sidebar, friendly approval prompts) together with a real terminal (a live shell pane and Warp-style command blocks), and wraps it in animated backdrops and a little pixel Claude who keeps you company.

It runs inside any terminal (Terminal.app, iTerm2, Ghostty, WezTerm, Kitty), or in its own Mac app. It drives Claude Code through Anthropic's Agent SDK, so it uses **your existing Claude Code login**. There's no API key to paste, no account to create and no telemetry.

![claudeterm in the middle of a conversation](docs/chat.svg)

> claudeterm is an independent, unofficial project. It isn't made or supported by Anthropic.

---

## Why claudeterm?

claudeterm doesn't replace Claude Code. It's a different front end for the same `claude`, with the same login, settings, permission rules, MCP servers, CLAUDE.md files and sessions. You can switch between the two at any time. What it changes is what it's like to sit with Claude Code for hours.

**Compared with plain `claude` in your terminal**

- **Approvals that stay put.** The approval card pins above the input box with a real diff, so it can't scroll away while Claude keeps talking.
- **A chat you can scan.** Replies render as Markdown, your messages are bubbles, and each tool call is a one-line card you open only when you care. A long session reads like a conversation, not a wall of scrollback.
- **Your shell is right there.** `!command` blocks and a full shell pane (Ctrl+T) share Claude's working folder, so you don't need a second tab to check `git status`. "Ask Claude about this" drops a command's output straight into your message.
- **Sessions you can see.** A sidebar lists this folder's past conversations with their git branch, instead of picking IDs from `claude --resume`.
- **Status at a glance.** Mode, model, cost and folder always show in the top bar, and you get a bell and a macOS notification when Claude needs you or finishes a long task.

**Inside the terminal you already use, or instead of it**

- **Inside it:** claudeterm is just a program, so it runs in Ghostty, iTerm2, WezTerm, Kitty or Terminal.app alongside your splits, tmux, fonts and keybindings. Nothing to give up.
- **Instead of it:** if you mostly open a terminal to work with Claude, Claudeterm.app is a native window that does only that, with tabs, ⌘N, drag-a-folder-on-the-Dock and no other terminal needed.

**Compared with other options**

- **Claude Desktop** gives you a polished chat, but your shell lives somewhere else. claudeterm keeps the chat next to your terminal and your keyboard.
- **AI terminals like Warp** build AI into the terminal itself, and that usually means an account, telemetry and a closed source app. claudeterm borrows the good parts (command blocks, a palette) and stays a small, open, local program with no login of its own and no telemetry.
- **Other Claude Code GUIs** are usually separate desktop or web apps. claudeterm stays in the terminal, so it also works over SSH on a machine where it's installed.

**And it's cozy on purpose.** Ten themes, animated backdrops and a pixel Claude who naps, walks and cheers sound like fluff. But if you spend all day in a tool, it matters that it feels nice.

**When to stick with something else:** if you want Claude Code exactly as Anthropic ships it, use `claude`. Its newest features arrive there first, and claudeterm only gets them as the Agent SDK supports them. If you need Windows or Linux today, claudeterm is only tested on macOS. And if you mostly run Claude on Anthropic's cloud, the cloud support here is still a [preview](#cloud-sessions-preview-has-bugs).

---

## Contents

- [Why claudeterm?](#why-claudeterm)
- [Pick an edition: Stable or Cloud Preview](#pick-an-edition-stable-or-cloud-preview)
- [What you need](#what-you-need)
- [Install](#install)
- [Quick start](#quick-start)
- [Using claudeterm](#using-claudeterm)
- [Keys](#keys)
- [Slash commands](#slash-commands)
- [Themes and backdrops](#themes-and-backdrops)
- [The Mac app](#the-mac-app)
- [Cloud sessions (preview, has bugs)](#cloud-sessions-preview-has-bugs)
- [Settings](#settings)
- [Troubleshooting](#troubleshooting)
- [How it works](#how-it-works)
- [Building releases](#building-releases)
- [Design notes](#design-notes)

---

## Pick an edition: Stable or Cloud Preview

Every release comes in two editions. They're the same app except for one feature.

| | **Stable** | **Cloud Preview** |
|---|---|---|
| Chat with Claude Code on your Mac | ✓ | ✓ |
| Tool cards, approvals, sessions, shell pane, `!` blocks | ✓ | ✓ |
| Themes, backdrops, the pixel buddy, the Mac app | ✓ | ✓ |
| **Cloud sessions** (Claude Code running on Anthropic's cloud) | | ✓ work in progress |
| Known bugs | none known | [several, in the cloud feature](#known-problems) |

- **Choose Stable** if you want claudeterm to just work. The cloud code isn't even included.
- **Choose Cloud Preview** if you want to try starting cloud sessions from claudeterm and don't mind rough edges. Everything outside the cloud feature is identical to Stable.

You can switch any time by installing the other edition over the top. Your settings and sessions carry over.

`claudeterm --version` tells you which edition you have, for example `claudeterm 0.1.0 (Stable)`.

## What you need

- **macOS 13 or newer.** The chat itself is plain Python and may run on Linux, but only macOS is tested. The Mac app and desktop notifications are macOS only.
- **Python 3.10+**, or [uv](https://docs.astral.sh/uv/) (`brew install uv`), which brings its own Python. The installer prefers uv.
- **Claude Code, logged in.** Install it with `npm install -g @anthropic-ai/claude-code` or the [native installer](https://docs.anthropic.com/en/docs/claude-code), then run `claude` once and log in. claudeterm uses that login.
- For the Mac app built from source: Apple's command line tools (`xcode-select --install`).
- For cloud sessions (Cloud Preview only): a Claude plan with Claude Code on the web, and a GitHub repo for Claude to work on.

## Install

### From a release (recommended)

1. Open the [Releases page](../../releases). Get **`v0.1.0`** for Stable or **`v0.1.0-cloud-preview`** for Cloud Preview.
2. Download `claudeterm-<version>-<edition>.zip`, unzip it, and in Terminal run:

   ```bash
   cd ~/Downloads/claudeterm-0.1.0-stable    # or the cloud-preview folder
   ./install.sh
   ```

   This installs the `claudeterm` command (and its short alias `ct`) into its own environment. It doesn't touch your system Python.
3. If the installer says `~/.local/bin` isn't on your PATH, add the line it prints to your `~/.zshrc` and open a new terminal.

### The Mac app (optional)

The release also has `Claudeterm-<version>-<edition>-macOS-arm64.zip`, a ready-built **Claudeterm.app** for Apple Silicon Macs. The app is a window that runs claudeterm, so **install the command first (step 2 above), using the same edition**.

1. Unzip it and drag **Claudeterm.app** into Applications.
2. The app isn't signed by Apple, so macOS blocks it the first time. Right-click it and choose **Open**, or go to **System Settings → Privacy & Security → Open Anyway**.

On an Intel Mac, or if you'd rather build it yourself, see [The Mac app](#the-mac-app).

### From source

```bash
git clone https://github.com/PandaPawn84/claudeterm.git
cd claudeterm
./install.sh
```

A source checkout is the **Cloud Preview** edition. For Stable from source, build a release with `scripts/make-release.sh` and install from `dist/claudeterm-<version>-stable.zip`, or download the Stable release.

The installer uses an editable install, so if you change the code, the next launch picks it up.

### Uninstall

```bash
uv tool uninstall claudeterm                                  # if it was installed with uv
rm -rf ~/.claudeterm ~/.local/bin/claudeterm ~/.local/bin/ct  # if it was installed without uv
rm -rf ~/.config/claudeterm                                   # settings and the cloud session list
rm -rf /Applications/Claudeterm.app                           # the Mac app
```

Your Claude Code conversations aren't stored by claudeterm, so they stay in Claude Code.

## Quick start

```bash
cd ~/code/my-app
claudeterm          # or: ct
```

![The welcome screen](docs/welcome.svg)

Type what you want and press **Enter**. Claude reads, edits and runs things in that folder just like `claude` does, and you watch it happen in the chat. Everyday actions like running your code, tests and git just happen without asking. When Claude wants to do something risky, a card pins itself above the input box: press **y** to allow, **a** to always allow that for this session, or **n** to deny.

Other ways to start:

| Command | What it does |
|---|---|
| `claudeterm path/to/project` | open claudeterm in that folder |
| `claudeterm -c` | continue the most recent conversation in this folder |
| `claudeterm -r <session-id>` | resume a specific conversation |
| `claudeterm --cloud [id or link]` | open a cloud session window (Cloud Preview only) |
| `claudeterm --version` | show the version and edition |

## Using claudeterm

### The chat

- Claude's replies stream in as Markdown with highlighted code, tables and lists. Your messages show as bubbles on the right.
- **Tool cards** show each thing Claude does (Read, Edit, Bash, Grep and the rest) with ✓ or ✗, how long it took, and the output. Click a card to expand it. Todo lists stay open as live checklists.
- Replies from subagents are indented, so you can tell them apart.
- Thinking shows as a collapsed "✻ thinking" card. Turn that off with `"show_thinking": false` in [settings](#settings).
- After each turn a footer shows the number of turns, the time and the cost. The top bar keeps a running total.
- **Esc** interrupts Claude. **↑/↓** in an empty box brings back earlier prompts. **Ctrl+J** adds a newline.

### Approvals and permission modes

claudeterm starts in Claude Code's **auto mode**, so you aren't asked about every little thing. Claude Code's own safety check looks at each action. The obvious ones go ahead without bothering you: running the project's code and tests, `ls`, `git status`, installing the project's declared dependencies, and editing files in the project. Only risky actions, like deleting things you didn't ask to delete, touching files outside the project, or sending data somewhere, get stopped or brought to you as an approval card.

The approval card shows exactly what Claude wants to do. For edits that's a real diff, and for commands it's the command. It stays pinned until you answer, so it can't scroll away.

**Shift+Tab** cycles the permission mode. The mode always shows in the top bar and under the input box.

| Mode | What Claude may do without asking |
|---|---|
| auto (asks only when risky) | anything Claude Code's safety check considers routine (default) |
| ask before acting | read only. Every command and edit asks first |
| auto-accept edits | edit files without asking, still ask before running commands |
| plan mode | look around and plan, change nothing |
| yolo (no prompts) | anything, no questions. Use it only where that's safe |

Auto mode depends on your Claude plan and model. If it isn't available, claudeterm says so once and falls back to asking before acting. Your own Claude Code permission rules (in `~/.claude/settings.json` or the project's `.claude/settings.json`) still apply in every mode, and `claude auto-mode config` shows how auto mode is set up.

### Sessions

**Ctrl+B** opens the sidebar of past conversations in this folder, newest first, with the git branch each one was on. Press Enter on one to load its history and keep going. **Ctrl+N** starts a fresh conversation. Sessions are Claude Code's own, so they also show up in `claude --resume`.

### Your shell, right there

- **`!command`** runs a shell command as a block in the chat (Warp-style), with its output, exit code and timing. Click **✻ ask Claude about this** to drop the command and its output into your message.
- **Ctrl+T** opens a real shell pane under the chat. It's a full terminal with your normal shell. Press Ctrl+T again, or click the message box, to go back.
- Claude, the shell pane and `!` blocks share one working folder. If Claude `cd`s somewhere, your shell follows. If you `cd` in the shell, claudeterm tells Claude on your next message.

### The buddy

The pixel Claude above the input box naps when nothing's happening, walks while Claude works, waves when it needs your approval, cheers when a task finishes and droops if something fails. `/buddy` hides or shows it.

### Notifications

If you've switched to another app, claudeterm rings the terminal bell and shows a macOS notification when Claude needs your approval, or when a task that took longer than 30 seconds finishes.

### The command palette

**Ctrl+P** opens a searchable list of nearly everything: themes, backdrops, models, permission modes, new conversation, the shell pane, the sidebar and context usage.

## Keys

| Key | Action |
|---|---|
| Enter | send |
| Ctrl+J (or Shift+Enter, if your terminal sends it) | newline |
| ↑ / ↓ | earlier / later prompts |
| Esc | interrupt Claude |
| Shift+Tab | next permission mode |
| Ctrl+T | shell pane |
| Ctrl+B | sessions sidebar |
| Ctrl+N | new conversation |
| Ctrl+P | command palette |
| F2 / F3 | next theme / next backdrop |
| Ctrl+L | clear the screen (the conversation continues) |
| Ctrl+Q | quit |
| y / a / n | on an approval card: allow / always allow / deny |

## Slash commands

Start typing `/` and hints appear as you go.

| Command | What it does |
|---|---|
| `/help` | list keys and commands |
| `/new` | start a fresh conversation |
| `/clear` | clear the screen (keeps the conversation) |
| `/theme <name>` | switch theme (no name lists them) |
| `/bg <name>` | switch backdrop (`auto` follows the theme) |
| `/model <opus\|sonnet\|haiku\|default>` | switch model |
| `/mode <auto\|default\|acceptEdits\|plan\|bypassPermissions>` | switch permission mode |
| `/cost` | what this session has cost so far |
| `/context` | how full the context window is |
| `/sessions` | toggle the sessions sidebar |
| `/shell` | toggle the shell pane |
| `/buddy` | show or hide the pixel buddy |
| `/cloud [id or link]` | open a cloud session window (Cloud Preview only) |
| `/quit` | exit |

Any other `/command` goes straight to Claude Code, so `/compact`, your own custom commands and plugin commands all work.

## Themes and backdrops

**F2** cycles themes and **F3** cycles backdrops. Both are also in the Ctrl+P palette and as `/theme` and `/bg`.

| Theme | Its backdrop |
|---|---|
| claude | constellation with shooting stars |
| paper (light) | floating dust |
| aurora | rippling northern lights |
| synthwave | neon sun and scrolling grid |
| mainframe | glyph rain |
| sakura | cherry petals |
| abyss | rising bubbles |
| campfire | flickering embers |
| frost | snowfall |
| meadow | fireflies over grass |

Any backdrop works with any theme, plus **warp starfield** and **none**. Backdrops only draw in the gaps between messages, so text stays readable. If one feels busy, set `"backdrop_fps"` lower in settings, or pick none.

## The Mac app

**Claudeterm.app** gives claudeterm its own native window with a built-in terminal engine ([SwiftTerm](https://github.com/migueldeicaza/SwiftTerm)), so you don't need another terminal app.

- ⌘N new window, ⌘T new tab, ⌘O open a folder, ⌘W close
- ⌘+ / ⌘- / ⌘0 font size
- Drag a folder onto the Dock icon to open claudeterm there
- It remembers the last folder you opened
- Cloud Preview only: ⇧⌘N **New Cloud Session Window (Preview)**

To build and install it yourself:

```bash
cd mac-app
./build-app.sh                    # builds, installs the command too, copies the app to /Applications and opens it
EDITION=stable ./build-app.sh     # the Stable edition of the app
NO_INSTALL=1 ./build-app.sh       # just build mac-app/build/Claudeterm.app
```

The first build downloads SwiftTerm and takes about a minute.

## Cloud sessions (preview, has bugs)

> **⚠ Work in progress.** This feature is only in the **Cloud Preview** edition. It works, but it has several known bugs and gaps, listed below. If you want a bug-free claudeterm, use **Stable**.

A cloud session runs Claude Code on Anthropic's servers instead of your Mac, like starting a task from the Claude Desktop app or claude.ai/code. You can close your laptop and it keeps going. claudeterm opens each cloud session in its own window.

![A cloud session window](docs/cloud.svg)

### How to use it

1. **Open a cloud window.** Go to a project folder with a GitHub remote, then type `/cloud` in claudeterm, pick **New cloud session window** in Ctrl+P, use ⇧⌘N in the Mac app, or run `claudeterm --cloud`. The window has ☁ in its title. It opens in Claudeterm.app if that's installed, otherwise in Terminal, or in iTerm2 if that's where you are.
2. **Describe a task** and press Enter, for example "Add a dark mode toggle to the settings page and open a PR". Claude starts from a copy of the folder's GitHub repo. In a folder that isn't a git repo, the session starts empty.
3. **The first time in a folder**, a card asks whether you trust it (the same question `claude` asks). Press **y** to go on.
4. A card at the top shows the session's name and link. **Press Ctrl+O to watch Claude work on claude.ai/code**, where its replies appear.
5. **Send follow-ups** by typing in the window. Each message goes to the same session and gets a "☁ sent" mark.

### Other commands in a cloud window

| Command / key | What it does |
|---|---|
| Ctrl+O or `/open` | open the session on claude.ai/code |
| `/link` | copy the session's link |
| Ctrl+B | your cloud sessions. Pick one to reopen it |
| `/attach <id or link>` | follow a session you started somewhere else (Desktop, claude.ai, another computer) |
| `/teleport` | bring the session onto this Mac. The window switches to Claude Code running `claude --teleport` |
| Ctrl+N or `/new` | start another session in this window |
| `/forget` | remove the session from your list. It keeps running in the cloud |
| Esc | cancel while starting or sending |

The shell pane, `!commands`, permission modes and the model picker are turned off in cloud windows. They only make sense for Claude running on your Mac.

### Known problems

1. **Claude's replies don't show in the window.** You give instructions in claudeterm but read the answers on claude.ai/code (Ctrl+O). Claude Code's command line can start cloud sessions and send them messages, but it has no supported way to stream a cloud session's replies to another app. claudeterm sticks to supported commands, so it can't show them. This is the biggest gap, and the reason the feature is a preview.
2. **"Sent" only means delivered.** The ☁ sent mark means the message reached the session, not that Claude has read or finished it.
3. **Starting a session can break when Claude Code updates.** Claude Code only starts new cloud sessions interactively, so claudeterm runs it on a hidden terminal and reads the screen for the session ID and the trust question. If a Claude Code update changes that screen, starting fails with "Claude Code didn't start a cloud session" and shows what it saw. Sending follow-ups uses a proper command and isn't affected.
4. **The session list is local.** Ctrl+B only lists sessions started or attached in claudeterm on this Mac. Sessions from the Desktop app or claude.ai don't show until you `/attach` them.
5. **New windows open in Terminal for most terminals.** claudeterm can open windows in Claudeterm.app, Terminal and iTerm2. Ghostty, WezTerm, Kitty and others get a Terminal.app window instead. Opening in iTerm2 hasn't been tested yet.
6. **The Mac app needs a rebuild for ⇧⌘N.** An older Claudeterm.app doesn't know cloud windows exist, so those open in Terminal until you install the Cloud Preview app.
7. **Cancelling might be too late.** Pressing Esc while a session is starting can still leave a session created in the cloud. Check claude.ai/code.
8. **Teleport leaves claudeterm.** `/teleport` hands the window over to plain Claude Code, and it may check out the session's branch in your repo.
9. **No model or permission choice.** Cloud sessions use your account's defaults.
10. **Live view in the terminal may be blocked.** Claude Code's own `claude --cloud <id>` viewer says "not enabled for your account" on some accounts, so it can't be used as a workaround.
11. **Your sign-in has to be current.** If Claude Code's login has expired, sends fail. Run `claude auth login`.

Bug reports are welcome in [Issues](../../issues).

### How it works

- **Starting a session** runs `claude --cloud "<task>"` on a hidden pseudo-terminal. claudeterm answers the folder-trust question only after you approve it on the card, then reads the new session's ID and link.
- **Sending a message** runs `claude -p --cloud <session id> --output-format json` with your text on standard input.
- **Teleport** exits claudeterm and runs `claude --teleport <session id>` in the same window.
- The list of sessions is stored at `~/.config/claudeterm/cloud_sessions.json`.
- From a normal window, `/cloud` opens a cloud window with the `claudeterm://cloud?folder=…&session=…` link (Mac app) or AppleScript (Terminal, iTerm2). The link can only ever open a cloud window for a folder and a well-formed session ID. It never runs other commands.

## Settings

Settings are saved automatically to `~/.config/claudeterm/config.json` when you change them in the app. You can also edit the file directly.

| Key | Default | Meaning |
|---|---|---|
| `theme` | `"claude"` | color theme |
| `backdrop` | `"auto"` | backdrop name, or `"auto"` to follow the theme |
| `backdrop_fps` | `8` | backdrop animation speed. `0` stops it |
| `model` | `null` | `"opus"`, `"sonnet"`, `"haiku"`, or `null` for Claude Code's default |
| `permission_mode` | `"auto"` | `auto`, `default` (ask before acting), `acceptEdits`, `plan` or `bypassPermissions` |
| `show_thinking` | `true` | show Claude's thinking cards |
| `sidebar` | `true` | sessions sidebar open at start |
| `buddy` | `true` | show the pixel buddy |

claudeterm also loads your normal Claude Code settings (user, project and local), so your permissions, hooks, MCP servers, CLAUDE.md files and custom commands all apply.

## Troubleshooting

**"Claude Code CLI not found"**: install Claude Code (`npm install -g @anthropic-ai/claude-code`) and make sure `claude` works in a new terminal.

**"authentication failed"**: run `claude` in a terminal, use `/login`, then try again.

**`claudeterm: command not found`**: add `~/.local/bin` to your PATH (the installer prints the exact line) and open a new terminal.

**The Mac app says the command isn't installed**: run `./install.sh` from the unzipped release, then press ⌘N.

**macOS won't open the app**: right-click Claudeterm.app → Open, or System Settings → Privacy & Security → Open Anyway.

**Colors look wrong**: use a terminal with true color (iTerm2, Ghostty, WezTerm, Kitty, or the Mac app). Terminal.app shows fewer colors.

**Backdrop is distracting or slow**: F3 until you reach "None", or lower `backdrop_fps`.

**Cloud windows open in Terminal instead of the app**: install the Cloud Preview Claudeterm.app (see known problem 6).

## How it works

claudeterm is a [Textual](https://textual.textualize.io/) app. It talks to Claude Code through the [Claude Agent SDK for Python](https://github.com/anthropics/claude-agent-sdk-python), which runs the same `claude` you use in the terminal with your login, settings and sessions. Approval prompts come from the SDK's permission callback. The shell pane is a real pseudo-terminal rendered with [pyte](https://github.com/selectel/pyte).

```
claudeterm/
  app.py            main app: layout, slash commands, rendering Claude's messages
  agent.py          Claude Agent SDK wrapper (Claude Code under the hood)
  edition.py        which edition this is (stable / cloud-preview)
  config.py         settings file
  themes.py         the 10 themes
  backdrops.py      animated backdrop effects
  widgets/chat.py   bubbles, tool cards, approval card, command blocks
  widgets/shell.py  the shell pane
  widgets/mascot.py the pixel buddy and its poses
  cloud.py          cloud sessions via the `claude` CLI   (Cloud Preview only)
  cloud_app.py      the cloud window                      (Cloud Preview only)
  windows.py        opens new windows                     (Cloud Preview only)
mac-app/            Claudeterm.app (Swift + SwiftTerm)
scripts/            release tooling
docs/               screenshots
```

## Building releases

```bash
# 1. raise the version in pyproject.toml and claudeterm/__init__.py, then commit
scripts/make-release.sh          # builds both editions from the last commit into dist/
```

`dist/` then holds, for each edition, a source zip and a Mac app zip for this Mac's architecture, plus `SHA256SUMS.txt`. The Stable source zip has `EDITION = "stable"` and leaves out the three cloud modules. Its Mac app is compiled with `-DSTABLE`, which removes the cloud menu item and the `claudeterm://` link.

Publish them as two GitHub releases: `vX.Y.Z` (Stable, marked latest) and `vX.Y.Z-cloud-preview` (marked pre-release).

## Design notes

What people like and dislike about other terminals and Claude Code front-ends shaped claudeterm:

- **Ghostty**: loved for speed, native feel and zero config. Missing: session persistence, GUI settings. → claudeterm resumes sessions and keeps config simple.
- **Kitty / WezTerm**: loved for power-user extensibility (kittens, Lua). Pain: OpenGL on macOS, WezTerm's stalled releases.
- **Alacritty**: loved for being lean. Pain: no tabs or splits. → a built-in shell pane.
- **iTerm2**: loved for profiles, tmux integration and notifications. Pain: heavy and slow.
- **Warp**: loved for command blocks and AI. Pain: required login, closed source, telemetry, and clashes with Claude Code. → blocks without the baggage.
- **Claude Code GUIs** (opcode, crystl, CloudCLI, Claude Chic): people want approvals that don't scroll away, a session list with resume, and status at a glance.
- **Claude Desktop**: cloud sessions in their own window. → the Cloud Preview.
