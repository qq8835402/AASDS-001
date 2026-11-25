"use strict";
const $ = id => document.getElementById(id);
let token = "", previewVersion = "", busy = false;
function item(container, heading, body) {
  const box = document.createElement("div"); box.className = "item";
  const strong = document.createElement("strong"); strong.textContent = heading;
  box.append(strong, document.createElement("br"), document.createTextNode(body)); container.append(box); return box;
}
function clear(id, fallback) { const el = $(id); el.replaceChildren(); el.classList.remove("muted"); if (fallback) el.textContent = fallback; return el; }
function selected() {
  const names = ["sources", "photos", "ai"].flatMap(id => Array.from($(id).files, f => f.name));
  $("selected").textContent = names.length ? `已选择 ${names.length} 个文件：${names.join("、")}` : "尚未选择文件，也可直接处理已有项目。";
}
for (const id of ["sources", "photos", "ai"]) $(id).addEventListener("change", selected);
function toBase64(file) { return new Promise((resolve, reject) => { const reader = new FileReader(); reader.onload = () => resolve(reader.result.split(",")[1]); reader.onerror = () => reject(new Error("读取文件失败：" + file.name)); reader.readAsDataURL(file); }); }
async function post(path, body) {
  const response = await fetch(path, {method:"POST", headers:{"Content-Type":"application/json", "X-CSRF-Token":token}, body:JSON.stringify(body)});
  const data = await response.json(); if (!response.ok) throw new Error(data.error || "请求失败"); return data;
}
$("start").addEventListener("click", async () => {
  if (busy) return; busy = true; $("start").disabled = true; $("message").textContent = "";
  try {
    const project = $("project").value.trim(); if (!project) throw new Error("请填写项目名称。");
    const files = [];
    for (const [id,kind] of [["sources","source"],["photos","photo"],["ai","ai"]]) {
      for (const file of $(id).files) {
        if (file.size > 20*1024*1024 || !file.size) throw new Error(`${file.name} 为空或超过 20 MiB。`);
        files.push({name:file.name, kind, data:await toBase64(file)});
      }
    }
    if (files.length) { await post("/api/upload", {project,files}); for (const id of ["sources","photos","ai"]) $(id).value=""; selected(); }
    await post("/api/start", {project,title:$("title").value,subtitle:$("subtitle").value});
    await refresh();
  } catch (error) { $("message").textContent = error.message; }
  finally { busy = false; if ($("phase").dataset.running !== "true") $("start").disabled = false; }
});
async function refresh() {
  try {
    const response = await fetch("/api/state", {cache:"no-store"}); if (!response.ok) throw new Error("无法连接工作台");
    const state = await response.json(); token = state.token;
    $("phase").textContent = state.phase; $("phase").dataset.running = String(state.running);
    $("start").disabled = state.running || busy; $("version").textContent = state.version ? "版本 " + state.version : "";
    if (state.error) $("message").textContent = state.error;
    const report = state.report;
    if (!report) {
      for (const id of ["events","bound","pending","gapsCount"]) $(id).textContent="—";
      clear("gaps", "完成后显示需要补充的字段。"); clear("bindings", "完成后显示逐事件的配图情况。");
      clear("prompts", "缺图时在此生成可复制的提示词。"); clear("aiList", "尚无存档信息。");
      $("preview").classList.add("hidden"); $("preview").removeAttribute("src"); $("emptyPreview").classList.remove("hidden"); $("openPreview").classList.add("hidden"); previewVersion="";
      return;
    }
    const c = report.counts; $("events").textContent=c.events; $("bound").textContent=c.real_photo_bound; $("pending").textContent=c.ai_visual_pending; $("gapsCount").textContent=c.fields_missing_total;
    const missing = report.gaps.filter(g => g.missing_fields.length);
    const gaps = clear("gaps", missing.length ? "" : "未发现必填字段缺口。");
    for (const g of missing) item(gaps, `${g.event_id} · ${g.title}`, g.missing_fields.map(f => `${f.field}：${f.status}`).join("、"));
    const bindings = clear("bindings"); for (const e of report.events) item(bindings, `${e.event_id} · ${e.title}`, e.image ? `实拍候选：${e.image}（请人工核对）` : "缺图：矢量占位 / AI 视觉待补");
    const prompts = clear("prompts", state.prompts.length ? "" : "暂无待生成提示词。");
    for (const p of state.prompts) { const text = `${p.prompt_zh}\n反向提示：${p.negative_prompt}`; const box = item(prompts, `${p.event_id} · ${p.title}`, text); const button = document.createElement("button"); button.className="copy"; button.textContent="复制提示词"; button.addEventListener("click", async () => { try { await navigator.clipboard.writeText(text); button.textContent="已复制"; } catch (_) { button.textContent="复制失败，请手动选择文本"; } }); box.append(document.createElement("br"),button); }
    const ai = report.inputs.ai_visual_uploads || []; clear("aiList", ai.length ? `${ai.length} 个文件，仅存档未绑定：${ai.join("、")}` : "没有 AI 视觉上传。");
    if (state.preview && previewVersion !== state.version) { previewVersion=state.version; $("preview").src="/preview?v="+encodeURIComponent(state.version); $("preview").classList.remove("hidden"); $("emptyPreview").classList.add("hidden"); $("openPreview").classList.remove("hidden"); }
  } catch (error) { $("message").textContent = error.message; }
}
refresh(); setInterval(refresh, 1500);