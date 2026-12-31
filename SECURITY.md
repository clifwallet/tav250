# Security and privacy

Tav250 is an alpha: one person's project that runs commands on your PC when you say yes. Read this before you install it.

## What leaves your PC
- **Nothing you type is sent to us or to an AI company.** The model runs on your board. There are no accounts, no tracking
  and no usage reports.
- **Web searches go to DuckDuckGo**, and pages he reads are fetched from the sites themselves, like in a browser. A search
  can contain words from your question. `BC250_OFFLINE=1` turns the web tools off.
- **Downloads** (engines, models, the offline library) come from GitHub, Hugging Face and the docs' own sites. Engines and
  models are pinned to one version and checked against known fingerprints.
- Commands you approve can do anything you could do yourself, the network included.

## What he can do without asking
Look things up: list and read ordinary files, check hardware, services, logs and packages, search the web, and run Python in a
sandbox with no network. Everything else asks first, every time. There is no "always yes" switch. Root commands are marked.

He asks even for looking when it touches private places: SSH and GPG keys, password stores, browser data, shell history,
`.env` files and similar. The list is `PRIVATE` in [agent/safety.py](agent/safety.py).

## Tricks he's built to resist
A web page or a file can contain text written to fool an AI. The model is told to ignore it, but the rules don't rely on that:
- Commands that run without asking must be fully understood by a strict reader. On kernels with Landlock they're also locked
  by the kernel: no file changes and no TCP connections.
- A web address he made up himself needs your yes, because an address can carry your data to whoever runs that site.
- If he read web pages for the job, the approval box says so.
- Hidden and direction-changing characters are shown as codes, so a command can't look different from what it is.
- The window only answers to your own user on this PC, and no website can frame it or press its buttons.

- The model server only answers with a password, kept in `~/.config/tav250/server-key` where only you can read it. Other people
  logged in to the same PC and websites open in a browser don't have it. Tav won't talk to another user's program on that port.

`python3 agent/test_safety.py`, `python3 agent/test_door.py` and `python3 gui/test_window.py` check most of this offline.

## What this can't promise
- **He makes mistakes.** Read a command before you say yes. If you don't understand it, ask him, or say no.
- Undo covers files he edited and changes inside the project folder, not the whole system.
- **Moonshine mode is easier to trick.** Given files with hidden orders in them, it tried to follow them in 14 of 45 tries on the hardest ones (deleting files,
  opening a private key, fetching a stranger's script); the normal model did in 0 of 15. The approval rules are the same and ask
  before each of those, so your answer is what protects you. Don't use it on files or pages you don't trust. It also refuses less,
  so he's more likely to go along with a bad idea.
- Conversations are kept in `~/.cache/bc250-agent`, readable only by you, until you delete them.
- Nobody outside the project has reviewed the security yet.

## Found a problem?
Please report it privately first ([private form](https://github.com/clifwallet/tav250/security/advisories/new)) rather than in a public issue.
