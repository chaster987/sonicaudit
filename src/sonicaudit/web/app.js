/* SonicAudit Modular Frontend — zero external dependencies, strict DOM safety */
(function () {
  "use strict";

  const TOKEN = document.querySelector('meta[name="sa-token"]')?.content || "";
  const PAGE_SIZE = 200;

  const I18N = {
    zh: {
      tab_audit: "曲库体检",
      tab_inspect: "单曲频谱透视",
      btn_browse: "浏览目录",
      btn_scan: "开始体检",
      btn_cancel: "取消扫描",
      opt_spectral: "频谱法医（假无损 / 假 Hi-Res / 假 24-bit）",
      opt_md5: "FLAC MD5 校验",
      opt_rg: "ReplayGain",
      opt_art: "封面体积",
      opt_cue: "CUE 编码/断链",
      opt_workers: "线程",
      health_score: "健康分",
      kpi_audio: "音频文件",
      kpi_cue: "CUE 列表",
      kpi_err: "错误 Errors",
      kpi_warn: "警告 Warnings",
      kpi_info: "提示 Info",
      btn_fix_preview: "安全修复预览",
      btn_export_html: "导出 HTML",
      btn_export_json: "导出 JSON",
      fix_title: "安全自动修复预览（绝不覆盖已有文件）",
      fix_sub: "仅执行高置信度的错后缀重命名（W001）与旧编码 CUE 转 UTF-8（W302）。",
      btn_apply_fixes: "确认执行安全修复",
      filter_all: "全部",
      filter_err: "错误",
      filter_warn: "警告",
      filter_info: "提示",
      col_sev: "级别",
      col_code: "代码",
      col_path: "文件路径",
      col_msg: "详情与建议",
      col_act: "操作",
      btn_more: "加载更多",
      welcome_title: "选择你的本地音乐目录，开始 Hi-Fi 法医级体检",
      welcome_desc: "自动识别假无损、假 Hi-Res 升频、假 24-bit 零填充、QQ/网易云加密伪装容器、错后缀音轨与乱码 CUE——纯本地运行，绝不上传任何音频文件。",
      btn_pick_file: "选择音频",
      btn_inspect: "深度透视",
      inspect_loading: "正在解码采样片段并计算 FFT 频谱…",
      spec_title: "平均功率频谱曲线（FFT Forensic Spectrum）",
      spec_legend: "虚线标记：16 kHz (MP3 128k) · 20 kHz (MP3 320k) · 22.05 kHz (CD Nyquist)",
      tags_title: "元数据标签",
      inspect_btn: "频谱",
      empty_ok: "全部检查通过 — 曲库非常健康！",
      no_match: "没有符合当前筛选条件的结果。",
      all_codes: "全部代码",
    },
    en: {
      tab_audit: "Library Audit",
      tab_inspect: "Spectrum Inspector",
      btn_browse: "Browse",
      btn_scan: "Start Audit",
      btn_cancel: "Cancel",
      opt_spectral: "Lossless Forensics (Fake Lossless / Hi-Res / 24-bit)",
      opt_md5: "FLAC MD5 Verify",
      opt_rg: "ReplayGain",
      opt_art: "Artwork Size",
      opt_cue: "CUE Sheets",
      opt_workers: "Workers",
      health_score: "Health Score",
      kpi_audio: "Audio Files",
      kpi_cue: "CUE Sheets",
      kpi_err: "Errors",
      kpi_warn: "Warnings",
      kpi_info: "Info",
      btn_fix_preview: "Fix Preview",
      btn_export_html: "Export HTML",
      btn_export_json: "Export JSON",
      fix_title: "Safe Autofix Preview (Never Overwrites Existing Files)",
      fix_sub: "Only performs high-confidence extension renames (W001) and legacy CUE UTF-8 conversions (W302).",
      btn_apply_fixes: "Apply Safe Fixes",
      filter_all: "All",
      filter_err: "Errors",
      filter_warn: "Warnings",
      filter_info: "Info",
      col_sev: "Severity",
      col_code: "Code",
      col_path: "Path",
      col_msg: "Message & Hint",
      col_act: "Action",
      btn_more: "Load More",
      welcome_title: "Choose a local music folder to start a Hi-Fi forensic audit",
      welcome_desc: "Detects fake lossless, upsampled Hi-Res, fake 24-bit zero-padding, disguised streaming DRM, wrong extensions, and mojibake CUE sheets — 100% local.",
      btn_pick_file: "Choose File",
      btn_inspect: "Inspect",
      inspect_loading: "Decoding PCM slices and computing FFT spectrum…",
      spec_title: "Average Power Spectrum (FFT Forensic Spectrum)",
      spec_legend: "Dashed markers: 16 kHz (MP3 128k) · 20 kHz (MP3 320k) · 22.05 kHz (CD Nyquist)",
      tags_title: "Metadata Tags",
      inspect_btn: "Spectrum",
      empty_ok: "All checks passed — library looks healthy!",
      no_match: "No findings match the current filter.",
      all_codes: "All Codes",
    },
  };

  let lang = (navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en";
  let currentJob = null;
  let activeJobId = null;
  let pollTimer = null;
  let hideProgressTimer = null;
  let inspectSeq = 0;
  let lastInspectData = null;
  let sevFilter = "all";
  let codeFilter = "all";
  let visibleLimit = PAGE_SIZE;
  let currentSpectrum = null;

  const $ = (id) => document.getElementById(id);

  function t(key) {
    return (I18N[lang] && I18N[lang][key]) || I18N.en[key] || key;
  }

  function applyI18n() {
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    $("lang-toggle").textContent = lang === "zh" ? "EN" : "中文";
    $("search-input").placeholder = lang === "zh" ? "搜索路径、代码、说明…" : "Search path, code, or message…";
    if (currentJob) {
      const fixable = currentJob.summary?.fixable ?? 0;
      if (fixable > 0 && !currentJob.fixes_applied) {
        $("btn-fix-preview").textContent = `${t("btn_fix_preview")} (${fixable})`;
      }
      const allCodeBtn = document.querySelector('#code-pills .pill[data-code="all"]');
      if (allCodeBtn) allCodeBtn.textContent = t("all_codes");
      if (currentJob.findings) renderTable();
    }
    if (lastInspectData) renderInspectResult(lastInspectData);
  }

  async function api(path, opts = {}) {
    const headers = Object.assign({}, opts.headers || {});
    if (opts.method && opts.method !== "GET") {
      headers["X-SonicAudit-Token"] = TOKEN;
      headers["Content-Type"] = "application/json";
    }
    const resp = await fetch(path, Object.assign({}, opts, { headers }));
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || `HTTP ${resp.status}`);
    }
    return data;
  }

  function switchTab(name) {
    document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("active", b.dataset.tab === name));
    document.querySelectorAll(".tab-panel").forEach((p) => p.classList.toggle("active", p.id === `tab-${name}`));
    if (name === "inspect" && currentSpectrum) {
      requestAnimationFrame(() => drawSpectrumCanvas(currentSpectrum, null));
    }
  }

  function showError(id, msg) {
    const el = $(id);
    if (!msg) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }
    el.textContent = msg;
    el.classList.remove("hidden");
  }

  // ---- Health Boot ----
  async function loadHealth() {
    try {
      const h = await api("/api/health");
      $("version-badge").textContent = `v${h.version}`;
      const fb = $("ffmpeg-badge");
      fb.textContent = h.ffmpeg ? "FFmpeg ✓" : "FFmpeg ✗ (WAV native)";
      fb.classList.toggle("c-ok", !!h.ffmpeg);
      fb.classList.toggle("c-warn", !h.ffmpeg);
    } catch {
      // Ignore transient startup error
    }
  }

  // ---- Tab 1: Library Audit ----
  async function startScan() {
    if ($("btn-start-scan").disabled) return;
    const dir = $("dir-input").value.trim();
    if (!dir) {
      showError("scan-error", lang === "zh" ? "请先输入或浏览选择音乐目录路径。" : "Please enter or browse a music folder path.");
      return;
    }
    if (pollTimer) { clearTimeout(pollTimer); pollTimer = null; }
    if (hideProgressTimer) { clearTimeout(hideProgressTimer); hideProgressTimer = null; }
    showError("scan-error", "");
    $("fix-drawer").classList.add("hidden");
    $("audit-welcome").classList.add("hidden");
    $("btn-start-scan").disabled = true;
    $("btn-cancel-scan").classList.remove("hidden");
    $("scan-progress").classList.remove("hidden");
    $("progress-bar").style.width = "4%";
    $("progress-label").textContent = lang === "zh" ? "正在发现音频文件…" : "Discovering audio files…";

    try {
      const job = await api("/api/scans", {
        method: "POST",
        body: JSON.stringify({
          directory: dir,
          spectral: $("opt-spectral").checked,
          verify_md5: $("opt-md5").checked,
          check_replaygain: $("opt-rg").checked,
          check_artwork: $("opt-art").checked,
          check_cue: $("opt-cue").checked,
          workers: Number($("opt-workers").value) || 0,
        }),
      });
      currentJob = job;
      activeJobId = job.job_id;
      pollJob(job.job_id);
    } catch (err) {
      $("btn-start-scan").disabled = false;
      $("btn-cancel-scan").classList.add("hidden");
      $("scan-progress").classList.add("hidden");
      showError("scan-error", err.message);
    }
  }

  async function pollJob(jobId) {
    if (jobId !== activeJobId) return;
    try {
      const job = await api(`/api/scans/${encodeURIComponent(jobId)}`);
      if (jobId !== activeJobId) return;
      currentJob = job;
      $("progress-elapsed").textContent = `${job.elapsed_sec.toFixed(1)}s`;
      if (job.total > 0) {
        const pct = Math.min(100, Math.round((job.done * 100) / job.total));
        $("progress-bar").style.width = `${pct}%`;
        $("progress-label").textContent = `${job.done} / ${job.total} (${pct}%)`;
      }
      if (job.status === "running") {
        pollTimer = setTimeout(() => pollJob(jobId), 350);
        return;
      }
      pollTimer = null;
      $("btn-start-scan").disabled = false;
      $("btn-cancel-scan").classList.add("hidden");
      if (job.status === "failed") {
        $("scan-progress").classList.add("hidden");
        showError("scan-error", job.error || "Scan failed");
      } else {
        $("progress-bar").style.width = "100%";
        hideProgressTimer = setTimeout(() => {
          hideProgressTimer = null;
          $("scan-progress").classList.add("hidden");
        }, 450);
        renderAuditDashboard(job);
      }
    } catch (err) {
      if (jobId !== activeJobId) return;
      pollTimer = null;
      $("btn-start-scan").disabled = false;
      $("btn-cancel-scan").classList.add("hidden");
      $("scan-progress").classList.add("hidden");
      showError("scan-error", err.message);
    }
  }

  async function cancelScan() {
    if (!currentJob) return;
    $("btn-cancel-scan").disabled = true;
    try {
      await api(`/api/scans/${encodeURIComponent(currentJob.job_id)}/cancel`, { method: "POST", body: "{}" });
    } catch (err) {
      showError("scan-error", err.message);
    } finally {
      $("btn-cancel-scan").disabled = false;
    }
  }

  function renderAuditDashboard(job) {
    $("audit-results").classList.remove("hidden");
    const score = job.health_score ?? 100;
    $("score-num").textContent = String(score);
    const arc = $("gauge-arc");
    const circ = 314.16;
    arc.style.strokeDashoffset = String(circ * (1 - score / 100));
    arc.style.stroke = score >= 85 ? "var(--ok)" : score >= 60 ? "var(--warn)" : "var(--err)";

    $("kpi-audio").textContent = String(job.audio_files_scanned ?? 0);
    $("kpi-cue").textContent = String(job.cue_files_scanned ?? 0);
    $("kpi-err").textContent = String(job.summary?.errors ?? 0);
    $("kpi-warn").textContent = String(job.summary?.warnings ?? 0);
    $("kpi-info").textContent = String(job.summary?.info ?? 0);
    $("scan-meta-note").textContent = `${job.status.toUpperCase()} · ${job.elapsed_sec.toFixed(2)}s`;

    const fixable = job.summary?.fixable ?? 0;
    const fixBtn = $("btn-fix-preview");
    if (fixable > 0 && !job.fixes_applied) {
      fixBtn.textContent = `${t("btn_fix_preview")} (${fixable})`;
      fixBtn.classList.remove("hidden");
    } else {
      fixBtn.classList.add("hidden");
    }

    sevFilter = "all";
    codeFilter = "all";
    visibleLimit = PAGE_SIZE;
    $("search-input").value = "";
    document.querySelectorAll("#sev-pills .pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.sev === "all");
    });

    // Build code pills
    const codeBar = $("code-pills");
    codeBar.textContent = "";
    const codes = Object.entries(job.code_counts || {});
    if (codes.length > 0) {
      const allBtn = document.createElement("button");
      allBtn.className = "pill active";
      allBtn.dataset.code = "all";
      allBtn.textContent = t("all_codes");
      allBtn.addEventListener("click", () => selectCode("all"));
      codeBar.appendChild(allBtn);

      for (const [code, cnt] of codes.slice(0, 14)) {
        const b = document.createElement("button");
        b.className = "pill mono";
        b.dataset.code = code;
        b.textContent = `${code} (${cnt})`;
        b.addEventListener("click", () => selectCode(code));
        codeBar.appendChild(b);
      }
    }

    renderTable();
  }

  function selectCode(code) {
    codeFilter = code;
    visibleLimit = PAGE_SIZE;
    if (code !== "all" && sevFilter !== "all") {
      sevFilter = "all";
      document.querySelectorAll("#sev-pills .pill").forEach((b) => {
        b.classList.toggle("active", b.dataset.sev === "all");
      });
    }
    document.querySelectorAll("#code-pills .pill").forEach((b) => {
      b.classList.toggle("active", b.dataset.code === code);
    });
    renderTable();
  }

  function renderTable() {
    const tbody = $("findings-tbody");
    tbody.textContent = "";
    const findings = currentJob?.findings || [];
    const q = $("search-input").value.trim().toLowerCase();

    const filtered = findings.filter((f) => {
      if (sevFilter !== "all" && f.severity !== sevFilter) return false;
      if (codeFilter !== "all" && f.code !== codeFilter) return false;
      if (q) {
        const hay = `${f.code} ${f.rel_path || f.path} ${f.message} ${f.fix_hint || ""}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    if (filtered.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 5;
      td.className = findings.length === 0 ? "c-ok" : "muted";
      td.style.textAlign = "center";
      td.style.padding = "26px";
      td.textContent = findings.length === 0 ? t("empty_ok") : t("no_match");
      tr.appendChild(td);
      tbody.appendChild(tr);
      $("table-footer").classList.add("hidden");
      return;
    }

    const slice = filtered.slice(0, visibleLimit);
    const frag = document.createDocumentFragment();
    for (const f of slice) {
      const tr = document.createElement("tr");

      const tdSev = document.createElement("td");
      const badge = document.createElement("span");
      badge.className = `badge ${f.severity}`;
      badge.textContent = f.severity.toUpperCase();
      tdSev.appendChild(badge);

      const tdCode = document.createElement("td");
      tdCode.className = "mono";
      tdCode.textContent = f.code;

      const tdPath = document.createElement("td");
      tdPath.className = "mono path-cell";
      tdPath.textContent = f.rel_path || f.path;

      const tdMsg = document.createElement("td");
      const msgDiv = document.createElement("div");
      msgDiv.textContent = f.message;
      tdMsg.appendChild(msgDiv);
      if (f.fix_hint) {
        const hint = document.createElement("div");
        hint.className = "hint";
        hint.textContent = f.fix_hint;
        tdMsg.appendChild(hint);
      }

      const tdAct = document.createElement("td");
      if (f.code !== "W102" && f.code !== "E301" && f.code !== "W302") {
        const btn = document.createElement("button");
        btn.className = "btn btn-secondary btn-sm";
        btn.textContent = t("inspect_btn");
        btn.addEventListener("click", () => {
          $("file-input").value = f.path;
          switchTab("inspect");
          inspectSingleFile();
        });
        tdAct.appendChild(btn);
      }

      tr.append(tdSev, tdCode, tdPath, tdMsg, tdAct);
      frag.appendChild(tr);
    }
    tbody.appendChild(frag);

    const footer = $("table-footer");
    footer.classList.remove("hidden");
    $("table-count").textContent = `${slice.length} / ${filtered.length}`;
    $("btn-load-more").classList.toggle("hidden", slice.length >= filtered.length);
  }

  // ---- Safe Fixes Drawer ----
  async function openFixPreview() {
    if (!currentJob) return;
    try {
      const data = await api(`/api/scans/${encodeURIComponent(currentJob.job_id)}/fixes`);
      const list = $("fix-list");
      list.textContent = "";
      for (const item of data.fixes || []) {
        const card = document.createElement("div");
        card.className = "fix-item";
        const head = document.createElement("div");
        head.className = "fix-item-head";

        const b = document.createElement("span");
        b.className = "badge warning";
        b.textContent = item.code;

        const detail = document.createElement("span");
        detail.className = "mono small";
        detail.textContent = item.detail;

        head.append(b, detail);
        card.appendChild(head);

        if (item.preview_lines && item.preview_lines.length > 0) {
          const pre = document.createElement("pre");
          pre.className = "fix-preview mono";
          pre.textContent = item.preview_lines.join("\n");
          card.appendChild(pre);
        }
        list.appendChild(card);
      }
      $("btn-apply-fixes").disabled = false;
      $("fix-drawer").classList.remove("hidden");
    } catch (err) {
      showError("scan-error", err.message);
    }
  }

  async function applyFixesNow() {
    if (!currentJob) return;
    $("btn-apply-fixes").disabled = true;
    try {
      const data = await api(`/api/scans/${encodeURIComponent(currentJob.job_id)}/fixes/apply`, {
        method: "POST",
        body: "{}",
      });
      const list = $("fix-list");
      list.textContent = "";
      for (const r of data.results || []) {
        const card = document.createElement("div");
        card.className = "fix-item";
        const head = document.createElement("div");
        head.className = "fix-item-head";
        const b = document.createElement("span");
        b.className = `badge ${r.status === "applied" ? "ok" : r.status === "skipped" ? "warning" : "error"}`;
        b.textContent = r.status.toUpperCase();
        const d = document.createElement("span");
        d.className = "mono small";
        d.textContent = r.detail;
        head.append(b, d);
        card.appendChild(head);
        list.appendChild(card);
      }
      currentJob.fixes_applied = true;
      $("btn-fix-preview").classList.add("hidden");
    } catch (err) {
      $("btn-apply-fixes").disabled = false;
      showError("scan-error", err.message);
    }
  }

  // ---- Tab 2: Single-File Forensic Spectrum Inspector ----
  async function inspectSingleFile() {
    const path = $("file-input").value.trim();
    if (!path) {
      showError("inspect-error", lang === "zh" ? "请输入或选择音频文件路径。" : "Please enter or pick an audio file.");
      return;
    }
    const seq = ++inspectSeq;
    showError("inspect-error", "");
    $("inspect-results").classList.add("hidden");
    $("inspect-loading").classList.remove("hidden");
    try {
      const data = await api("/api/inspect", {
        method: "POST",
        body: JSON.stringify({ path }),
      });
      if (seq !== inspectSeq) return;
      lastInspectData = data;
      $("inspect-loading").classList.add("hidden");
      renderInspectResult(data);
    } catch (err) {
      if (seq !== inspectSeq) return;
      $("inspect-loading").classList.add("hidden");
      showError("inspect-error", err.message);
    }
  }

  function formatBytes(n) {
    if (n < 1024) return `${n} B`;
    if (n < 1048576) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1048576).toFixed(2)} MB`;
  }

  function formatDuration(sec) {
    if (!sec || sec <= 0) return "--";
    const m = Math.floor(sec / 60);
    const s = Math.floor(sec % 60);
    return `${m}:${String(s).padStart(2, "0")}`;
  }

  function renderInspectResult(d) {
    $("inspect-results").classList.remove("hidden");
    $("insp-name").textContent = d.name;
    $("insp-path").textContent = d.path;

    const badges = $("insp-badges");
    badges.textContent = "";
    const addBadge = (text, cls) => {
      const s = document.createElement("span");
      s.className = `badge ${cls}`;
      s.textContent = text;
      badges.appendChild(s);
    };
    if (d.detected_format) {
      addBadge(d.detected_format, d.extension_ok ? "ok" : "warning");
      if (!d.extension_ok) addBadge(`.${d.extension} MISMATCH`, "warning");
    } else if (d.non_audio) {
      addBadge(d.non_audio.kind, "error");
    } else {
      addBadge("UNKNOWN", "error");
    }

    const alertEl = $("insp-alert");
    alertEl.className = "alert hidden";
    if (d.non_audio) {
      alertEl.className = "alert alert-error";
      alertEl.textContent = `${d.non_audio.kind}: ${d.non_audio.description}`;
    } else if (d.parse_error) {
      alertEl.className = "alert alert-error";
      alertEl.textContent = d.parse_error;
    } else if (d.wav_fallback_warning) {
      alertEl.className = "alert alert-warn";
      alertEl.textContent = `W003: Valid WAV PCM stream, malformed metadata chunk (${d.wav_fallback_warning})`;
    }

    const info = d.audio_info || {};
    const tele = $("insp-telemetry");
    tele.textContent = "";
    const cards = [
      ["Sample Rate", info.sample_rate ? `${(info.sample_rate / 1000).toFixed(1)} kHz` : "--"],
      ["Bit Depth", info.bits_per_sample ? `${info.bits_per_sample}-bit` : "--"],
      ["Channels", info.channels ? `${info.channels}ch` : "--"],
      ["Duration", formatDuration(info.duration)],
      ["File Size", formatBytes(d.size_bytes || 0)],
      ["Cover Art", d.embedded_art_kb ? `${d.embedded_art_kb} KB` : "None"],
    ];
    if (info.flac_md5) cards.push(["FLAC MD5", info.flac_md5.slice(0, 12) + "…"]);
    for (const [k, v] of cards) {
      const c = document.createElement("div");
      c.className = "tele-card";
      const val = document.createElement("div");
      val.className = "tele-val mono";
      val.textContent = v;
      const lbl = document.createElement("div");
      lbl.className = "tele-lbl";
      lbl.textContent = k;
      c.append(val, lbl);
      tele.appendChild(c);
    }

    // Forensics & Spectrum Canvas
    const fWrap = $("insp-forensics-wrap");
    if (d.forensics) {
      fWrap.classList.remove("hidden");
      const f = d.forensics;
      const vGrid = $("insp-verdicts");
      vGrid.textContent = "";
      const verdicts = [
        [
          lang === "zh" ? "假无损检测 (W401)" : "Lossy Transcode (W401)",
          f.is_lossy_transcode ? "SUSPECTED" : "PASS",
          f.is_lossy_transcode ? "warn" : "ok",
          f.transcode_detail || (lang === "zh" ? "未发现 16/20 kHz 悬崖式切频。" : "No sharp 16/20 kHz brickwall cutoff detected."),
        ],
        [
          lang === "zh" ? "假 Hi-Res 升频 (W402)" : "Upsampled Hi-Res (W402)",
          info.sample_rate < 88200 ? "N/A" : f.is_upsampled_hires ? "SUSPECTED" : "PASS",
          f.is_upsampled_hires ? "warn" : info.sample_rate >= 88200 ? "ok" : "",
          f.upsample_detail || (info.sample_rate < 88200 ? "CD/48 kHz sample rate." : (lang === "zh" ? "22.05 kHz 以上存在有效高频能量。" : "Ultrasonic band contains real energy.")),
        ],
        [
          lang === "zh" ? "真假 24-bit (W403)" : "24-bit Depth (W403)",
          info.bits_per_sample !== 24 ? "N/A" : f.is_fake_24bit ? "FAKE 24-BIT" : "TRUE 24-BIT",
          f.is_fake_24bit ? "warn" : info.bits_per_sample === 24 ? "ok" : "",
          f.fake_24bit_detail || (info.bits_per_sample !== 24 ? `${info.bits_per_sample || "--"}-bit stream.` : (lang === "zh" ? "低 8 位包含真实音频细节。" : "Lower 8 bits carry genuine audio detail.")),
        ],
        [
          lang === "zh" ? "数字削波 (W404)" : "Digital Clipping (W404)",
          f.clipped_runs >= 20 ? `${f.clipped_runs} RUNS` : "CLEAN",
          f.clipped_runs >= 20 ? "warn" : "ok",
          lang === "zh" ? `采样片段中检出 ${f.clipped_runs} 处连续满幅削波。` : `${f.clipped_runs} clipped full-scale runs in sampled slices.`,
        ],
      ];
      for (const [title, status, cls, desc] of verdicts) {
        const card = document.createElement("div");
        card.className = `verdict-card ${cls}`;
        const hd = document.createElement("div");
        hd.className = "verdict-head";
        const sp = document.createElement("span");
        sp.textContent = title;
        const bd = document.createElement("span");
        bd.className = `badge ${cls === "warn" ? "warning" : cls === "ok" ? "ok" : "info"}`;
        bd.textContent = status;
        hd.append(sp, bd);
        const p = document.createElement("div");
        p.className = "small muted";
        p.textContent = desc;
        card.append(hd, p);
        vGrid.appendChild(card);
      }

      currentSpectrum = {
        points: f.spectrum_points || [],
        nyquist: f.nyquist_hz || 22050,
      };
      $("spec-readout").textContent = "Hover chart";
      drawSpectrumCanvas(currentSpectrum, null);
    } else {
      fWrap.classList.add("hidden");
      currentSpectrum = null;
      $("spec-readout").textContent = "Hover chart";
    }

    // Tags
    const tagsGrid = $("insp-tags");
    tagsGrid.textContent = "";
    const tags = d.tags || {};
    const tagPairs = [
      ["Title", tags.title || "—"],
      ["Artist", tags.artist || "—"],
      ["Album", tags.album || "—"],
      ["AlbumArtist", tags.album_artist || "—"],
      ["ReplayGain", tags.has_rg ? "Present" : "Missing"],
    ];
    for (const [k, v] of tagPairs) {
      const box = document.createElement("div");
      box.className = "tag-box";
      const tk = document.createElement("div");
      tk.className = "tag-k";
      tk.textContent = k;
      const tv = document.createElement("div");
      tv.className = "tag-v";
      tv.textContent = v;
      box.append(tk, tv);
      tagsGrid.appendChild(box);
    }
  }

  function drawSpectrumCanvas(spec, hoverX) {
    const canvas = $("spectrum-canvas");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const rect = canvas.getBoundingClientRect();
    const W = Math.max(320, Math.round(rect.width || 960));
    const H = 320;
    const dpr = Math.min(3, window.devicePixelRatio || 1);
    const targetW = Math.round(W * dpr);
    const targetH = Math.round(H * dpr);
    if (canvas.width !== targetW || canvas.height !== targetH) {
      canvas.width = targetW;
      canvas.height = targetH;
    }
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, W, H);
    ctx.fillStyle = "#080a0f";
    ctx.fillRect(0, 0, W, H);

    if (!spec || !spec.points || !spec.points.length) {
      ctx.fillStyle = "#8c96ad";
      ctx.font = "13px ui-monospace, Consolas, monospace";
      ctx.textAlign = "center";
      ctx.fillText(lang === "zh" ? "无频谱数据（文件过短或纯静音）" : "No spectrum data available", W / 2, H / 2);
      ctx.textAlign = "start";
      return;
    }

    const padL = 54, padR = 20, padT = 18, padB = 32;
    const plotW = W - padL - padR;
    const plotH = H - padT - padB;
    const maxHz = Math.max(22050, spec.nyquist);
    const minDb = -130, maxDb = 0;

    const xOf = (hz) => padL + (hz / maxHz) * plotW;
    const yOf = (db) => {
      const clamped = Math.max(minDb, Math.min(maxDb, db));
      return padT + ((maxDb - clamped) / (maxDb - minDb)) * plotH;
    };

    // Horizontal dB grid
    ctx.strokeStyle = "#1c2233";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#7c869e";
    ctx.font = "11px ui-monospace, Consolas, monospace";
    for (let db = 0; db >= -120; db -= 20) {
      const y = yOf(db);
      ctx.beginPath();
      ctx.moveTo(padL, y);
      ctx.lineTo(W - padR, y);
      ctx.stroke();
      ctx.fillText(`${db} dB`, 6, y + 4);
    }

    // Vertical kHz grid
    const stepKhz = maxHz > 30000 ? 8 : 4;
    for (let khz = 0; khz * 1000 <= maxHz; khz += stepKhz) {
      const x = xOf(khz * 1000);
      ctx.beginPath();
      ctx.moveTo(x, padT);
      ctx.lineTo(x, H - padB);
      ctx.stroke();
      ctx.fillText(`${khz}k`, x - 8, H - 10);
    }

    // Reference cutoff markers
    const markers = [
      { hz: 16000, label: "16k", color: "rgba(248,113,113,0.75)" },
      { hz: 20000, label: "20k", color: "rgba(251,191,36,0.75)" },
      { hz: 22050, label: "22.05k CD", color: "rgba(56,189,248,0.85)" },
    ];
    ctx.save();
    ctx.setLineDash([4, 4]);
    for (const m of markers) {
      if (m.hz > maxHz * 0.995) continue;
      const x = xOf(m.hz);
      ctx.strokeStyle = m.color;
      ctx.beginPath();
      ctx.moveTo(x, padT);
      ctx.lineTo(x, H - padB);
      ctx.stroke();
      ctx.fillStyle = m.color;
      ctx.fillText(m.label, Math.min(W - padR - 46, x + 4), padT + 12);
    }
    ctx.restore();

    // Spectrum fill & curve
    const pts = spec.points;
    const grad = ctx.createLinearGradient(0, padT, 0, H - padB);
    grad.addColorStop(0, "rgba(56, 189, 248, 0.42)");
    grad.addColorStop(0.65, "rgba(245, 158, 11, 0.16)");
    grad.addColorStop(1, "rgba(56, 189, 248, 0.02)");

    ctx.beginPath();
    ctx.moveTo(xOf(pts[0][0]), H - padB);
    for (const [hz, db] of pts) ctx.lineTo(xOf(hz), yOf(db));
    ctx.lineTo(xOf(pts[pts.length - 1][0]), H - padB);
    ctx.closePath();
    ctx.fillStyle = grad;
    ctx.fill();

    ctx.beginPath();
    for (let i = 0; i < pts.length; i++) {
      const px = xOf(pts[i][0]);
      const py = yOf(pts[i][1]);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2;
    ctx.stroke();

    // Hover crosshair
    if (hoverX !== null && hoverX >= padL && hoverX <= W - padR) {
      const targetHz = ((hoverX - padL) / plotW) * maxHz;
      let nearest = pts[0];
      let bestDist = Infinity;
      for (const p of pts) {
        const d = Math.abs(p[0] - targetHz);
        if (d < bestDist) {
          bestDist = d;
          nearest = p;
        }
      }
      const nx = xOf(nearest[0]);
      const ny = yOf(nearest[1]);
      ctx.strokeStyle = "rgba(255,255,255,0.45)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(nx, padT);
      ctx.lineTo(nx, H - padB);
      ctx.stroke();

      ctx.fillStyle = "#f59e0b";
      ctx.beginPath();
      ctx.arc(nx, ny, 4, 0, Math.PI * 2);
      ctx.fill();
      $("spec-readout").textContent = `${(nearest[0] / 1000).toFixed(2)} kHz · ${nearest[1].toFixed(1)} dBFS`;
    }
  }

  async function downloadExport(fmt) {
    if (!currentJob) return;
    try {
      const resp = await fetch(`/api/scans/${encodeURIComponent(currentJob.job_id)}/export?format=${fmt}`);
      if (!resp.ok) {
        const d = await resp.json().catch(() => ({}));
        throw new Error(d.error || `HTTP ${resp.status}`);
      }
      const blob = await resp.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `sonicaudit-${currentJob.job_id}.${fmt}`;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (err) {
      showError("scan-error", err.message);
    }
  }

  // ---- Wire Events ----
  document.querySelectorAll(".tab").forEach((b) => {
    b.addEventListener("click", () => switchTab(b.dataset.tab));
  });
  $("lang-toggle").addEventListener("click", () => {
    lang = lang === "zh" ? "en" : "zh";
    applyI18n();
  });
  $("btn-pick-folder").addEventListener("click", async () => {
    const btn = $("btn-pick-folder");
    btn.disabled = true;
    try {
      const res = await api("/api/pick-folder", { method: "POST", body: "{}" });
      if (res.path) $("dir-input").value = res.path;
    } catch (err) {
      showError("scan-error", err.message);
    } finally {
      btn.disabled = false;
    }
  });
  $("btn-pick-file").addEventListener("click", async () => {
    const btn = $("btn-pick-file");
    btn.disabled = true;
    try {
      const res = await api("/api/pick-file", { method: "POST", body: "{}" });
      if (res.path) {
        $("file-input").value = res.path;
        inspectSingleFile();
      }
    } catch (err) {
      showError("inspect-error", err.message);
    } finally {
      btn.disabled = false;
    }
  });
  $("btn-start-scan").addEventListener("click", startScan);
  $("btn-cancel-scan").addEventListener("click", cancelScan);
  $("dir-input").addEventListener("keydown", (e) => { if (e.key === "Enter") startScan(); });
  $("file-input").addEventListener("keydown", (e) => { if (e.key === "Enter") inspectSingleFile(); });
  $("btn-inspect-file").addEventListener("click", inspectSingleFile);
  $("btn-fix-preview").addEventListener("click", openFixPreview);
  $("btn-close-fix").addEventListener("click", () => $("fix-drawer").classList.add("hidden"));
  $("btn-apply-fixes").addEventListener("click", applyFixesNow);
  $("btn-export-html").addEventListener("click", () => downloadExport("html"));
  $("btn-export-json").addEventListener("click", () => downloadExport("json"));
  document.querySelectorAll("#sev-pills .pill").forEach((b) => {
    b.addEventListener("click", () => {
      document.querySelectorAll("#sev-pills .pill").forEach((x) => x.classList.remove("active"));
      b.classList.add("active");
      sevFilter = b.dataset.sev;
      if (sevFilter !== "all" && codeFilter !== "all") {
        codeFilter = "all";
        document.querySelectorAll("#code-pills .pill").forEach((c) => {
          c.classList.toggle("active", c.dataset.code === "all");
        });
      }
      visibleLimit = PAGE_SIZE;
      renderTable();
    });
  });
  $("search-input").addEventListener("input", () => {
    visibleLimit = PAGE_SIZE;
    renderTable();
  });
  $("btn-load-more").addEventListener("click", () => {
    visibleLimit += PAGE_SIZE;
    renderTable();
  });

  const canvas = $("spectrum-canvas");
  canvas.addEventListener("mousemove", (e) => {
    if (!currentSpectrum || !currentSpectrum.points.length) return;
    const rect = canvas.getBoundingClientRect();
    if (rect.width <= 0) return;
    drawSpectrumCanvas(currentSpectrum, e.clientX - rect.left);
  });
  canvas.addEventListener("mouseleave", () => {
    if (!currentSpectrum) return;
    drawSpectrumCanvas(currentSpectrum, null);
    $("spec-readout").textContent = "Hover chart";
  });
  window.addEventListener("resize", () => {
    if (currentSpectrum) drawSpectrumCanvas(currentSpectrum, null);
  });

  applyI18n();
  loadHealth();
})();
