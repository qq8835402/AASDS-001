import sys; from pathlib import Path; sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from __future__ import annotations
from datetime import date
from pathlib import Path
from scripts.hsi_daily_briefing_runner import run_hsi_briefing

HTML_TMPL = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>恒生指数（HSI）五线开花客观复盘看板</title>
<style>
  body { font-family: -apple-system, "Microsoft YaHei", sans-serif; background: #0f172a; color: #e2e8f0; margin: 0; padding: 32px; }
  .wrap { max-width: 820px; margin: 0 auto; }
  .card { background: #1e293b; border: 1px solid #334155; border-radius: 14px; padding: 24px; margin-bottom: 20px; }
  .top { display: flex; justify-content: space-between; align-items: center; }
  .badge { background: #065f46; color: #6ee7b7; padding: 6px 14px; border-radius: 999px; font-size: 13px; font-weight: 600; }
  .price { font-size: 40px; font-weight: 700; margin: 12px 0 4px; color: #f8fafc; }
  .chg { font-size: 16px; color: __CHG_COLOR__; font-weight: 600; }
  .grid { display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; margin-top: 18px; }
  .box { background: #0f172a; padding: 14px; border-radius: 10px; border: 1px solid #1e293b; }
  .lbl { font-size: 12px; color: #94a3b8; }
  .val { font-size: 18px; font-weight: 600; margin-top: 6px; color: #f1f5f9; }
  .bar-row { display: flex; align-items: center; margin: 12px 0; gap: 12px; }
  .bar-lbl { width: 64px; font-weight: 600; color: #cbd5e1; }
  .bar-bg { flex: 1; background: #0f172a; height: 14px; border-radius: 7px; overflow: hidden; }
  .bar-fill { height: 100%; border-radius: 7px; }
  .bar-num { width: 90px; text-align: right; font-variant-numeric: tabular-nums; }
  .risk { font-size: 13px; color: #94a3b8; border-top: 1px solid #334155; padding-top: 14px; }
</style></head><body><div class="wrap">
  <div class="card">
    <div class="top">
      <div><strong>恒生指数（HSI）日线客观复盘</strong> · __DATE__</div>
      <div class="badge">5 关防幻觉质检：__DECISION__</div>
    </div>
    <div class="price">__CLOSE__</div>
    <div class="chg">日涨跌幅：__CHG__%  |  近20日区间：__LOW20__ ~ __HIGH20__</div>
    <div class="grid">
      <div class="box"><div class="lbl">五线排列形态</div><div class="val">__ALIGN__</div></div>
      <div class="box"><div class="lbl">极差发散度（__CONV__）</div><div class="val">__SPREAD__%</div></div>
      <div class="box"><div class="lbl">生命线相对位置</div><div class="val">__REL__</div></div>
    </div>
  </div>
  <div class="card">
    <div style="margin-bottom:14px;font-weight:600;">五线开花均线结构对比</div>
    __MA_ROWS__
    <div class="risk">风险提示：以上内容仅为客观盘面点位与均线结构记录，不构成任何投资建议或交易指令。</div>
  </div>
</div></body></html>"""

def generate_visual_report(push_feishu: bool = False) -> Path:
    notifier = None if push_feishu else (lambda m: (True, "local-preview"))
    res = run_hsi_briefing(date.today(), notifier=notifier)
    m = res["metrics"]
    items = [("收盘价", m["close"], "#38bdf8"), ("MA5", m["ma5"], "#a78bfa"), ("MA10", m["ma10"], "#818cf8"),
             ("MA20", m["ma20"], "#60a5fa"), ("MA30", m["ma30"], "#f59e0b"), ("MA60", m["ma60"], "#f43f5e")]
    lo, hi = min(v for _, v, _ in items) * 0.99, max(v for _, v, _ in items) * 1.01
    rows = []
    for name, val, color in items:
        pct = max(8, min(100, (val - lo) / (hi - lo) * 100))
        rows.append(f'<div class="bar-row"><div class="bar-lbl">{name}</div><div class="bar-bg"><div class="bar-fill" style="width:{pct:.1f}%;background:{color};"></div></div><div class="bar-num">{val:,.2f}</div></div>')
    html = (HTML_TMPL
        .replace("__DATE__", date.today().isoformat())
        .replace("__DECISION__", res["decision"])
        .replace("__CLOSE__", f"{m['close']:,.2f}")
        .replace("__CHG__", f"{m['change_pct']:+.2f}")
        .replace("__CHG_COLOR__", "#34d399" if m["change_pct"] >= 0 else "#f87171")
        .replace("__LOW20__", f"{m['low_20d']:,.2f}")
        .replace("__HIGH20__", f"{m['high_20d']:,.2f}")
        .replace("__ALIGN__", m["alignment_state"])
        .replace("__CONV__", m["convergence_state"])
        .replace("__SPREAD__", f"{m['ma_spread_pct']:.2f}")
        .replace("__REL__", m["relative_position"])
        .replace("__MA_ROWS__", "\n".join(rows)))
    out = Path("reports/hsi_latest.html")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out.resolve()

if __name__ == "__main__":
    p = generate_visual_report(push_feishu=False)
    print("Visual report generated:", p)

