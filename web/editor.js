"use strict";

const $ = (id) => document.getElementById(id);
const video = $("video");
const nudgeButtons = [...document.querySelectorAll("[data-shift]")];
const modeButtons = [...document.querySelectorAll("[data-mode]")];
const cueList = $("cue-list");
const emptyCues = $("cue-empty");
const openSrt = $("open-empty-srt");
let media = null;
let cues = [];
let activeTimeline = [];
let rows = new Map();
let shown = [];
let selected = null;
let loadedTrack = null;
let srtName = "";
let mode = "generate";
let history = [];
let firstPoint = null;
let pendingSeek = 0;
let waiting = false;
let job = null;
let pollTimer;
let noticeTimer;
let playerTimer;
let frame = null;
let previewTrack = null;
let preparedVideo = false;
let dialogBusy = false;

async function api(route, payload) {
  const options = payload === undefined ? {} : {
    method: "POST",
    headers: {"Content-Type": "application/json", "X-ACS-Studio": "1"},
    body: JSON.stringify(payload)
  };
  const response = await fetch("api/" + route, options);
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || "The studio action did not finish.");
  return data;
}

function setupModels(initial) {
  const open = $("models-open");
  const panel = $("models-panel");
  const details = $("models-details");
  const list = $("models-list");
  const action = $("models-action");
  const headings = {
    checking: "Checking AI models", downloading: "Downloading AI models", paused: "Downloads paused",
    waiting: "Waiting for current job", error: "Download failed", done: "AI models ready"
  };
  let status = initial;
  let timer;
  let request = 0;
  let pending = false;

  function bytes(value) {
    if (value >= 1e9) return (value / 1e9).toFixed(2) + " GB";
    if (value >= 1e6) return (value / 1e6).toFixed(1) + " MB";
    if (value >= 1e3) return Math.floor(value / 1e3) + " KB";
    return value + " B";
  }

  function size(item) {
    if (!item.total) return "";
    return (item.state === "done" ? "" : bytes(item.downloaded) + " / ") + bytes(item.total);
  }

  function percent(item) {
    return Number.isFinite(item.percent) ? Math.floor(item.percent) + "%" : "";
  }

  function meter(bar, item) {
    if (item.total && Number.isFinite(item.percent)) bar.value = item.percent;
    else bar.removeAttribute("value");
  }

  function expand(show) {
    list.hidden = !show;
    details.textContent = show ? "Hide details" : "Details";
    details.setAttribute("aria-expanded", String(show));
  }

  function display(show) {
    panel.hidden = !show;
    open.setAttribute("aria-expanded", String(show));
  }

  function render(problem = "") {
    const {state, models, current, file, completed, message} = status;
    const title = headings[state];
    const active = models.find(item => item.key === current);
    const summary = active ? [active.label, percent(active), file].filter(Boolean).join(" · ") : "";
    panel.dataset.state = open.dataset.state = state;
    open.title = state === "downloading" ? title + " · " + percent(status) : title;
    if ($("models-status").textContent !== title) $("models-status").textContent = title;
    $("models-current").textContent = summary;
    $("models-current").title = summary;
    $("models-current").hidden = !summary;
    $("models-count").textContent = completed + " of " + models.length + " ready";
    $("models-size").textContent = size(status);
    $("models-percent").textContent = percent(status);
    meter($("models-progress"), status);
    const info = $("models-message");
    if (info.textContent !== (problem || message)) info.textContent = problem || message;
    info.hidden = !info.textContent;
    action.hidden = state === "done";
    action.disabled = pending;
    action.textContent = state === "error" ? "Retry" : state === "paused" ? "Resume" : "Pause";
    details.hidden = state === "done";
    if (state === "done") expand(true);

    // Keep progress elements stable so a poll does not reset them or keyboard focus.
    while (list.children.length > models.length) list.lastElementChild.remove();
    models.forEach((item, index) => {
      if (!list.children[index]) list.append($("model-row").content.cloneNode(true));
      const row = list.children[index];
      const bar = row.querySelector("progress");
      row.dataset.state = item.state;
      row.querySelector(".model-label").textContent = item.label;
      row.querySelector(".model-state").textContent = {
        done: "Ready", pending: "Queued", paused: "Paused", error: "Failed"
      }[item.state] || percent(item);
      row.querySelector(".model-size").textContent = size(item);
      bar.setAttribute("aria-label", item.label);
      meter(bar, item);
    });
    clearTimeout(timer);
    if (state !== "done" && !pending) {
      const active = state === "checking" || state === "downloading";
      timer = setTimeout(() => refresh(state === "checking" ? "start" : undefined), active && !problem ? 1000 : 5000);
    }
  }

  async function refresh(command) {
    if (pending) return;
    const id = ++request;
    if (command) {
      pending = true;
      action.disabled = true;
      clearTimeout(timer);
    }
    let problem;
    try {
      const next = await api("models", command ? {action: command} : undefined);
      if (id !== request) return;
      if (next.state === "done") {
        if (panel.contains(document.activeElement)) open.focus();
        if (list.hidden) display(false);
        notify("All AI models are ready.");
      } else if (next.state === "error" && status.state !== "error") display(true);
      status = next;
    } catch (error) {
      problem = error.message;
    } finally {
      if (id === request) {
        pending = false;
        render(problem);
      }
    }
  }

  open.hidden = false;
  display(status.state !== "done");
  render();
  if (["checking", "waiting"].includes(status.state)) refresh("start");
  open.addEventListener("click", () => {
    display(panel.hidden);
    if (!panel.hidden) expand(true);
  });
  details.addEventListener("click", () => expand(list.hidden));
  action.addEventListener("click", () => {
    refresh(status.state === "error" ? "retry" : status.state === "paused" ? "resume" : "pause");
  });
}

function setupUpdates(initial) {
  const dialog = $("updates-dialog");
  const open = $("updates-open");
  const toggle = $("updates-enabled");
  const check = $("updates-check");
  const error = $("updates-error");
  let status = initial;
  let timer;
  let pending = false;
  let request = 0;

  function render() {
    const {version, state, enabled, latest, percent, message} = status;
    const active = state === "checking" || state === "downloading";
    const title = {
      checking: "Checking for updates…", current: "Studio is up to date",
      downloading: "Downloading " + (latest || "update"), ready: (latest || "Update") + " ready to install",
      disabled: "Automatic updates are off", error: "Update unavailable"
    }[state] || "App updates";
    dialog.dataset.state = open.dataset.state = state;
    open.title = "Updates · " + title;
    open.setAttribute("aria-label", open.title);
    $("updates-version").textContent = "Installed " + version;
    if ($("updates-status").textContent !== title) $("updates-status").textContent = title;
    $("updates-message").textContent = state === "ready"
      ? "Save your edits and close Studio when you finish. The update will install on exit."
      : message;
    $("updates-message").hidden = !$("updates-message").textContent;
    const progress = $("updates-progress");
    progress.hidden = state !== "downloading";
    if (Number.isFinite(percent)) progress.value = percent;
    else progress.removeAttribute("value");
    $("updates-percent").textContent = !progress.hidden && Number.isFinite(percent) ? Math.round(progress.value) + "%" : "";
    toggle.checked = enabled;
    toggle.disabled = pending;
    $("updates-hint").hidden = active || state === "ready";
    $("updates-hint").textContent = enabled
      ? "Studio checks GitHub when it opens and installs downloaded updates when you close it."
      : "Use Check now to download an available update without turning on automatic updates.";
    check.disabled = pending || active || state === "ready";
    clearTimeout(timer);
    if (!pending && (active || (enabled && state !== "ready"))) {
      timer = setTimeout(() => refresh(), active ? 1500 : 60000);
    }
  }

  async function refresh(action) {
    if (pending) return;
    const id = ++request;
    if (action) {
      pending = true;
      render();
    }
    try {
      const response = await api("updates", action ? {action} : undefined);
      // A background read may finish after the user has changed a setting.
      if (id !== request) return;
      status = response;
      error.hidden = true;
    } catch (problem) {
      if (id !== request) return;
      error.textContent = problem.message;
      error.hidden = false;
    } finally {
      if (id === request) {
        pending = false;
        render();
      }
    }
  }

  render();
  open.hidden = false;
  open.addEventListener("click", () => {
    dialog.showModal();
    refresh();
  });
  $("updates-close").addEventListener("click", () => dialog.close());
  toggle.addEventListener("change", () => refresh(toggle.checked ? "enable" : "disable"));
  check.addEventListener("click", () => refresh("check"));
}

function notify(message, error = false) {
  const notice = $("toast");
  clearTimeout(noticeTimer);
  notice.textContent = message;
  notice.classList.toggle("error", error);
  notice.hidden = false;
  noticeTimer = setTimeout(() => notice.hidden = true, error ? 11_000 : 4_500);
}

function feedback(message) {
  const label = $("player-feedback");
  clearTimeout(playerTimer);
  label.textContent = message;
  label.hidden = false;
  playerTimer = setTimeout(() => label.hidden = true, 2300);
}

function clock(milliseconds, includeMilliseconds = true) {
  const value = Math.abs(Math.round(milliseconds));
  const seconds = Math.floor(value / 1000);
  const hours = String(Math.floor(seconds / 3600)).padStart(2, "0");
  const minutes = String(Math.floor(seconds / 60) % 60).padStart(2, "0");
  const secondPart = String(seconds % 60).padStart(2, "0");
  const fraction = String(value % 1000).padStart(3, "0");
  return (milliseconds < 0 ? "−" : "") + hours + ":" + minutes + ":" + secondPart
    + (includeMilliseconds ? "." + fraction : "");
}

function plain(text) {
  return text.replace(/<br\s*\/?>/gi, "\n").replace(/<[^>]*>|\{\\[^}]*\}/g, "")
    .replace(/&amp;|&lt;|&gt;|&quot;|&#39;|&nbsp;/g, token => ({
      "&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"', "&#39;": "'", "&nbsp;": " "
    })[token]);
}

function duration() {
  return Number.isFinite(video.duration) && video.duration > 0 ? video.duration : 0;
}

function ready() {
  return Boolean(media && duration() && !video.error);
}

function trackIndex() {
  return $("audio-track").value === "" ? null : Number($("audio-track").value);
}

function selectedCue() {
  return cues.find(cue => cue.id === selected);
}

function updateSpeechControls(busy, method, prefix = "") {
  const language = $(prefix + "language");
  const hint = $(prefix + "language-detail");
  const timingOnly = method === "audio";
  language.disabled = $(prefix + "model").disabled = busy || timingOnly;
  hint.hidden = !timingOnly && language.value !== "multi";
  if (!hint.hidden) {
    hint.textContent = timingOnly ? "Speech recognition and language detection are off for this method."
      : method === "samples" ? "Checks selected speech sections for language changes. Sampling can miss brief switches. Detection takes longer."
      : "Checks each speech section for language changes within the audio track. Detection takes longer.";
  }
}

function updateControls() {
  const busy = waiting || Boolean(job && job.status === "working");
  if (typeof Batch !== "undefined") Batch.updateBusy(busy || dialogBusy);
  const hasCues = cues.length > 0;
  const canPlay = ready();
  const cueSelected = selected !== null;
  $("open-video").disabled = busy || dialogBusy;
  $("open-empty").disabled = busy || dialogBusy;
  $("paste-path").disabled = $("change-path").disabled = busy || dialogBusy;
  openSrt.disabled = busy || dialogBusy;
  $("srt-file").disabled = busy;
  $("srt-label").classList.toggle("disabled", busy);
  $("audio-track").disabled = busy || !media || !media.tracks.length;
  updateSpeechControls(busy, mode === "sync" ? $("match-method").value : "generate");
  if (mode === "sync") {
    $("match-detail").textContent = {
      samples: "Checks speech across the video and compares dialogue at several points.",
      precise: "Recognizes dialogue across the whole video and adjusts confident cue matches individually.",
      audio: "Checks speech intervals across the video for an overall delay or drift."
    }[$("match-method").value];
  }
  $("translation-mode").disabled = busy;
  $("preview").disabled = busy || !media;
  $("preview-empty").disabled = busy || !media;
  for (const button of modeButtons) button.disabled = busy;
  $("match-method").disabled = busy;
  $("auto-check").disabled = busy;
  $("autosave").disabled = busy;
  $("run").disabled = busy || !media || trackIndex() === null || (mode === "sync" && !hasCues);
  $("save").disabled = busy || !hasCues || dialogBusy;
  $("download").disabled = busy || !hasCues;
  for (const id of ["seek", "play", "back", "forward", "fullscreen"]) $(id).disabled = !canPlay;
  const canShift = hasCues && !busy && ($("scope").value === "all" || cueSelected);
  for (const button of nudgeButtons) button.disabled = !canShift;
  $("shift-value").disabled = !canShift;
  $("shift-apply").disabled = !canShift;
  $("undo").disabled = busy || !history.length;
  $("point-one").disabled = busy || !canPlay || !cueSelected;
  $("point-two").disabled = busy || !canPlay || !cueSelected || !firstPoint;
  $("jump").disabled = !canPlay || !cueSelected;
  $("apply-text").disabled = busy || !cueSelected;
  $("cue-text").disabled = busy || !cueSelected;
  $("run-hint").textContent = !media ? "Open a video to begin."
    : trackIndex() === null ? "Choose a video containing a dialogue track."
    : mode === "sync" && !hasCues ? "Open the Sinhala SRT to check its timing."
    : loadedTrack !== trackIndex() ? "Prepare a compatible preview to hear the selected audio track in the player."
    : mode === "generate" && $("translation-mode").value === "detailed" ? "Detailed translation can use about 5 GB of RAM."
    : "Audio and subtitles are processed on this PC.";
}

function setMode(nextMode) {
  mode = nextMode;
  for (const button of modeButtons) {
    const active = button.dataset.mode === mode;
    button.classList.toggle("selected", active);
    button.setAttribute("aria-pressed", String(active));
  }
  $("generate-options").hidden = mode !== "generate";
  $("sync-options").hidden = mode !== "sync";
  $("run-label").textContent = mode === "generate" ? "Generate Sinhala SRT" : "Check and sync SRT";
  $("job-result").hidden = true;
  updateControls();
}

function setPlaybackSource(url, position = 0) {
  video.pause();
  pendingSeek = position;
  $("video-empty").hidden = true;
  $("change-path").hidden = false;
  $("video-error").hidden = true;
  video.src = url;
  video.load();
  drawPlayer();
}

function setVideo(info) {
  media = info;
  loadedTrack = info.defaultTrack;
  preparedVideo = false;
  $("video-name").textContent = info.name;
  $("video-name").title = info.name;
  const selector = $("audio-track");
  selector.replaceChildren();
  for (const [position, track] of info.tracks.entries()) {
    const label = [track.language.toUpperCase(), track.title, track.codec.toUpperCase()].filter(Boolean).join(" · ");
    selector.add(new Option("Track " + (position + 1) + (label ? " · " + label : ""), track.index));
  }
  if (!info.tracks.length) selector.add(new Option("No audio track", ""));
  selector.value = info.defaultTrack === null ? "" : String(info.defaultTrack);
  $("job-result").hidden = true;
  firstPoint = null;
  drawPoints();
  setPlaybackSource(info.url);
  updateControls();
}

async function openVideo(path) {
  if (dialogBusy || waiting || job?.status === "working") return;
  dialogBusy = true;
  updateControls();
  try {
    const response = await api("open-video", path ? {path} : {});
    if (!response.cancelled) setVideo(response);
    maybeAutoSync();
  } catch (error) {
    notify(error.message, true);
  } finally {
    dialogBusy = false;
    updateControls();
  }
}

function reviewNotes(cue) {
  const notes = cue.review ? [...(cue.reviewReasons || [])] : [];
  if (cue.review && !notes.length) notes.push("Review translation");
  if (cue.syncReview) notes.push("Review timing");
  return notes.join(" · ");
}

function selectedDraft(previous) {
  const cue = selectedCue();
  $("text-editor").hidden = !cue;
  if (!cue) return;
  $("cue-edit-label").textContent = "Edit cue " + (cues.indexOf(cue) + 1);
  // A timing change can reorder rows without changing the text being edited.
  if (previous?.id !== cue.id || previous.text !== cue.text) $("cue-text").value = cue.text;
  $("cue-source").textContent = cue.source || "";
  $("cue-source").hidden = !cue.source;
  $("cue-review").textContent = reviewNotes(cue);
  $("cue-review").hidden = !cue.review && !cue.syncReview;
}

function chooseCue(id) {
  if (id === selected) return;
  const old = rows.get(selected);
  if (old) old.setAttribute("aria-selected", "false");
  selected = id;
  const row = rows.get(id);
  if (row) row.setAttribute("aria-selected", "true");
  selectedDraft();
  updateControls();
}

function buildTimeline() {
  let furthest = -Infinity;
  activeTimeline = cues.map(cue => {
    furthest = Math.max(furthest, cue.end);
    return {cue, furthest, text: plain(cue.text)};
  });
}

const languageNames = new Intl.DisplayNames(["en"], {type: "language"});

function languageName(code) {
  return /^[a-z]{2,3}$/i.test(code) ? languageNames.of(code) : code;
}

function languageBadge(cue) {
  const badge = document.createElement("span");
  badge.className = "cue-language";
  badge.textContent = cue.detectedLanguage.toUpperCase();
  badge.title = languageName(cue.detectedLanguage);
  if (Number.isFinite(cue.languageProbability)) {
    badge.title += " · " + Math.round(cue.languageProbability * 100) + "% confidence";
  }
  if (cue.languageReview) {
    badge.classList.add("uncertain");
    badge.textContent += " ?";
    badge.title += " · Review language";
  }
  badge.setAttribute("aria-label", badge.title);
  return badge;
}

function drawCues() {
  rows = new Map();
  const query = $("search").value.trim().toLocaleLowerCase();
  const fragment = document.createDocumentFragment();
  for (const [index, cue] of cues.entries()) {
    const dialogue = plain(cue.text);
    if (query && !(dialogue + " " + (cue.source || "") + " " + (index + 1) + " " + clock(cue.start)).toLocaleLowerCase().includes(query)) continue;
    const button = document.createElement("button");
    button.type = "button";
    button.className = "cue-row";
    button.setAttribute("role", "option");
    button.setAttribute("aria-selected", String(cue.id === selected));
    const number = document.createElement("span");
    number.className = "cue-number";
    number.textContent = index + 1;
    const time = document.createElement("span");
    time.className = "cue-time";
    time.textContent = clock(cue.start);
    const end = document.createElement("span");
    end.className = "cue-time cue-end";
    end.textContent = clock(cue.end);
    const text = document.createElement("span");
    text.className = "cue-text-value";
    if (cue.detectedLanguage) text.append(languageBadge(cue));
    if (cue.review || cue.syncReview) {
      const mark = document.createElement("span");
      mark.className = "review-mark";
      mark.title = reviewNotes(cue);
      mark.setAttribute("aria-label", mark.title);
      mark.textContent = "◇";
      text.append(mark);
    }
    text.append(document.createTextNode(dialogue));
    button.append(number, time, end, text);
    button.addEventListener("click", () => chooseCue(cue.id));
    button.addEventListener("dblclick", () => seekTo(cue.start / 1000));
    rows.set(cue.id, button);
    fragment.append(button);
  }
  if (!cues.length) {
    fragment.append(emptyCues);
  } else if (!rows.size) {
    const empty = document.createElement("p");
    empty.className = "empty-text";
    empty.textContent = "No cues match this search.";
    fragment.append(empty);
  }
  cueList.replaceChildren(fragment);
  shown = [];
  $("cue-count").textContent = cues.length.toLocaleString();
  $("subtitle-name").textContent = srtName || "No SRT open";
  $("subtitle-name").title = srtName;
  drawPlayer();
}

function replaceCues(source, name) {
  cues = source.map((cue, id) => ({...cue, id})).sort((a, b) => a.start - b.start);
  if (name !== undefined) srtName = name;
  selected = null;
  history = [];
  firstPoint = null;
  $("search").value = "";
  buildTimeline();
  drawCues();
  selectedDraft();
  drawPoints();
  updateControls();
}

function applyCues(next, preservePoint = false) {
  const previous = selectedCue();
  history.push({cues, firstPoint, selected});
  if (history.length > 22) history.shift();
  cues = [...next].sort((a, b) => a.start - b.start);
  if (!preservePoint) firstPoint = null;
  refreshTimeline(previous);
}

function refreshTimeline(previous) {
  // Edits and Undo invalidate the last sync offset or translation review count.
  $("job-result").hidden = true;
  buildTimeline();
  drawCues();
  selectedDraft(previous);
  drawPoints();
  updateControls();
}

function undo() {
  const prior = history.pop();
  if (!prior) return;
  const previous = selectedCue();
  ({cues, firstPoint, selected} = prior);
  refreshTimeline(previous);
  feedback("Timing or text change undone");
}

function pairsAt(time) {
  let left = 0;
  let right = activeTimeline.length;
  while (left < right) {
    const middle = (left + right) >> 1;
    if (activeTimeline[middle].cue.start <= time) left = middle + 1;
    else right = middle;
  }
  const current = [];
  for (let index = left - 1; index >= 0 && activeTimeline[index].furthest > time; index--) {
    const pair = activeTimeline[index];
    if (pair.cue.end > time) current.push(pair);
  }
  return current.reverse();
}

function drawPlayer() {
  const current = video.currentTime || 0;
  const all = duration();
  if (!$("seek").matches(":active")) $("seek").value = current;
  $("played").value = all ? current / all : 0;
  const label = $("time");
  const full = clock(current * 1000);
  const end = clock(all * 1000, false);
  if (label.dataset.time !== full || label.dataset.end !== end) {
    const remaining = document.createElement("span");
    remaining.textContent = " / " + end;
    label.replaceChildren(document.createTextNode(full), remaining);
    label.dataset.time = full;
    label.dataset.end = end;
  }
  const active = ready() ? pairsAt(current * 1000) : [];
  const ids = active.map(pair => pair.cue.id);
  if (String(shown) !== String(ids)) {
    for (const id of shown) rows.get(id)?.classList.remove("active");
    for (const id of ids) rows.get(id)?.classList.add("active");
    const row = rows.get(ids.at(-1));
    if (row && $("follow").checked) {
      if (row.offsetTop < cueList.scrollTop) cueList.scrollTop = row.offsetTop;
      else if (row.offsetTop + row.offsetHeight > cueList.scrollTop + cueList.clientHeight) {
        cueList.scrollTop = row.offsetTop + row.offsetHeight - cueList.clientHeight;
      }
    }
    shown = ids;
  }
  const caption = $("subtitle");
  const text = active.map(pair => pair.text).join("\n");
  if (caption.textContent !== text) caption.textContent = text;
  caption.hidden = !text;
}

function animate() {
  drawPlayer();
  frame = video.paused || video.ended ? null : requestAnimationFrame(animate);
}

function seekTo(seconds) {
  if (ready()) video.currentTime = Math.max(0, Math.min(duration(), seconds));
  drawPlayer();
}

function playback() {
  if (!ready()) return;
  if (video.paused) video.play().catch(error => notify(error.message, true));
  else video.pause();
}

function shiftBy(milliseconds) {
  if (!Number.isSafeInteger(milliseconds) || milliseconds === 0 || $("shift-apply").disabled) return;
  const scope = $("scope").value;
  const chosen = selectedCue();
  applyCues(cues.map(cue => {
    const move = scope === "all" || (scope === "one" ? cue.id === chosen?.id : cue.start >= chosen?.start);
    return move ? {...cue, start: cue.start + milliseconds, end: cue.end + milliseconds} : cue;
  }));
  const direction = milliseconds < 0 ? "earlier" : "later";
  feedback((Math.abs(milliseconds) / 1000).toFixed(3) + "s " + direction);
}

function drawPoints(another = null) {
  const details = $("anchor-points");
  details.hidden = !firstPoint;
  if (!firstPoint) return;
  details.textContent = "1  " + clock(firstPoint.source) + " → " + clock(firstPoint.target)
    + (another ? "\n2  " + clock(another.source) + " → " + clock(another.target) : "");
}

function setFirstPoint() {
  const cue = selectedCue();
  if (!cue || !ready()) return;
  const target = Math.round(video.currentTime * 1000);
  const offset = target - cue.start;
  const reference = {source: cue.start, target, raw: cues};
  applyCues(cues.map(item => ({...item, start: item.start + offset, end: item.end + offset})), true);
  firstPoint = reference;
  drawPoints();
  updateControls();
  feedback("Point 1 matched to the playhead");
}

function setSecondPoint() {
  if (!firstPoint || !ready()) return;
  const cue = firstPoint.raw.find(item => item.id === selected);
  if (!cue) return;
  const target = Math.round(video.currentTime * 1000);
  if (cue.start <= firstPoint.source || target <= firstPoint.target) {
    notify("Choose a later cue and the corresponding later point in the video.", true);
    return;
  }
  const scale = (target - firstPoint.target) / (cue.start - firstPoint.source);
  const transform = value => Math.round(firstPoint.target + (value - firstPoint.source) * scale);
  applyCues(firstPoint.raw.map(item => {
    const start = transform(item.start);
    return {...item, start, end: Math.max(start + 1, transform(item.end))};
  }), true);
  drawPoints({source: cue.start, target});
  feedback("Both dialogue points matched");
}

function jobResult(message, error = false) {
  const result = $("job-result");
  result.textContent = message;
  result.classList.toggle("error", error);
  result.hidden = false;
}

function languageSummary(result, method) {
  const names = (result.languages || []).map(languageName).join(", ");
  const scope = method === "samples" ? " in sampled dialogue" : "";
  let message = (names ? "Detected " + names : "No language detected") + scope + ".";
  if (result.review) message += " Review " + result.review + (result.review === 1 ? " marked cue." : " marked cues.");
  if (result.languageReview) {
    message += " " + result.languageReview + (result.languageReview === 1 ? " uncertain language match" : " uncertain language matches") + " (?).";
  }
  return message;
}

function timingReview(count) {
  return "Review timing for " + count + (count === 1 ? " marked cue." : " marked cues.");
}

function restoreSpeechSettings(record) {
  if (Number.isInteger(record.track)) $("audio-track").value = String(record.track);
  if (record.language) $("language").value = record.language;
  if (record.model) $("model").value = record.model;
  if (record.method) $("match-method").value = record.method;
  if (record.translationMode) $("translation-mode").value = record.translationMode;
  setMode(record.action === "generate" ? "generate" : "sync");
}

function setJob(record) {
  job = record;
  if (job?.action === "batch") Batch.progress(job);
  const working = job?.status === "working";
  $("progress-panel").hidden = !working;
  if (working) {
    $("job-stage").textContent = job.stage;
    $("job-percent").textContent = job.percent === null ? "" : job.percent + "%";
    const progress = $("job-progress");
    if (job.percent === null) progress.removeAttribute("value");
    else progress.value = job.percent;
  }
  updateControls();
}

async function startBatch(selection) {
  if (waiting || dialogBusy || job?.status === "working") throw new Error("A job is already running.");
  waiting = true;
  updateControls();
  try {
    setJob(await api("start", {...selection, action: "batch"}));
    clearTimeout(pollTimer);
    pollTimer = setTimeout(checkJob, 450);
  } finally {
    waiting = false;
    updateControls();
  }
}

async function openBatchItem(jobId, id) {
  if (waiting || dialogBusy || job?.status === "working") return;
  if (cues.length && !confirm("Replace the current video and subtitles? Unsaved edits in the editor will be lost.")) return;
  waiting = true;
  updateControls();
  try {
    const result = await api("batch-open", {jobId, id});
    setJob(null);
    setVideo(result.video);
    replaceCues(result.cues, result.name);
    restoreSpeechSettings(result);
    const languages = result.language === "multi" ? languageSummary(result, result.method) : "";
    if (result.sync.confidence === "Review") {
      jobResult("Timing needs review. The original cues are loaded. Use Set point 1 to match a line. " + languages, true);
    } else if (result.sync.review) {
      jobResult(timingReview(result.sync.review) + " " + languages);
    } else if (languages) {
      jobResult(languages);
    }
    Batch.hide();
  } finally {
    waiting = false;
    updateControls();
  }
}

async function startAction(action) {
  if (!media || waiting || job?.status === "working") return;
  if (action !== "preview" && trackIndex() === null) return;
  waiting = true;
  $("job-result").hidden = true;
  updateControls();
  try {
    const track = trackIndex();
    const actionData = {action, videoId: media.id, track, model: $("model").value, language: $("language").value};
    if (action === "preview") {
      previewTrack = track;
      actionData.forceEncode = preparedVideo && Boolean(video.error);
    } else if (action === "generate") {
      actionData.autosave = $("autosave").checked;
      actionData.translationMode = $("translation-mode").value;
    } else {
      actionData.cues = cues;
      actionData.precise = $("match-method").value === "precise";
      actionData.speedOnly = $("match-method").value === "audio";
      if (actionData.speedOnly) actionData.language = "auto";
    }
    setJob(await api("start", actionData));
    clearTimeout(pollTimer);
    pollTimer = setTimeout(checkJob, 450);
  } catch (error) {
    jobResult(error.message, true);
  } finally {
    waiting = false;
    updateControls();
  }
}

async function completeJob(current) {
  const result = await api("result");
  if (current.action === "preview") {
    const position = video.currentTime || 0;
    loadedTrack = previewTrack ?? trackIndex();
    preparedVideo = true;
    setPlaybackSource(result.preview, position);
    jobResult("Compatible preview ready.");
  } else if (current.action === "generate") {
    const name = result.saved ? result.saved.split(/[\\/]/).at(-1) : fallbackName(false);
    replaceCues(result.cues, name);
    let message = result.cues.length.toLocaleString() + " Sinhala cues ready. " + languageSummary(result);
    if (result.saved) message += " Saved to " + result.saved;
    if (result.saveError) message += " " + result.saveError;
    jobResult(message, Boolean(result.saveError));
  } else {
    const refreshLanguages = current.language === "multi" || cues.some(cue => cue.detectedLanguage);
    if (result.sync.applied || result.sync.review || refreshLanguages) {
      if (cues.length === result.cues.length) {
        applyCues(result.cues.map((cue, index) => ({...cue, id: cues[index].id})));
      } else {
        replaceCues(result.cues, srtName || fallbackName(true));
      }
    } else if (!cues.length && result.cues.length) {
      replaceCues(result.cues, fallbackName(true));
    }
    const summary = result.sync;
    const languages = current.language === "multi" ? " " + languageSummary(result, current.method) : "";
    if (summary.confidence === "Review") {
      jobResult("The timing evidence needs review. Select a line and use Set point 1 to match it to the dialogue." + languages, true);
    } else {
      const shift = (summary.offset >= 0 ? "+" : "−") + Math.abs(summary.offset / 1000).toFixed(3) + "s";
      const drift = summary.scale !== 1 ? " · drift " + ((summary.scale - 1) * 100).toFixed(3) + "%" : "";
      const exact = summary.exact ? " · " + summary.exact + " cues matched individually" : "";
      const review = summary.review ? " " + timingReview(summary.review) : "";
      jobResult((summary.applied ? "Applied " + shift + drift : "Already in sync") + " · " + summary.confidence + " confidence · " + summary.anchors + " dialogue anchors" + exact + "." + review + languages);
    }
  }
}

async function checkJob() {
  try {
    const current = await api("job");
    if (current?.status === "done") waiting = true;
    setJob(current);
    if (current?.status === "working") pollTimer = setTimeout(checkJob, 650);
    else if (current?.action === "batch") return;
    else if (current?.status === "done") await completeJob(current);
    else if (current?.status === "error") jobResult(current.error, true);
    else if (current?.status === "cancelled") jobResult("Job cancelled.");
  } catch (error) {
    if (job?.action === "batch" && job.status === "working") {
      notify("Reconnecting to the batch queue…", true);
      pollTimer = setTimeout(checkJob, 2500);
      return;
    }
    jobResult(error.message, true);
    setJob(null);
  } finally {
    waiting = false;
    updateControls();
  }
}

function fallbackName(synced) {
  const name = srtName || media?.name || "Sinhala";
  const base = name.replace(/\.[^.]+$/, "");
  return base + (synced && !base.endsWith(".synced") ? ".synced.srt" : ".srt");
}

async function saveSrt() {
  if ($("save").disabled) return;
  dialogBusy = true;
  updateControls();
  try {
    const response = await api("save", {name: fallbackName(mode === "sync"), cues});
    if (response.saved) notify("Saved " + response.saved);
  } catch (error) {
    notify(error.message, true);
  } finally {
    dialogBusy = false;
    updateControls();
  }
}

function downloadSrt() {
  const included = cues.filter(cue => cue.end > Math.max(0, cue.start) && cue.text.trim());
  if (!included.length) return notify("There are no cues on the timeline to save.", true);
  const content = included.map((cue, index) => {
    const range = clock(Math.max(0, cue.start)).replace(".", ",") + " --> " + clock(cue.end).replace(".", ",");
    const text = cue.text.replace(/\r\n|\r/g, "\n").split("\n").filter(line => line.trim()).join("\n");
    return (index + 1) + "\n" + range + (cue.suffix || "") + "\n" + text;
  }).join("\n\n") + "\n";
  const url = URL.createObjectURL(new Blob([content.replace(/\n/g, "\r\n")], {type: "application/x-subrip;charset=utf-8"}));
  const link = document.createElement("a");
  link.href = url;
  link.download = fallbackName(mode === "sync");
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}

function maybeAutoSync() {
  if (mode === "sync" && $("auto-check").checked && media && cues.length && !waiting && job?.status !== "working") {
    startAction("sync");
  }
}

$("open-video").addEventListener("click", () => openVideo());
$("open-empty").addEventListener("click", () => openVideo());
openSrt.addEventListener("click", () => $("srt-file").click());
for (const id of ["paste-path", "change-path"]) {
  $(id).addEventListener("click", () => {
    $("path-dialog").showModal();
    $("video-path").select();
  });
}
$("path-close").addEventListener("click", () => $("path-dialog").close());
$("path-form").addEventListener("submit", event => {
  event.preventDefault();
  const path = $("video-path").value.trim();
  if (!path) return;
  $("path-dialog").close();
  openVideo(path);
});
$("srt-file").addEventListener("change", async event => {
  const file = event.target.files[0];
  event.target.value = "";
  if (!file) return;
  try {
    if (file.size > 8_000_000) throw new Error("Choose an SRT file smaller than 8 MB.");
    let text;
    try {
      text = new TextDecoder("utf-8", {fatal: true}).decode(await file.arrayBuffer());
    } catch {
      throw new Error("Save the subtitle as UTF-8 and reopen it.");
    }
    const result = await api("parse", {text});
    replaceCues(result.cues, file.name);
    setMode("sync");
    if (result.skippedEmpty) {
      const count = result.skippedEmpty;
      notify(`Skipped ${count} empty subtitle ${count === 1 ? "block" : "blocks"}.`);
    }
    maybeAutoSync();
  } catch (error) {
    notify(error.message, true);
  }
});
$("save").addEventListener("click", saveSrt);
$("download").addEventListener("click", downloadSrt);
$("search").addEventListener("input", drawCues);
$("jump").addEventListener("click", () => seekTo(selectedCue()?.start / 1000));
$("apply-text").addEventListener("click", () => {
  const text = $("cue-text").value.trim();
  if (!text) return notify("Enter dialogue text for this cue.", true);
  applyCues(cues.map(cue => cue.id === selected ? {...cue, text, review: false} : cue));
  notify("Cue text updated.");
});
$("scope").addEventListener("change", updateControls);
$("undo").addEventListener("click", undo);
$("point-one").addEventListener("click", setFirstPoint);
$("point-two").addEventListener("click", setSecondPoint);
$("shift-form").addEventListener("submit", event => {
  event.preventDefault();
  shiftBy(Math.round($("shift-value").valueAsNumber * 1000));
  $("shift-value").value = "";
});
for (const button of nudgeButtons) button.addEventListener("click", () => shiftBy(Number(button.dataset.shift)));
for (const button of modeButtons) button.addEventListener("click", () => setMode(button.dataset.mode));
$("audio-track").addEventListener("change", updateControls);
$("language").addEventListener("change", updateControls);
$("translation-mode").addEventListener("change", updateControls);
$("auto-check").addEventListener("change", maybeAutoSync);
$("match-method").addEventListener("change", updateControls);
$("run").addEventListener("click", () => startAction(mode));
$("preview").addEventListener("click", () => startAction("preview"));
$("preview-empty").addEventListener("click", () => startAction("preview"));
$("cancel").addEventListener("click", async () => {
  try { await api("cancel", {}); }
  catch (error) { notify(error.message, true); }
});
$("play").addEventListener("click", playback);
$("back").addEventListener("click", () => seekTo(video.currentTime - 5));
$("forward").addEventListener("click", () => seekTo(video.currentTime + 5));
$("seek").addEventListener("input", () => seekTo(Number($("seek").value)));
$("volume").addEventListener("input", () => {
  video.volume = Number($("volume").value);
  video.muted = false;
});
$("mute").addEventListener("click", () => {
  if (!video.volume) {
    video.volume = 1;
    video.muted = false;
  } else video.muted = !video.muted;
});
video.addEventListener("volumechange", () => {
  const quiet = video.muted || !video.volume;
  $("volume").value = quiet ? 0 : video.volume;
  $("mute").title = quiet ? "Unmute" : "Mute";
  $("mute").setAttribute("aria-label", $("mute").title);
});
$("fullscreen").addEventListener("click", async () => {
  try {
    if (document.fullscreenElement) await document.exitFullscreen();
    else await $("player").requestFullscreen();
  } catch (error) {
    notify(error.message, true);
  }
});
video.addEventListener("loadedmetadata", () => {
  $("seek").max = duration();
  if (pendingSeek > 0) seekTo(pendingSeek);
  pendingSeek = 0;
  drawPlayer();
  updateControls();
});
for (const name of ["seeked", "timeupdate", "durationchange"]) video.addEventListener(name, drawPlayer);
video.addEventListener("play", () => {
  $("play").setAttribute("aria-label", "Pause");
  if (frame === null) frame = requestAnimationFrame(animate);
});
for (const name of ["pause", "ended"]) video.addEventListener(name, () => {
  $("play").setAttribute("aria-label", "Play");
});
video.addEventListener("error", () => {
  $("video-error").hidden = !media;
  drawPlayer();
  updateControls();
});
document.addEventListener("keydown", event => {
  if ($("editor-view").hidden || $("path-dialog").open || $("updates-dialog").open) return;
  if (event.ctrlKey || event.altKey || event.metaKey || event.target.closest("input, select, textarea, [contenteditable]")) return;
  if (event.code === "Space" && !event.target.closest("button, summary")) playback();
  else if (event.code === "ArrowLeft") seekTo(video.currentTime - 5);
  else if (event.code === "ArrowRight") seekTo(video.currentTime + 5);
  else if (event.code === "BracketLeft") shiftBy(event.shiftKey ? -1000 : -100);
  else if (event.code === "BracketRight") shiftBy(event.shiftKey ? 1000 : 100);
  else return;
  event.preventDefault();
});
$("exit").addEventListener("click", async () => {
  try {
    const result = await api("exit", {});
    // A desktop close can still be cancelled in the native window.
    if (result.desktop) return;
    video.pause();
    video.removeAttribute("src");
    video.load();
    clearTimeout(pollTimer);
    document.body.replaceChildren();
    const message = document.createElement("p");
    message.className = "empty-text";
    message.textContent = "ACS Subtitle Studio closed.";
    document.body.append(message);
  } catch (error) {
    notify(error.message, true);
  }
});

window.addEventListener("DOMContentLoaded", async () => {
  try {
    const state = await api("session");
    if (state.models) setupModels(state.models);
    if (state.updates) setupUpdates(state.updates);
    if (state.video) setVideo(state.video);
    if (state.batchPlan) Batch.restore(state.batchPlan);
    if (state.batchJob) Batch.progress(state.batchJob);
    if (state.batchPlan && !state.job && !state.video) Batch.show();
    if (state.job) {
      if (["generate", "sync"].includes(state.job.action)) restoreSpeechSettings(state.job);
      setJob(state.job);
      if (state.job.action === "batch") Batch.show();
      if (state.job.status === "working" || (state.job.status === "done" && state.job.action !== "batch")) checkJob();
    }
  } catch (error) {
    notify(error.message, true);
  } finally {
    updateControls();
  }
});
