"use strict";

const els = {
  input: document.getElementById("text-input"),
  checkBtn: document.getElementById("check-btn"),
  resetBtn: document.getElementById("reset-btn"),
  progressWrap: document.getElementById("progress-wrap"),
  progressFill: document.getElementById("progress-fill"),
  progressLabel: document.getElementById("progress-label"),
  results: document.getElementById("results"),
  annotated: document.getElementById("annotated-text"),
  unanchoredWrap: document.getElementById("unanchored-wrap"),
  unanchoredList: document.getElementById("unanchored-list"),
  detailEmpty: document.getElementById("detail-empty"),
  detailContent: document.getElementById("detail-content"),
};

const state = {
  text: "",
  claims: new Map(), // claim_id -> claim
  verdicts: new Map(), // claim_id -> verdict
  selectedId: null,
  source: null,
};

els.checkBtn.addEventListener("click", startCheck);
els.resetBtn.addEventListener("click", reset);

async function startCheck() {
  const text = els.input.value.trim();
  if (!text) return;
  state.text = text;
  state.claims.clear();
  state.verdicts.clear();
  state.selectedId = null;

  els.checkBtn.disabled = true;
  els.checkBtn.textContent = "Extracting claims…";
  try {
    const resp = await fetch("/api/analyze", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text }),
    });
    if (!resp.ok) throw new Error(`analyze failed (${resp.status})`);
    const { job_id } = await resp.json();
    listen(job_id);
  } catch (err) {
    alert(err.message);
    els.checkBtn.disabled = false;
    els.checkBtn.textContent = "Check facts";
  }
}

function listen(jobId) {
  const source = new EventSource(`/api/analyze/${jobId}/events`);
  state.source = source;

  source.addEventListener("claims", (e) => {
    const data = JSON.parse(e.data);
    for (const claim of data.claims) state.claims.set(claim.claim_id, claim);
    els.input.parentElement.hidden = true;
    els.results.hidden = false;
    els.checkBtn.hidden = true;
    els.resetBtn.hidden = false;
    if (data.verify_count > 0) {
      els.progressWrap.hidden = false;
      setProgress(0, data.verify_count);
    }
    renderText();
  });

  source.addEventListener("verdict", (e) => {
    const verdict = JSON.parse(e.data);
    state.verdicts.set(verdict.claim_id, verdict);
    const claim = state.claims.get(verdict.claim_id);
    if (claim) claim.status = verdict.error ? "error" : "done";
    updateMark(verdict.claim_id);
    if (state.selectedId === verdict.claim_id) renderDetail(verdict.claim_id);
  });

  source.addEventListener("progress", (e) => {
    const { done, total } = JSON.parse(e.data);
    setProgress(done, total);
  });

  source.addEventListener("error", (e) => {
    if (!e.data) return; // connection-level error event has no payload
    const { stage, message } = JSON.parse(e.data);
    alert(`Error during ${stage}: ${message}`);
  });

  source.addEventListener("done", () => {
    source.close();
    els.progressLabel.textContent = "Done";
    els.progressFill.style.width = "100%";
  });
}

function setProgress(done, total) {
  els.progressFill.style.width = total ? `${(100 * done) / total}%` : "0%";
  els.progressLabel.textContent = `${done}/${total} claims checked`;
}

function verdictClass(claimId) {
  const claim = state.claims.get(claimId);
  const verdict = state.verdicts.get(claimId);
  if (claim.status === "skipped") return "skipped";
  if (verdict) {
    if (verdict.error) return "error";
    return verdict.result.verdict; // supported | contradicted | disputed | unclear | not_checkable
  }
  return "pending";
}

function renderText() {
  els.annotated.replaceChildren();

  // Anchored spans, sorted; drop overlaps (keep earlier claim).
  const spans = [];
  for (const claim of state.claims.values()) {
    if (claim.span) spans.push({ claim, start: claim.span.start, end: claim.span.end });
  }
  spans.sort((a, b) => a.start - b.start);
  const kept = [];
  let lastEnd = -1;
  for (const s of spans) {
    if (s.start >= lastEnd) {
      kept.push(s);
      lastEnd = s.end;
    }
  }

  let cursor = 0;
  for (const s of kept) {
    if (s.start > cursor) {
      els.annotated.append(document.createTextNode(state.text.slice(cursor, s.start)));
    }
    const mark = document.createElement("mark");
    mark.dataset.claimId = s.claim.claim_id;
    mark.className = verdictClass(s.claim.claim_id);
    mark.textContent = state.text.slice(s.start, s.end);
    mark.addEventListener("click", () => select(s.claim.claim_id));
    els.annotated.append(mark);
    cursor = s.end;
  }
  if (cursor < state.text.length) {
    els.annotated.append(document.createTextNode(state.text.slice(cursor)));
  }

  // Unanchored claims still get listed.
  const unanchored = [...state.claims.values()].filter((c) => !c.span);
  els.unanchoredWrap.hidden = unanchored.length === 0;
  els.unanchoredList.replaceChildren();
  for (const claim of unanchored) {
    const li = document.createElement("li");
    li.dataset.claimId = claim.claim_id;
    li.className = verdictClass(claim.claim_id);
    li.textContent = claim.source_text;
    li.addEventListener("click", () => select(claim.claim_id));
    els.unanchoredList.append(li);
  }
}

function updateMark(claimId) {
  const nodes = document.querySelectorAll(`[data-claim-id="${claimId}"]`);
  for (const node of nodes) {
    node.className = verdictClass(claimId) + (state.selectedId === claimId ? " selected" : "");
  }
}

function select(claimId) {
  const prev = state.selectedId;
  state.selectedId = claimId;
  if (prev !== null) updateMark(prev);
  updateMark(claimId);
  renderDetail(claimId);
}

const VERDICT_LABELS = {
  supported: "Supported",
  contradicted: "Contradicted",
  disputed: "Disputed",
  unclear: "Unclear",
  not_checkable: "Not checkable",
};

function renderDetail(claimId) {
  const claim = state.claims.get(claimId);
  const verdict = state.verdicts.get(claimId);
  els.detailEmpty.hidden = true;
  const box = els.detailContent;
  box.hidden = false;
  box.replaceChildren();

  addEl(box, "blockquote", claim.source_text);

  if (claim.claim_type !== "factual") {
    const badge = addEl(box, "span", claim.claim_type === "opinion" ? "Opinion" : "Too vague to check");
    badge.className = "badge skipped";
    addEl(box, "p", claim.check_rationale);
    return;
  }

  addEl(box, "h3", "Extracted claim");
  addEl(box, "p", claim.atomic_claim).className = "atomic";

  if (!verdict) {
    if (claim.status === "skipped") {
      const badge = addEl(box, "span", "Skipped (over per-run limit)");
      badge.className = "badge skipped";
    } else {
      const badge = addEl(box, "span", "Checking…");
      badge.className = "badge pending";
    }
    return;
  }

  if (verdict.error) {
    const badge = addEl(box, "span", "Check failed");
    badge.className = "badge error";
    addEl(box, "p", verdict.error);
    return;
  }

  const r = verdict.result;
  const badgeRow = addEl(box, "div", "");
  badgeRow.className = "badge-row";
  const badge = addEl(badgeRow, "span", VERDICT_LABELS[r.verdict] || r.verdict);
  badge.className = `badge ${r.verdict}`;
  addEl(badgeRow, "span", `confidence: ${r.confidence}`).className = "confidence";
  if (verdict.cached) addEl(badgeRow, "span", "cached").className = "cached";

  addEl(box, "h3", "Why");
  addEl(box, "p", r.reasoning);

  if (r.suggested_correction) {
    addEl(box, "h3", "Suggested correction");
    addEl(box, "p", r.suggested_correction).className = "correction";
  }

  if (r.evidence.length) {
    addEl(box, "h3", "Evidence");
    const ul = document.createElement("ul");
    ul.className = "evidence";
    for (const item of r.evidence) {
      const li = document.createElement("li");
      li.className = `stance-${item.stance}`;
      const quote = document.createElement("p");
      quote.textContent = `“${item.quote}”`;
      const link = document.createElement("a");
      link.href = item.url;
      link.textContent = item.source_title || item.url;
      link.target = "_blank";
      link.rel = "noopener noreferrer";
      li.append(quote, link);
      ul.append(li);
    }
    box.append(ul);
  }
}

function addEl(parent, tag, text) {
  const el = document.createElement(tag);
  el.textContent = text;
  parent.append(el);
  return el;
}

function reset() {
  if (state.source) state.source.close();
  state.claims.clear();
  state.verdicts.clear();
  state.selectedId = null;
  els.results.hidden = true;
  els.unanchoredWrap.hidden = true;
  els.progressWrap.hidden = true;
  els.detailEmpty.hidden = false;
  els.detailContent.hidden = true;
  els.input.parentElement.hidden = false;
  els.checkBtn.hidden = false;
  els.checkBtn.disabled = false;
  els.checkBtn.textContent = "Check facts";
  els.resetBtn.hidden = true;
}
