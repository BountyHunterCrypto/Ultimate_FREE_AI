# Mega AI: your own fully free AI on Windows, macOS and Linux

Mega AI is a **general-purpose** assistant - questions, learning, writing, planning, coding in any language, life admin - that is also **tuned for Roblox game work**. Use it for anything.

One file (`mega_ai.py`) does everything. No API keys, no accounts, no cloud, no cost. It:

1. finds **Ollama** (the free local model runner) and installs it if it is missing;
2. checks your RAM and graphics card and picks the **strongest free open model that fits**;
3. downloads the model once (Ollama caches it) and starts the local server if needed;
4. gives the model a **brain**: a system prompt plus long-term memory with spreading-activation recall;
5. opens a **terminal chat** or a **local web chat page** (`--web`).

It needs only Python 3.9+ (already on macOS/Linux; on Windows get it from <https://www.python.org/downloads/> and tick "Add python.exe to PATH").

## Copy-paste install

**Windows** (PowerShell):

```powershell
irm https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_windows.ps1 -OutFile "$env:TEMP\mega_install.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\mega_install.ps1"
```

**macOS** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_macos_linux.sh | bash
```

**Linux** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_macos_linux.sh | bash
```

The installer saves `mega_ai.py` to `MegaAI` in your home folder and starts it. Run it again any time with `python mega_ai.py` (Windows: `python %USERPROFILE%\MegaAI\mega_ai.py`). Re-running the install command updates to the latest version.

## What model will it pick?

The strongest current free model that fits (December 2026 Ollama library). Override with `--model NAME`.

| Your machine | Model | Download |
|---|---|---|
| 8 GB RAM | `qwen3.5:4b` | 3.3 GB |
| 16 GB RAM or 6+ GB VRAM | `qwen3.5:9b` | 6.6 GB |
| 10+ GB VRAM | `gemma4:12b` | 8 GB |
| 18+ GB VRAM | `gpt-oss:20b` | 14 GB |
| 24 GB VRAM or 32 GB Mac | `qwen3.8:27b` | 18 GB |
| 64 GB+ RAM | `qwen4:35b-a3b` | 37 GB |
| 80 GB+ VRAM / 128 GB RAM | `gpt-120b` | 65 GB |

If the first choice cannot be downloaded, it falls back to `qwen3.5:9b`, `qwen3.5:4b`, `llama3.1:8b`, then `llama3.2:3b`. An already-installed model is never downloaded again.

## Using it

```
python mega_ai.py                    # terminal chat
python mega_ai.py --web              # local web chat page at http://127.0.0.1:8765
python mega_ai.py --once "hello"     # one answer and exit
python mega_ai.py --once "what is wrong in this screenshot?" --image shot.png
python mega_ai.py --model qwen3.8:27b
python mega_ai.py --list             # hardware, picked model, installed models, embedding model
python mega_ai.py --no-embeddings    # lexical recall only (no embedding model download)
```

On first start Mega AI also pulls a small free embedding model (`qwen3-embedding:0.6b`, about 640 MB; fallbacks
`embeddinggemma-2`, `nomic-embed-text`) and embeds your memory facts once (cached in `~/.mega_ai/embeddings.json`).
That adds **semantic recall** on top of the word/Kenyon/concept matching: a question like "which gpu do I have"
matches a fact that says "RTX 2060" even with no shared words. Use `--embed-model NAME` to pick another embedding
model. `/index` embeds your latest Roblox game code and key docs into `~/.mega_ai/repo_index.json`; after that,
answers automatically include the 3 most similar code/doc chunks (semantic search over your repo).

Terminal commands:

| Command | What it does |
|---|---|
| `/remember <fact>` | saves a fact to your long-term memory (used in every future chat) |
| `/forget <text>` | removes local memory facts that contain `<text>` |
| `/memory` | shows your long-term memory |
| `/recall <query>` | shows which memories the brain picks for a question |
| `/models`, `/pull <name>`, `/model <name>` | list, download and switch models |
| `/good` / `/bad` | rate the last answer: the memories it used are boosted or lowered for future recall |
| `/web <url>` | fetch a web page and pin it into this chat (then ask about it) |
| `/image <path>` | attach a png/jpg/webp image to your next message (needs a vision model such as `qwen3.5:9b`, `gemma4` or `qwen3-vl`) |
| `/index` | embed the latest version of each Roblox game + key docs for semantic code search (answers then pull the most relevant code/docs automatically) |
| `/learn` | pull durable facts about you out of this chat into long-term memory |
| `/compact` | summarize the chat so far into a short recap (keeps long chats fast) |
| `/reset`, `/save`, `/brain`, `/web`, `/help`, `/exit` | clear chat, save chat, brain stats, web page, help, quit |

In the web chat, start a message with `/remember <fact>` to teach it something.

## Roblox tools (built in, automatic)

When Mega AI finds your `roblox-ai-starter` repo on the PC (current folder, `MEGA_ROBLOX_REPO`, `--repo <path>`, or the usual places like `~/roblox-ai-starter`) it knows your games and switches on the Roblox/Luau skill pack automatically for Roblox questions (Rojo layout, server-authoritative remotes with validation, DataStore `pcall`, phone-first GUI, version folders, SHIP flow). Other questions stay general.

| Command | What it does |
|---|---|
| `/games` | lists every game in `Roblox_Games/`: latest and live version, play link, description |
| `/game <name>` | one game: versions, play/test links, newest `VERSION_NOTES.md` |
| `/roblox on` / `/roblox off` | always include / auto-detect the Roblox/Luau skill pack |
| `/roblox <question>` | ask a Roblox question with the skill pack forced on |
| `/read <path>` | pin a repo file (for example a game script) into this chat's context |
| `/check <game> [ver]` | run `scripts/game_quality_check.py` on a game version |
| `/repo [path]` | show or set the roblox-ai-starter folder |

Example: `python mega_ai.py --once "What should I add to steal_a_dino_egg V_11? Check the latest notes first."` - it sees the game list and, if you `/read` a file or mention the game, uses the Luau rules.

## The brain (memory)

- **Shared memory** lives in this repo at `memory/MEMORY.md` (fetched and cached; edit it or comment `remember: <fact>` on any issue of `roblox-ai-starter`).
- **Your own memory** lives in `~/.mega_ai/memory.md` on your computer (`/remember`).
- On every message, `brain/assoc.py`-style **spreading activation** picks the 8 memories most relevant to what you asked (query words light up -> memories -> co-occurring words -> more memories) instead of dumping everything into the prompt.
- `~/.mega_ai/system_prompt.md` caches the shared system prompt (`local_ai/SYSTEM_PROMPT.md`); `--offline` skips GitHub and uses the caches / built-in prompt.
- **Sparse Kenyon code** (fly mushroom body): every word's character trigrams hash to a sparse k-of-n code, so a typo like "cloudflar" still recalls "Cloudflare" with no embedding model.
- **Concept map + local embeddings**: words in the same group (gpu/graphics/rtx/vram, ship/publish/upload, …) share a concept token, and the local embedding model adds cosine similarity on top (`hybrid_recall`), so paraphrased questions still find the right memory.
- **Vision (`/image`, `--image`)**: attach a screenshot (Roblox UI, an error, a layout) to your next message; multimodal models such as `qwen3.5:9b`, `gemma4` or `qwen3-vl` can see it. Images are sent with that one message and never stored in the chat history.
- **Conversation heading** (fly central complex): a decaying topic vector carried across turns, so a short follow-up like "how do I ship it?" recalls the right memories from the previous topic.
- **Dopamine-style reward** (`/good`, `/bad`): the memories that were used in the last answer are eligible; rating the answer nudges their weights up or down and every weight slowly decays back to neutral. Helpful facts rank higher over time.
- **Sleep consolidation** (`brain/sleep.py`, weekly + `brain: sleep` comment on GitHub): like a brain replaying the day during sleep, it merges near-duplicate facts in `memory/MEMORY.md`, keeps the longer wording and newest date, trims the oldest bullets only when over the cap, and prunes reward weights for facts that were merged away or forgotten. Your own `/remember` facts live only on your PC, so they never leave it.
- **Chats auto-save**: when you exit the terminal chat (or type `/save`), the conversation is written to `~/.mega_ai/chats/chat-<date>.md`. The local web page streams replies as they are generated.

## Fly-brain experiment

The fruit-fly connectome simulation is a **separate experiment**, not part of this language model: a connectome (the wiring diagram of a fly brain) cannot be "uploaded into" an LLM to make it smarter. YouTubers' fly-brain projects simulate the brain's neurons to drive a body; see `brain/fly_sim.py` and the **BRAIN: simulate the fruit-fly connectome** workflow in `roblox-ai-starter`. You can run it locally too:

```bash
pip install numpy scipy pandas pyarrow
python -m brain.fly_sim --duration 500 --dt 0.5 --out brain/results/FLY_BRAIN_LATEST.md
```

## Troubleshooting

- **"Python 3 is needed"**: install Python 3 from python.org (Windows: tick "Add python.exe to PATH") and run the install command again.
- **Ollama installer opened and nothing else happened** (Windows without winget): finish the installer, then run the install command again.
- **A download stopped halfway**: run it again; Ollama resumes where it left off.
- **Slow answers**: you are probably running a model larger than your GPU can hold. Try `--model qwen3.5:4b` or a smaller model from the table.
- **`--list`** shows what was detected and which model would be picked.
