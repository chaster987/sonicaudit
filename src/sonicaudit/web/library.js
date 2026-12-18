"use strict";
/* The archive is read-only. It never replaces a live job or its repair plan. */
function createLibraryView({ $, t, api, switchTab, formatBytes, formatDuration, language, inspect, findingTitles }) {
  const local = (zh, en) => language() === "zh" ? zh : en;
  const kindLabel = kind => t(kind === "exact" ? "match_exact" : kind);
  const date = seconds => new Date(seconds * 1000).toLocaleString(language(), { hour12: false });
  const name = item => item.title || item.path.split(/[\\/]/).pop();
  const read = path => api("/api/" + path, {
    headers: { "X-SonicAudit-Token": document.querySelector('meta[name="sa-token"]').content }
  });
  let latest, source, selected, archive, historyRequest = 0;
  let limit = 80;

  function el(tag, text, cls) {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  }
  function button(text, click, cls = "link") {
    const node = el("button", text, cls);
    node.addEventListener("click", click);
    return node;
  }
  function stats(s) {
    return local(
      `复用 ${s.reused}　新增 ${s.added}　变更 ${s.changed}　移出 ${s.removed}`,
      `${s.reused} reused · ${s.added} new · ${s.changed} changed · ${s.removed} removed`
    );
  }
  function updateStrip() {
    if (!latest) return;
    const s = latest.stats;
    $("index-stats").textContent = s.storage_error || stats(s);
    $("open-compare").hidden = s.duplicate_mode === "off";
    $("open-compare").textContent = local(`重复音乐 · ${s.groups} 组 →`, `Duplicates · ${s.groups} groups →`);
  }
  function choose(data) {
    source = data;
    selected = null;
    limit = 80;
    $("kind").value = "all";
    $("group-search").value = "";
  }
  function current() {
    choose(latest);
    switchTab("compare");
  }
  $("open-compare").onclick = current;
  $("current-comparison").onclick = current;

  function render() {
    const groups = source?.duplicates || [];
    const s = source?.stats;
    $("current-comparison").hidden = !latest || source === latest;
    $("comparison-source").textContent = source?.directory || "";
    $("comparison").replaceChildren();
    $("groups").replaceChildren();
    $("group-nav").hidden = !groups.length;
    const note = $("comparison-note");
    note.replaceChildren();
    if (!source || s.duplicate_mode === "off") {
      note.append(button(local("前往曲库体检，选择查重方式 →", "Choose a comparison mode in Library Audit →"), () => {
        switchTab("audit");
        $("match-mode").focus();
      }));
      return;
    }
    const space = formatBytes(s.duplicate_bytes);
    note.textContent = local(
      `共 ${groups.length} 组 · 仅按完全相同的文件估算，可节省 ${space}。同一首歌可能出现在不同类型中。`,
      `${groups.length} groups · ${space} in exact copies only. Tracks may appear under multiple match types.`
    );
    if (s.pcm_skipped) note.append(local(` 未完成音频比对 ${s.pcm_skipped} 首。`, ` PCM unavailable for ${s.pcm_skipped} tracks.`));
    if (source.status === "cancelled") note.textContent = t("cancelled");
    if (!groups.length) return;
    const q = $("group-search").value.trim().toLowerCase();
    const kind = $("kind").value;
    const filtered = groups.filter(group => (kind === "all" || group.kind === kind) &&
      (!q || group.tracks.some(x => [x.path, x.artist, x.album, x.title].join(" ").toLowerCase().includes(q))));
    if (!filtered.length) {
      $("groups").textContent = t("no_match");
      return;
    }
    if (!filtered.includes(selected)) selected = filtered[0];
    for (const group of filtered.slice(0, limit)) {
      const first = group.tracks[0];
      const row = button("", () => {
        selected = group;
        for (const item of $("groups").children) item.removeAttribute("aria-current");
        row.setAttribute("aria-current", "true");
        compare(group);
      }, "group-row");
      if (selected === group) row.setAttribute("aria-current", "true");
      row.append(el("strong", name(first)), el("small", [kindLabel(group.kind), first.artist,
        local(group.tracks.length + " 份", group.tracks.length + " files")].filter(Boolean).join(" · ")));
      $("groups").append(row);
    }
    if (filtered.length > limit) $("groups").append(button(t("btn_more"), () => { limit += 80; render(); }));
    compare(selected);
  }
  async function moveFile(btn, track, group, index) {
    const restoring = !group;
    const message = restoring
      ? local("恢复到原路径？已有文件不会被覆盖。", "Restore to the original path without overwriting?")
      : local("隔离这份副本？引用它的播放列表或 CUE 可能失效。文件仍占用磁盘空间，可在扫描历史中恢复。",
              "Move this copy into quarantine? Playlists or CUE references may break. This retains the file on disk. Restore it from History.");
    if (!window.confirm(message + "\n\n" + track.path)) return;
    btn.disabled = true;
    const payload = restoring ? {id:track.id} : {
      job_id: source.job_id, group: source.duplicates.indexOf(group), item:index
    };
    try {
      await api(restoring ? "/api/quarantine/restore" : "/api/quarantine", {
        method: "POST", body: JSON.stringify({ ...payload, confirm:true })
      });
      if (restoring) await history();
      else {
        track.isolated = true;
        btn.textContent = local("已隔离，请重新扫描", "Quarantined. Scan again.");
      }
    } catch (err) {
      btn.disabled = false;
      window.alert(err.message);
    }
  }
  function compare(group) {
    const pane = $("comparison");
    const explanation = {
      exact: local("文件 SHA-256 一致，包括标签和封面。", "File SHA-256 matches, including tags and artwork."),
      pcm: local("采样率、声道数及解码后的采样一致。标签、封面或容器可能不同。", "Matching samples, rate and channels. Tags, art or containers can differ."),
      possible: local("歌手、曲名相同，时长相差不超过 2 秒。可能是不同母带，请试听后判断。", "Same artist and title, within two seconds. These may be different masters.")
    };
    pane.replaceChildren(el("h2", kindLabel(group.kind)), el("p", explanation[group.kind], "muted"));
    const grid = el("div", null, "versions");
    const matrix = el("table");
    const tbody = el("tbody");
    const different = el("input");
    different.type = "checkbox";
    const toggle = el("label", null, "difference");
    toggle.append(different, local(" 只看差异", " Differences only"));
    pane.append(toggle);
    different.onchange = () => matrix.classList.toggle("only-different", different.checked);
    const tracks = group.tracks;
    function line(label, values, permanent = false) {
      const row = el("tr");
      if (!permanent) row.className = new Set(values).size > 1 ? "different" : "same";
      row.append(el("th", label));
      for (const value of values) {
        const cell = el("td");
        if (value instanceof Node) cell.append(value);
        else cell.textContent = value || "—";
        row.append(cell);
      }
      tbody.append(row);
    }
    line(local("曲目", "Track"), tracks.map((x,i) => String(i+1).padStart(2,"0") + "  " + name(x)), true);
    // Keep the root in the heading. Preserve the full path for inspection.
    const root = source.root || source.directory;
    line(local("路径", "Path"), tracks.map(track => {
      const relative = track.path.startsWith(root) ? track.path.slice(root.length).replace(/^[\\/]/, "") : track.path;
      const path = el("span", relative, "mono");
      path.title = track.path;
      return path;
    }), true);
    const fields = [
      [local("歌手","Artist"), x => x.artist], [local("专辑","Album"), x => x.album],
      [local("格式","Format"), x => x.format], [local("时长","Duration"), x => formatDuration(x.duration)],
      [local("采样率","Rate"), x => x.rate && x.rate + " Hz"],
      [local("位深","Depth"), x => x.bits && x.bits + " bit"],
      [local("声道","Channels"), x => x.channels],
      [local("码率","Bitrate"), x => x.bitrate && Math.round(x.bitrate / 1000) + " kbps"],
      [local("大小","Size"), x => formatBytes(x.size)], [local("体检代码","Issues"), x => x.issues.join(", ")],
      ["SHA-256", x => x.sha256?.slice(0, 12)]
    ];
    for (const [label, field] of fields) line(label, tracks.map(field));
    if (source === latest && source.status === "completed") line(t("col_act"), tracks.map((track, i) => {
      const actions = el("div", null, "track-actions");
      actions.append(button(t("tab_inspect"), () => inspect(track.path)));
      if (group.kind === "exact" && track.links === 1 && !source.fixes_applied) {
        const action = button(local("隔离副本", "Quarantine"), () => moveFile(action, track, group, i));
        if (track.isolated) {
          action.disabled = true;
          action.textContent = local("已隔离", "Quarantined");
        }
        actions.append(action);
      }
      return actions;
    }), true);
    matrix.append(tbody);
    grid.append(matrix);
    pane.append(grid);
  }
  function displayArchive() {
    const box = $("history-record");
    box.replaceChildren();
    if (!archive) return;
    const { row, data } = archive;
    const heading = el("div", null, "section-heading");
    heading.append(el("h2", date(row.finished)), button(t("compare") + " →", () => {
      choose({ ...data, directory: date(row.finished) + " · " + row.directory });
      switchTab("compare");
    }), button(local("沿用设置","Reuse settings"), () => {
      const opts = data.options;
      $("dir-input").value = row.directory;
      $("match-mode").value = opts.duplicates;
      for (const [key, option] of Object.entries({spectral:"spectral", md5:"verify_md5", art:"check_artwork", rg:"check_replaygain", cue:"check_cue"})) {
        $("opt-" + key).checked = opts[option];
      }
      $("opt-refresh").checked = false;
      $("opt-workers").value = [0, 1, 4, 8].includes(opts.workers) ? String(opts.workers) : "0";
      $("match-mode").dispatchEvent(new Event("change"));
      switchTab("audit");
      $("dir-input").focus();
    }));
    box.append(heading, el("p", row.directory), el("p", stats(row), "muted"));
    const counts = local(
      `音频 ${row.audio}　CUE ${row.cue}　错误 ${row.errors}　警告 ${row.warnings}　提示 ${row.info}`,
      `${row.audio} tracks · ${row.cue} CUE · ${row.errors} errors · ${row.warnings} warnings · ${row.info} notices`
    );
    box.append(el("p", counts));
    const list = el("div", null, "archive-findings");
    let offset = 0;
    const more = button(t("btn_more"), append);
    function append() {
      for (const item of data.findings.slice(offset, offset + 100)) {
        const line = el("div");
        line.append(el("b", item.code), el("span", item.path), el("span", language() === "zh" ? (findingTitles[item.code] || item.message) : item.message, "muted"));
        list.append(line);
      }
      offset += 100;
      more.hidden = offset >= data.findings.length;
    }
    append();
    box.append(list, more);
  }
  async function history() {
    const request = ++historyRequest;
    const list = $("history-list");
    archive = null;
    displayArchive();
    list.replaceChildren();
    try {
      const [rows, items] = await Promise.all([read("history"), read("quarantine")]);
      if (request !== historyRequest) return;
      const bin = $("quarantine");
      bin.replaceChildren();
      if (items.length) bin.append(el("h2", local("已隔离的副本", "Quarantined copies")));
      for (const item of items) {
        const row = el("div", null, "scan-strip");
        const restore = button(local("恢复", "Restore"), () => moveFile(restore, item));
        row.append(el("span", item.path), restore);
        bin.append(row);
      }
      if (!rows.length) list.textContent = local("还没有完整扫描记录。", "No completed scans yet.");
      for (const row of rows) {
        const item = button("", async () => {
          const pending = ++historyRequest;
          try {
            const data = await read("history/" + row.id);
            if (pending !== historyRequest) return;
            archive = { row, data };
            displayArchive();
            $("history-record").scrollIntoView({block:"start"});
          } catch (error) {
            if (pending === historyRequest) $("history-record").textContent = error.message;
          }
        }, "history-row");
        item.append(el("time", date(row.finished)), el("strong", row.directory),
          el("span", local(`${row.audio} 首 · 复用 ${row.reused} · ${row.groups} 组重复 · ${row.errors} 错误`,
            `${row.audio} tracks · ${row.reused} reused · ${row.groups} groups · ${row.errors} errors`)),
          el("span", row.elapsed_sec + "s  ↗", "mono"));
        list.append(item);
      }
    } catch (error) {
      if (request === historyRequest) list.textContent = error.message;
    }
  }
  $("reload-history").onclick = history;
  $("group-search").oninput = $("kind").onchange = () => { limit = 80; render(); };
  return {
    history, render,
    scanned(job) { latest = job; choose(job); updateStrip(); },
    translate() {
      $("group-search").placeholder = local("搜索曲名、歌手、路径", "Track, artist or path");
      $("kind").setAttribute("aria-label", t("all_matches"));
      updateStrip();
      if ($("tab-compare").classList.contains("active")) render();
      if ($("tab-history").classList.contains("active")) history();
    }
  };
}
