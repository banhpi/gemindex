(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);
  let lastReport = null;
  let busy = false;

  const SUMMARY_LABELS = {
    heroes_added: "New heroes",
    heroes_removed: "Removed heroes",
    heroes_changed: "Heroes with changed values",
    progression_changed_tables: "Progression tables changed",
    hero_stat_heroes_changed: "Hero stat heroes changed",
    skills_added: "New skills",
    skills_removed: "Removed skills",
    skills_changed: "Skills changed",
    values_changed: "Values changed",
    new_item_count: "New item IDs",
    new_item_ids: "New item IDs",
    equipment_rows_added: "New equipment rows",
    equipment_rows_changed: "Equipment rows changed",
    crafting_items_added: "New crafting items",
    crafting_recipes_added: "New crafting recipes",
    crafting_recipes_changed: "Crafting recipes changed",
    sets_added: "New equipment sets",
    sets_changed: "Changed equipment sets",
    item_records_added: "New item records",
    item_records_changed: "Item records changed",
    item_table_rows_old: "Item table rows before",
    item_table_rows_new: "Item table rows after",
    enhancement_ladders_added: "New enhancement ladders",
    enhancement_ladders_changed: "Changed enhancement ladders",
    enhancement_upgrades_added: "New upgrade recipes",
    crafted_items_added: "New crafted-item entries",
    crafted_items_changed: "Changed crafted-item entries",
    monsters_added: "New monsters",
    monsters_removed: "Removed monsters",
    monsters_changed: "Monsters with changed stats/values",
    native_monster_rows_old: "Native monster rows before",
    native_monster_rows_new: "Native monster rows after",
    new_native_maps: "New native maps",
    removed_native_maps: "Removed native maps",
    changed_native_maps: "Native maps changed",
    map_monsters_added: "New map-monster links",
    map_monsters_removed: "Removed map-monster links",
    map_spawn_points_delta: "Spawn point delta",
    spawn_list_rows_delta: "Spawn-list row delta",
    map_spawn_rows_net_change: "Spawn-list row net change",
    map_regions_added: "New map regions",
    map_regions_changed: "Map regions changed",
    farm_rows_added: "New farm rows",
    field_bosses_added: "New field bosses",
    field_bosses_changed: "Field bosses changed",
  };

  const HIDDEN_SUMMARY_KEYS = new Set([
    "values_changed", "new_item_ids", "spawn_totals_old", "spawn_totals_new",
    "new_item_count",
  ]);

  function esc(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    }[c]));
  }

  function fmtBytes(n) {
    if (n == null) return "—";
    if (n < 1024) return `${n} B`;
    if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
    return `${(n / 1024 / 1024).toFixed(2)} MB`;
  }

  function fmtValue(value) {
    if (value === true) return "yes";
    if (value === false) return "no";
    if (value == null) return "—";
    if (Array.isArray(value)) return value.length ? value.join(", ") : "none";
    if (typeof value === "object") return JSON.stringify(value);
    return String(value);
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    let body = null;
    try { body = await res.json(); } catch (_) { /* ignore */ }
    if (!res.ok) {
      throw new Error((body && (body.detail || body.error)) || `HTTP ${res.status}`);
    }
    return body;
  }

  function setBusy(flag, text) {
    busy = flag;
    $("busy").classList.toggle("hidden", !flag);
    if (text) $("busyText").textContent = text;
    $("checkBtn").disabled = flag;
    $("applyBtn").disabled = flag;
    $("discardBtn").disabled = flag;
  }

  async function loadStatus() {
    try {
      const st = await api("/api/status");
      const m = st.manifest;
      $("statusChips").innerHTML = `
        <span class="chip" title="Reference PatchTable SHA-256">ref ${esc(m.reference_sha256.slice(0, 12))}</span>
        <span class="chip">${esc(m.steps.length)} pipeline steps</span>
        <span class="chip">${esc(m.managed_outputs)} managed files</span>
        <span class="chip">${esc(st.rollback_count)} rollback snapshot${st.rollback_count === 1 ? "" : "s"}</span>
      `;
    } catch (err) {
      $("statusChips").innerHTML = `<span class="chip">status error</span>`;
    }
  }

  function sourceBox(report) {
    const s = report.source || {};
    const match = s.source_matches_reference
      ? `<strong style="color: var(--good)">matches the current reference build</strong>`
      : `<strong style="color: var(--accent)">new build — differs from current reference</strong>`;
    const ref = !s.source_matches_reference && s.reference_sha256
      ? ` · reference ${esc(s.reference_sha256.slice(0, 16))}… (${esc(fmtBytes(s.reference_bytes))})`
      : "";
    const root = s.root_patchfile || {};
    let rootChange = " (same bytes as before)";
    if (root.changed) {
      const prev = root.previous_sha256
        ? `previous ${esc(String(root.previous_sha256).slice(0, 12))}… → `
        : "new file ";
      rootChange = ` (${prev}${esc(String(root.sha256 || "").slice(0, 12))}…)`;
    }
    const rootLine = s.root_patchfile_overwritten
      ? `<div><strong>Project patchfile:</strong> <code>${esc(root.path || "PatchTable_latest.bin")}</code> overwritten with the extracted file${rootChange}.</div>`
      : "";
    const backupLine = s.root_patchfile_overwritten && root.backup_path
      ? `<div><strong>Old patchfile backup:</strong> <code>${esc(root.backup_path)}</code> · restore: <code>${esc(root.restore_command || "")}</code></div>`
      : "";
    return `
      <div><strong>Source:</strong> ${esc(s.method || "?")} · ${esc(s.label || "")}</div>
      <div><strong>SHA-256:</strong> <code>${esc(s.sha256 || "")}</code> (${esc(fmtBytes(s.bytes))}) — ${match}${ref}</div>
      ${rootLine}
      ${backupLine}
    `;
  }

  function summaryGrid(summary) {
    const entries = Object.entries(summary || {}).filter(([k, v]) => {
      if (HIDDEN_SUMMARY_KEYS.has(k)) return false;
      if (v == null) return false;
      if (typeof v === "number" && v === 0) return false;
      if (typeof v === "boolean" && v === false) return false;
      if (Array.isArray(v) && !v.length) return false;
      return true;
    });
    // Show aggregate new-item count once, not the full ID array here.
    if (summary && typeof summary.new_item_count === "number") {
      entries.unshift(["new_item_count", summary.new_item_count]);
    }
    if (!entries.length) return "";
    return `<div class="summary-grid">${entries.map(([k, v]) => {
      const label = SUMMARY_LABELS[k] || k.replace(/_/g, " ");
      const text = fmtValue(v);
      const isList = Array.isArray(v);
      const shown = isList && text.length > 220 ? text.slice(0, 217) + "…" : text;
      return `<div class="summary-item"><span class="k">${esc(label)}</span><span class="v ${isList ? "list" : ""}">${esc(shown)}</span></div>`;
    }).join("")}</div>`;
  }

  function renderDomain(domain) {
    if (!domain.changed) {
      return `
        <section class="card domain-card">
          <div class="domain-head"><span class="domain-name">${esc(domain.label)}</span><span class="muted">unchanged</span></div>
          <p class="domain-desc">${esc(domain.description || "")}</p>
          <p class="domain-headline muted">No differences.</p>
        </section>`;
    }
    const detailsJson = JSON.stringify(domain.details || {}, null, 2);
    const hasDetails = detailsJson && detailsJson !== "{}";
    return `
      <section class="card domain-card changed">
        <div class="domain-head">
          <span class="domain-name">${esc(domain.label)}</span>
          <span class="muted">${esc(domain.files_changed)} file${domain.files_changed === 1 ? "" : "s"} changed</span>
        </div>
        <p class="domain-desc">${esc(domain.description || "")}</p>
        <p class="domain-headline"><strong>${esc(domain.headline || "Changed")}</strong></p>
        ${summaryGrid(domain.summary)}
        ${hasDetails ? `<details><summary>Show exact semantic diff (JSON)</summary><pre class="json">${esc(detailsJson)}</pre></details>` : ""}
        <details><summary>Changed files in this domain</summary><pre class="json">${esc((domain.file_changes || []).join("\n"))}</pre></details>
      </section>`;
  }

  function renderFiles(report) {
    const changes = report.file_changes || [];
    if (!changes.length) {
      $("filesTableWrap").innerHTML = `<p class="empty">No files need to change.</p>`;
      $("fileCount").textContent = "(0)";
      return;
    }
    $("fileCount").textContent = `(${changes.length})`;
    const rows = changes.map((c) => `
      <tr>
        <td><span class="tag ${esc(c.change)}">${esc(c.change)}</span></td>
        <td class="path">${esc(c.path)}</td>
        <td>${esc(c.domain)}</td>
        <td>${esc(fmtBytes(c.old_bytes))} → ${esc(fmtBytes(c.new_bytes))}</td>
      </tr>`).join("");
    $("filesTableWrap").innerHTML = `
      <table class="files-table">
        <thead><tr><th>Change</th><th>File</th><th>Domain</th><th>Size</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  }

  function renderReport(report) {
    lastReport = report;
    $("resultSection").classList.remove("hidden");
    const badge = $("resultBadge");
    badge.className = `badge ${report.status}`;
    badge.textContent = {
      up_to_date: "Up to date",
      update_available: "Update available",
      blocked: "Blocked",
      applied: "Applied",
    }[report.status] || report.status;

    $("resultMeta").textContent = `plan ${report.plan_id} · ${report.created_at} · ${report.managed_files} managed files compared · ${report.changed_file_count} changed`;
    $("sourceBox").innerHTML = sourceBox(report);

    const warnBox = $("warningBox");
    const warnings = report.warnings || [];
    warnBox.classList.toggle("hidden", !warnings.length);
    warnBox.textContent = warnings.join("\n");

    const errBox = $("errorBox");
    const errors = report.errors || [];
    errBox.classList.toggle("hidden", !errors.length);
    errBox.textContent = errors.join("\n");

    $("applyResult").classList.add("hidden");
    const canApply = report.status === "update_available" && report.changed_file_count > 0;
    $("applyBtn").classList.toggle("hidden", !canApply);
    $("discardBtn").classList.toggle("hidden", !canApply);

    const grid = $("domainGrid");
    grid.innerHTML = Object.values(report.domains || {}).map(renderDomain).join("");
    renderFiles(report);
    if (canApply) $("filesDetails").open = true;
  }

  function showSourceError(message) {
    const box = $("sourceError");
    box.textContent = message;
    box.classList.toggle("hidden", !message);
  }

  async function runCheck() {
    if (busy) return;
    showSourceError("");
    setBusy(true, "Pulling PatchTable and rebuilding candidate content in staging…");
    const sourcePath = $("sourcePath").value.trim();
    try {
      const payload = sourcePath ? { source_path: sourcePath } : {};
      const report = await api("/api/check", { method: "POST", body: JSON.stringify(payload) });
      renderReport(report);
      await loadStatus();
      if (report.status === "update_available") {
        $("resultSection").scrollIntoView({ behavior: "smooth", block: "start" });
      }
    } catch (err) {
      showSourceError(err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  async function runApply() {
    if (busy || !lastReport || lastReport.status !== "update_available") return;
    if (!window.confirm(`Apply ${lastReport.changed_file_count} changed file(s)? A rollback snapshot will be saved first.`)) return;
    setBusy(true, "Saving rollback snapshot and writing changed files…");
    try {
      const result = await api("/api/apply", {
        method: "POST",
        body: JSON.stringify({ plan_id: lastReport.plan_id }),
      });
      lastReport = { ...lastReport, status: "applied", applied_at: new Date().toISOString() };
      $("resultBadge").className = "badge applied";
      $("resultBadge").textContent = "Applied";
      $("applyBtn").classList.add("hidden");
      $("discardBtn").classList.add("hidden");
      const box = $("applyResult");
      box.classList.remove("hidden");
      box.textContent = result.message || "Applied.";
      $("rollbackResult").classList.add("hidden");
      await Promise.all([loadRollbacks(), loadStatus()]);
    } catch (err) {
      const box = $("applyResult");
      box.className = "alert error";
      box.classList.remove("hidden");
      box.textContent = err.message || String(err);
    } finally {
      setBusy(false);
    }
  }

  async function runDiscard() {
    if (busy || !lastReport) return;
    if (!window.confirm("Discard this staged update plan? No live files will change.")) return;
    setBusy(true, "Discarding staged files…");
    try {
      await api("/api/discard", {
        method: "POST",
        body: JSON.stringify({ plan_id: lastReport.plan_id }),
      });
      lastReport = null;
      $("resultSection").classList.add("hidden");
      $("sourcePath").focus();
    } catch (err) {
      showSourceError(err.message || String(err));
    } finally {
      setBusy(false);
    }
  }

  async function loadRollbacks() {
    const list = $("rollbacksList");
    try {
      const data = await api("/api/rollbacks");
      const items = data.rollbacks || [];
      if (!items.length) {
        list.innerHTML = `<p class="empty">No rollback snapshots yet.</p>`;
        return;
      }
      list.innerHTML = items.map((item) => `
        <div class="rollback-item">
          <div class="rollback-meta">
            <strong>${esc(item.run_id)}</strong> · ${esc(item.created_at || "")}${item.restored_at ? ` · restored ${esc(item.restored_at)}` : ""}<br>
            ${esc(item.file_count)} file${item.file_count === 1 ? "" : "s"} · source ${esc(String(item.source_sha256 || "").slice(0, 12))}…<br>
            <code>${esc(item.restore_command || "")}</code>
          </div>
          <button class="danger small rollback-btn" type="button" data-run="${esc(item.run_id)}">Restore this snapshot</button>
        </div>`).join("");
      list.querySelectorAll(".rollback-btn").forEach((btn) => {
        btn.addEventListener("click", () => runRollback(btn.dataset.run));
      });
    } catch (err) {
      list.innerHTML = `<p class="empty">Could not load rollback snapshots: ${esc(err.message)}</p>`;
    }
  }

  async function runRollback(runId) {
    if (busy) return;
    if (!window.confirm(`Restore rollback snapshot ${runId}? This overwrites the files from that apply and removes files it created.`)) return;
    setBusy(true, "Restoring rollback snapshot…");
    const box = $("rollbackResult");
    box.className = "alert success hidden";
    try {
      const result = await api("/api/rollback", {
        method: "POST",
        body: JSON.stringify({ run_id: runId }),
      });
      box.textContent = result.message || "Restored.";
      box.classList.remove("hidden");
      await Promise.all([loadRollbacks(), loadStatus()]);
      if (lastReport) {
        $("resultBadge").className = "badge update_available";
        $("resultBadge").textContent = "Restored — run check again";
        $("applyResult").classList.add("hidden");
      }
    } catch (err) {
      box.className = "alert error";
      box.textContent = err.message || String(err);
      box.classList.remove("hidden");
    } finally {
      setBusy(false);
    }
  }

  $("checkBtn").addEventListener("click", runCheck);
  $("applyBtn").addEventListener("click", runApply);
  $("discardBtn").addEventListener("click", runDiscard);
  $("refreshRollbacks").addEventListener("click", () => { loadStatus(); loadRollbacks(); });
  $("sourcePath").addEventListener("keydown", (event) => {
    if (event.key === "Enter") runCheck();
  });

  loadStatus();
  loadRollbacks();
})();
