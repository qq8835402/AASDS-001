"""Local Web Commander UI for batch importing cards, Feishu alerts, and log copy."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import threading

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.feishu_notifier import load_feishu_webhook, save_feishu_webhook, send_feishu_text
QUEUE_DIR = ROOT / "queue"
DONE_DIR = QUEUE_DIR / "done"
FAILED_DIR = QUEUE_DIR / "failed"

REPORT_FILE = ROOT / ".aasds" / "last_battle_report.txt"


def load_saved_logs() -> list[str]:
    if REPORT_FILE.exists():
        txt = REPORT_FILE.read_text(encoding="utf-8", errors="replace").strip()
        if txt:
            return [txt + "\n"]
    return ["[就绪] 自动化研发指挥官已上线，请导入《需求冻结卡》后点击发车。\n"]


def append_log(line: str, reset: bool = False) -> None:
    (ROOT / ".aasds").mkdir(parents=True, exist_ok=True)
    with LOCK:
        if reset:
            STATE["logs"] = [line]
            REPORT_FILE.write_text(line, encoding="utf-8")
        else:
            STATE["logs"].append(line)
            with REPORT_FILE.open("a", encoding="utf-8") as f:
                f.write(line)

LOCK = threading.RLock()
STATE = {"running": False, "logs": load_saved_logs()}


def ensure_dirs() -> None:
    for d in (QUEUE_DIR, DONE_DIR, FAILED_DIR):
        d.mkdir(parents=True, exist_ok=True)


def split_and_save_cards(raw_text: str) -> list[str]:
    ensure_dirs()
    if "===CARD_SPLIT===" in raw_text:
        parts = [p.strip() for p in raw_text.split("===CARD_SPLIT===") if "【需求冻结卡】" in p]
    else:
        parts = [p.strip() for p in re.split(r"(?=【需求冻结卡】)", raw_text) if "【需求冻结卡】" in p]
    if not parts:
        raise ValueError("未检测到有效卡片内容，请确认粘贴文本中包含【需求冻结卡】")
    existing = sorted(p.name for p in QUEUE_DIR.glob("*.md") if p.name != "README.md")
    next_idx = 1
    for name in existing:
        m = re.match(r"^(\d+)_", name)
        if m:
            next_idx = max(next_idx, int(m.group(1)) + 1)
    saved = []
    for card in parts:
        m_mod = re.search(r"scripts/([a-zA-Z0-9_]+)\.py", card)
        slug = m_mod.group(1) if m_mod else f"module_{next_idx}"
        fname = f"{next_idx:02d}_{slug}.md"
        (QUEUE_DIR / fname).write_text(card + "\n", encoding="utf-8")
        saved.append(fname)
        next_idx += 1
    return saved


def notify_run_finished(exit_code: int) -> None:
    if not load_feishu_webhook():
        return
    done_list = sorted(p.name for p in DONE_DIR.glob("*.md"))
    fail_list = sorted(p.name for p in FAILED_DIR.glob("*.md"))
    msg = (
        f"【AASDS-001 无人值守流水线战报】\n"
        f"运行状态：已完成 (退出码: {exit_code})\n"
        f"✅ 已质检入库 ({len(done_list)} 个)：{', '.join(done_list) if done_list else '无'}\n"
        f"⚠️ 隔离待排查 ({len(fail_list)} 个)：{', '.join(fail_list) if fail_list else '无'}\n"
        f"请回电脑端点击【一键复制完整战报】查看详细审计日志。"
    )
    ok, info = send_feishu_text(msg)
    append_log(f">>> [飞书通知] {'已推送至飞书群' if ok else '推送失败: ' + info}\n")


def run_pipeline_worker() -> None:
    with LOCK:
        if STATE["running"]:
            return
        STATE["running"] = True
        append_log(">>> [启动] 正在唤醒无人值守批量研发总控 (batch_runner.py)...\n", reset=True)
    exit_code = -1
    try:
        env = os.environ.copy()
        env["PYTHONPATH"] = str(ROOT)
        env["PYTHONUTF8"] = "1"
        proc = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "scripts" / "batch_runner.py")],
            cwd=str(ROOT),
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        assert proc.stdout is not None
        for line in proc.stdout:
            append_log(line)
        exit_code = proc.wait()
        append_log(f"\n>>> [结束] 本轮流水线执行完毕 (退出码: {exit_code})。\n")
    except Exception as exc:
        append_log(f"\n>>> [异常] 执行出错: {exc}\n")
    finally:
        with LOCK:
            STATE["running"] = False
        notify_run_finished(exit_code)


HTML_PAGE = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>自动化研发指挥官</title>
<style>
body{font-family:-apple-system,"Microsoft YaHei",sans-serif;background:#f4f6f9;margin:0;padding:24px;color:#1f2937}
.wrap{max-width:1120px;margin:0 auto;display:grid;gap:18px}
.header{background:#111827;color:#fff;padding:18px 24px;border-radius:12px;display:flex;justify-content:space-between;align-items:center}
.header h1{margin:0;font-size:20px}.badge{background:#10b981;padding:4px 12px;border-radius:999px;font-size:13px;font-weight:600}
.grid{display:grid;grid-template-columns:1.15fr 0.85fr;gap:18px}
.card{background:#fff;border-radius:12px;padding:18px;box-shadow:0 1px 4px rgba(0,0,0,.06);min-width:0}
.card-head{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px;gap:10px}
h2{margin:0 0 12px;font-size:16px}.card-head h2{margin:0}
textarea{width:100%;height:230px;box-sizing:border-box;border:1px solid #d1d5db;border-radius:8px;padding:12px;font-size:13px;line-height:1.5;resize:vertical}
input[type=text]{flex:1;border:1px solid #d1d5db;border-radius:8px;padding:8px 12px;font-size:13px}
.btns{display:flex;gap:10px;margin-top:12px;align-items:center;flex-wrap:wrap}
button{border:none;border-radius:8px;padding:9px 16px;font-size:13px;font-weight:600;cursor:pointer}
.btn-import{background:#2563eb;color:#fff}.btn-start{background:#059669;color:#fff}
.btn-copy{background:#334155;color:#fff}.btn-feishu{background:#0ea5e9;color:#fff}
button:disabled{opacity:.5;cursor:not-allowed}
#tip,#ftip{margin-top:8px;font-size:13px;font-weight:600;color:#059669}
.qbox{font-size:13px;line-height:1.8}.tag{display:inline-block;padding:2px 8px;border-radius:6px;margin:2px 4px 2px 0;font-family:monospace;word-break:break-all}
.t-wait{background:#fef3c7;color:#92400e}.t-done{background:#d1fae5;color:#065f46}.t-fail{background:#fee2e2;color:#991b1b}
pre{background:#0f172a;color:#e2e8f0;padding:14px;border-radius:8px;height:300px;overflow:auto;font-size:12px;line-height:1.5;margin:0;white-space:pre-wrap;word-break:break-word}
</style></head><body><div class="wrap">
<div class="header"><h1>自动化研发指挥官 · AASDS-001</h1><span class="badge" id="status">🟢 待命就绪</span></div>
<div class="grid">
  <div class="card">
    <h2>1. 批量导入《需求冻结卡》（支持一次粘贴多个模块）</h2>
    <textarea id="raw" placeholder="直接把 GPT 输出的整段《需求冻结卡》粘贴到这里..."></textarea>
    <div class="btns">
      <button type="button" class="btn-import" onclick="importCards()">📥 自动拆单并存入队列</button>
      <button type="button" class="btn-start" id="startBtn" onclick="startRun()">🚀 启动无人值守流水线</button>
    </div>
    <div id="tip"></div>
    <hr style="border:none;border-top:1px solid #eee;margin:14px 0">
    <div style="font-size:13px;font-weight:600;margin-bottom:6px">🔔 飞书完成通知（选填，留空则不推送）</div>
    <div class="btns" style="margin-top:0">
      <input type="text" id="feishuUrl" placeholder="粘贴飞书群自定义机器人 Webhook 地址 (https://open.feishu.cn/open-apis/bot/v2/hook/...)">
      <button type="button" class="btn-feishu" onclick="saveFeishu()">💾 保存并测试推送</button>
    </div>
    <div id="ftip"></div>
  </div>
  <div class="card">
    <h2>2. 研发任务队列看板</h2>
    <div class="qbox">
      <div><strong>⏳ 待施工队列：</strong><div id="q_wait">暂无</div></div><hr style="border:none;border-top:1px solid #eee;margin:10px 0">
      <div><strong>✅ 已质检入库：</strong><div id="q_done">暂无</div></div><hr style="border:none;border-top:1px solid #eee;margin:10px 0">
      <div><strong>⚠️ 隔离待排查：</strong><div id="q_fail">暂无</div></div>
    </div>
  </div>
</div>
<div class="card">
  <div class="card-head">
    <h2>3. 无人值守施工与独立质检实时战报</h2>
    <button type="button" class="btn-copy" id="copyBtn" onclick="copyLogs()">📋 一键复制完整战报</button>
  </div>
  <pre id="logs"></pre>
</div>
</div>
<script>
let feishuLoaded=false;
async function refresh(){
  const r=await fetch('/api/status');const d=await r.json();
  document.getElementById('status').textContent=d.running?'⚡ 流水线全速运转中...':'🟢 待命就绪';
  document.getElementById('startBtn').disabled=d.running;
  if(!feishuLoaded && d.feishu_url){document.getElementById('feishuUrl').value=d.feishu_url;feishuLoaded=true;}
  const render=(arr,cls)=>arr.length?arr.map(x=>`<span class="tag ${cls}">${x}</span>`).join(''):'<span style="color:#9ca3af">暂无</span>';
  document.getElementById('q_wait').innerHTML=render(d.queue,'t-wait');
  document.getElementById('q_done').innerHTML=render(d.done,'t-done');
  document.getElementById('q_fail').innerHTML=render(d.failed,'t-fail');
  const pre=document.getElementById('logs');
  const atBottom=pre.scrollHeight-pre.scrollTop-pre.clientHeight<60;
  pre.textContent=d.logs;
  if(atBottom)pre.scrollTop=pre.scrollHeight;
}
async function importCards(){
  const tip=document.getElementById('tip');
  const txt=document.getElementById('raw').value;
  const r=await fetch('/api/import',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:txt})});
  const d=await r.json();
  if(!r.ok){tip.style.color='#dc2626';tip.textContent='❌ '+(d.error||'导入失败');return;}
  document.getElementById('raw').value='';
  tip.style.color='#059669';
  tip.textContent='✅ 已成功拆分并存入 '+d.files.length+' 个模块：'+d.files.join('、');
  refresh();
}
async function startRun(){
  const tip=document.getElementById('tip');
  await fetch('/api/start',{method:'POST'});
  tip.style.color='#059669';
  tip.textContent='🚀 无人值守流水线已启动，完成后将自动通知并生成战报！';
  refresh();
}
async function saveFeishu(){
  const ftip=document.getElementById('ftip');
  const url=document.getElementById('feishuUrl').value;
  ftip.style.color='#2563eb';ftip.textContent='正在保存并发送测试消息...';
  const r=await fetch('/api/feishu',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({url:url})});
  const d=await r.json();
  ftip.style.color=r.ok?'#059669':'#dc2626';
  ftip.textContent=(r.ok?'✅ ':'❌ ')+d.message;
}
async function copyLogs(){
  const btn=document.getElementById('copyBtn');
  const txt=document.getElementById('logs').textContent;
  try{
    await navigator.clipboard.writeText(txt);
  }catch(e){
    const ta=document.createElement('textarea');ta.value=txt;document.body.appendChild(ta);ta.select();document.execCommand('copy');document.body.removeChild(ta);
  }
  btn.textContent='✅ 已复制到剪贴板，去粘贴即可';
  setTimeout(()=>{btn.textContent='📋 一键复制完整战报';},2500);
}
setInterval(refresh,1500);refresh();
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _send(self, code: int, body: str, ctype: str = "application/json; charset=utf-8"):
        data = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/":
            self._send(200, HTML_PAGE, "text/html; charset=utf-8")
        elif self.path == "/api/status":
            ensure_dirs()
            with LOCK:
                payload = {
                    "running": STATE["running"],
                    "logs": "".join(STATE["logs"][-2000:]),
                    "queue": sorted(p.name for p in QUEUE_DIR.glob("*.md") if p.name != "README.md"),
                    "done": sorted(p.name for p in DONE_DIR.glob("*.md")),
                    "failed": sorted(p.name for p in FAILED_DIR.glob("*.md")),
                    "feishu_url": load_feishu_webhook(),
                }
            self._send(200, json.dumps(payload, ensure_ascii=False))
        else:
            self._send(404, '{"error":"not found"}')

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length).decode("utf-8") if length else "{}"
        data = json.loads(raw) if raw else {}
        if self.path == "/api/import":
            try:
                files = split_and_save_cards(data.get("text", ""))
                self._send(200, json.dumps({"files": files}, ensure_ascii=False))
            except Exception as exc:
                self._send(400, json.dumps({"error": str(exc)}, ensure_ascii=False))
        elif self.path == "/api/start":
            threading.Thread(target=run_pipeline_worker, daemon=True).start()
            self._send(200, '{"ok":true}')
        elif self.path == "/api/feishu":
            url = data.get("url", "").strip()
            save_feishu_webhook(url)
            if not url:
                self._send(200, json.dumps({"message": "已清空飞书推送配置"}, ensure_ascii=False))
                return
            ok, info = send_feishu_text("【AASDS-001 自动化研发指挥官】飞书推送通道测试成功！后续流水线跑完将自动向本群发送汇总战报。", url)
            self._send(200 if ok else 400, json.dumps({"message": info}, ensure_ascii=False))
        else:
            self._send(404, '{"error":"not found"}')


def main() -> None:
    ensure_dirs()
    (ROOT / ".aasds").mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    url = f"http://127.0.0.1:{server.server_address[1]}"
    (ROOT / ".aasds" / "web_url.txt").write_text(url, encoding="utf-8")
    print(f"自动化研发指挥官已启动: {url}")
    server.serve_forever()


if __name__ == "__main__":
    main()
