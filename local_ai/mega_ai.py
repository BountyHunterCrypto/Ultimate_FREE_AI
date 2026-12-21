#!/usr/bin/env python3
"""MEGA AI - your own fully free AI that runs on your computer (Windows, macOS, Linux).

One file does everything:
  * finds Ollama (the free local model runner) and installs it if it is missing
  * picks the strongest free open model that fits your RAM / graphics card (or uses --model)
  * downloads the model once (Ollama caches it), starts the local server if it is not running
  * gives the model a brain: a system prompt plus long-term memory with spreading-activation recall
  * terminal chat with commands, or a local web chat page (--web)
No API keys, no accounts, no cloud, no cost. Standard library only (Python 3.9+).

  python mega_ai.py                  # install/check, pick model, chat in the terminal
  python mega_ai.py --web            # same, plus a local web chat page in your browser
  python mega_ai.py --once "hello"   # one answer, then exit
  python mega_ai.py --model NAME     # force any Ollama model name
  python mega_ai.py --list           # show this PC's hardware, the picked model and installed models

Terminal commands: /help /remember <fact> /memory /recall <query> /models /pull <name> /model <name>
                   /reset /save /brain /web /exit
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime, timezone
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "1.0"
PUBLIC_BASE = "https://raw.githubusercontent.com/BountyHunterCrypto/Ultimate_FREE_AI/main"
DEFAULT_HOST = "http://127.0.0.1:11434"
MEMORY_CAP = 9000
MEMORY_HEADER = (
    "# Mega AI long-term memory\n\n"
    "One fact per line. Type /remember <fact> in Mega AI to add one.\n"
)
DEFAULT_SYSTEM = (
    "You are Mega AI, the owner's own free AI running on their computer. You are a general-purpose assistant: you can "
    "help with anything - questions, learning, writing, planning, life admin, coding in any language, and the owner's "
    "Roblox games. You are direct, accurate, practical and friendly. Answer first, then the details. Use short "
    "paragraphs and lists only when they help. When you are not sure, say so in a few words and still give your best "
    "answer. Never invent facts about the owner; the memories below are what you know. Everything you suggest should "
    "be free or already owned by the owner unless they say otherwise."
)
MODEL_FALLBACKS = ["qwen3.5:9b", "qwen3.5:4b", "llama3.1:8b", "llama3.2:3b"]

# Roblox / Luau skill pack, injected only when the question is about Roblox (or /roblox is on). Mirrors the repo's
# .claude/skills/roblox-luau/SKILL.md and the game quality bar in AGENTS.md.
ROBLOX_KEYWORDS = (
    "roblox", "luau", "rojo", "roblox studio", "datastore", "remotevent", "remotefunction", "remote event", "remote function",
    "gamepass", "developer product", "robux", "obby", "tycoon", "simulator", "rebirth", "rbxl", "rblx", "stylua", "selene",
    "my game", "steal_a_dino_egg", "baking_game", "place_id", "universe_id", "proximityprompt", "humanoid", "startergui",
    "starterplayer", "serverscriptservice", "replicatedstorage", "marketplaceservice", "bindtoclose", "playerremoving",
)
ROBLOX_SKILL = """Roblox / Luau skill pack (use it for any Roblox work):
- Project layout (Rojo): default.project.json maps src/server -> ServerScriptService.Server (Scripts: *.server.luau or init.server.luau), src/client -> StarterPlayer.StarterPlayerScripts.Client (LocalScripts: *.client.luau or init.client.luau), src/shared -> ReplicatedStorage.Shared (ModuleScripts: *.luau). File ending decides the script type. Shared code both sides need goes in src/shared; never put secrets or anti-cheat logic there.
- Services: game:GetService("Players") etc. in locals at the top. WaitForChild for replicated instances, FindFirstChild when absence is normal. Use task.wait / task.spawn / task.delay, not wait/spawn/delay. Clean up per-player tables in Players.PlayerRemoving.
- The server is the authority for coins, inventory, damage, rewards. Treat every RemoteEvent argument as hostile: check typeof(x), ranges, integer/NaN, allowed values, game state, and rate-limit per player. Never let the client say how much money/XP it gets. Avoid RemoteFunction:InvokeClient. Keep remote names in one shared module.
- Typed Luau: start scripts with --!strict, annotate parameters/returns, use `unknown` for remote args then narrow with typeof, modern syntax (string interpolation, if-expressions, +=).
- Data: wrap DataStore calls in pcall, save on PlayerRemoving and game:BindToClose, keep data small and versioned.
- Quality bar: playable loop first (join, goal, one action, feedback, repeat); phone-first GUI (Scale sizes + UISizeConstraint, 44px buttons, bottom corners free, close button on every panel); fair monetization only when asked, ids in one Config with 0 = off, ProcessReceipt records PurchaseId.
- Checks before committing: stylua src, selene src, rojo build -o /tmp/check.rbxlx. You cannot run Roblox Studio; say what to test in game.
- Repo games live in Roblox_Games/<game>/<game>V_<n>/ (each version is a complete Rojo project with VERSION_NOTES.md; game.json has latest_version, live_version, live/test place ids, history). Never edit a merged version: copy to V_<n+1>. Pushing a new version starts SHIP (checks, test place, live place, play links). The starter at repo root src/ is never overwritten."""


def find_roblox_repo():
    """Locate the owner's roblox-ai-starter checkout (env MEGA_ROBLOX_REPO, the current folder, or common places)."""
    cands = []
    for env in ("MEGA_ROBLOX_REPO", "ROBLOX_REPO"):
        if os.environ.get(env):
            cands.append(Path(os.environ[env]))
    here = Path.cwd().resolve()
    cands += [here] + list(here.parents)[:3]
    home = Path.home()
    cands += [home / "roblox-ai-starter", home / "OneDrive" / "Documents" / "Default Project" / "roblox-ai-starter",
              home / "Documents" / "roblox-ai-starter", home / "Desktop" / "roblox-ai-starter"]
    for c in cands:
        try:
            if (c / "Roblox_Games").is_dir():
                return c
        except OSError:
            continue
    return None


def roblox_games(repo) -> list:
    """Every game folder with a game.json: name, versions, live/latest version, place ids, description."""
    out = []
    if not repo:
        return out
    root = Path(repo) / "Roblox_Games"
    if not root.is_dir():
        return out
    for gdir in sorted(root.iterdir()):
        gj = gdir / "game.json"
        if not gdir.is_dir() or gdir.name.startswith("_") or not gj.is_file():
            continue
        try:
            data = json.loads(gj.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        versions = sorted([p.name for p in gdir.iterdir() if p.is_dir() and re.match(re.escape(gdir.name) + r"V_\d+$", p.name)],
                          key=lambda n: int(n.rsplit("V_", 1)[1]))
        out.append({
            "name": data.get("name") or gdir.name,
            "latest_version": data.get("latest_version"),
            "live_version": data.get("live_version"),
            "live_place_id": data.get("live_place_id") or data.get("place_id"),
            "test_place_id": data.get("test_place_id"),
            "description": (data.get("description") or "").strip(),
            "versions": versions,
        })
    return out


def format_games(games: list) -> str:
    if not games:
        return "(no Roblox_Games found - set the repo with /repo <path>)"
    lines = []
    for g in games:
        live = f"V_{g['live_version']}" if g.get("live_version") else "not live yet"
        latest = f"V_{g['latest_version']}" if g.get("latest_version") else "?"
        link = f" | play: https://www.roblox.com/games/{g['live_place_id']}" if g.get("live_place_id") else ""
        lines.append(f"- {g['name']}: latest {latest}, live {live}, {len(g.get('versions') or [])} version(s){link}"
                     + (f" - {g['description'][:90]}" if g.get("description") else ""))
    return "\n".join(lines)


def is_roblox_question(text: str, games=None) -> bool:
    t = (text or "").lower()
    if any(k in t for k in ROBLOX_KEYWORDS):
        return True
    for g in games or []:
        name = str(g.get("name") or "").lower()
        if name and name in t:
            return True
    return False


def roblox_context(repo, games, with_skill: bool) -> str:
    parts = []
    if repo:
        parts.append("Roblox workspace on this PC: " + str(repo) + "\nGames:\n" + format_games(games))
    if with_skill:
        parts.append(ROBLOX_SKILL)
    return "\n\n".join(parts)

# ----------------------------------------------------------------------------- small helpers


def say(*args) -> None:
    print(*args, flush=True)


def home_dir() -> Path:
    override = os.environ.get("MEGA_AI_HOME")
    return Path(override) if override else Path.home() / ".mega_ai"


def normalize_host(host: str) -> str:
    host = (host or DEFAULT_HOST).strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    return host


def http(method: str, url: str, body=None, timeout: float = 120):
    """(status, parsed json or text). Never raises for HTTP errors."""
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={"Content-Type": "application/json", "User-Agent": "mega-ai/" + VERSION})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode("utf-8", "replace")
            try:
                return r.status, json.loads(raw)
            except ValueError:
                return r.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, raw


def download(url: str, dest: str, timeout: float = 120) -> bool:
    try:
        os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
        req = urllib.request.Request(url, headers={"User-Agent": "mega-ai/" + VERSION})
        with urllib.request.urlopen(req, timeout=timeout) as r, open(dest + ".part", "wb") as f:
            shutil.copyfileobj(r, f)
        os.replace(dest + ".part", dest)
        return True
    except Exception:
        return False


def fetch_text(url: str, timeout: float = 6) -> str:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "mega-ai/" + VERSION})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read().decode("utf-8", "replace")
    except Exception:
        return ""


# ----------------------------------------------------------------------------- hardware + model choice


def total_ram_gb() -> float:
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(st)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st))
            return st.ullTotalPhys / 1024 ** 3
        if sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5).stdout.strip()
            return int(out) / 1024 ** 3 if out.isdigit() else 0.0
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                if line.startswith("MemTotal:"):
                    return int(line.split()[1]) / 1024 ** 2
    except Exception:
        pass
    return 0.0


def gpu_info() -> tuple:
    """(name, usable vram GB). NVIDIA via nvidia-smi; Apple Silicon uses unified memory."""
    try:
        exe = shutil.which("nvidia-smi")
        if exe:
            out = subprocess.run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                                 capture_output=True, text=True, timeout=8).stdout
            best_name, best_mb = "", 0.0
            for line in out.splitlines():
                parts = [p.strip() for p in line.split(",")]
                if len(parts) >= 2:
                    try:
                        mb = float(parts[1])
                    except ValueError:
                        continue
                    if mb > best_mb:
                        best_name, best_mb = parts[0], mb
            if best_mb > 0:
                return best_name, best_mb / 1024.0
    except Exception:
        pass
    if sys.platform == "darwin" and platform.machine().lower() in ("arm64", "aarch64"):
        return "Apple Silicon (unified memory)", total_ram_gb() * 0.75
    return "", 0.0


def pick_model(ram_gb: float, vram_gb: float, apple: bool = False) -> str:
    """The strongest free open model that fits this machine (Ollama library names, Dec 2026)."""
    if vram_gb >= 80 or ram_gb >= 128:
        return "gpt-120b"
    if vram_gb >= 40 or ram_gb >= 96:
        return "qwen4:35b-a3b"
    if vram_gb >= 22 or (apple and ram_gb >= 32) or ram_gb >= 48:
        return "qwen3.8:27b"
    if vram_gb >= 18:
        return "gpt-oss:20b"
    if vram_gb >= 10:
        return "gemma4:12b"
    if vram_gb >= 5 or ram_gb >= 16:
        return "qwen3.5:9b"
    if vram_gb >= 3.5 or ram_gb >= 8:
        return "qwen3.5:4b"
    return "qwen3.5:2b"


# ----------------------------------------------------------------------------- Ollama lifecycle


def find_ollama():
    p = shutil.which("ollama")
    if p:
        return p
    if sys.platform.startswith("win"):
        cands = [os.path.expandvars(r"%LOCALAPPDATA%\Programs\Ollama\ollama.exe"),
                 r"C:\Program Files\Ollama\ollama.exe"]
    elif sys.platform == "darwin":
        cands = ["/Applications/Ollama.app/Contents/Resources/ollama", "/usr/local/bin/ollama",
                 os.path.expanduser("~/.local/bin/ollama")]
    else:
        cands = ["/usr/local/bin/ollama", "/usr/bin/ollama", os.path.expanduser("~/.local/bin/ollama")]
    for c in cands:
        if os.path.isfile(c):
            return c
    return None


def _run(cmd) -> None:
    say("  $ " + (cmd if isinstance(cmd, str) else " ".join(cmd)))
    subprocess.run(cmd, shell=isinstance(cmd, str), check=True)


def install_ollama():
    say("Ollama is not installed. Installing it now (free, official installer)...")
    if sys.platform.startswith("win"):
        if shutil.which("winget"):
            _run(["winget", "install", "-e", "--id", "Ollama.Ollama", "--accept-package-agreements",
                  "--accept-source-agreements"])
        else:
            dest = os.path.join(tempfile.gettempdir(), "OllamaSetup.exe")
            if not download("https://ollama.com/download/OllamaSetup.exe", dest, timeout=300):
                raise SystemExit("Could not download Ollama. Install it from https://ollama.com/download and run again.")
            say("  Opening the official Ollama installer. Finish it, then run Mega AI again.")
            os.startfile(dest)  # type: ignore[attr-defined]
            raise SystemExit(0)
    elif sys.platform == "darwin":
        if shutil.which("brew"):
            _run(["brew", "install", "ollama"])
        else:
            dest = os.path.join(tempfile.gettempdir(), "Ollama-darwin.zip")
            if not download("https://ollama.com/download/Ollama-darwin.zip", dest, timeout=600):
                raise SystemExit("Could not download Ollama. Install it from https://ollama.com/download and run again.")
            _run(["unzip", "-o", "-q", dest, "-d", "/Applications"])
    else:
        _run("curl -fsSL https://ollama.com/install.sh | sh")
    p = find_ollama()
    if not p:
        raise SystemExit("Ollama was installed but was not found. Open a new terminal and run Mega AI again.")
    return p


def server_up(host: str) -> bool:
    try:
        status, _ = http("GET", host + "/api/tags", timeout=3)
        return status == 200
    except Exception:
        return False


def ensure_server(host: str, ollama=None) -> None:
    if server_up(host):
        return
    if not ollama:
        raise SystemExit(f"Ollama is not running at {host} and the ollama program was not found.")
    hd = home_dir()
    hd.mkdir(parents=True, exist_ok=True)
    log = open(hd / "ollama.log", "ab")
    kwargs = {"stdout": log, "stderr": subprocess.STDOUT}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = 0x08000000  # CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen([ollama, "serve"], **kwargs)
    for _ in range(80):
        time.sleep(0.5)
        if server_up(host):
            return
    raise SystemExit("Ollama server did not start. See " + str(hd / "ollama.log"))


def installed_models(host: str) -> list:
    status, data = http("GET", host + "/api/tags", timeout=10)
    if status != 200 or not isinstance(data, dict):
        return []
    return [m.get("name", "") for m in data.get("models", []) if isinstance(m, dict)]


def pull_model(host: str, name: str) -> None:
    say(f"Downloading model {name} (one time only; Ollama caches it)...")
    req = urllib.request.Request(host + "/api/pull", method="POST",
                                 data=json.dumps({"name": name, "stream": True}).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "mega-ai/" + VERSION})
    last = -1
    try:
        with urllib.request.urlopen(req, timeout=3600) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("error"):
                    raise RuntimeError(str(msg["error"])[:200])
                total, done = msg.get("total"), msg.get("completed")
                if total and done is not None:
                    pct = int(done * 100 / total)
                    if pct >= last + 10:
                        last = pct
                        say(f"  {msg.get('status', 'downloading')}: {pct}%")
                elif msg.get("status") and msg["status"] != "pulling manifest":
                    say("  " + str(msg["status"]))
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:160]}")


def ensure_model(host: str, wanted: str, fallbacks=None) -> str:
    have = installed_models(host)
    if wanted in have:
        return wanted
    errors = []
    for name in [wanted] + [f for f in (fallbacks if fallbacks is not None else MODEL_FALLBACKS) if f != wanted]:
        if name in installed_models(host):
            say(f"Using the already-installed model {name}.")
            return name
        try:
            pull_model(host, name)
            if name in installed_models(host):
                return name
            errors.append(f"{name}: not listed after download")
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")
            say(f"Could not get {name} ({e}). Trying the next choice...")
    raise SystemExit("No model could be downloaded. Check your internet connection. Last errors: " + "; ".join(errors[-3:]))


# ----------------------------------------------------------------------------- chat


def chat_stream(host: str, model: str, messages: list, options=None):
    """Yield reply text pieces as Ollama generates them."""
    body = {"model": model, "messages": messages, "stream": True}
    if options:
        body["options"] = options
    req = urllib.request.Request(host + "/api/chat", method="POST", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json", "User-Agent": "mega-ai/" + VERSION})
    try:
        with urllib.request.urlopen(req, timeout=900) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line:
                    continue
                try:
                    msg = json.loads(line)
                except ValueError:
                    continue
                if msg.get("error"):
                    raise RuntimeError(str(msg["error"])[:300])
                piece = (msg.get("message") or {}).get("content") or ""
                if piece:
                    yield piece
                if msg.get("done"):
                    break
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"Ollama HTTP {e.code}: {e.read().decode('utf-8', 'replace')[:200]}")


def chat_once(host: str, model: str, messages: list, options=None) -> str:
    body = {"model": model, "messages": messages, "stream": False}
    if options:
        body["options"] = options
    status, data = http("POST", host + "/api/chat", body, timeout=900)
    if status != 200 or not isinstance(data, dict):
        raise RuntimeError(f"Ollama HTTP {status}: {str(data)[:200]}")
    return (data.get("message") or {}).get("content") or ""


def html_to_text(html: str) -> str:
    """Readable text from a web page: drop scripts/styles/tags, turn block ends into newlines, unescape entities."""
    import html as _html
    s = re.sub(r"(?is)<(script|style|noscript|svg)[^>]*>.*?</\1>", " ", html or "")
    s = re.sub(r"(?is)<!--.*?-->", " ", s)
    s = re.sub(r"(?i)<(br|/p|/div|/li|/h[1-6]|/tr)[^>]*>", "\n", s)
    s = re.sub(r"(?s)<[^>]+>", " ", s)
    s = _html.unescape(s)
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r"\n\s*\n+", "\n\n", s)
    return s.strip()


def fetch_page(url: str, timeout: float = 15, cap: int = 8000) -> str:
    """Download a web page (http/https) and return its readable text, capped."""
    if not re.match(r"^https?://", (url or "").strip(), re.I):
        raise ValueError("URL must start with http:// or https://")
    req = urllib.request.Request(url.strip(), headers={"User-Agent": "Mozilla/5.0 (mega-ai/" + VERSION + ")"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read(2_000_000).decode("utf-8", "replace")
        ctype = (r.headers.get("Content-Type") or "").lower()
    text = html_to_text(raw) if ("html" in ctype or "<html" in raw[:500].lower()) else raw
    return text[:cap]


def parse_facts(text: str, limit: int = 8) -> list:
    """Durable facts from a model reply (lines starting with -, * or a bullet): cleaned, unique, capped."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"^\s*[-*\u2022]\s+(.{8,220})$", line.strip())
        if m:
            fact = re.sub(r"\s+", " ", m.group(1)).strip().strip('"')
            if fact and fact.lower() not in [f.lower() for f in out]:
                out.append(fact)
        if len(out) >= limit:
            break
    return out


# ----------------------------------------------------------------------------- brain: memory + spreading-activation recall

STOP = set(
    "a an the and or of to in on for with is are was were be been being it its this that these those as at by from "
    "you your yours i my me mine we our ours he she they them their do does did done can could should would will "
    "not no yes if then so than too very just about into over under again more most some any all each every have has "
    "had having there here what which who whom when where why how".split()
)
SPREAD = 0.35
# Fly mushroom-body style expansion coding (Kenyon cells): each word's character trigrams hash to KENYON_K of
# KENYON_DIM sparse cells, so typos and word variants ("cloudflar") still match ("Cloudflare").
KENYON_DIM = 2048
KENYON_K = 12
CODE_WEIGHT = 1.0
CODE_MIN = 0.08
ALPHA = 0.25     # reward nudge per good/bad rating
DECAY = 0.02     # pull weights toward 1.0 on each rating
W_LO, W_HI = 0.25, 2.0
# Concept map (same as brain/assoc.py): words in a group share a "~N" token, so "gpu" matches "RTX 2060 graphics card"
# even with zero literal word overlap. Embeddings (below) go further when the embedding model is available.
CONCEPTS = [
    {"gpu", "graphics", "card", "vram", "nvidia", "rtx", "gtx", "radeon", "amd", "video"},
    {"pc", "computer", "laptop", "machine", "desktop", "workstation"},
    {"ship", "ships", "shipping", "publish", "publishes", "upload", "deploy", "release", "live", "launch"},
    {"memory", "memories", "remember", "recall", "forget", "brain", "mind"},
    {"free", "cost", "paid", "pay", "billing", "money", "price", "pricing", "dollar", "spend", "budget"},
    {"roblox", "luau", "rojo", "studio", "game", "games"},
    {"phone", "android", "mobile", "iphone", "ios"},
    {"ai", "model", "models", "llm", "ollama", "mega"},
    {"key", "keys", "secret", "secrets", "token", "api"},
    {"error", "bug", "crash", "broken", "fail", "failing", "issue", "problem"},
    {"speed", "fast", "slow", "performance", "latency", "quick", "faster"},
    {"fix", "repair", "solve", "patch", "debug"},
    {"friend", "friends", "party", "co-op", "multiplayer", "team"},
    {"shop", "store", "buy", "purchase", "sell", "coins", "robux"},
]
_WORD_CONCEPT: dict = {}
for _ci, _grp in enumerate(CONCEPTS):
    for _w in _grp:
        _WORD_CONCEPT.setdefault(_w, []).append(_ci)
CONCEPT_WEIGHT = 0.6


def concept_tokens(tokens) -> set:
    return {f"~{c}" for t in tokens for c in _WORD_CONCEPT.get(t, ())}


SMALL_MEMORY_ITEMS = 16
SMALL_MEMORY_CHARS = 3500


@lru_cache(maxsize=4096)
def _tokenize_cached(text: str) -> tuple:
    # Two-letter words stay ("pc", "ai", "os"): dropping them made "what is my PC's GPU" miss the PC fact.
    return tuple(w for w in re.findall(r"[a-z0-9_]+", (text or "").lower())
                 if len(w) > 1 and w not in STOP and not w.isdigit())


def tokenize(text: str) -> tuple:
    return _tokenize_cached(text or "")


def fact_key(item: str) -> str:
    s = re.sub(r"^\s*[-*]\s+", "", (item or "").strip())
    s = re.sub(r"^\d{4}-\d{2}-\d{2}:\s*", "", s)
    return re.sub(r"\s+", " ", s).strip().lower()


@lru_cache(maxsize=4096)
def _kenyon_cached(text: str) -> frozenset:
    import hashlib
    cells = set()
    for w in re.findall(r"[a-z0-9]+", (text or "").lower()):
        grams = [w] if len(w) <= 3 else [w[i:i + 3] for i in range(len(w) - 2)]
        for g in grams:
            h = hashlib.sha256(g.encode("utf-8")).digest()
            for j in range(KENYON_K):
                cells.add(int.from_bytes(h[4 * j:4 * j + 4], "big") % KENYON_DIM)
    return frozenset(cells)


def kenyon_code(text: str) -> frozenset:
    return _kenyon_cached(text or "")


def code_similarity(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def load_items(text: str) -> list:
    items = []
    for line in (text or "").splitlines():
        s = line.strip()
        if s[:2] in ("- ", "* ") and len(s) > 3:
            items.append(s[2:].strip())
    return items


def recall(query: str, items: list, k: int = 6, weights: dict | None = None) -> list:
    """Recall = spreading activation over words + sparse Kenyon-code similarity (typo tolerant), times reward weight."""
    if not items:
        return []
    q_words = tokenize(query)
    q_concepts = concept_tokens(q_words)
    q = set(q_words) | q_concepts
    q_code = kenyon_code(query)
    if not q and not q_code:
        return []
    item_words = []
    for it in items:
        toks = tokenize(it)
        item_words.append(set(toks) | concept_tokens(toks))
    word_mems: dict = {}
    for i, ws in enumerate(item_words):
        for w in ws:
            word_mems.setdefault(w, []).append(i)
    act = {w: 1.0 for w in q_words}
    for c in q_concepts:
        act[c] = CONCEPT_WEIGHT
    for w in q_words:
        for i in word_mems.get(w, []):
            spread = SPREAD / max(1.0, len(item_words[i]) ** 0.5)
            for w2 in item_words[i]:
                if w2 not in act:
                    act[w2] = spread
    scores = {}
    for i, ws in enumerate(item_words):
        s = sum(act.get(w, 0.0) for w in ws)
        if q_code:
            code = code_similarity(q_code, kenyon_code(items[i]))
            if code >= CODE_MIN:
                s += CODE_WEIGHT * code
        if s <= 0:
            continue
        s *= 1.0 + 0.02 * (i / max(1, len(items) - 1 or 1))
        if weights:
            s *= float(weights.get(fact_key(items[i]), 1.0))
        scores[i] = s
    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))[: max(0, int(k))]
    return [(items[i], round(sc, 3)) for i, sc in ranked]


def recall_text(query: str, memory_text: str, k: int = 6, weights: dict | None = None, qvec=None, vectors=None) -> str:
    items = load_items(memory_text)
    if not items:
        return ""
    hits = hybrid_recall(query, items, k=k, weights=weights, qvec=qvec, vectors=vectors) if (qvec and vectors) \
        else recall(query, items, k=k, weights=weights)
    if len(items) <= SMALL_MEMORY_ITEMS and len(memory_text) <= SMALL_MEMORY_CHARS:
        ranked = [m for m, _ in hits]  # small memory fits whole: relevant first, then the rest
        return "\n".join(f"- {m}" for m in ranked + [it for it in items if it not in ranked])
    return "\n".join(f"- {m}" for m, _ in hits)


# ----------------------------------------------------------------------------- semantic memory (local embeddings) + repo RAG

EMBED_FALLBACKS = ["qwen3-embedding:0.6b", "embeddinggemma-2", "nomic-embed-text"]
EMBED_WEIGHT = 2.0
EMBED_COS_MIN = 0.35
RAG_COS_MIN = 0.42
# Qwen3-Embedding (and similar models) retrieve better when the QUERY carries a short task instruction; documents
# and memory facts stay plain. Tested on this repo: "shop button" went from default.project.json to ShopUi/ShopButton.
MEM_INSTRUCT = "Instruct: Given a question about the owner and their projects, retrieve the facts that answer it\nQuery: "
RAG_INSTRUCT = "Instruct: Given a question about a Roblox game codebase, retrieve the code or docs that answer it\nQuery: "
IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
IMAGE_MAX_MB = 20


def cosine(a, b) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    return dot / (na * nb) if na and nb else 0.0


def embed_texts(host: str, model: str, texts: list, timeout: float = 180) -> list:
    """Embed a list of texts with Ollama (/api/embed). Returns one vector per text."""
    if not texts:
        return []
    status, data = http("POST", host + "/api/embed", {"model": model, "input": list(texts)}, timeout=timeout)
    if status != 200 or not isinstance(data, dict) or not isinstance(data.get("embeddings"), list):
        raise RuntimeError(f"embed HTTP {status}: {str(data)[:160]}")
    return data["embeddings"]


def embed_batches(host: str, model: str, texts: list, batch: int = 32) -> list:
    out = []
    for i in range(0, len(texts), batch):
        out.extend(embed_texts(host, model, texts[i:i + batch]))
    return out


def ensure_embed_model(host: str, preferred: str = ""):
    """Find/pull a small local embedding model; None when none can be used (embeddings are optional)."""
    wanted = preferred or os.environ.get("MEGA_EMBED_MODEL") or EMBED_FALLBACKS[0]
    try:
        return ensure_model(host, wanted, fallbacks=EMBED_FALLBACKS)
    except SystemExit:
        return None


def embed_cache_path() -> Path:
    return home_dir() / "embeddings.json"


def repo_index_path() -> Path:
    return home_dir() / "repo_index.json"


def read_json_file(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def write_json_file(path, data) -> None:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    tmp.write_text(json.dumps(data), encoding="utf-8")
    os.replace(tmp, p)


def update_memory_embeddings(host: str, model: str, memory_text: str, cache=None) -> dict:
    """Embed memory facts that are new, drop vectors for facts that were forgotten, save the cache."""
    facts = load_items(memory_text)
    cache = cache if isinstance(cache, dict) else {}
    if cache.get("model") != model:
        cache = {"model": model, "vectors": {}}
    keys = {fact_key(f) for f in facts}
    vecs = {k: v for k, v in (cache.get("vectors") or {}).items() if k in keys}
    missing = [f for f in facts if fact_key(f) not in vecs]
    if missing:
        for f, v in zip(missing, embed_batches(host, model, missing)):
            vecs[fact_key(f)] = v
    cache = {"model": model, "vectors": vecs}
    write_json_file(embed_cache_path(), cache)
    return cache


def hybrid_recall(query: str, items: list, k: int = 6, weights: dict | None = None, qvec=None, vectors=None,
                  embed_weight: float = EMBED_WEIGHT, cos_min: float = EMBED_COS_MIN) -> list:
    """Lexical + Kenyon + concept recall, plus embedding cosine similarity (semantic matches) when available."""
    if not items:
        return []
    base = {m: s for m, s in recall(query, items, k=len(items), weights=weights)}
    out = []
    for it in items:
        s = base.get(it, 0.0)
        if qvec and vectors:
            v = (vectors or {}).get(fact_key(it))
            if v:
                c = cosine(qvec, v)
                if c >= cos_min:
                    s += embed_weight * c
        if s > 0:
            out.append((it, s))
    out.sort(key=lambda kv: (-kv[1], kv[0]))
    return [(m, round(s, 3)) for m, s in out[: max(0, int(k))]]


def chunk_text(text: str, max_chars: int = 1500, max_lines: int = 45) -> list:
    chunks, cur, size = [], [], 0
    for ln in (text or "").splitlines():
        if cur and (size + len(ln) > max_chars or len(cur) >= max_lines):
            chunks.append("\n".join(cur))
            cur, size = [], 0
        cur.append(ln)
        size += len(ln) + 1
    if cur:
        chunks.append("\n".join(cur))
    return [c for c in chunks if c.strip()]


def repo_source_files(repo) -> list:
    """Latest version of each game + key docs: what /index embeds for semantic code search."""
    files, seen = [], set()
    root = Path(repo)
    for g in roblox_games(repo):
        latest = g.get("latest_version")
        if not latest:
            continue
        vdir = root / "Roblox_Games" / g["name"] / f"{g['name']}V_{latest}"
        if vdir.is_dir():
            for p in sorted(vdir.rglob("*")):
                try:
                    if p.is_file() and p.suffix.lower() in (".luau", ".lua", ".md", ".json", ".toml", ".txt") \
                            and p.stat().st_size < 200_000:
                        files.append(p)
                except OSError:
                    continue
    for extra in ("HOW_IT_WORKS.md", "STATUS.md", "START_HERE.md", "docs/AI_GAME_BUILDER_GUIDE.md"):
        p = root / extra
        if p.is_file():
            files.append(p)
    out = []
    for p in files:
        key = str(p.resolve()).lower()
        if key not in seen:
            seen.add(key)
            out.append(p)
    return out


def build_repo_index(repo, host: str, model: str, log=say) -> dict:
    """Embed the repo's latest game code + key docs into ~/.mega_ai/repo_index.json for semantic search."""
    files = repo_source_files(repo)
    root = Path(repo)
    chunks = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        rel = str(p.relative_to(root)).replace("\\", "/")
        for ch in chunk_text(text):
            chunks.append({"path": rel, "text": ch})
    if not chunks:
        return {"model": model, "files": 0, "chunks": []}
    log(f"Embedding {len(chunks)} chunks from {len(files)} files (one time, cached)...")
    vecs = embed_batches(host, model, [c["path"] + "\n" + c["text"] for c in chunks])
    for c, v in zip(chunks, vecs):
        c["vec"] = v
    idx = {"model": model, "built": datetime.now().strftime("%Y-%m-%d %H:%M"), "files": len(files), "chunks": chunks}
    write_json_file(repo_index_path(), idx)
    return idx


def repo_search(qvec, chunks: list, k: int = 3, cos_min: float = RAG_COS_MIN) -> list:
    if not qvec or not chunks:
        return []
    scored = [(c, cosine(qvec, c.get("vec") or [])) for c in chunks if c.get("vec")]
    scored = [(c, s) for c, s in scored if s >= cos_min]
    scored.sort(key=lambda cs: -cs[1])
    return scored[:k]


def load_image(path: str) -> str:
    """Read an image file and return base64 for Ollama's message 'images' field."""
    import base64
    p = Path(path).expanduser()
    if p.suffix.lower() not in IMAGE_EXTS:
        raise ValueError("image must be one of: " + ", ".join(IMAGE_EXTS))
    if not p.is_file():
        raise ValueError("file not found: " + str(p))
    size = p.stat().st_size
    if size > IMAGE_MAX_MB * 1024 * 1024:
        raise ValueError(f"image is too large ({size // (1024 * 1024)} MB; max {IMAGE_MAX_MB} MB)")
    return base64.b64encode(p.read_bytes()).decode("ascii")


def attach_images(state: dict, path: str) -> int:
    """Attach an image to the next message. Returns the image size in bytes."""
    p = Path(path).expanduser()
    data = load_image(str(p))
    state.setdefault("images", []).append(data)
    state.setdefault("image_names", []).append(p.name)
    return len(data) * 3 // 4


def update_heading(heading: dict, text: str, decay: float = 0.6, keep: int = 24) -> dict:
    """Central-complex style heading: a decaying topic vector carried across turns, so follow-ups like
    'how do I ship it?' still recall the right memories from the previous topic."""
    h = {w: v * decay for w, v in (heading or {}).items() if v * decay > 0.05}
    for w in tokenize(text):
        h[w] = h.get(w, 0.0) + 1.0
    return dict(sorted(h.items(), key=lambda kv: -kv[1])[:keep])


def reward_path() -> Path:
    return home_dir() / "reward.json"


def load_weights(path=None) -> dict:
    try:
        d = json.loads(Path(path or reward_path()).read_text(encoding="utf-8"))
        return {str(k): float(v) for k, v in d.items() if isinstance(v, (int, float))} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_weights(weights: dict, path=None) -> None:
    p = Path(path or reward_path())
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(dict(sorted(weights.items())), indent=1) + "\n", encoding="utf-8")


def reward_update(weights: dict, used_facts, reward: int) -> dict:
    """Dopamine-style: nudge the memories that were used, decay every weight toward 1.0, clamp [0.25, 2.0]."""
    reward = 1 if reward > 0 else (-1 if reward < 0 else 0)
    w = {k: 1.0 + (float(v) - 1.0) * (1.0 - DECAY) for k, v in (weights or {}).items()}
    for f in used_facts or []:
        k = fact_key(f)
        if k:
            w[k] = min(W_HI, max(W_LO, w.get(k, 1.0) + ALPHA * reward))
    return {k: round(v, 4) for k, v in w.items() if abs(v - 1.0) > 0.0005}


def append_memory_file(path, fact: str, now: datetime | None = None, cap: int = MEMORY_CAP) -> str:
    fact = re.sub(r"\s+", " ", (fact or "").strip())[:500]
    if not fact:
        return ""
    now = now or datetime.now(timezone.utc)
    bullet = f"- {now.strftime('%Y-%m-%d')}: {fact}"
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        lines = MEMORY_HEADER.splitlines()
    for ln in lines:
        m = re.match(r"^\s*[-*]\s+\d{4}-\d{2}-\d{2}:\s*(.*)$", ln)
        if m and m.group(1).strip().lower() == fact.lower():
            return ln.strip()
    bullets = [ln for ln in lines if ln.strip()[:2] in ("- ", "* ")] + [bullet]
    header = [ln for ln in lines if ln.strip()[:2] not in ("- ", "* ")]
    while len("\n".join(header + bullets)) > cap and len(bullets) > 1:
        bullets.pop(0)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text("\n".join(header + bullets).rstrip("\n") + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return bullet


def remove_memory_file(path, text: str) -> list:
    """Remove local memory bullets whose fact contains `text` (case-insensitive). Returns the removed lines."""
    needle = re.sub(r"\s+", " ", (text or "").strip()).lower()
    if not needle:
        return []
    path = Path(path)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    kept, removed = [], []
    for ln in lines:
        if ln.strip()[:2] in ("- ", "* ") and needle in re.sub(r"\s+", " ", ln[2:].strip()).lower():
            removed.append(ln.strip())
        else:
            kept.append(ln)
    if removed:
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text("\n".join(kept).rstrip("\n") + "\n", encoding="utf-8")
        os.replace(tmp, path)
    return removed


def save_chat(history: list) -> Path:
    """Save a conversation to ~/.mega_ai/chats/chat-<timestamp>.md and return the path."""
    d = home_dir() / "chats"
    d.mkdir(parents=True, exist_ok=True)
    path = d / ("chat-" + datetime.now().strftime("%Y%m%d-%H%M%S") + ".md")
    path.write_text("# Mega AI chat " + datetime.now().strftime("%Y-%m-%d %H:%M") + "\n\n"
                    + "\n\n".join(f"**{m['role']}**: {m['content']}" for m in history) + "\n", encoding="utf-8")
    return path


def load_memory(offline: bool = False) -> str:
    """Shared repo memory (fetched and cached) + this computer's own memory file, merged without duplicates."""
    hd = home_dir()
    hd.mkdir(parents=True, exist_ok=True)
    cache = hd / "shared_memory.md"
    if not offline:
        remote = fetch_text(PUBLIC_BASE + "/memory/MEMORY.md")
        if remote.strip():
            try:
                cache.write_text(remote, encoding="utf-8")
            except OSError:
                pass
    remote_text = cache.read_text(encoding="utf-8") if cache.exists() else ""
    local_path = hd / "memory.md"
    local_text = local_path.read_text(encoding="utf-8") if local_path.exists() else ""
    seen, bullets = set(), []
    for text in (remote_text, local_text):
        for ln in text.splitlines():
            s = ln.strip()
            if s[:2] in ("- ", "* "):
                key = re.sub(r"^\d{4}-\d{2}-\d{2}:\s*", "", s[2:].strip()).lower()
                if key not in seen:
                    seen.add(key)
                    bullets.append(s)
    return "\n".join(bullets)


def remote_system_prompt(offline: bool = False) -> str:
    hd = home_dir()
    hd.mkdir(parents=True, exist_ok=True)
    cache = hd / "system_prompt.md"
    if not offline:
        text = fetch_text(PUBLIC_BASE + "/local_ai/SYSTEM_PROMPT.md")
        if text.strip():
            try:
                cache.write_text(text, encoding="utf-8")
            except OSError:
                pass
    if cache.exists():
        try:
            return cache.read_text(encoding="utf-8").strip()
        except OSError:
            return ""
    return ""


def build_system_prompt(user_text: str, memory_text: str, extra: str = "", k: int = 8, roblox: str = "",
                        weights: dict | None = None, qvec=None, vectors=None) -> str:
    parts = [extra.strip() if (extra or "").strip() else DEFAULT_SYSTEM]
    relevant = recall_text(user_text, memory_text, k=k, weights=weights, qvec=qvec, vectors=vectors)
    if relevant:
        parts.append("What you remember about the owner and this project (most relevant first):\n" + relevant)
    if (roblox or "").strip():
        parts.append(roblox.strip())
    return "\n\n".join(parts)


def make_system_builder(memory_state: dict, state: dict, system_extra: str = "", host: str = ""):
    """One system-prompt builder shared by the terminal chat, --once and the web page.

    Uses the local embedding model when available: the query vector ranks memories semantically (hybrid recall)
    and pulls the 3 most similar code/doc chunks from the indexed repo (RAG).
    """
    def system_for(text: str, force_roblox: bool = False) -> str:
        with_skill = bool(force_roblox or state.get("roblox_always") or is_roblox_question(text, state.get("games")))
        rx = roblox_context(state.get("repo"), state.get("games") or [], with_skill)
        heading = state.get("heading") or []
        mem_query = text + (" " + " ".join(heading) if heading else "")  # heading keeps follow-ups on topic
        qvec, qvec_rag = None, None
        em = state.get("embed_model")
        if em and host:
            try:
                vs = embed_texts(host, em, [MEM_INSTRUCT + mem_query, RAG_INSTRUCT + mem_query])
                qvec, qvec_rag = vs[0], vs[1]
            except Exception:  # noqa: BLE001 - embeddings are optional; lexical recall still works
                qvec, qvec_rag = None, None
        vectors = (state.get("embed_cache") or {}).get("vectors")
        prompt = build_system_prompt(mem_query, memory_state["text"], extra=system_extra, roblox=rx,
                                     weights=state.get("weights"), qvec=qvec, vectors=vectors)
        idx = state.get("repo_index")
        if qvec_rag and idx and idx.get("chunks") and idx.get("model") == em:
            top = repo_search(qvec_rag, idx["chunks"], k=3)
            if top:
                prompt += ("\n\nRelevant code and docs from the owner's repo (semantic search, most similar first):\n"
                           + "\n\n".join(f"=== {c['path']} (similarity {s:.2f}) ===\n{c['text'][:1400]}" for c, s in top))
        if state.get("pinned"):
            prompt += "\n\nFiles the owner pinned for this chat:\n" + state["pinned"][-12000:]
        return prompt
    return system_for


def game_details(repo, name: str) -> str:
    """Text summary of one game: versions, live/latest, links, and the newest VERSION_NOTES.md."""
    if not repo:
        return "No Roblox repo found. Set it with /repo <path>."
    gdir = Path(repo) / "Roblox_Games" / name
    if not gdir.is_dir():
        return f"No game folder named {name}. Try /games."
    out = []
    for g in roblox_games(repo):
        if g["name"] == name:
            live = f"V_{g['live_version']}" if g.get("live_version") else "not live yet"
            out.append(f"{name}: latest V_{g.get('latest_version')} | live {live} | versions: {', '.join(g.get('versions') or [])}")
            if g.get("live_place_id"):
                out.append(f"play: https://www.roblox.com/games/{g['live_place_id']}"
                           + (f" | test: https://www.roblox.com/games/{g['test_place_id']}" if g.get("test_place_id") else ""))
            if g.get("description"):
                out.append(g["description"])
            latest = f"V_{g.get('latest_version')}"
            notes = gdir / f"{name}{latest}" / "VERSION_NOTES.md"
            if notes.is_file():
                lines = [ln for ln in notes.read_text(encoding="utf-8", errors="replace").splitlines() if ln.strip()]
                out.append(f"\nNewest notes ({notes.name}):\n" + "\n".join(lines[:18]))
            break
    return "\n".join(out) or f"Game {name} has no game.json yet."


# ----------------------------------------------------------------------------- local web chat page

WEB_HTML = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Mega AI</title>
<style>
:root{color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;font:16px/1.5 system-ui,Segoe UI,Roboto,sans-serif;background:#0e1116;color:#e6e6e6;display:flex;flex-direction:column;height:100vh}
header{padding:12px 16px;border-bottom:1px solid #232a35;display:flex;justify-content:space-between;align-items:center;gap:10px}
header b{font-size:17px}
#model{font-size:12px;color:#8b98a9}
#log{flex:1;overflow:auto;padding:16px;display:flex;flex-direction:column;gap:10px}
.msg{max-width:820px;padding:10px 14px;border-radius:12px;white-space:pre-wrap;word-wrap:break-word}
.user{align-self:flex-end;background:#1d4ed8;color:#fff}
.bot{align-self:flex-start;background:#1a212c;border:1px solid #263140}
.err{align-self:flex-start;background:#3b1218;border:1px solid #6b1c28;color:#ffb4bd}
form{display:flex;gap:8px;padding:12px;border-top:1px solid #232a35}
textarea{flex:1;resize:none;background:#141a22;color:#e6e6e6;border:1px solid #2a3442;border-radius:10px;padding:10px;font:inherit;min-height:46px;max-height:180px}
button{background:#2563eb;color:#fff;border:0;border-radius:10px;padding:0 18px;font:inherit;cursor:pointer}
button:disabled{opacity:.5;cursor:default}
small{color:#8b98a9}
</style></head><body>
<header><b>Mega AI</b><span id="model">loading...</span></header>
<div id="log"><div class="msg bot">Hi. I run on your computer, for free, with no internet needed. Ask me anything.</div></div>
<form id="f"><textarea id="q" rows="1" placeholder="Message Mega AI" autofocus></textarea><button id="send">Send</button></form>
<small style="padding:0 14px 10px">Memory: type /remember &lt;fact&gt; at the start of a message to teach me something about you.</small>
<script>
const log=document.getElementById('log'),q=document.getElementById('q'),send=document.getElementById('send'),f=document.getElementById('f');
let history=[],busy=false;
fetch('/api/status').then(r=>r.json()).then(d=>{document.getElementById('model').textContent=d.model});
function add(cls,text){const d=document.createElement('div');d.className='msg '+cls;d.textContent=text;log.appendChild(d);log.scrollTop=log.scrollHeight;return d}
q.addEventListener('input',()=>{q.style.height='auto';q.style.height=Math.min(q.scrollHeight,180)+'px'});
q.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey){e.preventDefault();f.requestSubmit()}});
f.addEventListener('submit',async e=>{
  e.preventDefault();const text=q.value.trim();if(!text||busy)return;busy=true;send.disabled=true;q.value='';q.style.height='auto';
  add('user',text);const box=add('bot','');let reply='';
  try{
    const r=await fetch('/api/chat',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({stream:true,messages:history.concat([{role:'user',content:text}])})});
    if(!r.ok){let d={};try{d=await r.json()}catch(_){}throw new Error(d.error||('HTTP '+r.status));}
    const reader=r.body.getReader(),dec=new TextDecoder();let buf='';
    for(;;){const {value,done}=await reader.read();if(done)break;buf+=dec.decode(value,{stream:true});let i;
      while((i=buf.indexOf('\n'))!==-1){const line=buf.slice(0,i).trim();buf=buf.slice(i+1);if(!line)continue;const m=JSON.parse(line);
        if(m.error)throw new Error(m.error);if(m.delta){reply+=m.delta;box.textContent=reply;log.scrollTop=log.scrollHeight;}}}
    if(!reply)throw new Error('Empty reply');
    history.push({role:'user',content:text},{role:'assistant',content:reply});history=history.slice(-24);
  }catch(err){box.className='msg err';box.textContent='Error: '+err.message}
  busy=false;send.disabled=false;q.focus();log.scrollTop=log.scrollHeight;
});
</script></body></html>"""


def make_web_server(host: str, model: str, system_builder, port: int = 8765, options=None):
    """Build (not start) the local web chat server. Returns (httpd, actual_port)."""
    state = {"model": model}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, code, body, ctype):
            data = body.encode("utf-8") if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path in ("/", "/index.html"):
                self._send(200, WEB_HTML, "text/html; charset=utf-8")
            elif self.path == "/api/status":
                self._send(200, json.dumps({"model": state["model"]}), "application/json")
            else:
                self._send(404, "not found", "text/plain")

        def do_POST(self):
            if self.path != "/api/chat":
                self._send(404, "not found", "text/plain")
                return
            try:
                n = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
                history = [{"role": m["role"], "content": str(m["content"])}
                           for m in body.get("messages", []) if isinstance(m, dict)
                           and m.get("role") in ("user", "assistant") and m.get("content")][-24:]
                last_user = next((m["content"] for m in reversed(history) if m["role"] == "user"), "")
                msgs = [{"role": "system", "content": system_builder(last_user)}] + history
                if body.get("stream"):
                    self.send_response(200)
                    self.send_header("Content-Type", "application/x-ndjson")
                    self.send_header("Cache-Control", "no-store")
                    self.end_headers()
                    try:
                        for piece in chat_stream(host, state["model"], msgs, options):
                            self.wfile.write((json.dumps({"delta": piece}) + "\n").encode("utf-8"))
                            self.wfile.flush()
                        self.wfile.write(b'{"done": true}\n')
                    except Exception as e:  # noqa: BLE001
                        self.wfile.write((json.dumps({"error": str(e)[:300]}) + "\n").encode("utf-8"))
                    return
                reply = chat_once(host, state["model"], msgs, options)
                self._send(200, json.dumps({"reply": reply}), "application/json")
            except Exception as e:  # noqa: BLE001
                self._send(500, json.dumps({"error": str(e)[:300]}), "application/json")

    httpd = ThreadingHTTPServer(("127.0.0.1", int(port)), Handler)
    return httpd, httpd.server_address[1]


def serve_web(host: str, model: str, system_builder, port: int = 8765, open_browser: bool = True, options=None) -> None:
    httpd, actual = make_web_server(host, model, system_builder, port, options)
    url = f"http://127.0.0.1:{actual}/"
    say(f"\nMega AI web chat is running at {url}  (Ctrl+C to stop)")
    if open_browser:
        try:
            webbrowser.open(url)
        except Exception:
            pass
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        say("\nStopped.")
    finally:
        httpd.server_close()


# ----------------------------------------------------------------------------- terminal chat


HELP = """Ask me anything - general questions, coding, writing, planning, or your Roblox games.
Commands:
  /help                 show this help
  /remember <fact>      save a fact to your long-term memory (used in every future chat)
  /forget <text>        remove local memory facts that contain <text>
  /memory               show your long-term memory
  /recall <query>       show which memories the brain picks for a question
  /models               list installed models
  /pull <name>          download another model (for example qwen3.8:27b)
  /model <name>         switch to another model for this chat
  /reset                forget the current conversation (memory is kept)
  /save                 save this conversation to a text file
  /brain                show brain / memory / embeddings stats
  /good                 the last answer was good: boost the memories it used (dopamine-style reward)
  /bad                  the last answer was bad: lower the memories it used
  /image <path>         attach an image (png/jpg/webp) to your next message (needs a vision model: qwen3.5:9b, gemma4, qwen3-vl)
  /web                  open the web chat page (in the background)
  /web <url>            fetch a web page and pin it into this chat (then ask about it)
  /learn                pull durable facts about you out of this chat into long-term memory
  /compact              summarize the chat so far into a short recap (keeps long chats fast)
  /exit                 quit
Roblox tools (auto-detected when a roblox-ai-starter repo is on this PC; /repo <path> to point at it):
  /index                embed the latest game code + docs for semantic search (answers pull the most relevant code)
  /games                list your Roblox games (latest/live version, play link)
  /game <name>          one game: versions, links, newest VERSION_NOTES.md
  /roblox on|off        always include the Roblox/Luau skill pack (default: only when the question is Roblox)
  /roblox <question>    ask a Roblox question with the skill pack forced on
  /read <path>          pin a repo file (e.g. a game script) into this chat's context
  /check <game> [ver]   run scripts/game_quality_check.py on a game version
  /repo [path]          show or set the roblox-ai-starter folder"""


def _banner(model: str, ram: float, vram: float, gpu_name: str, host: str) -> None:
    say("=" * 68)
    say(f" MEGA AI {VERSION} - free, private, runs on your computer")
    say(f" Model: {model}")
    hw = f" RAM {ram:.0f} GB"
    if vram > 0:
        hw += f" | {gpu_name or 'GPU'} {vram:.0f} GB"
    say(f" Machine:{hw}")
    say(f" Server: {host}")
    say("=" * 68)


def repl(host: str, model: str, memory_state: dict, options=None, offline: bool = False, system_extra: str = "",
         web_port: int = 8765, state=None) -> None:
    history: list = []
    state = state if state is not None else {"repo": find_roblox_repo(), "games": [], "roblox_always": False, "pinned": ""}
    state.setdefault("heading", [])
    state.setdefault("weights", load_weights())
    state.setdefault("last_used", [])
    state.setdefault("embed_model", None)
    state.setdefault("embed_cache", {})
    state.setdefault("repo_index", {})
    state.setdefault("images", [])
    state.setdefault("image_names", [])
    if state.get("repo") and not state.get("games"):
        state["games"] = roblox_games(state["repo"])
    system_for = make_system_builder(memory_state, state, system_extra, host=host)

    def refresh_embeddings() -> None:
        em = state.get("embed_model")
        if em:
            try:
                state["embed_cache"] = update_memory_embeddings(host, em, memory_state["text"], state.get("embed_cache"))
            except Exception:  # noqa: BLE001 - embeddings are optional
                pass

    def finish() -> None:
        if len(history) >= 2:  # auto-save the conversation, so nothing is lost
            try:
                say("Chat saved to " + str(save_chat(history)))
            except OSError:
                pass
        say("Bye.")

    say("Ask me anything (general questions, coding, writing, or your Roblox games). /help shows the commands, /exit quits.\n")
    while True:
        try:
            line = input("you> ").strip()
        except (EOFError, KeyboardInterrupt):
            say("")
            finish()
            return
        if not line:
            continue
        force_roblox = False
        if line in ("/exit", "/quit", "exit", "quit"):
            finish()
            return
        if line == "/help":
            say(HELP)
            continue
        if line == "/memory":
            say(memory_state["text"] or "(memory is empty)")
            continue
        if line.startswith("/remember "):
            fact = line[len("/remember "):].strip()
            append_memory_file(home_dir() / "memory.md", fact)
            memory_state["text"] = load_memory(offline=offline)
            refresh_embeddings()
            say("Saved to memory: " + fact)
            continue
        if line.startswith("/forget "):
            removed = remove_memory_file(home_dir() / "memory.md", line[len("/forget "):].strip())
            if removed:
                memory_state["text"] = load_memory(offline=offline)
                refresh_embeddings()
                say(f"Forgot {len(removed)} fact(s):\n" + "\n".join(removed[:10]))
            else:
                say("No local memory fact matched. (Shared facts from GitHub are read-only here.)")
            continue
        if line.startswith("/image "):
            path = line[len("/image "):].strip().strip('"')
            try:
                size = attach_images(state, path)
                say(f"Attached {Path(path).name} ({max(1, size // 1024)} KB). Ask your question about it now. "
                    "Needs a vision model (qwen3.5:9b, gemma4, qwen3-vl); text-only models will refuse.")
            except Exception as e:  # noqa: BLE001
                say("Could not attach image: " + str(e))
            continue
        if line == "/index":
            repo, em = state.get("repo"), state.get("embed_model")
            if not repo:
                say("No Roblox repo found (/repo <path>).")
                continue
            if not em:
                say("Embeddings are off (--no-embeddings) or the embedding model could not be loaded.")
                continue
            try:
                say("Indexing the latest version of each game + key docs (semantic search)...")
                idx = build_repo_index(repo, host, em, log=say)
                state["repo_index"] = idx
                say(f"Indexed {idx.get('files', 0)} files, {len(idx.get('chunks') or [])} chunks. "
                    "Relevant code/docs are now added to answers automatically.")
            except Exception as e:  # noqa: BLE001
                say("Index failed: " + str(e)[:200])
            continue
        if line.startswith("/recall "):
            query = line[len("/recall "):].strip()
            say(recall_text(query, memory_state["text"], k=8) or "(nothing relevant in memory)")
            continue
        if line == "/models":
            say("\n".join("  " + m for m in installed_models(host)) or "(none installed)")
            continue
        if line.startswith("/pull "):
            try:
                pull_model(host, line[len("/pull "):].strip())
            except Exception as e:  # noqa: BLE001
                say("Could not pull that model: " + str(e))
            continue
        if line.startswith("/model "):
            name = line[len("/model "):].strip()
            try:
                model = ensure_model(host, name)
                say("Now using " + model)
            except SystemExit as e:
                say(str(e))
            continue
        if line == "/reset":
            history = []
            state["heading"] = []
            state["last_used"] = []
            say("Conversation cleared. Memory is kept.")
            continue
        if line == "/brain":
            items = load_items(memory_state["text"])
            words = set()
            for it in items:
                words.update(tokenize(it))
            vecs = (state.get("embed_cache") or {}).get("vectors") or {}
            idx = state.get("repo_index") or {}
            say(f"Brain: {len(items)} memories, {len(words)} linked words, spreading activation {SPREAD}, "
                f"Kenyon code {KENYON_K}-of-{KENYON_DIM}, {len(state.get('weights') or {})} reward-weighted facts, "
                f"embeddings: {state.get('embed_model') or 'off'}"
                + (f" ({len(vecs)} memories embedded)" if vecs else "")
                + (f", repo index: {len(idx.get('chunks') or [])} chunks" if idx.get("chunks") else ""))
            continue
        if line in ("/good", "/bad"):
            used = state.get("last_used") or []
            if not used:
                say("Nothing to rate yet - ask something first, then /good or /bad right after the answer.")
                continue
            reward = 1 if line == "/good" else -1
            state["weights"] = reward_update(state.get("weights") or {}, used, reward)
            save_weights(state["weights"])
            say(("Noted: good answer. " if reward > 0 else "Noted: bad answer. ")
                + f"Adjusted {len(used)} memories used for the last answer; they will rank "
                + ("higher" if reward > 0 else "lower") + " next time.")
            continue
        if line == "/web":
            httpd, actual = make_web_server(host, model, lambda text: system_for(text), web_port, options)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            say(f"Web chat: http://127.0.0.1:{actual}/")
            continue
        if line == "/save":
            say("Saved to " + str(save_chat(history)))
            continue
        # ----- Roblox tools (general AI first, Roblox when you need it) -----
        if line == "/games":
            say(format_games(state.get("games") or []))
            continue
        if line.startswith("/game "):
            say(game_details(state.get("repo"), line[len("/game "):].strip()))
            continue
        if line == "/repo" or line.startswith("/repo "):
            arg = line[len("/repo"):].strip()
            if arg:
                p = Path(arg).expanduser()
                if (p / "Roblox_Games").is_dir():
                    state["repo"], state["games"] = p.resolve(), roblox_games(p.resolve())
                    say("Roblox repo set to " + str(state["repo"]) + " (" + str(len(state["games"])) + " games)")
                else:
                    say("That folder has no Roblox_Games directory: " + str(p))
            else:
                say("Roblox repo: " + (str(state.get("repo")) if state.get("repo") else "(not found - use /repo <path>)")
                    + " | Roblox mode always-on: " + ("yes" if state.get("roblox_always") else "no (auto)"))
            continue
        if line == "/roblox" or line.startswith("/roblox "):
            arg = line[len("/roblox"):].strip()
            low = arg.lower()
            if low in ("on", "off"):
                state["roblox_always"] = low == "on"
                say("Roblox/Luau skill pack: " + ("always on" if state["roblox_always"] else "auto (only for Roblox questions)"))
                continue
            if not arg:
                say("Roblox mode always-on: " + ("yes" if state.get("roblox_always") else "no (auto)")
                    + " | repo: " + str(state.get("repo") or "(not found)"))
                continue
            line = arg  # /roblox <question>: ask it with the skill pack forced on
            force_roblox = True
        if line.startswith("/read "):
            rel = line[len("/read "):].strip()
            repo = state.get("repo")
            target = Path(rel).expanduser()
            if not target.is_absolute() and repo:
                target = Path(repo) / rel
            try:
                text = target.read_text(encoding="utf-8", errors="replace")[:20000]
                state["pinned"] = (state.get("pinned", "") + f"\n\n=== {rel} ===\n" + text)[-40000:]
                say(f"Pinned {rel} ({len(text)} chars) into this chat's context.")
                say("\n".join(text.splitlines()[:8]))
            except OSError as e:
                say("Could not read " + str(target) + ": " + str(e))
            continue
        if line.startswith("/check "):
            args = line[len("/check "):].strip().split()
            repo = state.get("repo")
            if not repo or not args:
                say("Usage: /check <game> [version]   (needs the roblox-ai-starter repo; /repo <path>)")
                continue
            script = Path(repo) / "scripts" / "game_quality_check.py"
            if not script.is_file():
                say("scripts/game_quality_check.py not found in " + str(repo))
                continue
            cmd = [sys.executable, str(script), args[0]] + args[1:2]
            say("  $ " + " ".join(cmd))
            try:
                res = subprocess.run(cmd, cwd=str(repo), capture_output=True, text=True, timeout=180)
                out = (res.stdout + res.stderr).strip().splitlines()
                say("\n".join(out[-40:]) or "(no output)")
            except Exception as e:  # noqa: BLE001
                say("Check failed to run: " + str(e))
            continue
        if line.startswith("/web "):
            url = line[len("/web "):].strip()
            try:
                page = fetch_page(url)
                state["pinned"] = (state.get("pinned", "") + f"\n\n=== {url} ===\n" + page)[-40000:]
                say(f"Pinned {url} ({len(page)} chars). Now ask your question about it.")
                say("\n".join(page.splitlines()[:6]))
            except Exception as e:  # noqa: BLE001
                say("Could not fetch that page: " + str(e))
            continue
        if line == "/learn":
            if not history:
                say("Nothing to learn yet - chat a bit first, then /learn.")
                continue
            convo = "\n".join(f"{m['role']}: {m['content']}" for m in history[-12:])
            prompt = ("From this conversation, list up to 5 durable facts about the owner worth remembering in future chats "
                      "(preferences, projects, decisions, hardware, goals). Reply with one fact per line starting with '- '. "
                      "No other text. Skip small talk.\n\n" + convo[:8000])
            try:
                reply = chat_once(host, model, [{"role": "system", "content": "You extract durable facts."},
                                                {"role": "user", "content": prompt}], options)
                facts = parse_facts(reply)
            except Exception as e:  # noqa: BLE001
                say("Could not learn right now: " + str(e))
                continue
            if not facts:
                say("No durable facts found in this conversation.")
                continue
            for f in facts:
                append_memory_file(home_dir() / "memory.md", f)
            memory_state["text"] = load_memory(offline=offline)
            refresh_embeddings()
            say(f"Learned {len(facts)} fact(s) and saved them to memory:")
            for f in facts:
                say("  - " + f)
            continue
        if line == "/compact":
            if len(history) < 4:
                say("Conversation is already short.")
                continue
            convo = "\n".join(f"{m['role']}: {m['content']}" for m in history)
            try:
                summary = chat_once(host, model, [
                    {"role": "system", "content": "You summarize conversations so the same assistant can continue later."},
                    {"role": "user", "content": "Summarize this conversation in at most 8 short bullet points: decisions, facts, open tasks.\n\n" + convo[:12000]}], options)
            except Exception as e:  # noqa: BLE001
                say("Could not compact right now: " + str(e))
                continue
            history = [{"role": "user", "content": "Summary of our conversation so far:\n" + summary.strip()[:4000]},
                       {"role": "assistant", "content": "Got it - continuing from that summary."}]
            say(f"Compacted the conversation ({len(summary)} chars kept). Memory is untouched.")
            continue
        if line.startswith("/"):
            say("Unknown command. /help shows the commands.")
            continue
        state["heading"] = update_heading(state.get("heading") or {}, line)
        mem_query = line + " " + " ".join(state["heading"])
        state["last_used"] = [m for m, _ in recall(mem_query, load_items(memory_state["text"]), k=8, weights=state.get("weights"))]
        user_msg = {"role": "user", "content": line}
        if state.get("images"):  # attached with /image: sent with this message only, never stored in history
            user_msg["images"] = list(state["images"])
            state["images"], state["image_names"] = [], []
        messages = [{"role": "system", "content": system_for(line, force_roblox=force_roblox)}] + history + [user_msg]
        say("mega> ", end="")
        reply = ""
        try:
            for piece in chat_stream(host, model, messages, options):
                say(piece, end="")
                reply += piece
            say("\n")
        except Exception as e:  # noqa: BLE001
            say("\n[error] " + str(e))
            continue
        if reply.strip():
            history = (history + [{"role": "user", "content": line}, {"role": "assistant", "content": reply}])[-24:]


# ----------------------------------------------------------------------------- main


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Mega AI: your own free local AI, one file, Windows/macOS/Linux.")
    ap.add_argument("--model", default="", help="Ollama model name (default: strongest one that fits this machine)")
    ap.add_argument("--host", default=os.environ.get("OLLAMA_HOST", DEFAULT_HOST))
    ap.add_argument("--once", default="", help="ask one question, print the answer and exit")
    ap.add_argument("--web", action="store_true", help="serve a local web chat page instead of the terminal chat")
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--list", action="store_true", help="show hardware, picked model and installed models, then exit")
    ap.add_argument("--no-install", action="store_true", help="never try to install Ollama")
    ap.add_argument("--offline", action="store_true", help="do not fetch shared memory/prompt from GitHub")
    ap.add_argument("--temperature", type=float, default=0.7)
    ap.add_argument("--num-ctx", type=int, default=8192)
    ap.add_argument("--repo", default="", help="roblox-ai-starter folder for the Roblox game tools (default: auto-detect)")
    ap.add_argument("--roblox", action="store_true", help="always include the Roblox/Luau skill pack")
    ap.add_argument("--embed-model", default="", help="Ollama embedding model for semantic memory (default qwen3-embedding:0.6b)")
    ap.add_argument("--no-embeddings", action="store_true", help="disable local embeddings (lexical recall only)")
    ap.add_argument("--image", action="append", default=[], help="attach an image to --once (repeatable)")
    a = ap.parse_args(argv)
    host = normalize_host(a.host)
    options = {"temperature": a.temperature, "num_ctx": a.num_ctx}

    ram = total_ram_gb()
    gpu_name, vram = gpu_info()
    apple = sys.platform == "darwin" and platform.machine().lower() in ("arm64", "aarch64")
    picked = a.model or pick_model(ram, vram, apple)

    if a.list:
        say(f"Machine: RAM {ram:.1f} GB, {gpu_name or 'no NVIDIA GPU'} {vram:.1f} GB, {platform.system()} {platform.machine()}")
        say(f"Picked model: {picked}")
        say(f"Embedding model: {a.embed_model or os.environ.get('MEGA_EMBED_MODEL') or EMBED_FALLBACKS[0]}")
        ollama = find_ollama()
        say(f"Ollama: {ollama or 'not installed'}")
        if server_up(host):
            say("Installed models: " + (", ".join(installed_models(host)) or "(none)"))
        else:
            say("Installed models: (Ollama server is not running)")
        return 0

    ollama = find_ollama()
    if not ollama:
        if a.no_install:
            raise SystemExit("Ollama is not installed. Install it from https://ollama.com/download and run again.")
        ollama = install_ollama()
    ensure_server(host, ollama)
    model = ensure_model(host, picked)
    _banner(model, ram, vram, gpu_name, host)

    memory_state = {"text": load_memory(offline=a.offline)}
    system_extra = remote_system_prompt(offline=a.offline)
    repo = Path(a.repo).expanduser() if a.repo else find_roblox_repo()
    if repo and not (repo / "Roblox_Games").is_dir():
        repo = None
    state = {"repo": repo, "games": roblox_games(repo) if repo else [], "roblox_always": bool(a.roblox), "pinned": "",
             "heading": [], "weights": load_weights(), "last_used": [], "embed_model": None, "embed_cache": {},
             "repo_index": {}, "images": [], "image_names": []}
    if not a.no_embeddings:
        try:
            state["embed_model"] = ensure_embed_model(host, a.embed_model)
        except Exception as e:  # noqa: BLE001
            say(" Embedding model unavailable (" + str(e)[:100] + "); lexical recall only.")
    if state["embed_model"]:
        try:
            state["embed_cache"] = update_memory_embeddings(host, state["embed_model"], memory_state["text"],
                                                            read_json_file(embed_cache_path(), {}))
            idx = read_json_file(repo_index_path(), {})
            if isinstance(idx, dict) and idx.get("model") == state["embed_model"]:
                state["repo_index"] = idx
            nvec = len((state["embed_cache"] or {}).get("vectors") or {})
            say(f" Embeddings: {state['embed_model']} ({nvec} memories"
                + (f", repo index {len(state['repo_index'].get('chunks') or [])} chunks" if state["repo_index"] else "")
                + "; /index builds or refreshes the repo index)")
        except Exception as e:  # noqa: BLE001
            say(" Embeddings skipped (" + str(e)[:100] + "); lexical recall only.")
            state["embed_model"] = None
    system_for = make_system_builder(memory_state, state, system_extra, host=host)
    if repo:
        say(f" Roblox repo: {repo} ({len(state['games'])} games; /games to list, /roblox on to force the Luau skill pack)")

    if a.once:
        user_msg = {"role": "user", "content": a.once}
        if a.image:
            try:
                user_msg["images"] = [load_image(p) for p in a.image]
            except Exception as e:  # noqa: BLE001
                say("[error] " + str(e))
                return 1
        msgs = [{"role": "system", "content": system_for(a.once)}, user_msg]
        try:
            say(chat_once(host, model, msgs, options))
        except Exception as e:  # noqa: BLE001
            say("[error] " + str(e))
            return 1
        return 0
    if a.web:
        serve_web(host, model, system_for, a.port, open_browser=not a.no_browser, options=options)
        return 0
    repl(host, model, memory_state, options=options, offline=a.offline, system_extra=system_extra, web_port=a.port,
         state=state)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        say("\nBye.")
        sys.exit(0)
