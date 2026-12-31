# M.O.E.'S Tav250: the lean local agent

(The launcher is `bc250-agent`; the install below also links it as `tav250`. `tav250 --gui [folder]` opens the
cartoon window from `gui/` instead of the terminal; everything below applies to both.)

A terminal agent for a local `llama-server`, built for the AMD BC-250. It's one Python file using only the
standard library, plus a launcher script. It replaces OpenCode for everyday use. OpenCode sends about 12.6K
tokens of instructions with every new conversation, which takes about 22 s to read on the BC-250 before the
first word appears. This agent sends about 1.5K.

## Run it

```bash
bc250-agent              # starts the model (or reuses a running one) and opens the agent in this folder
bc250-agent --mini       # the small model, so other programs still fit (bc250-agent --big for the big one)
bc250-agent -p "question"   # one question, then exit (commands and edits are declined: nobody to approve)
```

`install.sh` in the repo root links the `tav250` command and adds two app-menu entries (cartoon window and
terminal) using `icon.svg` from this folder. Closing the agent stops the model server it started and frees the GPU
memory. If a server is already running on the port, it is reused and left running.

The launcher uses `LLAMA_SERVER` if set, else the llama.cpp that `install.sh` downloaded
(`~/.local/share/tav250/llama.cpp/current`), else `llama-server` on your PATH. For the cartoon window it uses
`firefox`, or the Flathub Firefox (`org.mozilla.firefox`, Bazzite's default) with its profile in
`~/.var/app/org.mozilla.firefox/tav250-profile`.

**Engines.** `agent/get-preonstar all` downloads [PreonStar](https://github.com/Trecto34/PreonStar) and its Qwen4 model
(checksum-checked, about 24 GB, plus 338 MB for looking at pictures; `TAV250_EYES=0` turns those off); from then on it's the everyday engine, with a 32K tab. Without it, or if it won't start, he
runs Qwen3.6 on llama.cpp. `TAV250_ENGINE=llama` forces that. Moonshine mode always uses llama.cpp (b12971 or newer)
and its own model, which `agent/get-moonshine` downloads (24 GB, checksum-checked).

**Switching.** `/model` lists the big models (PreonStar, the dynamic Qwen4, the Qwen3.6 backup) and `/model 2` picks one; the pick is kept in
`~/.config/tav250/model`. `/mini` loads the small model and `/big` goes back. If a model won't start, the one before it comes back.
`agent/get-model dynamic|mini` downloads the two extra ones with their eyes for pictures, checksum-checked; `get-model eyes` gets the backup's.
On llama.cpp the eyes stay on the SSD until the first picture; then the model is started again with them (`TAV250_LOOK=1`). In Moonshine mode the tab is 24K from then on.

Inside, type `/help` to see the commands. Paste multi-line text directly. Ctrl-C stops a reply, and Ctrl-D quits.
Put project notes in an `AGENT.md` in the folder and the agent reads them at start.

Settings (environment variables for the launcher):

| Variable | Default | What it sets |
|---|---|---|
| `LLM_MODEL` | `~/models/Qwen3.6-35B-A3B-UD-IQ1_M.gguf` | The llama.cpp model file; setting it also turns PreonStar off |
| `TAV250_ENGINE` | unset | `llama` uses llama.cpp even if PreonStar is installed |
| `LLM_CTX` | `32768` on PreonStar, the dynamic Qwen4 and mini; `49152` on the others | Context length |
| `LLM_THINK_BUDGET` | `1024` | Thinking token cap |
| `LLM_PORT` | `8088` | Server port |
| `LLAMA_SERVER` | see above | Path to the `llama-server` to start |
| `BC250_PLAIN` | unset | `1` turns off the bar look (banner, barkeep labels, bar wording). Answers are the same either way |
| `BC250_OFFLINE` | unset | `1` removes the web tools; the model is told it has no internet |
| `BC250_OS` | detected | `cachyos`, `bazzite` or `none`: which OS knowledge pack goes into the prompt. Normally read from `/etc/os-release` |

**OS knowledge packs.** The board ships with CachyOS or Bazzite, which install software in very different ways.
At start the agent reads `/etc/os-release` and adds a short pack to its prompt: pacman, partial upgrades, the
CachyOS repos and the AUR on CachyOS; on Bazzite the read-only image, Flatpak → ujust → Distrobox → Homebrew →
`rpm-ostree install` as the last resort, `ujust update`, and `rpm-ostree rollback`. Their query commands
(`rpm-ostree status`, `flatpak list`, `rpm -q`, `paru -Si`, `brew list`, ...) run without asking.
Bazzite support is tested by forcing the pack on CachyOS (`bench/tasks/os1.py`); nobody has run it on a Bazzite board yet.

## What it does

- **Tools:**
  - `run`: bash in the project folder.
  - `python`: runs in a jail.
  - `read_file`, `list_dir`, `search` (ripgrep).
  - `edit_file`: exact, unique replacements.
  - `write_file`.
  - `undo`: takes back his last change ("put it back" or `/undo`): files he edited, or what an approved command changed in the
    project folder. The home folder itself, system folders and folders over 3000 files or 1 GB aren't copied, so commands
    there can't be undone this way.
  - `remember` / `forget`: short facts kept between conversations in `~/.config/tav250/memory.md`. He asks first; `/memory`
    lists them, and you can edit the file.
  - `web_search`: top DuckDuckGo results (title, link, snippet) from its plain HTML page. No account or key.
  - `fetch_url`: one web page as text, in 10K-character parts, followed by its links with magnet links first.
    Files that aren't text pages are not downloaded; saving one goes through `run`, which asks you.
- **Web safety:**
  - The web tools only read. They run without asking and show on screen what was searched or opened.
  - They refuse this machine, the local network and anything that isn't http(s), including after a redirect,
    so a web page can't make the model reach your model server or LAN.
  - An address he made up himself asks first, unless it's on a well-known Linux site. So does a search over 300
    characters or an address over 500. Text in an address could carry your data out.
  - Page text is marked to the model as data, not instructions. The model is told to give only links and facts
    it actually read, and to say which page they came from.
  - What leaves the board: your search words go to DuckDuckGo, and sites you open see the board's internet address.
    `BC250_OFFLINE=1` turns all of it off.
- **Approvals:**
  - Shell commands and file changes show you the command or a diff and ask y/N. You can also type what
    to do instead.
  - Commands that only look run without asking: `ls`, `cat`, `grep`, `df`, `git status`, `pacman -Q`, `systemctl status`,
    `--help` of installed programs and so on. `safety.py` has the list. It asks about anything it doesn't fully understand
    and about private files, and it starts these commands under the kernel's Landlock lock (no file changes, no TCP).
  - Any command containing `sudo` asks with a red **AS ROOT** warning. On boards where sudo needs no password,
    that approval is the only thing between the model and root.
  - There is no auto-approve mode on purpose.
- **Python jail (bubblewrap):**
  - The system is read-only and the project folder is read-only.
  - Home and /tmp are empty. The only writable folder it keeps is `work/` in the session folder. `.env` files and keys in the project can't be read.
  - No network. CPU, memory and file-size limits apply.
  - The model computes and inspects data with it, and changes files only through the approved tools.
- **Guards measured in `bench/`:**
  - A short no-bluff system prompt with facts about the machine.
  - Long pastes saved to a file without your question, so the model can count or search them with code.
  - Python the model wrote in its reply instead of running it gets run.
  - One nudge after an empty reply.
  - A check-in every 20 tool calls.
  - Tool calls the model wrote as text get recovered.
- **Context:**
  - Prompt caching keeps follow-ups fast.
  - When the conversation passes 70% of the context, old tool output is dropped first, then the oldest turns.
- **Files:** each session's pastes and transcript go to `~/.cache/bc250-agent/<time>/`.

## Tests

`python3 agent/test_agent.py` runs the offline checks: the read-only command list, the tools, the jail and
paste handling. It doesn't need a model server.
`python3 agent/test_safety.py` checks that known tricks still ask first and that the kernel lock holds.
`python3 agent/test_door.py` checks the model server's password (`door.py`). To use the server from another program, give it the key in
`~/.config/tav250/server-key` (as `Authorization: Bearer ...`).
`python3 gui/test_window.py` checks the window's server, the Stop button, and that Python can't get out of its jail.
`python3 agent/test_plain.py` checks the plain words shown under a command (`plain.py`: fixed rules, never the model).
