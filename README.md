# Ultimate_FREE_AI

A private chat app. The web page is in `web/` and is served by GitHub Pages. The Cloudflare Worker in `worker/` sends messages to OpenRouter. Cloudflare KV stores chat memory (`MEMORY`) and the compiled prompt (`PROMPT`).

## Local Mega AI (Windows, macOS, Linux) - fully free, on your own computer

One file, `local_ai/mega_ai.py`, finds or installs Ollama, picks the strongest free open model that fits your RAM and graphics card, downloads it once, and opens a chat with long-term memory (`/remember <fact>`) and an optional local web page (`--web`). No API keys, no accounts, no cloud, no cost.

**Windows** (PowerShell):

```powershell
irm https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_windows.ps1 -OutFile "$env:TEMP\mega_install.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\mega_install.ps1"
```

**macOS or Linux** (Terminal):

```bash
curl -fsSL https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main/local_ai/install_macos_linux.sh | bash
```

Full guide, commands and model table: [local_ai/README.md](local_ai/README.md). Shared long-term memory: [memory/MEMORY.md](memory/MEMORY.md).

## Prompt modules

- Prompt modules are the `.md` files in `prompts/modules/`.
- Numeric prefixes set the order: `100_` comes before `110_`.
- At build time, `prompts/build.mjs` joins the core prompt files and every enabled prompt module, sorted by filename, into one system prompt.
- A leading underscore disables a prompt module without deleting it. For example, `_120_optional.md` is skipped.
- To add a prompt module, drop a `.md` file into `prompts/modules/` and push. A push to `prompts/**` runs Publish prompts, which builds the system prompt and publishes it to KV.

## Setup

1. Create the two KV namespaces (MEMORY, PROMPT) and paste their ids into wrangler.toml.
2. `wrangler secret put` OPENROUTER_API_KEY, ADMIN_SECRET and ALLOWED_ORIGIN.
3. Add repo secrets CLOUDFLARE_API_TOKEN and CLOUDFLARE_ACCOUNT_ID.
4. Enable Pages. GitHub's branch picker only offers / (root) or /docs, so choose root; the app is served at https://bountyhuntercrypto.github.io/Ultimate_FREE_AI/web/, and ALLOWED_ORIGIN is https://bountyhuntercrypto.github.io.
5. Set WORKER_URL in web/app.js.
6. Push once to trigger both workflows (or run Publish prompts manually).
7. GET /debug with the X-Admin header to confirm the build hash was published.

## Your one step: OpenRouter key

The OpenRouter key is already saved and working, so you can skip this unless chat stops working and asks for a key again.

1. On your phone, open https://openrouter.ai
2. Tap **Sign in** (signing in with Google works).
3. Open https://openrouter.ai/settings/keys
4. Tap **Create Key**.
5. Type a name, for example `Ultimate_FREE_AI`, then tap **Create**.
6. Tap **Copy** to copy the key.
7. Paste it into the secure box Grok Bot shows you, then tell Grok Bot **key saved**.
