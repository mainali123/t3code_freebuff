# t3code_freebuff

Use [Freebuff](https://www.codebuff.com/freebuff), the free AI coding assistant, as an agent inside [T3 Code](https://t3.codes). Sign in to Freebuff, run one script, and pick **Freebuff** in T3 Code's agent list.

What you get in T3 Code:

- **Freebuff as an agent** in new threads.
- **All 14 Freebuff models in the model picker**, with Freebuff's names and labels. Standard models are marked **(free)**. Premium models are marked **(paid)** because they use up your free hours 2–3x faster.
- **Separate thinking, steps and replies.** Freebuff's thinking shows as reasoning, its steps (create, read, run…) as step cards, and its answer as the reply.
- **Token and cost reports.** After each reply, T3 Code gets how full Freebuff's context window is, rough input and output token counts, and a cost of $0.
- **Remaining usage** on T3 Code's **Usage → Limits** page: daily hours left, session minutes left, and when each resets, shown for every free model.

## Requirements

| Requirement | Notes |
|---|---|
| **Linux** | Tested on Arch Linux with systemd. On macOS the agent should work, but you have to start the usage endpoint yourself (see the installer's output). |
| **[T3 Code](https://t3.codes)** | Open it at least once so that `~/.t3/userdata/settings.json` exists. |
| **[Freebuff](https://freebuff.com/cli)** and a Freebuff account | Install the CLI with the [Freebuff install guide](https://freebuff.com/cli), or the quick version: `npm install -g freebuff` (needs Node.js and npm). On Arch Linux you can use the `freebuff` package instead. Sign in with `freebuff login`; the installer runs this for you if needed. |
| **Python 3.9+** with `venv` | The installer creates a private environment and installs `pyte` and `ptyprocess` into it. `uv` is used if you have it but isn't required. |
| **bash** and **systemd user services** | Used by `install.sh` and to keep the usage endpoint running. |

> **mise or asdf users:** if `freebuff` is a mise/asdf shortcut that fails to install (for example a "trust downgrade" error), install Freebuff directly with npm or your package manager. Then run `./install.sh` again, or point it at the program with `FREEBUFF_BIN=/path/to/freebuff ./install.sh`.

## Install

```bash
git clone https://github.com/mainali123/t3code_freebuff.git
cd t3code_freebuff
./install.sh
```

The installer:

1. Finds the Freebuff program. It prefers a real binary over mise/asdf shortcuts, because those can try to reinstall Freebuff each time T3 Code starts it.
2. Copies the adapter to `~/.local/share/freebuff-acp` and creates a small Python environment there with `pyte` and `ptyprocess`.
3. Starts the usage endpoint as a systemd user service (`freebuff-quota`) on `127.0.0.1:47831`.
4. Adds the **Freebuff** agent and its usage source to T3 Code's `settings.json`, after backing up that file.
5. Runs `freebuff login` if you aren't signed in yet.

Then **restart T3 Code**, start a new thread, and choose **Freebuff**.

Re-running `./install.sh` updates an existing install. To remove everything:

```bash
./uninstall.sh
```

Your Freebuff login isn't removed.

### Options

Set these before running `./install.sh`:

| Variable | Default | What it does |
|---|---|---|
| `FREEBUFF_BIN` | auto-detected | Path to the `freebuff` program |
| `FREEBUFF_ACP_HOME` | `~/.local/share/freebuff-acp` | Where the adapter is installed |
| `FREEBUFF_QUOTA_PORT` | `47831` | Port for the usage endpoint |
| `T3_HOME` | `~/.t3` | T3 Code's data folder |

## How it works

Freebuff has no API or headless mode. It's a full-screen terminal app, so the adapter:

- Speaks ACP (Agent Client Protocol), the protocol T3 Code uses to talk to agents.
- Runs Freebuff in a hidden terminal for each T3 Code chat.
- Removes the instruction blocks T3 Code adds for its built-in agents, then types only your message into Freebuff.
- Reads Freebuff's reply off the screen and splits it into thinking, steps and answer for T3 Code.
- Switches models through Freebuff's own `/model` menu.
- Saves the counters Freebuff shows on screen (daily hours, session time, context use) for the usage endpoint.

```
T3 Code ──ACP──▶ freebuff-acp (adapter.py) ──hidden terminal──▶ freebuff
   ▲                         │
   └── Usage → Limits ◀── quota_server.py ◀── quota.json
```

## Limitations

- **One chat at a time.** Freebuff's free plan allows one session across its terminal and desktop apps. Sending a message in a second Freebuff thread takes the session from the first; the adapter answers Freebuff's "take over" prompt for you.
- **Daily limit.** Freebuff gives about 5 hours a day, or 4 on a VPN or proxy. Premium models use the time 2–3x faster.
- **Steps only show after they finish.** Steps are read from the screen, so T3 Code can't show them running, ask you to approve them, or show file diffs. Freebuff edits files and runs commands without asking.
- **Messages are sent as one line.** Pressing Enter sends a message in Freebuff, so line breaks are replaced with spaces and pasted code loses its formatting.
- **Reopened threads start a new Freebuff chat.** After T3 Code restarts, T3 Code keeps the conversation it shows you, but Freebuff doesn't remember it.
- **Token counts are estimates.** Freebuff only shows the total for its context window, not per-message counts.
- **No bars on the Limits page.** T3 Code shows custom usage sources as text lines.
- **Freebuff updates can break it.** If Freebuff changes how its screen looks or renames models, the adapter may need an update. The model list is in `src/adapter.py` (`MODELS`).
- **Training data.** Some models "may use data for AI training", and their descriptions in the picker say so. Avoid them for private code.

## Troubleshooting

- **The adapter's log** is at `~/.local/share/freebuff-acp/adapter.log`. It records Freebuff starting, model switches, and each message's size before and after cleanup.
- **To check the usage endpoint**, run `curl -s 127.0.0.1:47831`.
- **"Failed to open provider session"**: run `./install.sh` again to get the latest adapter, then restart T3 Code.
- **Freebuff never answers**: run `freebuff` in a terminal. If it asks you to sign in, accept terms or take over a session, do that once there, then retry in T3 Code.

## License

MIT. This project isn't affiliated with Freebuff, Codebuff or T3 Code.
