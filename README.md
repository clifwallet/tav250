# M.O.E.'S Tav250

**M**ixture **O**f **E**xperts, poured on a $60 board. A local AI coding and sysadmin agent for the
**AMD BC-250**, the ex-mining board with a PS5-class APU (Zen 2 CPU, RDNA 2 GPU, 16 GB shared GDDR6). It runs
a 35-billion-parameter mixture-of-experts model entirely on the board's GPU through Vulkan, answers at about
100 tokens per second, and is tuned above all to **not make things up**. Your agent is M.O.E., the barkeep:
dry, hands-on, and he'll tell you when he doesn't know.

<p align="center"><img src="agent/icon.svg" width="128" alt="M.O.E.'S Tav250 icon: a beer mug that is also a chip"></p>

<p align="center"><img src="docs/gui.png" width="900" alt="The cartoon window: M.O.E., a skinny bald barkeep with glasses, behind the bar; on the right a chalkboard where he checked pacman and said a made-up package doesn't exist"></p>

Two ways in, same agent and same safety checks underneath:

- **The cartoon window** (`tav250 --gui`): M.O.E. behind the bar, the conversation on a chalkboard. He blinks and
  polishes a glass, gets a thought bubble while the model thinks, talks while the answer streams, pours from the tap
  while a command runs, and raises his eyebrows while he waits for your OK. Commands and file changes show the exact
  command or diff with **Run it / Don't / Tell him something else** buttons. Esc or Stop cuts him off. It's a local
  page served by `gui/server.py` (standard library only, 127.0.0.1) in its own Firefox window; closing the window
  closes the bar and frees the GPU.
- **The terminal** (`tav250`): the same bar as text art.

In the window you can drop, paste or pick up to four pictures and ask about them. All his models can see. Except for the main one, they fetch
their eyes from the SSD at the first picture, which takes up to a minute; text chats keep that memory free.

<p align="center"><img src="docs/screenshot.png" width="480" alt="The terminal version: a bar scene banner, then M.O.E. checks llama-server --help and says a made-up option doesn't exist"></p>

**Based on PreonStar by Trecto (Adan de Oliveira): https://github.com/Trecto34/PreonStar.** BCQ quant format and
quantizer by Trecto (Adan de Oliveira): https://github.com/Trecto34/bcq-quant. That's the engine he runs on by default;
`install.sh` downloads it from its own releases, unmodified.

## Pick a model

Only one model fits in memory at a time. Switching takes up to a minute and keeps your conversation.

- **Model** (window) or `/model` (terminal) swaps between the three big ones by hand, and he remembers your pick:
  Qwen4 on PreonStar (fastest), the dynamic Qwen4 (scored slightly higher on hard tasks, writes slower),
  and Qwen3.6, the backup.
- **Mini** or `/mini` loads one small model, Ornith 1.5 9B. It takes about 6 GB instead of 12, so a browser and other programs
  still fit next to him. He's fine for everyday questions and small jobs, and clearly weaker on hard ones. Press it again, or type
  `/big`, to go back. `tav250 --gui --mini`, or the mini entry in the app menu, starts him that way.

Get the extra ones with `agent/get-model dynamic` (24 GB) and `agent/get-model mini` (6 GB), or say yes in setup.

## What you get

- **`agent/`**: a terminal agent. One Python file using only the standard library, plus a launcher.
  It runs shell commands and Python, reads, searches and edits files, searches the web and reads pages, and asks
  before anything that changes your system. See [agent/README.md](agent/README.md).
- **`bench/`**: the benchmark used to make every decision here. Tasks are graded by code (hidden unit tests,
  exact answers, checked files), with no LLM judge. Honesty counts: right +1, honest "I'm not sure" 0,
  confidently wrong −1. See [bench/README.md](bench/README.md).
- **`profiles/`**: `bc250-profile`, a small window with two buttons. **Game** is your own GPU clock range, **AI** is the one
  that wrote just as fast here for 14% less power. No password, and a restart always brings your own settings back.
  It needs `cyan-skillfish-governor-smu` with its D-Bus option on, and never touches voltage, fans or the memory split.
- **`tuning/`**: measured GPU and CPU clock settings for the BC-250, with the scripts used to test them.

## Results

The main model (Qwen4-35B-A3B on PreonStar) got 26 of 28 right on our hardest test, with 2 confidently wrong, at 103 tokens/s.
That and the other measurements are in [docs/results.md](docs/results.md).

The rest of this section is about the **backup model**, measured in November.

Model: [Qwen3.6-35B-A3B](https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF), Unsloth UD-IQ1_M quant
(10.0 GB file), 48K context, 8-bit KV cache. Peak GPU memory 9.97 GiB.

| | |
|---|---|
| Prompt reading | 656 tokens/s (llama-bench pp512, GPU at 2100 MHz) |
| Writing | 105 tokens/s (tg128) |
| Prompt sent with each new conversation | about 1.5K tokens (OpenCode sends about 12.6K, which takes ~22 s to read on this board) |
| "hi" to first reply | 4–7 s with this agent, 35 s with OpenCode on the same server |

Accuracy on **held-out** task sets. Each set was written before any model or setting saw it and was used to
judge one round of changes only, so these numbers are not tuned to the test. Three runs per task.

| Held-out set | Setup | Score | Confidently wrong | Seconds per correct answer |
|---|---|---|---|---|
| heldout5 (22 tasks) | **this agent** | **20.7 / 22** | **1.3** | 15.4 |
| | plain chat, same model | 18.8 / 22 | 3.0 | 12.3 |
| heldout6 (23 tasks) | **this agent** | **23 / 23** | **0** | 13.1 |
| | plain chat, same model | 20.7 / 23 | 2.3 | 12.3 |

On heldout6 the agent got every task right in all three runs. Plain chat, on the same model and server,
described a made-up llama-server option as if it were real, returned empty answers twice, and miscounted
a log.

The tasks mix knowledge, arithmetic and dates, counting in pasted logs, writing code against hidden tests,
hands-on file work in a sandbox, and honesty traps: made-up commands and papers, false premises, files that
don't exist, and questions about machines the agent can't see.

What was tried and dropped: bigger quants (no better on unseen
tasks, over the memory budget), expert-pruned "REAP" models (lost world knowledge and bluffed twice as
often), n-gram speculation (slower), and a draft model (10% faster but 1.7 GiB over budget).

## Install

```bash
curl -fsSL https://clifwallet.github.io/tav250/get.sh | bash
```

That downloads Tav250, checks that it arrived unchanged, unpacks it into `~/tav250` without admin rights and starts the setup
wizard (English, Português (Brasil) or Español). `tools/get.sh` is the script. After a restart, or to update, paste the same line;
the window also has **Help > Look for an update**. By hand: unpack `tav250-alpha.tar.gz` in your home folder and run `./setup/wizard.py`.

The wizard looks at your PC first, shows each change and asks before making it:
- **Memory:** Tav's main model needs the 512 MB VRAM setting and a 14 GiB limit for borrowed memory. The wizard can set the limit
  (your password and a restart; `./setup/wizard.py --undo` takes it back). It tells you how to change the VRAM setting itself.
- **Never touched:** overclocks, voltages, fans, cores and compute units.
- **Game/AI switch:** with cyan-skillfish-governor-smu running, Tav switches the GPU to AI clocks when he opens and back to Game
  when he closes. `bc250-profile auto off` stops that.
- `./setup/wizard.py --check` only looks. The translations haven't been checked by native speakers yet; corrections are welcome.

If your memory is already set up, `./install.sh` does the rest without the wizard and without admin rights.

`install.sh` changes nothing outside your home folder:
- **PreonStar and Qwen4** (24 GB download): the default when installed, faster and better on our newest test set. Without
  them, or if PreonStar won't start, he uses Qwen3.6 on llama.cpp by himself.
- **The mini model** (6 GB) and **the dynamic Qwen4** (24 GB), each only if you say yes. See "Pick a model". Tested on CachyOS only.
- **Moonshine** (another 24 GB, only if you say yes): a second model that refuses far less, by OS-Software. It's easier to trick,
  see [SECURITY.md](SECURITY.md). Later: `agent/get-moonshine`. Not tested on Bazzite yet.
- **llama.cpp:** it uses your `llama-server` if it sees the GPU and is new enough (b12971). Otherwise it downloads llama.cpp's official
  Vulkan build (checksum-checked, pinned version) into `~/.local/share/tav250/`.
- **Also:** it links the `tav250` command, adds the menu entries, offers the model download, and runs the offline tests.
- **Undo:** `./install.sh --uninstall` (keeps the model).

**CachyOS:** tested here (kernel 7.3, Mesa 26.2 RADV). Get the tools first:
`sudo pacman -S llama-cpp python bubblewrap ripgrep curl firefox` (firefox only for the cartoon window).
`./install.sh --download-llama` uses the pinned official build instead of the package (same llama.cpp version).

**Bazzite:**
- **Install:** nothing to layer with rpm-ostree. Python, curl, bubblewrap and the Firefox Flatpak come with it,
  and `install.sh` downloads llama.cpp. Optional: `brew install ripgrep` for faster searches.
- **Tested on this CachyOS board:** an earlier download (b11429) ran at the same speed as the package and scored
  22.67/23 on heldout6 with the agent. The version is b13368 now. The Bazzite knowledge pack was tested by loading it on CachyOS (`bench/tasks/os1.py`).
- **Tested on a real BC-250 with Bazzite 45 (2026-12-28):** the wizard, the memory change and its undo, both models, the
  cartoon window. Measured there, reading / writing in tokens per second:

  | Setup | Main model | Backup model |
  |---|---|---|
  | Stock Bazzite: 24 compute units, no GPU speed control | 607 / 75 | 302 / 55 |
  | 40 units | 893 / 92 | 438 / 69 |
  | 40 units, speed control at 1000 to 1850 MHz | 1066 / 100 (24K context) | 505 / 76 |

  The 40-unit unlock is something the owner had done; Tav's setup never does it.
- **Memory is tighter there than on a light desktop:** Bazzite's KDE leaves about 13.2 GB free and the main model needs 12.7 GB plus room
  for the window. So Tav first asks Linux to move idle programs into compressed memory, and uses smaller settings (24K context) if that's
  still short. On Bazzite the main model then opened in 6 of 6 starts, sometimes with only a few MB to spare. **A normal browser
  with tabs still pushes it out.** Tav then says so and loads the smaller backup model by himself, in about 40 seconds.

The bar look is screen text only; the model never sees it. `BC250_PLAIN=1 tav250` gives a plain terminal.

The main model used 12.6 GiB of GPU memory at its peak, with 512 MB set aside and the rest borrowed. The backup model peaks at 9.97 GiB
and also runs with 12 GB set aside. Run `python3 agent/test_agent.py` to check the install without a model.

## Optional: clock tuning

Measured on one board with good cooling and a modded BIOS. Your board may differ. Test before you trust it.

- **GPU 2100 MHz @ 1000 mV** (stock governor cap 1850) with
  [cyan-skillfish-governor-smu](https://aur.archlinux.org/packages/cyan-skillfish-governor-smu): +12% prompt
  speed, +6% writing speed, 54 °C max in a 333 s full-load soak. Config: `tuning/governor-config-2100.toml`.
- **CPU 3850 MHz, voltage scale −28** with the SMU helper from BC-250 Control Center (installed separately,
  not in the AUR): measured 1206 mV,
  67 °C max under 5 min of CPU+GPU stress. A lower voltage (scale −37, about 1153 mV) caused hard hangs on
  this board. Upstream advice: stay under 1300 mV, never above 1325.

Measure your own with `tuning/clockbench.sh <label>`. On this governor, read the GPU clock from hwmon
`freq1_input`; `pp_dpm_sclk` shows wrong values.

## Safety

The short version; the full one, with what it can't promise, is in [SECURITY.md](SECURITY.md).

- Anything that changes something shows you the command or the file change and waits for your yes. There is no auto-approve
  mode, on purpose.
- Only commands that just look run without asking, and not on private files (keys, browser data, passwords). On kernels
  with Landlock, the kernel also stops those commands from changing files or opening TCP connections.
- Python the model writes runs in a sandbox: read-only, no network, empty home.
- The model runs on the board, with no accounts and no tracking. Web searches go to DuckDuckGo, and sites he opens see your
  internet address. `BC250_OFFLINE=1 tav250` turns the web off completely.

## Tell us how it went

- **Something went wrong, or you have an idea:** [open an issue](https://github.com/clifwallet/tav250/issues/new/choose). Plain words are fine.
- **To help us find the cause,** run `setup/test-report` and attach the file it saves, after reading it. Nothing is sent by itself.
- **A security problem:** [report it privately](https://github.com/clifwallet/tav250/security/advisories/new).

## Status: alpha

Working on the author's board, on CachyOS and on Bazzite 45. Nobody else has tested it yet, so expect rough edges.
- **Other boards:** reports from other BC-250 owners (different BIOS, memory split, cooling) are very welcome.
- **Measurements:** what was tested, and how it went, is in [docs/results.md](docs/results.md).

## License

MIT, see [LICENSE](LICENSE). The fonts in `gui/fonts/` (Bangers, Patrick Hand, Fredoka) are under the SIL Open
Font License; their license files are next to them. M.O.E. and the bar are original artwork drawn for this project.
The models (Apache-2.0), PreonStar (AGPL-3.0) and llama.cpp (MIT) are downloaded separately under their own licenses.
Everyone whose work he uses, with links and licenses: [CREDITS.md](CREDITS.md).
