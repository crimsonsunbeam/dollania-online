const http = require("node:http");

const PORT = Number(process.env.PORT || 3000);
const BRIDGE_SECRET = process.env.BRIDGE_SECRET;
const VK_ACCESS_TOKEN = process.env.VK_ACCESS_TOKEN;
const VK_API_VERSION = process.env.VK_API_VERSION || "5.199";

function send(res, status, data) {
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store"
  });
  res.end(JSON.stringify(data));
}

function readJson(req) {
  return new Promise((resolve, reject) => {
    let body = "";
    req.on("data", chunk => {
      body += chunk;
      if (body.length > 32_000) {
        reject(new Error("Request body too large"));
        req.destroy();
      }
    });
    req.on("end", () => {
      try { resolve(JSON.parse(body || "{}")); }
      catch { reject(new Error("Invalid JSON")); }
    });
    req.on("error", reject);
  });
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://localhost");

  if (req.method === "GET" && url.pathname === "/health") {
    return send(res, 200, { ok: true, service: "vk-bridge" });
  }

  if (req.method !== "POST" || url.pathname !== "/vk/post") {
    return send(res, 404, { error: "Not found" });
  }

  if (!BRIDGE_SECRET || !VK_ACCESS_TOKEN) {
    return send(res, 503, { error: "Service is not configured" });
  }

  if (req.headers.authorization !== `Bearer ${BRIDGE_SECRET}`) {
    return send(res, 401, { error: "Unauthorized" });
  }

  try {
    const body = await readJson(req);
    const message = typeof body.message === "string" ? body.message.trim() : "";

    if (!message || message.length > 15000) {
      return send(res, 400, { error: "message must contain 1–15000 characters" });
    }

    const params = new URLSearchParams({
      access_token: VK_ACCESS_TOKEN,
      v: VK_API_VERSION,
      message
    });

    const vkResponse = await fetch("https://api.vk.com/method/wall.post", {
      method: "POST",
      headers: { "content-type": "application/x-www-form-urlencoded" },
      body: params
    });

    const result = await vkResponse.json();

    if (result.error) {
      return send(res, 502, {
        error: "VK API rejected the request",
        vk_error_code: result.error.error_code,
        vk_error_message: result.error.error_msg
      });
    }

    return send(res, 200, {
      ok: true,
      post_id: result.response?.post_id ?? null
    });
  } catch (error) {
    return send(res, 400, { error: error.message || "Request failed" });
  }
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`VK bridge listening on port ${PORT}`);
});