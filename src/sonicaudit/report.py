"""Terminal, JSON, and offline interactive HTML report formatters for sonicaudit."""
# ruff: noqa: E501

from __future__ import annotations

import html
import json
from collections import Counter
from pathlib import Path

from sonicaudit.checks import AuditReport, Severity
from sonicaudit.fixer import FixResult

_ANSI = {
	"reset": "\033[0m",
	"bold": "\033[1m",
	"dim": "\033[2m",
	"red": "\033[31m",
	"yellow": "\033[33m",
	"cyan": "\033[36m",
	"green": "\033[32m",
}


def _c(text: str, style: str, *, color: bool) -> str:
	if not color:
		return text
	return f"{_ANSI[style]}{text}{_ANSI['reset']}"


def render_terminal(
	report: AuditReport,
	fix_results: list[FixResult] | None = None,
	*,
	color: bool = True,
) -> str:
	"""Render a concise human-readable terminal summary of an AuditReport."""
	lines: list[str] = []
	lines.append(_c(f"sonicaudit — {report.root}", "bold", color=color))
	lines.append(
		f"Scanned: {report.audio_files_scanned} audio file(s), "
		f"{report.cue_files_scanned} CUE sheet(s)"
	)
	lines.append(
		"Findings: "
		+ _c(f"{report.error_count} error(s)", "red", color=color)
		+ ", "
		+ _c(f"{report.warning_count} warning(s)", "yellow", color=color)
		+ ", "
		+ _c(f"{report.info_count} info", "cyan", color=color)
	)

	if report.storage_error:
		lines.append(f"Index unavailable: {report.storage_error}")
	lines.append(f"Reused {report.reused} cached checks")
	if report.duplicate_mode != "off":
		lines.append(
			f"Duplicate groups: {len(report.duplicates)} | "
			f"Exact copy savings: {report.duplicate_bytes} bytes | PCM skipped: {report.pcm_skipped}"
		)
		for group in report.duplicates:
			lines.append(f"[{group['kind']}]")
			lines.extend(f"  {t['path']}" for t in group["tracks"])

	if not report.findings:
		lines.append(_c("All checks passed — library looks healthy!", "green", color=color))
	else:
		lines.append("")
		sev_style = {
			Severity.ERROR: ("ERR ", "red"),
			Severity.WARNING: ("WARN", "yellow"),
			Severity.INFO: ("INFO", "cyan"),
		}
		root = Path(report.root)
		for finding in report.findings:
			label, col = sev_style[finding.severity]
			try:
				rel = str(Path(finding.path).relative_to(root))
			except ValueError:
				rel = finding.path
			tag = _c(f"[{label} {finding.code}]", col, color=color)
			lines.append(f"  {tag} {rel}")
			lines.append(f"      {finding.message}")
			if finding.fix_hint:
				lines.append(_c(f"      Hint: {finding.fix_hint}", "dim", color=color))

	if fix_results:
		lines.append("")
		lines.append(_c("Fix results:", "bold", color=color))
		for res in fix_results:
			col = "green" if res.status == "applied" else ("yellow" if res.status == "dry_run" else "red")
			lines.append(f"  {_c(f'[{res.status.upper():7s}]', col, color=color)} {res.detail}")

	return "\n".join(lines)


def write_json_report(report: AuditReport, out_path: str | Path) -> Path:
	"""Write an AuditReport as formatted UTF-8 JSON."""
	target = Path(out_path)
	target.parent.mkdir(parents=True, exist_ok=True)
	target.write_text(
		json.dumps(report.to_dict(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
	)
	return target


def compute_health_score(report: AuditReport) -> int:
	"""Compute a 0-100 library health score from an AuditReport."""
	total_items = max(1, report.audio_files_scanned + report.cue_files_scanned)
	err_ratio = report.error_count / total_items
	warn_ratio = report.warning_count / total_items
	return max(0, min(100, round(100 - (err_ratio * 120 + warn_ratio * 40))))


def render_html_report(report: AuditReport) -> str:
	"""Render a self-contained offline interactive HTML report (zero external CDN calls)."""
	root = Path(report.root)

	comparisons = []
	if report.duplicate_mode != "off":
		comparisons.append(
			f"<h2>Duplicate groups ({len(report.duplicates)})</h2>"
			f"<p>Exact copy savings: {report.duplicate_bytes} bytes · "
			f"PCM skipped: {report.pcm_skipped}</p>"
		)
		for group in report.duplicates:
			rows = "".join(
				f"<li>{html.escape(t['path'])} · {html.escape(t['format'])} · "
				f"{t['rate']} Hz · {t['size']} bytes</li>" for t in group["tracks"]
			)
			comparisons.append(
				f"<details><summary>{group['kind']} ({len(group['tracks'])})</summary>"
				f"<ul>{rows}</ul></details>"
			)
	rows_html: list[str] = []
	code_counts: Counter[str] = Counter()
	for f in report.findings:
		code_counts[f.code] += 1
		try:
			rel = str(Path(f.path).relative_to(root))
		except ValueError:
			rel = f.path
		sev = html.escape(f.severity.value)
		code = html.escape(f.code)
		rel_esc = html.escape(rel)
		msg_esc = html.escape(f.message)
		hint_esc = html.escape(f.fix_hint)
		hint_block = f'<div class="hint">{hint_esc}</div>' if hint_esc else ""
		rows_html.append(
			f'<tr data-sev="{sev}" data-code="{code}">'
			f'<td><span class="badge {sev}">{sev.upper()}</span></td>'
			f'<td class="code">{code}</td>'
			f'<td class="path">{rel_esc}</td>'
			f'<td>{msg_esc}{hint_block}</td>'
			f"</tr>"
		)

	health_score = compute_health_score(report)
	score_color = "var(--ok)" if health_score >= 85 else ("var(--warn)" if health_score >= 60 else "var(--err)")

	code_pills_html = "".join(
		f'<button class="pill code-pill" data-code="{html.escape(c)}">{html.escape(c)} ({cnt})</button>'
		for c, cnt in code_counts.most_common(12)
	)
	code_bar = f'<div class="toolbar codebar"><span class="sub">Codes:</span> <button class="pill code-pill active" data-code="all">All Codes</button>{code_pills_html}</div>' if code_pills_html else ""

	tbody = (
		"\n".join(rows_html)
		if rows_html
		else '<tr><td colspan="4" class="empty">No findings — library looks healthy!</td></tr>'
	)

	doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>sonicaudit report — {html.escape(report.root)}</title>
<style>
:root {{
  --bg: #0f1117; --panel: #171a23; --border: #262b38; --text: #e6e9f2;
  --muted: #939bb0; --err: #f87171; --warn: #fbbf24; --info: #38bdf8; --ok: #4ade80;
}}
* {{ box-sizing: border-box; }}
body {{ margin: 0; font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        background: var(--bg); color: var(--text); padding: 24px; }}
.wrap {{ max-width: 1180px; margin: 0 auto; }}
h1 {{ margin: 0 0 6px; font-size: 22px; }}
.sub {{ color: var(--muted); font-family: ui-monospace, SFMono-Regular, monospace; font-size: 13px; }}
.cards {{ display: grid; grid-template-columns: repeat(auto-fit, minmax(150px, 1fr)); gap: 12px; margin: 18px 0; }}
.card {{ background: var(--panel); border: 1px solid var(--border); border-radius: 10px; padding: 14px; }}
.card .n {{ font-size: 26px; font-weight: 700; }}
.card .l {{ color: var(--muted); font-size: 12px; text-transform: uppercase; letter-spacing: .05em; }}
.toolbar {{ display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-bottom: 14px; }}
button.pill {{ background: var(--panel); color: var(--text); border: 1px solid var(--border);
               border-radius: 999px; padding: 6px 14px; cursor: pointer; font-size: 13px; }}
button.pill.active {{ border-color: var(--info); color: var(--info); }}
input#q {{ flex: 1; min-width: 220px; background: var(--panel); color: var(--text);
           border: 1px solid var(--border); border-radius: 8px; padding: 7px 12px; font-size: 13px; }}
table {{ width: 100%; border-collapse: collapse; background: var(--panel);
         border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }}
th, td {{ text-align: left; padding: 10px 12px; border-bottom: 1px solid var(--border); vertical-align: top; }}
th {{ font-size: 12px; color: var(--muted); text-transform: uppercase; }}
.badge {{ display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 11px; font-weight: 700; }}
.badge.error {{ background: rgba(248,113,113,.15); color: var(--err); }}
.badge.warning {{ background: rgba(251,191,36,.15); color: var(--warn); }}
.badge.info {{ background: rgba(56,189,248,.15); color: var(--info); }}
.code, .path {{ font-family: ui-monospace, SFMono-Regular, monospace; font-size: 12.5px; word-break: break-word; }}
.hint {{ color: var(--muted); font-size: 12px; margin-top: 4px; }}
.empty {{ text-align: center; color: var(--ok); padding: 28px; font-weight: 600; }}
</style>
</head>
<body>
<div class="wrap">
  <h1>sonicaudit Library Report</h1>
  <div class="sub">{html.escape(report.root)}</div>
  <div class="cards">
    <div class="card"><div class="n" style="color:{score_color}">{health_score}</div><div class="l">Health Score</div></div>
    <div class="card"><div class="n">{report.audio_files_scanned}</div><div class="l">Audio Files</div></div>
    <div class="card"><div class="n">{report.cue_files_scanned}</div><div class="l">CUE Sheets</div></div>
    <div class="card"><div class="n" style="color:var(--err)">{report.error_count}</div><div class="l">Errors</div></div>
    <div class="card"><div class="n" style="color:var(--warn)">{report.warning_count}</div><div class="l">Warnings</div></div>
    <div class="card"><div class="n" style="color:var(--info)">{report.info_count}</div><div class="l">Info</div></div>
  </div>
  {"".join(comparisons)}
  <div class="toolbar">
    <button class="pill sev-pill active" data-filter="all">All ({len(report.findings)})</button>
    <button class="pill sev-pill" data-filter="error">Errors ({report.error_count})</button>
    <button class="pill sev-pill" data-filter="warning">Warnings ({report.warning_count})</button>
    <button class="pill sev-pill" data-filter="info">Info ({report.info_count})</button>
    <input id="q" type="search" placeholder="Filter by path, code, or message...">
  </div>
  {code_bar}
  <table>
    <thead><tr><th>Severity</th><th>Code</th><th>Path</th><th>Message</th></tr></thead>
    <tbody id="rows">
{tbody}
    </tbody>
  </table>
</div>
<script>
let sev = "all";
let codeFilter = "all";
const rows = Array.from(document.querySelectorAll("#rows tr[data-sev]"));
const input = document.getElementById("q");
function apply() {{
  const q = input.value.trim().toLowerCase();
  for (const r of rows) {{
    const okSev = sev === "all" || r.dataset.sev === sev;
    const okCode = codeFilter === "all" || r.dataset.code === codeFilter;
    const okQ = !q || r.textContent.toLowerCase().includes(q);
    r.style.display = (okSev && okCode && okQ) ? "" : "none";
  }}
}}
for (const btn of document.querySelectorAll("button.sev-pill")) {{
  btn.addEventListener("click", () => {{
    document.querySelectorAll("button.sev-pill").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    sev = btn.dataset.filter;
    apply();
  }});
}}
for (const btn of document.querySelectorAll("button.code-pill")) {{
  btn.addEventListener("click", () => {{
    document.querySelectorAll("button.code-pill").forEach(b => b.classList.remove("active"));
    btn.classList.add("active");
    codeFilter = btn.dataset.code;
    if (codeFilter !== "all" && sev !== "all") {{
      sev = "all";
      document.querySelectorAll("button.sev-pill").forEach(b => b.classList.toggle("active", b.dataset.filter === "all"));
    }}
    apply();
  }});
}}
input.addEventListener("input", apply);
</script>
</body>
</html>
"""
	return doc


def write_html_report(report: AuditReport, out_path: str | Path) -> Path:
	"""Write a self-contained offline interactive HTML report (zero external CDN calls)."""
	target = Path(out_path)
	target.parent.mkdir(parents=True, exist_ok=True)
	target.write_text(render_html_report(report), encoding="utf-8")
	return target
