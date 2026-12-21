const http = require("node:http");
const crypto = require("node:crypto");

const PORT = Number(process.env.PORT || 3000);
const BRIDGE_SECRET = process.env.BRIDGE_SECRET;
const VK_ACCESS_TOKEN = process.env.VK_ACCESS_TOKEN;
const VK_API_VERSION = process.env.VK_API_VERSION || "5.199";
const SESSION_TTL_MS = 12 * 60 * 60 * 1000;
const sessions = new Map();

function sendJson(res, status, data, extraHeaders = {}) {
  res.writeHead(status, {
    "content-type": "application/json; charset=utf-8",
    "cache-control": "no-store",
    ...extraHeaders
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

function getCookie(req, name) {
  const cookies = (req.headers.cookie || "").split(";");
  for (const item of cookies) {
    const index = item.indexOf("=");
    if (index < 0) continue;
    if (item.slice(0, index).trim() === name) {
      return decodeURIComponent(item.slice(index + 1).trim());
    }
  }
  return "";
}

function hasSession(req) {
  const token = getCookie(req, "vk_bridge_session");
  const expiresAt = sessions.get(token);
  if (!token || !expiresAt) return false;
  if (expiresAt < Date.now()) {
    sessions.delete(token);
    return false;
  }
  return true;
}

function page(res) {
  const html = `<!doctype html>
<html lang="ru">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="theme-color" content="#111827">
  <title>VK Bridge</title>
  <style>
    *{box-sizing:border-box}
    body{margin:0;min-height:100vh;background:#0b1120;color:#e5e7eb;font:16px system-ui,-apple-system,Segoe UI,sans-serif;display:flex;align-items:center;justify-content:center;padding:20px}
    main{width:100%;max-width:620px;background:#111827;border:1px solid #263244;border-radius:20px;padding:24px;box-shadow:0 20px 60px #0005}
    h1{margin:0 0 8px;font-size:27px}
    .muted{color:#9ca3af;line-height:1.5;margin:0 0 22px}
    label{display:block;font-weight:600;margin:16px 0 8px}
    input,textarea{width:100%;border:1px solid #374151;border-radius:12px;background:#0b1120;color:#f9fafb;padding:13px 14px;font:inherit;outline:none}
    input:focus,textarea:focus{border-color:#60a5fa}
    textarea{min-height:190px;resize:vertical}
    button{width:100%;border:0;border-radius:12px;background:#2563eb;color:white;font:600 16px system-ui;padding:14px;margin-top:16px;cursor:pointer}
    button:disabled{opacity:.55;cursor:wait}
    .secondary{background:#374151}
    .row{display:flex;justify-content:space-between;align-items:center;gap:12px}
    .counter{font-size:13px;color:#9ca3af}
    #status{min-height:24px;margin-top:14px;line-height:1.45}
    .ok{color:#86efac}.error{color:#fca5a5}
    #editor{display:none}
    #logout{width:auto;margin:0;padding:9px 13px;font-size:14px}
    .top{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:16px}
    @media(max-width:480px){main{padding:19px;border-radius:16px}h1{font-size:24px}}
  </style>
</head>
<body>
<main>
  <h1>VK Bridge</h1>
  <p class="muted">Отдельная программа для публикации записей на личной странице ВКонтакте.</p>
  <section id="login">
    <label for="password">Пароль доступа</label>
    <input id="password" type="password" autocomplete="current-password" placeholder="Введи секрет доступа">
    <button id="loginBtn">Войти</button>
  </section>
  <section id="editor">
    <div class="top"><strong>Новая запись</strong><button class="secondary" id="logout">Выйти</button></div>
    <label for="message">Текст публикации</label>
    <textarea id="message" maxlength="15000" placeholder="Напиши текст, который нужно опубликовать..."></textarea>
    <div class="row"><span class="counter" id="counter">0 / 15000</span></div>
    <button id="postBtn">Опубликовать в ВКонтакте</button>
  </section>
  <div id="status" role="status" aria-live="polite"></div>
</main>
<script>
const loginBox=document.getElementById("login");
const editor=document.getElementById("editor");
const password=document.getElementById("password");
const message=document.getElementById("message");
const statusBox=document.getElementById("status");
const loginBtn=document.getElementById("loginBtn");
const postBtn=document.getElementById("postBtn");
const counter=document.getElementById("counter");
function status(text,type=""){statusBox.textContent=text;statusBox.className=type}
function showEditor(){loginBox.style.display="none";editor.style.display="block";status("")}
loginBtn.addEventListener("click",async()=>{
  loginBtn.disabled=true;status("Проверяю пароль...");
  try{
    const r=await fetch("/login",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({password:password.value})});
    const d=await r.json();
    if(!r.ok)throw new Error(d.error||"Не удалось войти");
    password.value="";showEditor();
  }catch(e){status(e.message,"error")}
  finally{loginBtn.disabled=false}
});
password.addEventListener("keydown",e=>{if(e.key==="Enter")loginBtn.click()});
message.addEventListener("input",()=>{counter.textContent=message.value.length+" / 15000"});
postBtn.addEventListener("click",async()=>{
  const text=message.value.trim();
  if(!text){status("Сначала напиши текст публикации.","error");return}
  if(!confirm("Опубликовать эту запись на твоей странице ВКонтакте?"))return;
  postBtn.disabled=true;status("Отправляю запись в ВКонтакте...");
  try{
    const r=await fetch("/vk/post",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({message:text})});
    const d=await r.json();
    if(!r.ok)throw new Error(d.vk_error_message||d.error||"Ошибка публикации");
    status("Запись опубликована. ID записи: "+d.post_id,"ok");
    message.value="";counter.textContent="0 / 15000";
  }catch(e){status(e.message,"error")}
  finally{postBtn.disabled=false}
});
document.getElementById("logout").addEventListener("click",async()=>{
  await fetch("/logout",{method:"POST"});editor.style.display="none";loginBox.style.display="block";status("Ты вышел из программы.");
});
</script>
</body>
</html>`;
  res.writeHead(200, {
    "content-type": "text/html; charset=utf-8",
    "cache-control": "no-store",
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer"
  });
  res.end(html);
}

const server = http.createServer(async (req, res) => {
  const url = new URL(req.url, "http://localhost");

  if (req.method === "GET" && url.pathname === "/") return page(res);

  if (req.method === "GET" && url.pathname === "/health") {
    return sendJson(res, 200, { ok: true, service: "vk-bridge" });
  }

  if (req.method === "POST" && url.pathname === "/login") {
    if (!BRIDGE_SECRET) return sendJson(res, 503, { error: "Service is not configured" });
    try {
      const body = await readJson(req);
      if (typeof body.password !== "string" || body.password !== BRIDGE_SECRET) {
        return sendJson(res, 401, { error: "Неверный пароль" });
      }
      const token = crypto.randomBytes(32).toString("hex");
      sessions.set(token, Date.now() + SESSION_TTL_MS);
      return sendJson(res, 200, { ok: true }, {
        "set-cookie": `vk_bridge_session=${token}; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=43200`
      });
    } catch (error) {
      return sendJson(res, 400, { error: error.message || "Invalid request" });
    }
  }

  if (req.method === "POST" && url.pathname === "/logout") {
    const token = getCookie(req, "vk_bridge_session");
    sessions.delete(token);
    return sendJson(res, 200, { ok: true }, {
      "set-cookie": "vk_bridge_session=; HttpOnly; Secure; SameSite=Strict; Path=/; Max-Age=0"
    });
  }

  if (req.method !== "POST" || url.pathname !== "/vk/post") {
    return sendJson(res, 404, { error: "Not found" });
  }

  if (!BRIDGE_SECRET || !VK_ACCESS_TOKEN) {
    return sendJson(res, 503, { error: "Service is not configured" });
  }

  const bearerAuthorized = req.headers.authorization === `Bearer ${BRIDGE_SECRET}`;
  if (!bearerAuthorized && !hasSession(req)) {
    return sendJson(res, 401, { error: "Unauthorized" });
  }

  try {
    const body = await readJson(req);
    const message = typeof body.message === "string" ? body.message.trim() : "";

    if (!message || message.length > 15000) {
      return sendJson(res, 400, { error: "message must contain 1–15000 characters" });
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
      return sendJson(res, 502, {
        error: "VK API rejected the request",
        vk_error_code: result.error.error_code,
        vk_error_message: result.error.error_msg
      });
    }

    return sendJson(res, 200, {
      ok: true,
      post_id: result.response?.post_id ?? null
    });
  } catch (error) {
    return sendJson(res, 400, { error: error.message || "Request failed" });
  }
});

server.listen(PORT, "0.0.0.0", () => {
  console.log(`VK Bridge listening on port ${PORT}`);
});
