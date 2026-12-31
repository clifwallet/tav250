# Credits

Tav250's own code is MIT ([LICENSE](LICENSE)) and all of it is in this repository. It's one BC-250 owner's project, and most of the code was
written with Claude, an AI made by Anthropic. Everything below is other people's work. Except for the fonts, none of it is included here: setup
downloads it from the places linked, checks it, and doesn't change it.

## Programs he runs on
| What | Who | License |
|---|---|---|
| [PreonStar](https://github.com/Trecto34/PreonStar), the engine for the main model. Tav is built around it | Trecto (Adan de Oliveira) | AGPL-3.0 |
| [llama.cpp](https://github.com/ggml-org/llama.cpp), the engine for every other model | the ggml-org / llama.cpp contributors | MIT |

Their source code is at those links.

## Models
| What | Who | License |
|---|---|---|
| [Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) and [Qwen3.6-35B-A3B](https://huggingface.co/Qwen/Qwen3.6-35B-A3B), the original models | Qwen team | Apache-2.0 |
| [Main model](https://huggingface.co/Trecto/Qwen4-35B-A3B-BCQ) and his eyes for pictures, made small with [bcq-quant](https://github.com/Trecto34/bcq-quant) (AGPL-3.0) | Trecto (Adan de Oliveira) | Apache-2.0 |
| [Backup model](https://huggingface.co/unsloth/Qwen3.6-35B-A3B-GGUF), made small | Unsloth | Apache-2.0 |
| [Dynamic Qwen4](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) (UD-IQ2_XXS), made small | Unsloth | Apache-2.0 |
| [The dynamic model's](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF) and [the backup's](https://huggingface.co/ggml-org/Qwen3.6-35B-A3B-GGUF) eyes for pictures, by Qwen | ggml-org | Apache-2.0 |
| [Ornith 1.5 9B](https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF), the small model for mini mode | ornith-ai | MIT |
| [Moonshine](https://huggingface.co/OS-Software/Qwen4-35B-A3B-Uncensored-Heretic-v3-GGUF), Qwen4 with most refusals removed | OS-Software | Apache-2.0 |

OS-Software made Moonshine with a fork of [Heretic](https://github.com/p-e-w/heretic) by p-e-w (AGPL-3.0), from files by
[Unsloth](https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF) and [ISTA-DASLab](https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF).

## The guides in his offline library (optional download)
| What | Who | License |
|---|---|---|
| [Arch Wiki](https://wiki.archlinux.org/), from Arch's `arch-wiki-docs` package | the Arch Wiki contributors | GFDL-1.3 or later |
| [CachyOS wiki](https://wiki.cachyos.org/) ([source](https://github.com/CachyOS/wiki)) | CachyOS | see their site |
| [Bazzite docs](https://docs.bazzite.gg/) ([source](https://github.com/ublue-os/docs.bazzite.gg)) | Universal Blue | see their site |
| [BC-250 community docs](https://elektricm.github.io/amd-bc250-docs/) ([source](https://github.com/elektricM/amd-bc250-docs)) | elektricM and contributors | see their repository |

## Fonts (included in `gui/fonts/`, each with its license)
Bangers by the Bangers Project Authors, Fredoka by the Fredoka Project Authors, Patrick Hand by Patrick Wagesreiter. All SIL Open Font License 1.1.

## Other BC-250 tools he works with
[cyan-skillfish-governor](https://github.com/filippor/cyan-skillfish-governor) by filippor (MIT) and
[BC250 Control Center](https://github.com/movacx/bc250-control-center) by movacx (MIT). Setup doesn't install them; he uses them if they're there.

Something missing or wrong? Please [tell us](https://github.com/clifwallet/tav250/issues/new/choose).
