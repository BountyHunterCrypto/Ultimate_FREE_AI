# Long-term memory (what your AI knows about you and this project)

One fact per line, newest at the bottom. The AI helper, the local Mega AI and the brain modules all read this file.
To add a fact: comment `remember: <fact>` on any issue (or `ai: remember <fact>`), or type `/remember <fact>` in the
local Mega AI.

- 2026-12-20: Owner is BountyHunterCrypto on GitHub (private repo roblox-ai-starter, public Ultimate_FREE_AI chat app). Uses an Android phone as the main device; prefers short, plain answers.
- 2026-12-20: Everything must stay $0: only documented free tiers that hard-stop at the limit (no card, no billing), or models running locally. Never suggest a paid API.
- 2026-12-20: The factory builds Roblox games by itself on GitHub Actions (auto_queue, at most 1 full-auto build a day). auto_live stays false, so nothing goes public or to Roblox until the owner taps SHIP or GO PUBLIC.
- 2026-12-20: Free AI pool that actually works (live-tested): Gemini (5 keys), Groq, Z.ai (glm-4.5-flash first) and OpenRouter :free models. Mistral, SambaNova, Cloudflare Workers AI and Pollinations are excluded (402/403/400, not free).
- 2026-12-20: The Cloudflare account is on the Workers Free plan (confirmed by the owner). It hosts the scheduler Worker, the key-proxy Worker and the Ultimate_FREE_AI chat proxy.
- 2026-12-20: The owner's PC is Windows with 32 GB RAM and an i9-12900K, with Ollama installed. The local Mega AI should pick the strongest free model that fits the machine.
- 2026-12-20: The owner wants a fully free, GitHub-hosted AI that remembers things and runs by itself; the fly-brain connectome simulation is a separate experiment, not part of the language model.
- 2026-12-21: The AI is general-purpose: use it for anything (questions, writing, coding, planning). It is also tuned for Roblox/Luau work: games live in Roblox_Games/<game>/<game>V_<n>/ (Rojo layout, server-authoritative remotes, phone-first GUI, SHIP flow); the dino game steal_a_dino_egg is the main one, and the phone control page works for any game.
- 2026-12-21: The owner's public repo fluidfly is a deterministic headless Navier-Stokes + connectome simulation engine, Gate 2 complete (field layer); its brain module (LIF connectome, Kenyon-cell coding, heading, dopamine TD) is planned for Gate 3 and is separate from the AI.
- 2026-12-21: Mega AI can do semantic recall with a local embedding model (qwen3-embedding:0.6b, cached in ~/.mega_ai/embeddings.json), index the latest Roblox game code/docs for semantic search (/index -> ~/.mega_ai/repo_index.json), and see images with /image <path> or --image on a vision model (qwen3.5:9b, gemma4, qwen3-vl). The GitHub helper recalls with spreading activation + Kenyon sparse code + a synonym concept map, and accepts up to 10 Gemini keys plus _2 keys for Groq/OpenRouter/Z.ai.
- 2026-12-21: The AI's brain: remember (encode facts into memory/MEMORY.md), recall (brain/assoc.py: spreading activation + sparse Kenyon-code trigram matching for typos + conversation heading for follow-ups), reward (brain/reward.py: good:/bad: feedback nudges the memories an answer used, weights decay toward neutral), forget (forget: removes facts), and sleep consolidation (brain/sleep.py: merges near-duplicates and prunes orphaned reward weights weekly or with brain: sleep). The full system report is reports/AI_SYSTEM_REPORT.md.
- 2026-12-21: The owner's PC has an NVIDIA RTX 2060 graphics card with 6 GB of VRAM, 32 GB of RAM and an i9-12900K CPU.
