// EASY-RAG frontend — vanilla JS, no framework.
// The browser keeps the BARE conversation and sends it every turn. The server uses
// your newest message as the query, retrieves the top-K chunks over the threshold,
// fills the template with them, and reports back what it retrieved and sent.

const $ = (sel) => document.querySelector(sel);
const els = {
  model: $("#model"), mode: $("#mode"), reset: $("#reset"),
  list: $("#assistant-list"), newBtn: $("#new-assistant"),
  form: $("#assistant-form"), formTitle: $("#form-title"), formError: $("#form-error"),
  fName: $("#f-name"), fSystem: $("#f-system"), fTemplate: $("#f-template"),
  fTopk: $("#f-topk"), fThreshold: $("#f-threshold"), fStrategy: $("#f-strategy"),
  fSize: $("#f-size"), fOverlap: $("#f-overlap"), fLevel: $("#f-level"),
  fDocs: $("#f-docs"), fFiles: $("#f-files"), fProgress: $("#f-progress"),
  fCancel: $("#f-cancel"), fDelete: $("#f-delete"), fSave: $("#f-save"),
  chatTitle: $("#chat-title"), chatDoc: $("#chat-doc"), editBtn: $("#edit-assistant"),
  messages: $("#messages"), composer: $("#composer"), input: $("#input"), send: $("#send"),
  retrievalBody: $("#retrieval tbody"), retrievalStats: $("#retrieval-stats"),
  bars: $("#bars"), usageBody: $("#usage tbody"),
  filled: $("#filled"), filledStats: $("#filled-stats"), request: $("#request"), msgcount: $("#msgcount"),
};

let config = {};
let assistants = [];
let active = null;      // the selected assistant
let editing = null;     // id of the assistant being edited, or null when creating
let history = [];       // bare OpenAI-format messages for the active assistant
let turns = [];         // [{chunks, prompt, completion, total, refused}]
let busy = false;

const renderMarkdown = (text) => DOMPurify.sanitize(marked.parse(text || ""));
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const sim = (x) => x.toFixed(3);

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  if (res.status === 204) return null;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) {
    const d = data.detail; // FastAPI validation errors come back as a list
    throw new Error(Array.isArray(d) ? d.map((x) => x.msg.replace(/^Value error, /, "")).join("; ") : d || res.statusText);
  }
  return data;
}

// ---------- assistants ----------

async function loadAssistants(selectId) {
  assistants = await api("/api/assistants");
  renderList();
  const pick = assistants.find((a) => a.id === (selectId ?? active?.id)) || assistants[0];
  if (pick) select(pick.id, pick.id === active?.id);
  else { active = null; renderChatHead(); }
}

function renderList() {
  els.list.innerHTML = assistants.length
    ? assistants.map((a) => `
      <li class="${a.id === active?.id ? "active" : ""}" data-id="${a.id}">
        <span class="a-name">${esc(a.name)}</span>
        <span class="muted">${a.documents.length
          ? `📚 ${a.documents.length} document${a.documents.length > 1 ? "s" : ""} · ${a.chunk_count} chunks`
          : "⚠️ no documents"}</span>
      </li>`).join("")
    : '<li class="muted none">No assistants yet.</li>';
}

els.list.addEventListener("click", (e) => {
  const li = e.target.closest("li[data-id]");
  if (li && !busy) select(li.dataset.id);
});

function select(id, keepChat = false) {
  active = assistants.find((a) => a.id === id) || null;
  if (!keepChat) resetChat();
  renderList();
  renderChatHead();
}

function renderChatHead() {
  els.editBtn.hidden = !active;
  if (!active) {
    els.chatTitle.textContent = "No assistant selected";
    els.chatDoc.textContent = "";
  } else {
    els.chatTitle.textContent = active.name;
    const n = active.documents.length;
    els.chatDoc.textContent = n
      ? `📚 ${n} document${n > 1 ? "s" : ""} · ${active.chunk_count} chunks · top-${active.rag.top_k} over ${active.rag.threshold.toFixed(2)}`
      : "⚠️ no documents — edit the assistant to upload some";
  }
  const ready = !!active?.documents.length;
  els.input.disabled = !ready;
  els.send.disabled = !ready || busy;
}

function renderDocs(a) {
  els.fDocs.innerHTML = (a?.documents || []).map((d) => `
    <li><a href="${esc(d.doc_url)}" target="_blank" rel="noopener">${esc(d.title)}</a>
      <span class="muted">${esc(d.filename)} · ${d.inserted} chunks · ${esc(d.chunking_strategy)} ·
      <a href="${esc(d.md_url)}" target="_blank" rel="noopener">markdown</a></span></li>`).join("")
    || '<li class="muted">No documents yet.</li>';
}

function openForm(a) {
  editing = a?.id ?? null;
  const rag = a?.rag ?? config.default_rag;
  els.formTitle.textContent = a ? `Edit “${a.name}”` : "New assistant";
  els.fName.value = a?.name ?? "";
  els.fSystem.value = a?.system_prompt ?? config.default_system_prompt ?? "";
  els.fTemplate.value = a?.prompt_template ?? config.default_template ?? "";
  els.fTopk.value = rag.top_k; els.fThreshold.value = rag.threshold;
  els.fStrategy.value = rag.strategy; els.fSize.value = rag.chunk_size;
  els.fOverlap.value = rag.chunk_overlap; els.fLevel.value = rag.heading_level;
  els.fFiles.value = ""; els.fProgress.innerHTML = "";
  renderDocs(a);
  els.fDelete.hidden = !a;
  els.formError.hidden = true;
  els.form.hidden = false;
  els.fName.focus();
}

function closeForm() { els.form.hidden = true; editing = null; }

els.newBtn.addEventListener("click", () => openForm(null));
els.editBtn.addEventListener("click", () => active && openForm(active));
els.fCancel.addEventListener("click", closeForm);

function formBody() {
  return JSON.stringify({
    name: els.fName.value, system_prompt: els.fSystem.value, prompt_template: els.fTemplate.value,
    rag: {
      top_k: Number(els.fTopk.value), threshold: Number(els.fThreshold.value),
      strategy: els.fStrategy.value, chunk_size: Number(els.fSize.value),
      chunk_overlap: Number(els.fOverlap.value), heading_level: Number(els.fLevel.value),
    },
  });
}

// Save settings, then ingest each picked file, one at a time, reporting as we go.
els.form.addEventListener("submit", async (e) => {
  e.preventDefault();
  els.formError.hidden = true;
  els.fSave.disabled = true;
  try {
    const headers = { "Content-Type": "application/json" };
    let a = editing
      ? await api(`/api/assistants/${editing}`, { method: "PUT", headers, body: formBody() })
      : await api("/api/assistants", { method: "POST", headers, body: formBody() });
    editing = a.id; // a retry edits this assistant instead of creating a duplicate
    els.formTitle.textContent = `Edit “${a.name}”`;
    els.fDelete.hidden = false;

    const files = [...els.fFiles.files];
    els.fProgress.innerHTML = "";
    for (const [i, file] of files.entries()) {
      const li = document.createElement("li");
      li.textContent = `⏳ ingesting ${file.name} (${i + 1}/${files.length})…`;
      els.fProgress.appendChild(li);
      const fd = new FormData();
      fd.append("file", file);
      try {
        const r = await api(`/api/assistants/${a.id}/documents`, { method: "POST", body: fd });
        a = r.assistant;
        li.textContent = `✓ ${file.name} → ${r.document.markdown_chars.toLocaleString()} chars of markdown → `
          + `${r.document.chunks} chunks (${r.document.chunking_strategy}) → ${r.document.inserted} inserted`
          + (r.errors.length ? ` · ${r.errors.length} failed` : "");
      } catch (err) {
        li.textContent = `✗ ${file.name}: ${err.message}`;
        li.className = "error-text";
      }
      renderDocs(a);
    }
    els.fFiles.value = "";
    const changedActive = a.id === active?.id;
    await loadAssistants(a.id);
    if (changedActive && files.length) resetChat(); // new knowledge → old turns no longer comparable
    if (!files.length) closeForm();
  } catch (err) {
    els.formError.textContent = err.message;
    els.formError.hidden = false;
    if (editing) await loadAssistants(editing).catch(() => {});
  } finally {
    els.fSave.disabled = false;
  }
});

els.fDelete.addEventListener("click", async () => {
  if (!editing || !confirm("Delete this assistant, its documents and its collection?")) return;
  await api(`/api/assistants/${editing}`, { method: "DELETE" });
  closeForm();
  active = null;
  await loadAssistants();
});

// ---------- chat window ----------

function addBubble(role, text) {
  els.messages.querySelector(".empty")?.remove();
  const div = document.createElement("div");
  div.className = `msg ${role}`;
  const body = document.createElement("div");
  body.className = "body";
  if (role === "user") body.textContent = text;
  else body.innerHTML = renderMarkdown(text);
  div.appendChild(body);
  els.messages.appendChild(div);
  scrollDown();
  return body;
}

function addReasoning(bubbleBody) {
  const det = document.createElement("details");
  det.className = "reasoning";
  det.innerHTML = "<summary>thinking…</summary><div class=\"r-body\"></div>";
  bubbleBody.parentElement.insertBefore(det, bubbleBody);
  return det.querySelector(".r-body");
}

// Provenance under the answer: which chunks were used, from which document, how similar.
function addSources(bubbleBody, retrieval, usage, refused) {
  const box = document.createElement("div");
  box.className = "sources";
  const chunkRow = (h) => `
    <li><details><summary>
      <a href="${esc(h.doc_url)}" target="_blank" rel="noopener">${esc(h.title)}</a>
      <span class="muted">· chunk ${h.chunk_number} · similarity <b>${sim(h.similarity)}</b> ·
      <a href="${esc(h.md_url)}" target="_blank" rel="noopener">md</a></span></summary>
      <pre>${esc(h.chunk)}</pre></details></li>`;
  const head = refused
    ? `🚫 <b>Refused</b>: no chunk reached the threshold ${retrieval.threshold.toFixed(2)}, so the model was not called.`
    : `📎 <b>Sources</b>: ${retrieval.kept.length} chunk${retrieval.kept.length === 1 ? "" : "s"} over ${retrieval.threshold.toFixed(2)}`;
  box.innerHTML = `<div>${head}</div>
    <ul>${(refused ? [] : retrieval.kept).map(chunkRow).join("")}</ul>
    ${retrieval.dropped.length ? `<div class="muted">${refused ? "Closest" : "Dropped"} (below threshold):</div>
      <ul class="dropped">${retrieval.dropped.map(chunkRow).join("")}</ul>` : ""}
    <div class="muted tokens">${usage
      ? `prompt_tokens <b>${usage.prompt_tokens}</b> · completion_tokens ${usage.completion_tokens} · total ${usage.total_tokens}`
      : "no LLM call · 0 tokens"}</div>`;
  bubbleBody.closest(".msg").appendChild(box);
  scrollDown();
}

function scrollDown() { els.messages.scrollTop = els.messages.scrollHeight; }

function setBusy(b) {
  busy = b;
  els.send.textContent = b ? "…" : "Send";
  renderChatHead();
}

function resetChat() {
  history = []; turns = [];
  els.messages.innerHTML = `<p class="empty">${active?.documents.length
    ? `Ask <b>${esc(active.name)}</b> about its ${active.documents.length} document${active.documents.length > 1 ? "s" : ""}: `
      + active.documents.map((d) => `<a href="${esc(d.doc_url)}" target="_blank" rel="noopener">${esc(d.title)}</a>`).join(", ") + "."
    : "Create an assistant, upload some documents, and ask questions about them."}</p>`;
  els.filled.textContent = "—"; els.filledStats.textContent = "";
  els.request.textContent = "—"; els.msgcount.textContent = "";
  els.retrievalBody.innerHTML = '<tr><td colspan="4" class="muted">—</td></tr>'; els.retrievalStats.textContent = "";
  renderUsage();
}
els.reset.addEventListener("click", resetChat);

// ---------- context view ----------

function showRetrieval(r) {
  const row = (h, kept) => `<tr class="${kept ? "" : "below"}">
    <td>${sim(h.similarity)}</td>
    <td><a href="${esc(h.doc_url)}" target="_blank" rel="noopener">${esc(h.filename)}</a></td>
    <td>${h.chunk_number}</td><td>${kept ? "→ injected" : "✗ below"}</td></tr>`;
  els.retrievalBody.innerHTML = [...r.kept.map((h) => row(h, true)), ...r.dropped.map((h) => row(h, false))].join("")
    || '<tr><td colspan="4" class="muted">nothing retrieved</td></tr>';
  els.retrievalStats.textContent = `(top-${r.top_k} · threshold ${r.threshold.toFixed(2)} · ${r.kept.length} injected)`;
}

function showRequest(payload, parts) {
  if (!payload) {
    els.filled.textContent = "— nothing sent: the question was refused before calling the model —";
    els.filledStats.textContent = ""; els.request.textContent = "—"; els.msgcount.textContent = "";
    return;
  }
  els.request.textContent = JSON.stringify(payload, null, 2);
  els.msgcount.textContent = `(${payload.messages.length} messages)`;
  els.filled.innerHTML = parts.map((p) =>
    p.kind === "template" ? esc(p.text) : `<mark class="${p.kind === "context" ? "ctx" : "usr"}">${esc(p.text)}</mark>`
  ).join("");
  const ctx = parts.find((p) => p.kind === "context")?.text ?? "";
  const total = parts.reduce((n, p) => n + p.text.length, 0);
  els.filledStats.textContent = `(${total.toLocaleString()} chars, ${Math.round((ctx.length / total) * 100)}% is retrieved chunks)`;
}

function addUsage(usage, retrieval, refused) {
  turns.push({
    chunks: retrieval.kept.length, refused,
    prompt: usage?.prompt_tokens ?? 0, completion: usage?.completion_tokens ?? 0, total: usage?.total_tokens ?? 0,
  });
  renderUsage();
}

function renderUsage() {
  els.usageBody.innerHTML = turns.map((t, i) => t.refused
    ? `<tr><td>${i + 1}</td><td>0</td><td colspan="3" class="muted">refused — no LLM call</td></tr>`
    : `<tr><td>${i + 1}</td><td>${t.chunks}</td><td><b>${t.prompt}</b></td><td>${t.completion}</td><td>${t.total}</td></tr>`
  ).join("");
  const max = Math.max(1, ...turns.map((t) => t.total));
  els.bars.innerHTML = turns.map((t, i) => `
    <div class="bar" title="turn ${i + 1}: ${t.prompt} prompt + ${t.completion} completion">
      <span class="p" style="height:${(t.prompt / max) * 100}%"></span>
      <span class="c" style="height:${(t.completion / max) * 100}%"></span>
    </div>`).join("");
}

// ---------- sending ----------

async function sendBaseline(body) {
  const data = await api(`/api/assistants/${active.id}/chat`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: history }),
  });
  showRetrieval(data.retrieval);
  showRequest(data.request, data.filled_parts);
  if (data.reasoning) addReasoning(body).textContent = data.reasoning;
  body.innerHTML = renderMarkdown(data.content);
  addSources(body, data.retrieval, data.usage, data.refused);
  addUsage(data.usage, data.retrieval, data.refused);
  return data.content;
}

// SSE over POST: EventSource only does GET, so we read the fetch body stream and parse events ourselves.
async function sendStream(body) {
  const res = await fetch(`/api/assistants/${active.id}/chat/stream`, {
    method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ messages: history }),
  });
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || res.statusText);

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "", text = "", thinking = "", thinkingEl = null, retrieval = null;

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let sep;
    while ((sep = buffer.indexOf("\n\n")) !== -1) {
      const raw = buffer.slice(0, sep);
      buffer = buffer.slice(sep + 2);
      let event = "message", data = "";
      for (const line of raw.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      const payload = JSON.parse(data);
      if (event === "retrieval") { retrieval = payload; showRetrieval(payload); }
      else if (event === "request") showRequest(payload.request, payload.filled_parts);
      else if (event === "reasoning") {
        thinkingEl ??= addReasoning(body);
        thinking += payload.content;
        thinkingEl.textContent = thinking;
        scrollDown();
      } else if (event === "delta") {
        text += payload.content;
        body.innerHTML = renderMarkdown(text);
        scrollDown();
      } else if (event === "done") {
        if (payload.refused) showRequest(null);
        addSources(body, retrieval, payload.usage, payload.refused);
        addUsage(payload.usage, retrieval, payload.refused);
      } else if (event === "error") throw new Error(payload.detail);
    }
  }
  if (thinkingEl) thinkingEl.closest("details").querySelector("summary").textContent = "thought for a bit";
  return text;
}

els.composer.addEventListener("submit", async (e) => {
  e.preventDefault();
  const text = els.input.value.trim();
  if (busy || !text || !active?.documents.length) return;

  history.push({ role: "user", content: text }); // bare — the server adds the retrieved chunks
  addBubble("user", text);
  els.input.value = "";

  const body = addBubble("assistant", "");
  body.classList.add("typing");
  setBusy(true);
  try {
    const reply = els.mode.value === "stream" ? await sendStream(body) : await sendBaseline(body);
    history.push({ role: "assistant", content: reply });
  } catch (err) {
    history.pop(); // drop the user turn that failed so the conversation stays consistent
    body.closest(".msg").classList.add("error");
    body.textContent = `Error: ${err.message}`;
  } finally {
    body.classList.remove("typing");
    setBusy(false);
    els.input.focus();
  }
});

els.input.addEventListener("keydown", (e) => {
  if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); els.composer.requestSubmit(); }
});

// ---------- boot ----------

(async () => {
  config = await api("/api/config");
  els.model.textContent = `${config.model} · ${config.embed_model}`;
  els.fFiles.accept = config.allowed_extensions.join(",");
  await loadAssistants();
  if (!assistants.length) openForm(null);
})();
