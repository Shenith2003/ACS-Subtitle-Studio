"use strict";

const Batch = (() => {
  const folder = $("batch-folder");
  const srtFolder = $("batch-srt-folder");
  const method = $("batch-method");
  const model = $("batch-model");
  const language = $("batch-language");
  const selectAll = $("batch-all");
  const start = $("batch-start");
  const cancel = $("batch-cancel");
  const views = new Map();
  let plan = null;
  let record = null;
  let busy = false;
  let pending = false;
  let scannedPaths = "";

  for (const [target, source] of [[method, "match-method"], [model, "model"], [language, "language"]]) {
    for (const option of $(source).options) target.add(option.cloneNode(true));
  }

  function show() {
    video.pause();
    $("editor-actions").hidden = $("editor-view").hidden = true;
    $("batch-back").hidden = $("batch-view").hidden = false;
    if (!plan) folder.focus();
    window.scrollTo(0, 0);
  }

  function hide() {
    $("batch-back").hidden = $("batch-view").hidden = true;
    $("editor-actions").hidden = $("editor-view").hidden = false;
    $("batch-open").focus();
    window.scrollTo(0, 0);
  }

  function report(message = "") {
    $("batch-error").hidden = !message;
    $("batch-error").textContent = message;
  }

  async function request(action) {
    if (pending) return;
    pending = true;
    report();
    refresh();
    try {
      await action();
    } catch (error) {
      report(error.message);
    } finally {
      pending = false;
      refresh();
    }
  }

  const pathKey = () => JSON.stringify([folder.value.trim(), srtFolder.value.trim()]);
  function browse(input) {
    request(async () => {
      const choice = await api("batch-folder", {folder: input.value.trim() || folder.value.trim()});
      if (choice.folder) input.value = choice.folder;
    });
  }

  function element(tag, text, className) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (className) node.className = className;
    return node;
  }

  function makeRow(row) {
    const label = row.episode || row.video;
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = row.subtitle !== null;
    box.setAttribute("aria-label", "Select " + label);
    const select = document.createElement("select");
    select.setAttribute("aria-label", "Subtitle for " + label);
    select.add(new Option("Choose an SRT", ""));
    const candidates = new Set(row.candidates);
    for (const index of candidates) select.add(new Option(plan.subtitles[index], index));
    // Populate other episodes only when this selector is used.
    function addOtherFiles() {
      if (select.querySelector("optgroup")) return;
      const group = element("optgroup");
      group.label = "Other files";
      for (const [i, path] of plan.subtitles.entries()) {
        if (!candidates.has(i)) group.append(new Option(path, i));
      }
      if (group.childElementCount) select.append(group);
      select.removeEventListener("focus", addOtherFiles);
      select.removeEventListener("pointerdown", addOtherFiles);
    }
    select.addEventListener("focus", addOtherFiles);
    select.addEventListener("pointerdown", addOtherFiles);
    select.value = row.subtitle ?? "";
    const line = element("div", "", "batch-columns batch-row");
    const sub = element("div", "", "batch-sub");
    const hint = element("small");
    const status = element("div", "", "batch-status");
    sub.append(select, hint);
    line.append(box, element("span", row.episode || "—", "batch-episode"), element("span", row.video), sub, status);
    const view = {row, box, select, hint, status, line, addOtherFiles};
    views.set(row.id, view);
    box.addEventListener("change", refresh);
    select.addEventListener("change", () => {
      box.checked = select.value !== "";
      refresh();
    });
    return line;
  }

  function restore(scan) {
    plan = scan;
    record = null;
    folder.value = plan.folder;
    srtFolder.value = plan.srtFolder === plan.folder ? "" : plan.srtFolder;
    scannedPaths = pathKey();
    views.clear();
    $("batch-rows").replaceChildren(...plan.rows.map(makeRow));
    $("batch-list").hidden = false;
    $("batch-empty").hidden = true;
    $("batch-count").textContent = plan.rows.length;
    refresh();
  }

  function statusFor(view, item, duplicate) {
    const {line, select, row, status, hint, box} = view;
    const hasFile = select.value !== "";
    const state = duplicate ? "error" : item?.status || (!hasFile ? "missing" : box.checked ? "ready" : "skip");
    const names = {ready: "Ready", missing: "Needs SRT", skip: "Skipped", queued: "Queued", working: "Syncing",
      done: "Saved", review: "Review", error: "Failed", cancelled: "Cancelled"};
    line.dataset.state = state;
    select.title = hasFile ? plan.subtitles[select.value] : "";
    hint.textContent = !hasFile ? row.reason || "Select a subtitle file" :
      row.candidates.length > 1 ? row.candidates.length + " possible matches" : "";
    hint.hidden = !hint.textContent;
    const key = [state, duplicate, item?.saved, item?.error, item?.sync?.offset, item?.languages, item?.languageReview, record?.id].join("|");
    if (status.dataset.key !== key) {
      status.dataset.key = key;
      status.replaceChildren(element("strong", duplicate ? "SRT used twice" : names[state]));
      if (!duplicate && item) {
        if (item.error) status.append(element("small", item.error));
        if (item.sync) {
          const sync = item.sync;
          const details = sync.confidence === "Review" ? "Check timing manually" :
            (sync.applied ? (sync.offset > 0 ? "+" : "") + (sync.offset / 1000).toFixed(3) + "s" : "Already in sync")
              + " · " + sync.confidence + " confidence";
          status.append(element("small", details));
          if (sync.review) status.append(element("small", timingReview(sync.review)));
          if (record.language === "multi") {
            status.append(element("small", languageSummary(item, record.method)));
          }
          if (item.skippedEmpty) status.append(element("small", "Empty blocks skipped: " + item.skippedEmpty));
          if (item.saved) {
            const file = element("small", item.saved.split(/[\\/]/).pop(), "batch-output");
            file.title = item.saved;
            status.append(file);
          } else status.append(element("small", "No file saved"));
          const open = element("button", "Open in editor");
          open.addEventListener("click", () => request(() => openBatchItem(record.id, row.id)));
          status.append(open);
        }
      }
    }
    const open = status.querySelector("button");
    if (open) open.disabled = pending || busy;
  }

  function selectedPairs() {
    return [...views.values()].filter(v => v.box.checked && v.select.value !== "")
      .map(v => ({id: v.row.id, subtitle: Number(v.select.value)}));
  }

  function refresh() {
    const running = record?.status === "working";
    const locked = busy || pending || running;
    $("batch-open").disabled = pending || (busy && !running);
    $("batch-back").disabled = pending;
    for (const input of $("batch-form").elements) input.disabled = locked;
    updateSpeechControls(locked, method.value, "batch-");
    start.hidden = running;
    $("batch-progress").hidden = cancel.hidden = !running;
    cancel.disabled = pending || record?.stage === "Cancelling";
    const pairs = selectedPairs();
    const used = new Set();
    const duplicates = new Set();
    for (const {subtitle} of pairs) {
      if (used.has(subtitle)) duplicates.add(subtitle);
      used.add(subtitle);
    }
    const results = new Map(record?.items.map(item => [item.id, item]));
    let matched = 0;
    for (const view of views.values()) {
      const {box, select, row} = view;
      if (select.value !== "") matched++;
      box.disabled = locked || select.value === "";
      select.disabled = locked || !plan.subtitles.length;
      const item = results.get(row.id);
      statusFor(view, String(item?.subtitle) === select.value ? item : null,
        box.checked && duplicates.has(Number(select.value)));
    }
    const stale = plan && pathKey() !== scannedPaths;
    selectAll.disabled = locked || !matched;
    selectAll.checked = matched > 0 && pairs.length === matched;
    selectAll.indeterminate = pairs.length > 0 && pairs.length < matched;
    start.disabled = locked || stale || !pairs.length || duplicates.size > 0;
    start.textContent = pairs.length ? "Sync selected (" + pairs.length + ")" : "Sync selected";
    const unmatched = views.size - matched;
    let summary = plan ? matched + " matched" + (unmatched ? " · " + unmatched + " unassigned" : "") : "";
    if (record) {
      const count = state => record.items.filter(i => i.status === state).length;
      const saved = record.items.filter(i => i.saved).length;
      const active = record.items.findIndex(i => i.status === "working");
      summary = [saved + " saved", count("review") + " for review", count("error") + " failed"];
      if (count("cancelled")) summary.push(count("cancelled") + " cancelled");
      if (views.size > record.items.length) summary.push((views.size - record.items.length) + " skipped");
      summary = summary.join(" · ");
      if (running) {
        const current = record.items[active];
        const label = current ? views.get(current.id).row.episode : "";
        const prefix = current ? (active + 1) + " of " + record.items.length + (label ? " · " + label : "") + " · " : "";
        $("batch-stage").textContent = prefix + record.stage;
        $("batch-percent").textContent = record.percent === null ? "" : record.percent + "%";
        if (record.percent === null) $("batch-bar").removeAttribute("value");
        else $("batch-bar").value = record.percent;
      }
    }
    if (stale) summary = "Folders changed. Scan again to update the matches.";
    else if (duplicates.size) summary = "Choose a different SRT for each selected episode.";
    else if (plan && !plan.subtitles.length) summary = "No SRT files found. Choose a subtitle folder and scan again.";
    $("batch-summary").textContent = summary;
  }

  function progress(next) {
    if (next.planId !== plan?.id) return;
    const fresh = next.id !== record?.id;
    const finished = next.status !== "working" && (fresh || record.status === "working");
    record = next;
    if (fresh) {
      method.value = next.method;
      language.value = next.language;
      model.value = next.model;
      for (const view of views.values()) view.box.checked = false;
      for (const item of next.items) {
        const view = views.get(item.id);
        if (!view.row.candidates.includes(item.subtitle)) view.addOtherFiles();
        view.select.value = item.subtitle;
        view.box.checked = true;
      }
    }
    if (finished) {
      for (const item of next.items) views.get(item.id).box.checked = ["error", "cancelled"].includes(item.status);
      if (next.error) report(next.error);
    }
    refresh();
  }

  $("batch-open").addEventListener("click", show);
  $("batch-back").addEventListener("click", hide);
  $("batch-browse").addEventListener("click", () => browse(folder));
  $("batch-srt-browse").addEventListener("click", () => browse(srtFolder));
  folder.addEventListener("input", refresh);
  srtFolder.addEventListener("input", refresh);
  method.addEventListener("change", refresh);
  language.addEventListener("change", refresh);
  $("batch-form").addEventListener("submit", event => {
    event.preventDefault();
    request(async () => restore(await api("batch-scan", {folder: folder.value.trim(), srtFolder: srtFolder.value.trim()})));
  });
  selectAll.addEventListener("change", () => {
    for (const {select, box} of views.values()) box.checked = selectAll.checked && select.value !== "";
    refresh();
  });
  start.addEventListener("click", () => request(() => startBatch({
    planId: plan.id, pairs: selectedPairs(), method: method.value, model: model.value,
    language: method.value === "audio" ? "auto" : language.value
  })));
  cancel.addEventListener("click", () => request(() => api("cancel", {})));

  return {show, hide, restore, progress, updateBusy(value) {
    if (busy === value && plan) return;
    busy = value;
    refresh();
  }};
})();
