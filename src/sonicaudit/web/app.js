/* SonicAudit Modular Frontend — zero external dependencies, strict DOM safety */
(function () {
  "use strict";

  const TOKEN = document.querySelector('meta[name="sa-token"]')?.content || "";
  const PAGE_SIZE = 200;

  const I18N = {
    zh: {
      tab_audit: "曲库体检",
      compare: "重复音乐", history: "扫描历史", all_matches: "全部类型",
      match_off: "不查重", match_exact: "文件相同", match_audio: "深度查重",
      pcm: "音频相同", possible: "疑似版本", latest: "当前扫描", reload: "刷新",
      history_hint: "本机保留最近 30 次完整扫描。点选记录可回看当时的结果。",
      refresh: "忽略缓存，重新检查",
      tab_inspect: "单曲分析",
      btn_browse: "浏览目录",
      btn_scan: "开始体检",
      btn_cancel: "取消扫描",
      opt_spectral: "分析音质",
      opt_md5: "校验 FLAC 完整性",
      opt_rg: "ReplayGain",
      opt_art: "封面体积",
      opt_cue: "CUE 编码/断链",
      opt_workers: "线程",
      health_score: "健康分",
      kpi_audio: "音频文件",
      kpi_cue: "CUE 列表",
      kpi_err: "错误",
      kpi_warn: "警告",
      kpi_info: "提示",
      btn_fix_preview: "预览修复",
      btn_export_html: "导出 HTML",
      btn_export_json: "导出 JSON",
      fix_title: "确认以下文件变更",
      fix_sub: "仅修改下列可执行项。文件已变化或目标已存在时会跳过。",
      btn_apply_fixes: "应用修复",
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
      welcome_title: "曲库体检",
      welcome_desc: "检查音频文件和重复曲目。未变动的文件会复用检查结果。",
      btn_pick_file: "选择音频",
      btn_inspect: "分析单曲",
      inspect_loading: "正在解码采样片段并计算 FFT 频谱…",
      spec_title: "平均功率频谱",
      spec_legend: "虚线标记：16 kHz (MP3 128k) · 20 kHz (MP3 320k) · 22.05 kHz (CD Nyquist)",
      tags_title: "元数据标签",
      inspect_btn: "频谱",
      empty_ok: "本次检查未发现问题。",
      no_match: "没有符合当前筛选条件的结果。",
      all_codes: "全部代码",
      folder: "音乐文件夹",
      track: "选择一首歌，查看音频信息和频谱",
      advanced: "更多设置",
      spectral_desc: "抽样检查可疑转码、升频、位深和削波。",
      md5_desc: "完整解码并核对 MD5，大型曲库耗时较长。",
      cancelled: "扫描已取消，仅显示部分结果。",
      no_files: "没有找到支持的音频或 CUE 文件。",
      insufficient: "数据不足",
      unavailable: "无法解码采样片段，请检查文件或 FFmpeg。",
      finished: "修复处理结束，请重新扫描以更新结果。",
    },
    en: {
      tab_audit: "Library Audit",
      compare: "Duplicates", history: "History", all_matches: "All matches",
      match_off: "Off", match_exact: "Exact files", match_audio: "Deep scan",
      pcm: "Same audio", possible: "Possible versions", latest: "Current scan", reload: "Reload",
      history_hint: "The last 30 completed scans are stored locally. Select one to review it.",
      refresh: "Ignore cache and recheck",
      tab_inspect: "Track inspector",
      btn_browse: "Browse",
      btn_scan: "Start Audit",
      btn_cancel: "Cancel",
      opt_spectral: "Analyze audio quality",
      opt_md5: "Verify FLAC integrity",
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
      btn_fix_preview: "Preview fixes",
      btn_export_html: "Export HTML",
      btn_export_json: "Export JSON",
      fix_title: "Review file changes",
      fix_sub: "Only eligible items below will change. Modified sources and existing destinations are skipped.",
      btn_apply_fixes: "Apply fixes",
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
      welcome_title: "Library audit",
      welcome_desc: "Compare tracks and check your files locally. Unchanged files reuse previous results.",
      btn_pick_file: "Choose File",
      btn_inspect: "Inspect",
      inspect_loading: "Decoding PCM slices and computing FFT spectrum…",
      spec_title: "Average power spectrum",
      spec_legend: "Dashed markers: 16 kHz (MP3 128k) · 20 kHz (MP3 320k) · 22.05 kHz (CD Nyquist)",
      tags_title: "Metadata Tags",
      inspect_btn: "Spectrum",
      empty_ok: "No findings for the selected checks.",
      no_match: "No findings match the current filter.",
      all_codes: "All Codes",
      folder: "Music folder",
      track: "Choose a track to inspect its details and spectrum",
      advanced: "More settings",
      spectral_desc: "Sample tracks for signs of transcoding, upsampling, padding and clipping.",
      md5_desc: "Decode entire tracks and check MD5. Large libraries take longer.",
      cancelled: "Scan cancelled. Results are partial.",
      no_files: "No supported audio or CUE files found.",
      insufficient: "Insufficient data",
      unavailable: "Unable to decode samples. Check the file or FFmpeg.",
      finished: "Fixes processed. Scan again to refresh results.",
    },
  };

  const findingTitles = {
    I007: "文件在扫描时发生变化，请重新扫描",
    E001: "文件为空", E002: "无法读取音频", E003: "FLAC 解码或校验失败",
    E004: "可能是加密文件或其他格式", E301: "CUE 引用的文件不存在",
    W001: "扩展名与音频格式不符", W002: "音频时长为零", W003: "WAV 元数据格式异常",
    W101: "缺少歌曲信息", W102: "同一专辑的艺术家信息不一致",
    W201: "内嵌封面过大", W302: "CUE 编码可能导致乱码",
    W401: "疑似有损转码", W402: "疑似升频", W403: "疑似 24 位补零", W404: "发现严重削波",
    I003: "文件未提供 MD5", I004: "校验超时，可稍后重试", I005: "未能完成校验",
    I006: "频谱分析未得出结论", I101: "未找到音量增益标签", I201: "未找到专辑封面",
  };

  let lang = (navigator.language || "").toLowerCase().startsWith("zh") ? "zh" : "en";
  let currentJob = null;
  let activeJobId = null;
  let previewJobId = null;
  let previewSeq = 0;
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

  let capabilities;
  const collection = createLibraryView({
    $, t, api, switchTab, formatBytes, formatDuration, language: () => lang, findingTitles,
    inspect(path) {
      $("file-input").value = path;
      switchTab("inspect");
      inspectSingleFile();
    }
  });
  function updateTools() {
    const zh = lang === "zh";
    const light = $("server-light");
    light.textContent = capabilities ? (zh ? "本机已连接" : "Local server") : (zh ? "未连接" : "Offline");
    light.classList.toggle("online", !!capabilities);
    const mode = $("match-mode").value;
    $("match-help").textContent = {
      off: zh ? "只做常规体检。" : "Run the standard audit only.",
      exact: zh ? "用 SHA-256 比对完整文件，不会自动删除。" : "Compare entire files by SHA-256. No automatic deletion.",
      audio: zh ? "另比对音频内容、标签与时长。首次扫描较慢。" : "Also compare decoded audio, tags and length. Slower on the first scan.",
    }[mode];
    if (!capabilities) return;
    const notes = [];
    if (mode === "audio" && !capabilities.ffmpeg) {
      notes.push(zh ? "未找到 FFmpeg，仅对 PCM WAV 比对音频内容。文件与标签查重仍可用。" :
        "Without FFmpeg, only PCM WAV supports sample comparison. File and tag matching still work.");
    }
    if (!capabilities.ffmpeg && $("opt-spectral").checked) {
      notes.push(zh ? "当前仅能分析 PCM WAV。分析 FLAC 等格式的频谱需要 FFmpeg。" :
        "Only PCM WAV analysis is available. Install FFmpeg for FLAC and other formats.");
    }
    if (!capabilities.ffmpeg && !capabilities.flac_cli && $("opt-md5").checked) {
      notes.push(zh ? "完整校验需要安装 flac 或 FFmpeg。" : "Full verification needs flac or FFmpeg.");
    }
    $("tool-notice").textContent = notes.join(" ");
    $("tool-notice").classList.toggle("hidden", !notes.length);
  }

  function applyI18n() {
    updateTools();
    document.documentElement.lang = lang === "zh" ? "zh-CN" : "en";
    document.title = "SonicAudit · " + t("tab_audit");
    document.querySelectorAll("[data-i18n]").forEach((el) => {
      el.textContent = t(el.dataset.i18n);
    });
    $("lang-toggle").textContent = lang === "zh" ? "EN" : "中文";
    $("search-input").placeholder = lang === "zh" ? "搜索路径、代码、说明…" : "Search path, code, or message…";
    if (currentJob) {
      if (currentJob.summary) updateScanMeta(currentJob);
      const fixable = currentJob.summary?.fixable ?? 0;
      if (fixable > 0 && !currentJob.fixes_applied) {
        $("btn-fix-preview").textContent = `${t("btn_fix_preview")} (${fixable})`;
      }
      const allCodeBtn = document.querySelector('#code-pills .pill[data-code="all"]');
      if (allCodeBtn) allCodeBtn.textContent = t("all_codes");
      if (currentJob.findings) renderTable();
    }
    if (lastInspectData) renderInspectResult(lastInspectData);
    collection.translate();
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
    window.scrollTo(0, 0);
    if (name === "history") collection.history();
    if (name === "compare") collection.render();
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
      capabilities = h;
      updateTools();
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
    closePreview();
    currentJob = null;
    activeJobId = null;
    $("audit-results").classList.add("hidden");
    $("audit-welcome").classList.add("hidden");
    $("btn-start-scan").disabled = true;
    $("btn-cancel-scan").classList.remove("hidden");
    $("btn-cancel-scan").disabled = true;
    $("progress-elapsed").textContent = "0.0s";
    $("scan-progress").classList.remove("hidden");
    $("progress-bar").style.width = "4%";
    $("progress-label").textContent = lang === "zh" ? "正在发现音频文件…" : "Discovering audio files…";

    try {
      const job = await api("/api/scans", {
        method: "POST",
        body: JSON.stringify({
          directory: dir,
          duplicates: $("match-mode").value,
          refresh: $("opt-refresh").checked,
          spectral: $("opt-spectral").checked,
          verify_md5: $("opt-md5").checked,
          check_replaygain: $("opt-rg").checked,
          check_artwork: $("opt-art").checked,
          check_cue: $("opt-cue").checked,
          workers: Number($("opt-workers").value) || 0,
        }),
      });
      $("btn-cancel-scan").disabled = false;
      currentJob = job;
      activeJobId = job.job_id;
      pollJob(job.job_id);
    } catch (err) {
      $("btn-start-scan").disabled = false;
      $("btn-cancel-scan").classList.add("hidden");
      $("scan-progress").classList.add("hidden");
      $("audit-welcome").classList.remove("hidden");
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
        if (job.status === "completed") $("progress-bar").style.width = "100%";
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

  function updateScanMeta(job) {
    const state = job.status === "completed" ? "已完成" : "已取消";
    $("scan-meta-note").textContent = (lang === "zh" ? state : job.status.toUpperCase()) +
      " · " + job.elapsed_sec.toFixed(2) + "s";
  }

  function renderAuditDashboard(job) {
    $("audit-results").classList.remove("hidden");
    collection.scanned(job);
    const partial = job.status === "cancelled";
    const empty = !job.audio_files_scanned && !job.cue_files_scanned;
    $("result-note").textContent = [partial ? t("cancelled") : empty ? t("no_files") : "", job.directory].filter(Boolean).join(" · ");
    const score = partial || empty ? 0 : job.health_score;
    $("score-num").textContent = partial || empty ? "—" : String(score);
    const arc = $("gauge-arc");
    const circ = 314.16;
    arc.style.strokeDashoffset = String(circ * (1 - score / 100));
    arc.style.stroke = score >= 85 ? "var(--accent)" : score >= 60 ? "var(--warn)" : "var(--err)";

    $("kpi-audio").textContent = String(job.audio_files_scanned ?? 0);
    $("kpi-cue").textContent = String(job.cue_files_scanned ?? 0);
    $("kpi-err").textContent = String(job.summary?.errors ?? 0);
    $("kpi-warn").textContent = String(job.summary?.warnings ?? 0);
    $("kpi-info").textContent = String(job.summary?.info ?? 0);
    updateScanMeta(job);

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
        const hay = `${f.code} ${findingTitles[f.code] || ""} ${f.rel_path || f.path} ${f.message} ${f.fix_hint || ""}`.toLowerCase();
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
      td.textContent = findings.length ? t("no_match")
        : currentJob.status === "cancelled" ? t("cancelled")
        : currentJob.audio_files_scanned || currentJob.cue_files_scanned ? t("empty_ok") : t("no_files");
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
      badge.textContent = t({ error: "filter_err", warning: "filter_warn", info: "filter_info" }[f.severity]);
      tdSev.appendChild(badge);

      const tdCode = document.createElement("td");
      tdCode.className = "mono";
      tdCode.textContent = f.code;

      const tdPath = document.createElement("td");
      tdPath.className = "mono path-cell";
      tdPath.textContent = f.rel_path || f.path;

      const tdMsg = document.createElement("td");
      let description = tdMsg;
      if (lang === "zh" && findingTitles[f.code]) {
        description = document.createElement("details");
        const title = document.createElement("summary");
        title.textContent = findingTitles[f.code];
        description.appendChild(title);
        tdMsg.appendChild(description);
      }
      const msgDiv = document.createElement("div");
      msgDiv.textContent = f.message;
      description.appendChild(msgDiv);
      if (f.fix_hint) {
        const hint = document.createElement("div");
        hint.className = "hint";
        hint.textContent = f.fix_hint;
        description.appendChild(hint);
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
  function closePreview() {
    previewSeq++;
    previewJobId = null;
    $("btn-apply-fixes").disabled = true;
    $("fix-drawer").classList.add("hidden");
  }

  async function openFixPreview() {
    if (currentJob?.status !== "completed" || currentJob.fixes_applied) return;
    closePreview();
    const request = previewSeq;
    const jobId = currentJob.job_id;
    try {
      const data = await api(`/api/scans/${encodeURIComponent(jobId)}/fixes`);
      if (request !== previewSeq || jobId !== activeJobId) return;
      previewJobId = jobId;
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
        const action = lang === "zh" && item.status === "dry_run"
          ? (item.code === "W302" ? "转换为 UTF-8" : "重命名为 " + item.target_name)
          : item.detail;
        detail.textContent = item.path + " · " + action;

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
      const count = data.fixes.filter(item => item.status === "dry_run").length;
      $("btn-apply-fixes").classList.remove("hidden");
      $("btn-apply-fixes").disabled = !count;
      $("btn-apply-fixes").textContent = t("btn_apply_fixes") + " (" + count + ")";
      $("fix-drawer").classList.remove("hidden");
      $("fix-drawer").scrollIntoView({ block: "nearest" });
    } catch (err) {
      if (request === previewSeq) showError("scan-error", err.message);
    }
  }

  async function applyFixesNow() {
    const jobId = previewJobId;
    if (!jobId || jobId !== currentJob?.job_id || $("btn-apply-fixes").disabled) return;
    $("btn-start-scan").disabled = true;
    $("btn-fix-preview").disabled = true;
    $("btn-close-fix").disabled = true;
    $("btn-apply-fixes").disabled = true;
    try {
      const data = await api(`/api/scans/${encodeURIComponent(jobId)}/fixes/apply`, {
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
        d.textContent = r.path + " · " + r.detail;
        head.append(b, d);
        card.appendChild(head);
        list.appendChild(card);
      }
      previewJobId = null;
      $("result-note").textContent = t("finished");
      currentJob.fixes_applied = true;
      $("btn-apply-fixes").classList.add("hidden");
      $("btn-fix-preview").classList.add("hidden");
    } catch (err) {
      closePreview();
      showError("scan-error", err.message);
    } finally {
      $("btn-start-scan").disabled = false;
      $("btn-fix-preview").disabled = false;
      $("btn-close-fix").disabled = false;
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
    if (n >= 1073741824) return (n / 1073741824).toFixed(2) + " GB";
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
    alertEl.textContent = "";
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

    if (!d.forensics && ["insufficient", "unavailable"].includes(d.analysis_status)) {
      alertEl.classList.remove("hidden");
      alertEl.classList.add("alert-warn");
      alertEl.textContent = [alertEl.textContent, t(d.analysis_status)].filter(Boolean).join(" · ");
    }
    const info = d.audio_info || {};
    const tele = $("insp-telemetry");
    tele.textContent = "";
    const cards = [
      [lang === "zh" ? "采样率" : "Sample Rate", info.sample_rate ? `${(info.sample_rate / 1000).toFixed(1)} kHz` : "--"],
      [lang === "zh" ? "位深" : "Bit Depth", info.bits_per_sample ? `${info.bits_per_sample}-bit` : "--"],
      [lang === "zh" ? "声道" : "Channels", info.channels ? `${info.channels}ch` : "--"],
      [lang === "zh" ? "时长" : "Duration", formatDuration(info.duration)],
      [lang === "zh" ? "文件大小" : "File Size", formatBytes(d.size_bytes || 0)],
      [lang === "zh" ? "封面" : "Cover Art", d.embedded_art_kb ? `${d.embedded_art_kb} KB` : (lang === "zh" ? "无" : "None")],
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
      const zh = lang === "zh";
      function verdict(title, applicable, evaluated, suspected, detail, normal) {
        if (!applicable) return [title, "N/A", "", zh ? "此格式不适用。" : "Not applicable to this format."];
        if (!evaluated) return [title, t("insufficient"), "", zh ? "采样片段缺少有效信号，无法判断。" : "Too little usable signal in the samples."];
        return suspected
          ? [title, zh ? "可疑" : "Suspected", "warn", detail]
          : [title, zh ? "未发现异常" : "No flag", "ok", normal];
      }
      const runs = zh ? `采样片段中有 ${f.clipped_runs} 处连续满幅信号。` : `${f.clipped_runs} full-scale runs in sampled audio.`;
      const verdicts = [
        verdict(zh ? "有损转码" : "Transcoding", true, f.spectral_evaluated, f.is_lossy_transcode,
          f.transcode_detail, zh ? "未检测到典型的高频截断。" : "No typical sharp cutoff detected."),
        verdict(zh ? "升频" : "Upsampling", info.sample_rate >= 88200, f.spectral_evaluated, f.is_upsampled_hires,
          f.upsample_detail, zh ? "未检测到典型升频特征。" : "No typical upsampling pattern detected."),
        verdict(zh ? "24 位补零" : "24-bit padding", info.bits_per_sample === 24, f.depth_evaluated, f.is_fake_24bit,
          f.fake_24bit_detail, zh ? "未检测到明显补零，无法据此确认原始位深。" : "No obvious zero padding. Original bit depth is unknown."),
        verdict(zh ? "严重削波" : "Heavy clipping", true, true, f.clipped_runs >= 20, runs, runs),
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
      $("spec-readout").textContent = lang === "zh" ? "移动指针查看频率" : "Hover chart";
      drawSpectrumCanvas(currentSpectrum, null);
    } else {
      fWrap.classList.add("hidden");
      currentSpectrum = null;
      $("spec-readout").textContent = lang === "zh" ? "移动指针查看频率" : "Hover chart";
    }

    // Tags
    const tagsGrid = $("insp-tags");
    tagsGrid.textContent = "";
    const tags = d.tags || {};
    const tagPairs = [
      [lang === "zh" ? "曲名" : "Title", tags.title || "—"],
      [lang === "zh" ? "艺术家" : "Artist", tags.artist || "—"],
      [lang === "zh" ? "专辑" : "Album", tags.album || "—"],
      [lang === "zh" ? "专辑艺术家" : "AlbumArtist", tags.album_artist || "—"],
      ["ReplayGain", tags.has_rg ? (lang === "zh" ? "已有" : "Present") : (lang === "zh" ? "缺失" : "Missing")],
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
    ctx.fillStyle = "#100f0e";
    ctx.fillRect(0, 0, W, H);

    if (!spec || !spec.points || !spec.points.length) {
      ctx.fillStyle = "#b6b1a8";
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
    ctx.strokeStyle = "#332f28";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#b6b1a8";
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
      { hz: 22050, label: "22.05k CD", color: "rgba(207,212,230,0.85)" },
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
    grad.addColorStop(0, "rgba(232, 191, 118, 0.42)");
    grad.addColorStop(0.65, "rgba(203, 150, 73, 0.16)");
    grad.addColorStop(1, "rgba(232, 191, 118, 0.02)");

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
    ctx.strokeStyle = "#f0ca86";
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

      ctx.fillStyle = "#fff0b9";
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
  $("btn-close-fix").addEventListener("click", closePreview);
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
    $("spec-readout").textContent = lang === "zh" ? "移动指针查看频率" : "Hover chart";
  });
  window.addEventListener("resize", () => {
    if (currentSpectrum) drawSpectrumCanvas(currentSpectrum, null);
  });

  $("match-mode").addEventListener("change", updateTools);
  $("opt-spectral").addEventListener("change", updateTools);
  $("opt-md5").addEventListener("change", updateTools);
  applyI18n();
  loadHealth();
})();
