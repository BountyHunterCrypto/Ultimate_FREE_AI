// Free OpenRouter models only (20 RPM, 50 requests/day, no credits bought). Every id must end in ":free".
const MODELS = [
  "z-ai/glm-5.3:free",
  "nvidia/nemotron-3-ultra-550b-a55b:free",
  "nvidia/nemotron-3.5-lightning:free",
];
const OPENROUTER_URL = "https://openrouter.ai/api/v1/chat/completions";
const RATE_LIMIT = 60;
const RATE_WINDOW_SECONDS = 3600;
const MEMORY_CAP = 40;
const SESSION_ID_PATTERN = /^[A-Za-z0-9-]{8,64}$/;
const ALLOWED_ROLES = new Set(["user", "assistant"]);

function corsHeaders(env) {
  return {
    "Access-Control-Allow-Origin": env.ALLOWED_ORIGIN || "",
    "Access-Control-Allow-Methods": "POST, GET, OPTIONS",
    "Access-Control-Allow-Headers": "content-type, x-strict, x-admin",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
}

function json(env, status, body, extra = {}) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json", ...corsHeaders(env), ...extra },
  });
}

function safeEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || a.length !== b.length) return false;
  let diff = 0;
  for (let i = 0; i < a.length; i++) diff |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return diff === 0;
}

async function checkRateLimit(env, ip) {
  const key = `ip:${ip}`;
  const now = Math.floor(Date.now() / 1000);
  const saved = await env.MEMORY.get(key, "json");
  const state = saved && saved.reset > now ? saved : { count: 0, reset: now + RATE_WINDOW_SECONDS };
  if (state.count >= RATE_LIMIT) return { ok: false, retryAfter: state.reset - now };
  state.count += 1;
  await env.MEMORY.put(key, JSON.stringify(state), {
    expirationTtl: Math.max(60, state.reset - now),
  });
  return { ok: true };
}

async function callUpstream(env, model, messages) {
  if (!env.OPENROUTER_API_KEY) throw new Error("OPENROUTER_API_KEY is not set");
  if (!String(model).endsWith(":free")) throw new Error(`Refusing non-free model: ${model}`);
  const res = await fetch(OPENROUTER_URL, {
    method: "POST",
    headers: {
      "authorization": `Bearer ${env.OPENROUTER_API_KEY}`,
      "content-type": "application/json",
      "http-referer": env.ALLOWED_ORIGIN || "https://localhost",
      "x-title": "Private Chat",
    },
    body: JSON.stringify({ model, messages, stream: true, max_tokens: 2000 }),
  });
  if (!res.ok || !res.body) {
    const detail = await res.text().catch(() => "");
    throw new Error(`OpenRouter ${res.status} on ${model}: ${detail.slice(0, 300)}`);
  }
  return res;
}

async function readStreamText(stream) {
  const reader = stream.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  let text = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let idx;
    while ((idx = buffer.indexOf("\n")) !== -1) {
      const line = buffer.slice(0, idx).trim();
      buffer = buffer.slice(idx + 1);
      if (!line.startsWith("data:")) continue;
      const data = line.slice(5).trim();
      if (data === "[DONE]") continue;
      try {
        const delta = JSON.parse(data)?.choices?.[0]?.delta?.content;
        if (typeof delta === "string") text += delta;
      } catch {
        continue;
      }
    }
  }
  return text;
}

async function persist(env, sessionId, history, prefill, stream) {
  try {
    const text = await readStreamText(stream);
    if (!text) return;
    const stored = [...history, { role: "assistant", content: prefill + text }].slice(-MEMORY_CAP);
    await env.MEMORY.put(sessionId, JSON.stringify(stored));
  } catch (err) {
    console.error("persist failed", err);
  }
}

async function handleChat(request, env, ctx) {
  const ip = request.headers.get("cf-connecting-ip") || "unknown";
  const limit = await checkRateLimit(env, ip);
  if (!limit.ok) {
    return json(env, 429, { error: "Rate limit exceeded: 60 requests per hour.", retryAfter: limit.retryAfter }, {
      "Retry-After": String(limit.retryAfter),
    });
  }

  let body;
  try {
    body = await request.json();
  } catch {
    return json(env, 400, { error: "Body must be JSON." });
  }

  const sessionId = body?.sessionId;
  if (typeof sessionId !== "string" || !SESSION_ID_PATTERN.test(sessionId)) {
    return json(env, 400, { error: "sessionId must be 8-64 characters of letters, digits, or dashes." });
  }
  if (!Array.isArray(body?.messages)) {
    return json(env, 400, { error: "messages must be an array." });
  }
  const history = body.messages
    .filter((m) => m && ALLOWED_ROLES.has(m.role) && typeof m.content === "string")
    .map((m) => ({ role: m.role, content: m.content }));
  if (history.length === 0) {
    return json(env, 400, { error: "messages must contain at least one user or assistant message." });
  }

  const [system, prefillRaw] = await Promise.all([env.PROMPT.get("system"), env.PROMPT.get("prefill")]);
  const prefill = prefillRaw || "";
  const messages = [{ role: "system", content: system || "" }, ...history];
  if (prefill) messages.push({ role: "assistant", content: prefill });

  const strict = request.headers.get("x-strict") === "1";
  let upstream = null;
  let lastErr = null;
  for (const model of strict ? [...MODELS].reverse() : MODELS) {
    try {
      upstream = await callUpstream(env, model, messages);
      break;
    } catch (err) {
      console.error(`attempt failed on ${model}`, err);
      lastErr = err;
    }
  }
  if (!upstream) {
    return json(env, 500, { error: String(lastErr?.message || lastErr) });
  }

  const [toClient, toMemory] = upstream.body.tee();
  ctx.waitUntil(persist(env, sessionId, history, prefill, toMemory));

  return new Response(toClient, {
    status: 200,
    headers: {
      "content-type": upstream.headers.get("content-type") || "text/event-stream",
      "cache-control": "no-cache",
      ...corsHeaders(env),
    },
  });
}

async function handleDebug(request, env) {
  if (!env.ADMIN_SECRET || !safeEqual(request.headers.get("x-admin") || "", env.ADMIN_SECRET)) {
    return json(env, 401, { error: "Unauthorized." });
  }
  const meta = await env.PROMPT.get("meta");
  if (meta === null) return json(env, 404, { error: "No meta published yet." });
  return new Response(meta, {
    status: 200,
    headers: { "content-type": "application/json", ...corsHeaders(env) },
  });
}

export default {
  async fetch(request, env, ctx) {
    if (request.method === "OPTIONS") {
      return new Response(null, { status: 204, headers: corsHeaders(env) });
    }
    const { pathname } = new URL(request.url);
    try {
      if (pathname === "/chat" && request.method === "POST") return await handleChat(request, env, ctx);
      if (pathname === "/health" && request.method === "GET") return json(env, 200, { ok: true });
      if (pathname === "/debug" && request.method === "GET") return await handleDebug(request, env);
      return json(env, 404, { error: "Not found." });
    } catch (err) {
      return json(env, 500, { error: String(err?.message || err) });
    }
  },
};
