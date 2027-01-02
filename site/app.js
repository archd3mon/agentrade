const state = {
  overview: null,
  evaluation: null,
  analyses: [],
  commitments: null,
  visibleLimit: 12,
  mobileFiltersOpen: false,
  filters: { company: "", ai: "", month: "", verdict: "" },
  lastFocusedTrigger: null,
};

const VALID_VIEWS = new Set(["home", "how-it-works", "past-calls", "scorecard", "fine-print"]);

const ICONS = {
  right: `<svg class="icon-svg" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M3.5 8.5L6.5 11.5L12.5 4.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>`,
  missed: `<svg class="icon-svg" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4.5 4.5L11.5 11.5M11.5 4.5L4.5 11.5" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
  neutral: `<svg class="icon-svg" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 8H12" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>`,
  pending: `<svg class="icon-svg" viewBox="0 0 16 16" fill="none" aria-hidden="true"><circle cx="8" cy="8" r="5" stroke="currentColor" stroke-width="1.6"/></svg>`,
};

function esc(s) {
  return String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function fmtPct(v) {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  const pct = (Number(v) * 100).toFixed(2);
  return (Number(v) > 0 ? "+" : "") + pct + "%";
}

function fmtInr(v) {
  return "₹" + Math.round(v).toLocaleString("en-IN");
}

function fmtMonth(isoDate) {
  if (!isoDate) return "";
  const [y, m] = isoDate.split("-");
  const names = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  const idx = Number(m) - 1;
  return names[idx] ? `${names[idx]} ${y}` : isoDate;
}

function fmtMonthLong(ym) {
  if (!ym) return "";
  const [y, m] = ym.split("-");
  const names = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
  const idx = Number(m) - 1;
  return names[idx] ? `${names[idx]} ${y}` : ym;
}

function shortTicker(ticker) {
  return String(ticker || "").replace(/\.(NS|BO)$/i, "");
}

function armFullLabel(arm) {
  return arm === "single_prompt" ? "One AI, one question" : "Team of AI agents";
}

function armShortTag(arm) {
  return arm === "single_prompt" ? "One AI" : "Team";
}

function extractDecisionReason(rawDecision) {
  const text = String(rawDecision || "").trim();
  if (!text) return "";

  const thesisMatch = text.match(/\*\*Investment Thesis\*\*\s*:\s*([^\n]+)/i);
  const sourceBlock = thesisMatch ? thesisMatch[1] : text;

  const cleanedLines = [];
  for (const rawLine of sourceBlock.split(/\r?\n/)) {
    let line = rawLine.trim();
    if (!line) continue;
    if (/^#{1,6}\s/.test(line)) continue;
    if (/^(?:[-*•]|\d+[.)])?\s*(?:\*\*|__)?(?:final\s+|our\s+)?rating\b/i.test(line)) continue;
    line = line
      .replace(/^(?:[-*•]|\d+[.)])\s+/, "")
      .replace(/^(?:\*\*|__)?(?:Executive Summary|Investment Thesis|Recommendation|Summary)\s*:?(?:\*\*|__)?\s*:?\s*/i, "")
      .replace(/\*\*([^*]+)\*\*/g, "$1")
      .replace(/`([^`]+)`/g, "$1")
      .trim();
    if (line) cleanedLines.push(line);
  }
  const joined = cleanedLines.join(" ").replace(/\s+/g, " ").trim();
  if (!joined) return "";

  const words = joined.split(" ");
  const sentences = [];
  let buf = [];
  for (const w of words) {
    buf.push(w);
    const endsSentence =
      /[.!?]["')]*$/.test(w) &&
      !/\.(?:NS|BO)["')]*$/i.test(w) &&
      !/^(?:Rs|Dr|Mr|Ms|No|vs|etc|e\.g|i\.e)\.$/i.test(w);
    if (endsSentence) {
      sentences.push(buf.join(" "));
      buf = [];
      if (sentences.length >= 2) break;
    }
  }
  if (!sentences.length) {
    return joined.length > 220 ? `${joined.slice(0, 217).trim()}...` : joined;
  }
  let reason = sentences[0];
  if (sentences.length > 1 && reason.length + sentences[1].length + 1 <= 240) {
    reason = `${reason} ${sentences[1]}`;
  }
  return reason;
}

function renderMarkdownSafe(raw) {
  const safe = esc(raw || "").trim();
  if (!safe) return `<p class="muted">Nothing recorded.</p>`;
  const formatInline = (line) =>
    line
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/`([^`]+)`/g, "<code>$1</code>");

  const lines = safe.split(/\r?\n/);
  const out = [];
  let inList = false;

  for (const line of lines) {
    const trimmed = line.trim();
    if (!trimmed) {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      continue;
    }
    const bulletMatch = trimmed.match(/^(?:[-*]|\d+\.)\s+(.*)$/);
    if (bulletMatch) {
      if (!inList) {
        out.push("<ul>");
        inList = true;
      }
      out.push(`<li>${formatInline(bulletMatch[1])}</li>`);
    } else {
      if (inList) {
        out.push("</ul>");
        inList = false;
      }
      out.push(`<p>${formatInline(trimmed)}</p>`);
    }
  }
  if (inList) out.push("</ul>");
  return `<div class="md-body">${out.join("")}</div>`;
}

/**
 * Verdict grading matching hit_rate in tradingagents/eval/metrics.py:
 * - Buy / Overweight: gross > bench -> Right call (ties -> Missed)
 * - Underweight / Sell: gross < bench -> Right call (ties -> Missed)
 * - Hold -> Not graded
 * - Missing outcome -> No result yet
 */
function gradeCall(item) {
  const rating = String(item.rating || "Hold");
  const gross = item.outcome?.gross_return;
  const bench = item.outcome?.bench_return;
  const hasOutcome = gross !== null && gross !== undefined && bench !== null && bench !== undefined;

  let expectedFull = "AI was neutral";
  let expectedShort = "Neutral";
  if (rating === "Buy" || rating === "Overweight") {
    expectedFull = "AI expected it to do well";
    expectedShort = "Do well";
  } else if (rating === "Underweight" || rating === "Sell") {
    expectedFull = "AI expected it to lag";
    expectedShort = "Lag";
  }

  if (!hasOutcome) {
    return {
      expectedFull,
      expectedShort,
      verdict: "No result yet",
      key: "pending",
      icon: ICONS.pending,
    };
  }
  if (rating === "Buy" || rating === "Overweight") {
    const right = Number(gross) > Number(bench);
    return {
      expectedFull,
      expectedShort,
      verdict: right ? "Right call" : "Missed",
      key: right ? "right" : "missed",
      icon: right ? ICONS.right : ICONS.missed,
    };
  }
  if (rating === "Underweight" || rating === "Sell") {
    const right = Number(gross) < Number(bench);
    return {
      expectedFull,
      expectedShort,
      verdict: right ? "Right call" : "Missed",
      key: right ? "right" : "missed",
      icon: right ? ICONS.right : ICONS.missed,
    };
  }
  return {
    expectedFull,
    expectedShort,
    verdict: "Not graded",
    key: "neutral",
    icon: ICONS.neutral,
  };
}

function verdictInline(grade) {
  return `<span class="verdict-inline verdict-${grade.key}">${grade.icon}<span>${esc(grade.verdict)}</span></span>`;
}

function buildComparisonSummary(sortedBars, ciPairs) {
  const vals = sortedBars.map((b) => Number(b.val ?? 0));
  const aiIndices = sortedBars.map((b, i) => (b.isAi ? i : -1)).filter((i) => i >= 0);
  const allNegative = vals.every((v) => v < 0);
  const allPositive = vals.every((v) => v > 0);
  const countWord = sortedBars.length === 5 ? "five" : sortedBars.length === 4 ? "four" : String(sortedBars.length);

  let levelClause = `Results varied across the ${countWord} methods.`;
  if (allNegative) {
    levelClause = `All ${countWord} finished negative on average.`;
  } else if (allPositive) {
    levelClause = `All ${countWord} finished positive on average.`;
  }

  let rankClause = "";
  if (aiIndices.length === 1) {
    const aiIdx = aiIndices[0];
    if (aiIdx === 0) rankClause = " The AI finished on top.";
    else if (aiIdx === sortedBars.length - 1) rankClause = " The AI finished at the bottom.";
    else rankClause = ` The AI placed ${aiIdx + 1} of ${sortedBars.length}.`;
  } else if (aiIndices.length > 1) {
    const lastIdx = sortedBars.length - 1;
    const allAiTrailing = aiIndices.every((idx) => idx >= sortedBars.length - aiIndices.length);
    const anyAiFirst = aiIndices.includes(0);
    if (allAiTrailing) {
      rankClause = ` Both AI methods trailed the baselines.`;
    } else if (anyAiFirst) {
      rankClause = ` An AI method finished on top.`;
    } else if (aiIndices.includes(lastIdx)) {
      rankClause = ` One AI method finished at the bottom.`;
    }
  }

  const validPairs = (ciPairs || []).filter(
    ([lo, hi]) => lo !== null && lo !== undefined && hi !== null && hi !== undefined
  );
  const anyCrossesZero =
    validPairs.length > 0 && validPairs.some(([lo, hi]) => lo <= 0 && hi >= 0);
  const allAboveZero =
    validPairs.length > 0 && validPairs.every(([lo, hi]) => lo > 0 && hi > 0);
  const allBelowZero =
    validPairs.length > 0 && validPairs.every(([lo, hi]) => lo < 0 && hi < 0);

  let chanceNote = "The gap from the Nifty 50 is too small to rule out chance (95% confidence interval crosses zero).";
  if (!anyCrossesZero && (allAboveZero || allBelowZero)) {
    chanceNote = "The gap from the Nifty 50 sits outside the 95% confidence band around zero.";
  }

  return {
    heading: `${levelClause}${rankClause}`,
    chanceNote,
  };
}

function renderHome() {
  const el = document.getElementById("view-home");
  const ov = state.overview;
  const ev = state.evaluation;
  const heldBase = ev.baselines?.held_out?.reports || {};
  const heldSP = (ev.llm_runs || []).find((r) => r.arm === "single_prompt" && r.split === "held_out");
  const heldC = (ev.llm_runs || []).find((r) => r.arm === "C" && r.split === "held_out");
  const multiHeldDone = state.analyses.filter(
    (a) => a.arm === "C" && a.split === "held_out" && a.outcome?.gross_return !== null
  ).length;
  const cFinished = Boolean(heldC && (heldC.n_settled ?? 0) >= 60);

  const ciLo = heldSP?.report?.net_alpha_ci95_low;
  const ciHi = heldSP?.report?.net_alpha_ci95_high;
  const cCiLo = heldC?.report?.net_alpha_ci95_low;
  const cCiHi = heldC?.report?.net_alpha_ci95_high;

  let soFarTitle = "No clear edge yet";
  const cAhead = cFinished && cCiLo > 0 && cCiHi > 0;
  const cBehind = cFinished && cCiLo < 0 && cCiHi < 0;
  const spAhead = ciLo > 0 && ciHi > 0;
  const spBehind = ciLo < 0 && ciHi < 0;
  if (spAhead && (!cFinished || cAhead)) soFarTitle = "Ahead of the Nifty 50";
  else if (spBehind && (!cFinished || cBehind)) soFarTitle = "Behind the Nifty 50";

  const spDone = heldSP?.n_settled ?? 0;
  const cDone = heldC?.n_settled ?? multiHeldDone;

  // Band 2: sort comparison rows by the new numbers descending
  const rawBars = [
    {
      name: "Single-prompt AI",
      sub: `Finished (${spDone}/60 calls)`,
      val: heldSP?.report?.mean_net_return,
      isAi: true,
    },
    ...(cFinished
      ? [
          {
            name: "Team of AI agents",
            sub: `Finished (${cDone}/60 calls)`,
            val: heldC?.report?.mean_net_return,
            isAi: true,
          },
        ]
      : []),
    {
      name: "Nifty 50 buy & hold",
      sub: "50 largest Indian companies",
      val: heldBase.nifty_buy_and_hold?.mean_net_return,
      isAi: false,
    },
    {
      name: "Holding the 10 stocks",
      sub: "Always invested, equal weight",
      val: heldBase.stock_buy_and_hold?.mean_net_return,
      isAi: false,
    },
    {
      name: "Simple momentum rule",
      sub: "Long when 20d > 60d & above 50-DMA, else cash",
      val: heldBase.momentum_rule?.mean_net_return,
      isAi: false,
    },
  ].sort((a, b) => Number(b.val ?? -Infinity) - Number(a.val ?? -Infinity));

  const validVals = rawBars.map((b) => Number(b.val ?? 0));
  const minVal = Math.min(0, ...validVals);
  const maxVal = Math.max(0, ...validVals);
  const domainMin = minVal < 0 ? minVal * 1.12 : 0;
  const domainMax = maxVal > 0 ? maxVal * 1.12 : 0;
  const span = domainMax - domainMin || 0.01;
  const zeroRaw = ((0 - domainMin) / span) * 100;
  const zeroAt = maxVal === 0 ? 98.5 : minVal === 0 ? 1.5 : zeroRaw;

  const { heading: band2Heading, chanceNote } = buildComparisonSummary(
    rawBars,
    cFinished ? [[ciLo, ciHi], [cCiLo, cCiHi]] : [[ciLo, ciHi]]
  );

  const chartHtml = rawBars
    .map((b) => {
      const v = Number(b.val ?? 0);
      const isPos = v > 0;
      const wPct = isPos
        ? (v / (domainMax || span)) * (100 - zeroAt - 1.5)
        : (Math.abs(v) / (Math.abs(domainMin) || span)) * (zeroAt - 1.5);
      const leftPct = isPos ? zeroAt : zeroAt - wPct;
      return `
        <div class="chart-row${b.isAi ? " is-ai" : ""}">
          <div class="chart-label">
            <span class="chart-label-main">${esc(b.name)}</span>
            <span class="chart-label-sub">${esc(b.sub)}</span>
          </div>
          <div class="chart-track" aria-hidden="true">
            <div class="chart-zero" style="left:${zeroAt.toFixed(1)}%"></div>
            <div class="chart-bar" style="left:${leftPct.toFixed(1)}%;width:${Math.max(1.5, wPct).toFixed(1)}%"></div>
          </div>
          <div class="chart-val num">${fmtPct(b.val)}</div>
        </div>
      `;
    })
    .join("");

  // Band 3: Worked example by fixed rule (latest graded directional multi-agent call, alphabetically first)
  const gradedMulti = state.analyses
    .filter(
      (a) =>
        a.arm === "C" &&
        a.rating !== "Hold" &&
        a.rating !== "REVIEW" &&
        a.outcome?.gross_return !== null &&
        a.outcome?.bench_return !== null
    )
    .sort((a, b) => (b.trade_date !== a.trade_date ? b.trade_date.localeCompare(a.trade_date) : a.ticker.localeCompare(b.ticker)));
  const ex = gradedMulti[0];

  let band3Heading = "One real past call, worked out";
  let exampleVisual = `<p class="band-copy">No graded multi-agent call is available yet.</p>`;
  if (ex) {
    const exGrade = gradeCall(ex);
    const stockRs = 10000 * (1 + Number(ex.outcome.gross_return));
    const niftyRs = 10000 * (1 + Number(ex.outcome.bench_return));
    const beatNifty = Number(ex.outcome.gross_return) > Number(ex.outcome.bench_return);
    band3Heading = beatNifty
      ? `${ex.company_name.replace(/ Limited$/i, "")} beat the Nifty 50 in ${fmtMonth(ex.trade_date)}.`
      : `${ex.company_name.replace(/ Limited$/i, "")} lagged the Nifty 50 in ${fmtMonth(ex.trade_date)}.`;
    exampleVisual = `
      <div class="example-figures">
        <div class="figure-block">
          <span class="figure-big num">${fmtInr(stockRs)}</span>
          <span class="figure-caption">in ${esc(shortTicker(ex.ticker))} (${fmtPct(ex.outcome.gross_return)})</span>
        </div>
        <div class="figure-block">
          <span class="figure-big num">${fmtInr(niftyRs)}</span>
          <span class="figure-caption">in the Nifty 50 (${fmtPct(ex.outcome.bench_return)})</span>
        </div>
      </div>
      <div class="example-meta-row">
        ${verdictInline(exGrade)}
        <span>&middot;</span>
        <span>${esc(exGrade.expectedFull)}</span>
        <span>&middot;</span>
        <span>From ₹10,000 before costs and tax</span>
      </div>
      <div style="margin-top:16px">
        <button type="button" class="text-action" data-open-id="${esc(ex.id)}">Read the debate behind this call &rarr;</button>
      </div>
    `;
  }

  const bps = ov?.round_trip_cost_bps ?? 23.88;
  const stcgPct = ((ov?.stcg_tax_rate ?? 0.208) * 100).toFixed(1);

  el.innerHTML = `
    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <h1 id="home-heading" class="hero-title">Can a team of AI agents judge Indian stocks?</h1>
          <p class="band-copy">
            An open test checking whether AI reading official Indian filings beats simple <span class="term-wrap">Nifty 50<button type="button" class="info-btn" data-def-target="def-nifty" aria-expanded="false" aria-label="What is Nifty 50?">i</button></span> rules on <span class="term-wrap">held-out<button type="button" class="info-btn" data-def-target="def-heldout" aria-expanded="false" aria-label="What are held-out dates?">i</button></span> dates.
          </p>
          <div id="hero-defs" class="inline-defs hidden" aria-live="polite">
            <div id="def-nifty" class="inline-def-item hidden"><strong>Nifty 50:</strong> an index tracking 50 of India's largest listed companies on the NSE.</div>
            <div id="def-heldout" class="inline-def-item hidden"><strong>Held-out dates:</strong> May–Oct 2026 dates set aside before testing and run after the model's training cutoff.</div>
          </div>

          <hr class="hero-rule" />

          <p class="band-label">01 &middot; The answer so far</p>
          <div class="answer-verdict">${esc(soFarTitle)}</div>
          <p class="band-copy">
            ${
              cFinished
                ? `Both finished held-out tests (${spDone} of 60 single-prompt calls and ${cDone} of 60 multi-agent calls) show no clear edge over the Nifty 50.`
                : `The finished single-prompt test (${spDone} of 60 calls) shows no clear edge over the Nifty 50. The team of AI agents has finished ${cDone} of 60 calls, so it is too early to judge it.`
            }
          </p>

          <div class="progress-list">
            <div>
              <div class="progress-row-head">
                <span class="progress-name">Single-prompt AI (held-out)</span>
                <span class="progress-count num">${spDone} of 60 tests</span>
              </div>
              <div class="progress-track"><div class="progress-fill" style="width:${Math.round((spDone / 60) * 100)}%"></div></div>
            </div>
            <div>
              <div class="progress-row-head">
                <span class="progress-name">Team of AI agents (held-out)</span>
                <span class="progress-count num">${cDone} of 60 tests</span>
              </div>
              <div class="progress-track"><div class="progress-fill" style="width:${Math.round((cDone / 60) * 100)}%"></div></div>
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="band band-tint">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">02 &middot; How it compares</p>
          <h2 class="band-title">${esc(band2Heading)}</h2>
          <p class="band-copy">
            ${esc(chanceNote)} 20-trading-day averages on held-out dates; charges and tax apply only to trades the method actually makes.
          </p>
          <details class="method-disclosure">
            <summary>How this is calculated</summary>
            <div class="method-disclosure-body">
              Buying calls (<em>Buy</em> / <em>Overweight</em>) pay statutory Indian delivery charges (~${bps} bps round-trip) plus ${stcgPct}% STCG tax on positive net gains. <em>Hold</em>, <em>Underweight</em>, and <em>Sell</em> stay in cash (0.00%, zero charges). Passive Nifty 50 and 10-stock buy-and-hold remain always invested.
            </div>
          </details>
          <div class="chart-axis-row" aria-hidden="true">
            <div></div>
            <div class="chart-axis-track">
              <span class="chart-zero-label num" style="left:${zeroAt.toFixed(1)}%">0%</span>
            </div>
            <div></div>
          </div>
          <div class="chart-list">${chartHtml}</div>
        </div>
      </div>
    </div>

    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">03 &middot; One real example</p>
          <h2 class="band-title">${esc(band3Heading)}</h2>
          <p class="band-copy">
            Selected by a fixed rule (latest graded team call, alphabetical) — never picked to look good. Price targets are removed and long text is shortened. Winners and losers are both shown.
          </p>
          ${exampleVisual}
          <div class="explore-links">
            <a class="explore-link" href="#past-calls">See all past calls &rarr;</a>
            <a class="explore-link" href="#how-it-works">How it works &rarr;</a>
          </div>
        </div>
      </div>
    </div>
  `;

  el.querySelectorAll("[data-def-target]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetId = btn.dataset.defTarget;
      const target = document.getElementById(targetId);
      const wrap = document.getElementById("hero-defs");
      if (!target || !wrap) return;
      const nextOpen = target.classList.contains("hidden");
      target.classList.toggle("hidden", !nextOpen);
      btn.setAttribute("aria-expanded", String(nextOpen));
      const anyVisible = Array.from(wrap.children).some((c) => !c.classList.contains("hidden"));
      wrap.classList.toggle("hidden", !anyVisible);
    });
  });

  el.querySelectorAll("[data-open-id]").forEach((btn) => {
    btn.addEventListener("click", () => openDossier(btn.dataset.openId, btn));
  });
}

function renderPastCalls() {
  const el = document.getElementById("view-past-calls");
  const companies = [...new Map(state.analyses.map((a) => [a.ticker, a.company_name])).entries()].sort((a, b) =>
    a[1].localeCompare(b[1])
  );
  const months = [...new Set(state.analyses.map((a) => a.trade_date.slice(0, 7)))].sort().reverse();

  el.innerHTML = `
    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Past calls</p>
          <h1 id="calls-heading" class="band-title">Loading call tally...</h1>
          <p id="calls-sub" class="band-copy"></p>

          <div class="filter-toggle-row">
            <button type="button" id="btn-toggle-filters" class="btn-filter-toggle" aria-expanded="${String(state.mobileFiltersOpen)}">
              Filter
            </button>
          </div>

          <div id="filters-bar" class="filters-bar${state.mobileFiltersOpen ? " mobile-open" : ""}">
            <div class="filter-field">
              <label for="f-company">Company</label>
              <select id="f-company">
                <option value="">All 10 companies</option>
                ${companies.map(([t, n]) => `<option value="${esc(t)}">${esc(n)}</option>`).join("")}
              </select>
            </div>
            <div class="filter-field">
              <label for="f-ai">AI type</label>
              <select id="f-ai">
                <option value="">All AI types</option>
                <option value="C">Team of AI agents</option>
                <option value="single_prompt">One AI, one question</option>
              </select>
            </div>
            <div class="filter-field">
              <label for="f-month">Month</label>
              <select id="f-month">
                <option value="">All months</option>
                ${months.map((m) => `<option value="${esc(m)}">${esc(fmtMonth(m + "-01"))}</option>`).join("")}
              </select>
            </div>
            <div class="filter-field">
              <label for="f-verdict">Verdict</label>
              <select id="f-verdict">
                <option value="">All verdicts</option>
                <option value="right">Right call</option>
                <option value="missed">Missed</option>
                <option value="neutral">Not graded</option>
              </select>
            </div>
          </div>

          <div id="calls-list-region" style="margin-top:32px"></div>
          <div id="calls-more" class="load-more-wrap"></div>
        </div>
      </div>
    </div>
  `;

  document.getElementById("f-company").value = state.filters.company;
  document.getElementById("f-ai").value = state.filters.ai;
  document.getElementById("f-month").value = state.filters.month;
  document.getElementById("f-verdict").value = state.filters.verdict;

  const toggleBtn = document.getElementById("btn-toggle-filters");
  const filterBar = document.getElementById("filters-bar");

  const updateFilterToggleLabel = () => {
    const activeCount = Object.values(state.filters).filter(Boolean).length;
    toggleBtn.textContent = activeCount > 0 ? `Filter (${activeCount})` : "Filter";
  };
  updateFilterToggleLabel();

  toggleBtn.addEventListener("click", () => {
    state.mobileFiltersOpen = !state.mobileFiltersOpen;
    filterBar.classList.toggle("mobile-open", state.mobileFiltersOpen);
    toggleBtn.setAttribute("aria-expanded", String(state.mobileFiltersOpen));
  });

  const applyFilters = (resetLimit = true) => {
    if (resetLimit) state.visibleLimit = 12;
    state.filters = {
      company: document.getElementById("f-company").value,
      ai: document.getElementById("f-ai").value,
      month: document.getElementById("f-month").value,
      verdict: document.getElementById("f-verdict").value,
    };
    updateFilterToggleLabel();

    const { company: fc, ai: fa, month: fm, verdict: fv } = state.filters;
    const enriched = state.analyses
      .map((a) => ({ item: a, grade: gradeCall(a) }))
      .filter(({ item, grade }) => {
        if (fc && item.ticker !== fc) return false;
        if (fa && item.arm !== fa) return false;
        if (fm && !item.trade_date.startsWith(fm)) return false;
        if (fv && grade.key !== fv) return false;
        return true;
      });

    let rightCnt = 0;
    let missedCnt = 0;
    let neutralCnt = 0;
    for (const { grade } of enriched) {
      if (grade.key === "right") rightCnt += 1;
      else if (grade.key === "missed") missedCnt += 1;
      else if (grade.key === "neutral") neutralCnt += 1;
    }
    const gradedCnt = rightCnt + missedCnt;
    document.getElementById("calls-heading").textContent =
      gradedCnt > 0 ? `${rightCnt} of ${gradedCnt} graded calls were right` : "0 graded calls";

    document.getElementById("calls-sub").textContent =
      `${neutralCnt} neutral not graded. Right call = the stock did better or worse than the Nifty 50, as the AI expected. Price targets are removed and long text is shortened. Winners and losers are both shown.`;

    const region = document.getElementById("calls-list-region");
    const more = document.getElementById("calls-more");

    if (!enriched.length) {
      region.innerHTML = `<p class="band-copy">No past calls match these filters.</p>`;
      more.innerHTML = "";
      return;
    }

    const slice = enriched.slice(0, state.visibleLimit);
    const groups = [];
    const groupMap = new Map();
    for (const entry of slice) {
      const ym = entry.item.trade_date.slice(0, 7);
      if (!groupMap.has(ym)) {
        const grp = { ym, entries: [] };
        groupMap.set(ym, grp);
        groups.push(grp);
      }
      groupMap.get(ym).entries.push(entry);
    }

    const desktopRows = groups
      .map(
        ({ ym, entries }) => `
        <tr class="month-section-row">
          <th colspan="5" scope="colgroup">${esc(fmtMonthLong(ym))}</th>
        </tr>
        ${entries
          .map(({ item, grade }) => {
            const quietCls = grade.key === "neutral" ? " is-quiet" : "";
            return `
              <tr class="call-row${quietCls}" tabindex="0" role="button" data-id="${esc(item.id)}" aria-label="${esc(item.company_name)}, ${esc(fmtMonthLong(ym))}, ${esc(grade.expectedFull)}, ${esc(grade.verdict)}">
                <td>
                  <span class="cell-company-name">${esc(item.company_name)}</span>
                  <span class="ai-tag">${esc(armShortTag(item.arm))}</span>
                </td>
                <td>${esc(grade.expectedShort)}</td>
                <td class="num">${fmtPct(item.outcome?.gross_return)}</td>
                <td class="num">${fmtPct(item.outcome?.bench_return)}</td>
                <td>${verdictInline(grade)}</td>
              </tr>
            `;
          })
          .join("")}
      `
      )
      .join("");

    const mobileRows = groups
      .map(
        ({ ym, entries }) => `
        <h2 class="mobile-month-heading">${esc(fmtMonthLong(ym))}</h2>
        ${entries
          .map(({ item, grade }) => {
            const quietCls = grade.key === "neutral" ? " is-quiet" : "";
            return `
              <button type="button" class="mobile-call-btn${quietCls}" data-id="${esc(item.id)}">
                <div class="mobile-call-line1">
                  <span class="mobile-call-title">${esc(item.company_name)} <span class="ai-tag">${esc(armShortTag(item.arm))}</span></span>
                  ${verdictInline(grade)}
                </div>
                <div class="mobile-call-line2 num">
                  ${esc(grade.expectedShort)} &middot; Stock ${fmtPct(item.outcome?.gross_return)} &middot; Nifty ${fmtPct(item.outcome?.bench_return)}
                </div>
              </button>
            `;
          })
          .join("")}
      `
      )
      .join("");

    region.innerHTML = `
      <div class="calls-count-bar">
        <span>Every call at least 45 calendar days old</span>
        <span class="num">Showing ${slice.length} of ${enriched.length}</span>
      </div>
      <table class="calls-table">
        <thead>
          <tr>
            <th scope="col">Company</th>
            <th scope="col">AI expected</th>
            <th scope="col" class="num">This stock</th>
            <th scope="col" class="num">Nifty 50</th>
            <th scope="col">Verdict</th>
          </tr>
        </thead>
        <tbody>${desktopRows}</tbody>
      </table>
      <div class="calls-mobile-list">${mobileRows}</div>
    `;

    region.querySelectorAll("[data-id]").forEach((row) => {
      row.addEventListener("click", () => openDossier(row.dataset.id, row));
      if (row.tagName === "TR") {
        row.addEventListener("keydown", (e) => {
          if (e.key === "Enter" || e.key === " ") {
            e.preventDefault();
            openDossier(row.dataset.id, row);
          }
        });
      }
    });

    const remaining = enriched.length - slice.length;
    if (remaining > 0) {
      more.innerHTML = `<button type="button" id="btn-load-more" class="btn-load-more">Load more (${remaining} left)</button>`;
      document.getElementById("btn-load-more").addEventListener("click", () => {
        state.visibleLimit += 12;
        applyFilters(false);
      });
    } else {
      more.innerHTML = "";
    }
  };

  ["f-company", "f-ai", "f-month", "f-verdict"].forEach((id) => {
    document.getElementById(id).addEventListener("change", () => applyFilters(true));
  });
  applyFilters(true);
}

function openDossier(id, triggerEl = null) {
  const item = state.analyses.find((x) => x.id === id);
  if (!item) return;
  state.lastFocusedTrigger = triggerEl || document.activeElement;

  const grade = gradeCall(item);
  const gross = item.outcome?.gross_return;
  const bench = item.outcome?.bench_return;
  const reasonLine = extractDecisionReason(item.summary?.decision);

  document.getElementById("modal-header-meta").innerHTML = `
    <h2 id="modal-title" style="margin:0 0 4px;font-size:24px;line-height:30px;font-weight:600">${esc(item.company_name)} <span class="muted small">(${esc(shortTicker(item.ticker))})</span></h2>
    <div class="small muted">${esc(item.trade_date)} &middot; ${esc(armFullLabel(item.arm))} &middot; Delayed ${item.age_days} days</div>
  `;

  const hasDebate = Boolean(item.summary?.bull_case || item.summary?.bear_case);
  const sourcesList = item.sources?.length
    ? `<ul>${item.sources.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>`
    : `<p class="muted">Individual exchange filing tags were not separated in this single-prompt summary.</p>`;

  const hasOutcome = gross !== null && gross !== undefined && bench !== null && bench !== undefined;
  const figuresHtml = hasOutcome
    ? `
      <div class="modal-figures">
        <div class="figure-block">
          <span class="figure-big num">${fmtPct(gross)}</span>
          <span class="figure-caption">This stock (20 trading days)</span>
        </div>
        <div class="figure-block">
          <span class="figure-big num">${fmtPct(bench)}</span>
          <span class="figure-caption">Nifty 50 (same window)</span>
        </div>
      </div>
    `
    : `<p class="band-copy" style="margin-top:16px">Outcome not settled yet.</p>`;

  document.getElementById("modal-body").innerHTML = `
    <div class="modal-verdict-row">
      ${verdictInline(grade)}
      <span class="muted">&middot;</span>
      <span>${esc(grade.expectedFull)}</span>
    </div>

    ${figuresHtml}

    ${reasonLine ? `<p class="modal-reason">${esc(reasonLine)}</p>` : ""}

    <div class="modal-sections">
      <details class="dossier-section">
        <summary>Full AI summary (price targets removed)</summary>
        <div class="dossier-content">${renderMarkdownSafe(item.summary?.decision)}</div>
      </details>

      ${hasDebate ? `
        <details class="dossier-section">
          <summary>Bull case</summary>
          <div class="dossier-content">${renderMarkdownSafe(item.summary?.bull_case)}</div>
        </details>
        <details class="dossier-section">
          <summary>Bear case</summary>
          <div class="dossier-content">${renderMarkdownSafe(item.summary?.bear_case)}</div>
        </details>
        <details class="dossier-section">
          <summary>Risk check</summary>
          <div class="dossier-content">${renderMarkdownSafe(item.summary?.risk_view)}</div>
        </details>
      ` : ""}

      <details class="dossier-section">
        <summary>Sources</summary>
        <div class="dossier-content">${sourcesList}</div>
      </details>
    </div>
  `;

  const modal = document.getElementById("dossier-modal");
  modal.classList.remove("hidden");
  document.getElementById("modal-close").focus();
}

function closeModal() {
  const modal = document.getElementById("dossier-modal");
  if (modal.classList.contains("hidden")) return;
  modal.classList.add("hidden");
  if (state.lastFocusedTrigger && typeof state.lastFocusedTrigger.focus === "function") {
    state.lastFocusedTrigger.focus();
  }
  state.lastFocusedTrigger = null;
}

function renderHowItWorks() {
  const el = document.getElementById("view-how-it-works");
  const ov = state.overview;
  const lagDays = ov?.min_public_lag_days ?? 45;
  const bps = ov?.round_trip_cost_bps ?? 23.88;
  const stcgPct = ((ov?.stcg_tax_rate ?? 0.208) * 100).toFixed(1);

  const steps = [
    {
      num: "01",
      title: "Collect filings",
      body: "Official quarterly and annual company results, promoter shareholding disclosures, policy rates, and dated news are downloaded and stored before any test starts.",
      svg: `<svg class="timeline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/><path d="M14 2v6h6"/><path d="M8 13h8M8 17h6"/></svg>`,
    },
    {
      num: "02",
      title: "Freeze the date",
      body: "Every test sees only records published by 15:30 Indian Standard Time on the test date; automated checks block future prices and later filings.",
      svg: `<svg class="timeline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>`,
    },
    {
      num: "03",
      title: "Analysts read",
      body: "Separate analysts summarize recent price behavior, official financial numbers, and dated news strictly from those verified records.",
      svg: `<svg class="timeline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="M21 21l-4.35-4.35"/></svg>`,
    },
    {
      num: "04",
      title: "Bull and bear argue",
      body: "A bull researcher and a bear researcher debate both sides from the same evidence before a research lead writes an investment thesis.",
      svg: `<svg class="timeline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/></svg>`,
    },
    {
      num: "05",
      title: "Risk check and rating",
      body: "Risk reviewers check downside, debt, and pledged shares before assigning Buy, Overweight, Hold, Underweight, or Sell for a 20-trading-day horizon.",
      svg: `<svg class="timeline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z"/></svg>`,
    },
    {
      num: "06",
      title: "Publish 45+ days later",
      body: `Price targets are removed and long text is shortened. Winners and losers are both shown once at least ${lagDays} calendar days have passed.`,
      svg: `<svg class="timeline-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><rect x="3" y="4" width="18" height="18" rx="2"/><path d="M16 2v4M8 2v4M3 10h18"/></svg>`,
    },
  ];

  const universeRows = (ov?.universe || [])
    .map(
      (u) => `
      <tr>
        <td><strong>${esc(u.company_name)}</strong></td>
        <td>${esc(u.nse_symbol)}</td>
        <td class="muted">${esc(u.sector)}</td>
      </tr>
    `
    )
    .join("");

  const glossary = [
    {
      term: "Nifty 50",
      body: "An index tracking 50 of India's largest listed companies on the National Stock Exchange (NSE). It serves as the main yardstick for whether a stock call outperformed or lagged.",
    },
    {
      term: "Held-out dates",
      body: "Six monthly test dates (May–Oct 2026, 60 company-date cells) set aside before running any backtest and dated strictly after the model's March 2026 training cutoff.",
    },
    {
      term: "Development (dev) dates",
      body: "Four earlier dates (Jan–Apr 2026, 40 cells) used while building the system. They include dates before the model's training cutoff, so they are diagnostic only and do not prove live skill.",
    },
    {
      term: "Short-term capital gains tax (STCG)",
      body: `A ${stcgPct}% tax (20% rate plus 4% cess) applied whenever a simulated 20-day buying trade finishes with a positive net profit. Losing trades do not receive a tax rebate.`,
    },
    {
      term: "Statutory Indian delivery charges",
      body: `Securities Transaction Tax, stamp duty, exchange fees, SEBI fee, GST, and DP sell fees totaling roughly ${bps} basis points (~0.24%) round-trip on a ₹1,00,000 reference lot — charged only when the method takes a buying position.`,
    },
    {
      term: "Right call vs. Missed vs. Not graded",
      body: "For Buy or Overweight ('expected to do well'), Right call means the stock beat the Nifty 50 over 20 trading days. For Underweight or Sell ('expected to lag'), Right call means the stock trailed the Nifty 50. Neutral Hold calls are left ungraded and stay in cash.",
    },
    {
      term: "Forward paper-trading hash",
      body: "A SHA-256 cryptographic fingerprint computed from a live call and committed to git before trading begins, proving later that the rating was not altered after seeing outcomes.",
    },
  ];

  el.innerHTML = `
    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">How it works</p>
          <h1 id="how-heading" class="band-title">Six steps from official filings to a delayed public record.</h1>
          <p class="band-copy">
            Every test freezes information at market close on the analysis date, forces a structured debate on real Indian disclosures, and scores outcomes against simple rules.
          </p>

          <div class="timeline-list">
            ${steps
              .map(
                (s) => `
              <div class="timeline-item">
                <div class="timeline-num num">${esc(s.num)}</div>
                <div>${s.svg}</div>
                <div>
                  <h2 class="timeline-title">${esc(s.title)}</h2>
                  <p class="timeline-body">${esc(s.body)}</p>
                </div>
              </div>
            `
              )
              .join("")}
          </div>
        </div>
      </div>
    </div>

    <div class="band band-tint">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">The 10 companies</p>
          <h2 class="band-title">Ten large Indian companies fixed before testing.</h2>
          <p class="band-copy">
            Chosen in writing on 25 December 2026 for high liquidity and clean exchange filing coverage across sectors. Exchange codes and accounting templates appear in Fine print.
          </p>
          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Company</th>
                  <th scope="col">NSE symbol</th>
                  <th scope="col">Sector</th>
                </tr>
              </thead>
              <tbody>${universeRows}</tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Glossary</p>
          <h2 class="band-title">Plain-English terms.</h2>
          <div class="modal-sections" style="max-width:65ch">
            ${glossary
              .map(
                (g) => `
              <details class="dossier-section">
                <summary>${esc(g.term)}</summary>
                <div class="dossier-content"><p style="margin:0">${esc(g.body)}</p></div>
              </details>
            `
              )
              .join("")}
          </div>
        </div>
      </div>
    </div>
  `;
}

function fmtCi(lo, hi) {
  if (lo === null || lo === undefined || hi === null || hi === undefined) return "N/A";
  return `${fmtPct(lo)} to ${fmtPct(hi)}`;
}

function renderScorecard() {
  const el = document.getElementById("view-scorecard");
  const ev = state.evaluation;
  const heldBase = ev.baselines?.held_out?.reports || {};
  const devBase = ev.baselines?.dev?.reports || {};
  const runs = ev.llm_runs || [];

  const heldSP = runs.find((r) => r.arm === "single_prompt" && r.split === "held_out");
  const heldC = runs.find((r) => r.arm === "C" && r.split === "held_out" && (r.repeat_index ?? 0) === 0);
  const heldB = runs.find((r) => r.arm === "B" && r.split === "held_out" && (r.repeat_index ?? 0) === 0);
  const heldA = runs.find((r) => r.arm === "A" && r.split === "held_out" && (r.repeat_index ?? 0) === 0);
  const devSP = runs.find((r) => r.arm === "single_prompt" && r.split === "dev");
  const devC = runs.find((r) => r.arm === "C" && r.split === "dev");
  const fwdRun = runs.find((r) => String(r.run_id || "").startsWith("fwd_"));

  const multiHeldSettled = state.analyses.filter(
    (a) => a.arm === "C" && a.split === "held_out" && a.outcome?.gross_return !== null
  ).length;
  const cHeldDone = Boolean(heldC && (heldC.n_settled ?? 0) >= 60);
  const bHeldDone = Boolean(heldB && (heldB.n_settled ?? 0) >= 60);
  const aHeldDone = Boolean(heldA && (heldA.n_settled ?? 0) >= 60);

  const heldRows = [
    {
      name: "Single-prompt AI (One AI, one question)",
      n: heldSP?.n_settled ?? 0,
      netRet: heldSP?.report?.mean_net_return,
      netAlpha: heldSP?.report?.mean_net_alpha_vs_bench,
      ciLo: heldSP?.report?.net_alpha_ci95_low,
      ciHi: heldSP?.report?.net_alpha_ci95_high,
      isZero: (heldSP?.n_settled ?? 0) === 0,
    },
    ...(cHeldDone
      ? [
          {
            name: "Team of AI agents (Arm C: +India data + prompts)",
            n: heldC?.n_settled ?? 0,
            netRet: heldC?.report?.mean_net_return,
            netAlpha: heldC?.report?.mean_net_alpha_vs_bench,
            ciLo: heldC?.report?.net_alpha_ci95_low,
            ciHi: heldC?.report?.net_alpha_ci95_high,
            isZero: false,
          },
        ]
      : []),
    ...(bHeldDone
      ? [
          {
            name: "Team of AI agents (Arm B: +India data only)",
            n: heldB?.n_settled ?? 0,
            netRet: heldB?.report?.mean_net_return,
            netAlpha: heldB?.report?.mean_net_alpha_vs_bench,
            ciLo: heldB?.report?.net_alpha_ci95_low,
            ciHi: heldB?.report?.net_alpha_ci95_high,
            isZero: false,
          },
        ]
      : []),
    ...(aHeldDone
      ? [
          {
            name: "Team of AI agents (Arm A: upstream unchanged)",
            n: heldA?.n_settled ?? 0,
            netRet: heldA?.report?.mean_net_return,
            netAlpha: heldA?.report?.mean_net_alpha_vs_bench,
            ciLo: heldA?.report?.net_alpha_ci95_low,
            ciHi: heldA?.report?.net_alpha_ci95_high,
            isZero: false,
          },
        ]
      : []),
    {
      name: "Nifty 50 buy & hold",
      n: heldBase.nifty_buy_and_hold?.n_cells ?? 0,
      netRet: heldBase.nifty_buy_and_hold?.mean_net_return,
      netAlpha: heldBase.nifty_buy_and_hold?.mean_net_alpha_vs_bench,
      ciLo: null,
      ciHi: null,
      verdictOverride: "Reference index",
    },
    {
      name: "Holding the same 10 stocks",
      n: heldBase.stock_buy_and_hold?.n_cells ?? 0,
      netRet: heldBase.stock_buy_and_hold?.mean_net_return,
      netAlpha: heldBase.stock_buy_and_hold?.mean_net_alpha_vs_bench,
      ciLo: heldBase.stock_buy_and_hold?.net_alpha_ci95_low,
      ciHi: heldBase.stock_buy_and_hold?.net_alpha_ci95_high,
    },
    {
      name: "Simple momentum rule",
      n: heldBase.momentum_rule?.n_cells ?? 0,
      netRet: heldBase.momentum_rule?.mean_net_return,
      netAlpha: heldBase.momentum_rule?.mean_net_alpha_vs_bench,
      ciLo: heldBase.momentum_rule?.net_alpha_ci95_low,
      ciHi: heldBase.momentum_rule?.net_alpha_ci95_high,
    },
  ];

  const verdictWords = (row) => {
    if (row.verdictOverride) return row.verdictOverride;
    if (row.isZero) return "No results yet";
    if (row.ciLo !== null && row.ciHi !== null && row.ciLo !== undefined && row.ciHi !== undefined) {
      if (row.ciLo > 0 && row.ciHi > 0) return "Ahead of Nifty 50";
      if (row.ciLo < 0 && row.ciHi < 0) return "Behind Nifty 50";
      return "Too close to call (within chance)";
    }
    return Number(row.netAlpha ?? 0) >= 0 ? "Slightly above Nifty 50" : "Slightly below Nifty 50";
  };

  const leadRowsHtml = heldRows
    .map(
      (r) => `
      <tr>
        <td><strong>${esc(r.name)}</strong> <span class="small muted num">(${r.n}/60)</span></td>
        <td class="num">${r.isZero ? "No results yet" : fmtPct(r.netRet)}</td>
        <td class="num">${r.isZero ? "No results yet" : fmtPct(r.netAlpha)}</td>
        <td>${esc(verdictWords(r))}</td>
      </tr>
    `
    )
    .join("");

  const teamRowHtml = cHeldDone
    ? ""
    : `
    <tr class="is-sub">
      <td>Team of AI agents (held-out) <span class="small muted num">(${multiHeldSettled}/60)</span></td>
      <td class="num">Unfinished</td>
      <td class="num">—</td>
      <td>In progress — ${multiHeldSettled} of 60 tests settled</td>
    </tr>
  `;

  const fwdSettled = fwdRun?.n_settled ?? 0;
  const fwdLeadHtml = fwdRun
    ? `
    <tr class="is-sub">
      <td>Forward paper log (${esc(fwdRun.run_id)}) <span class="small muted num">(${fwdRun.n_records} logged, ${fwdSettled} settled)</span></td>
      <td class="num">${fwdSettled === 0 ? "No results yet" : fmtPct(fwdRun.report?.mean_net_return)}</td>
      <td class="num">${fwdSettled === 0 ? "No results yet" : fmtPct(fwdRun.report?.mean_net_alpha_vs_bench)}</td>
      <td>${fwdSettled === 0 ? "No results yet (inside holding / 45-day window)" : esc(verdictWords({ netAlpha: fwdRun.report?.mean_net_alpha_vs_bench, ciLo: fwdRun.report?.net_alpha_ci95_low, ciHi: fwdRun.report?.net_alpha_ci95_high }))}</td>
    </tr>
  `
    : "";

  const techRows = [];
  const pushTechReport = (name, splitNote, rep, randomNull) => {
    if (!rep) return;
    const nCells = rep.n_cells ?? 0;
    const empty = nCells === 0;
    const nullStr =
      empty || !randomNull
        ? "No results yet"
        : `${fmtPct(randomNull.mean_net_alpha)} (p=${randomNull.p_value !== null && randomNull.p_value !== undefined ? Number(randomNull.p_value).toFixed(3) : "—"})`;
    techRows.push(`
      <tr>
        <td><strong>${esc(name)}</strong><div class="small muted">${esc(splitNote)}</div></td>
        <td class="num">${empty ? "0 settled" : nCells}</td>
        <td class="num">${empty ? "—" : `${(Number(rep.turnover) * 100).toFixed(1)}%`}</td>
        <td class="num">${empty ? "No results yet" : fmtPct(rep.mean_gross_alpha_vs_bench)}</td>
        <td class="num">${empty ? "No results yet" : fmtPct(rep.mean_net_return)}</td>
        <td class="num">${empty ? "No results yet" : fmtPct(rep.mean_net_alpha_vs_bench)}</td>
        <td class="num">${empty ? "No results yet" : fmtCi(rep.net_alpha_ci95_low, rep.net_alpha_ci95_high)}</td>
        <td class="num">${empty ? "No results yet" : fmtPct(rep.max_drawdown)}</td>
        <td class="num">${esc(nullStr)}</td>
      </tr>
    `);
  };

  pushTechReport("Single-prompt AI", "Held-out (POST_CUTOFF)", heldSP?.report, heldSP?.empirical_random_null);
  if (heldC) {
    pushTechReport("Team of AI agents (Arm C)", "Held-out (POST_CUTOFF)", heldC?.report, heldC?.empirical_random_null);
  }
  if (heldB) {
    pushTechReport("Team of AI agents (Arm B)", "Held-out (+India data)", heldB?.report, heldB?.empirical_random_null);
  }
  if (heldA) {
    pushTechReport("Team of AI agents (Arm A)", "Held-out (upstream)", heldA?.report, heldA?.empirical_random_null);
  }
  for (const r of runs.filter((x) => (x.repeat_index ?? 0) > 0)) {
    pushTechReport(
      `${r.run_id} (repeat ${r.repeat_index})`,
      `Arm ${r.arm}, ${r.split}`,
      r.report,
      r.empirical_random_null
    );
  }
  pushTechReport("Nifty 50 Buy & Hold", "Held-out", heldBase.nifty_buy_and_hold, null);
  pushTechReport("Stock Buy & Hold", "Held-out", heldBase.stock_buy_and_hold, null);
  pushTechReport("Momentum Rule", "Held-out", heldBase.momentum_rule, heldBase.random_uniform_null);
  pushTechReport("Single-prompt AI (Dev)", "Dev: 30 PRE_CUTOFF / 10 POST_CUTOFF", devSP?.report, devSP?.empirical_random_null);
  pushTechReport("Team of AI agents (Dev)", "Dev: Apr 2026 (POST_CUTOFF)", devC?.report, devC?.empirical_random_null);
  pushTechReport("Nifty 50 Buy & Hold (Dev)", "Dev", devBase.nifty_buy_and_hold, null);
  pushTechReport("Stock Buy & Hold (Dev)", "Dev", devBase.stock_buy_and_hold, null);
  pushTechReport("Momentum Rule (Dev)", "Dev", devBase.momentum_rule, devBase.random_uniform_null);
  if (fwdRun) {
    pushTechReport(`Forward (${fwdRun.run_id})`, `${fwdRun.n_records} logged calls`, fwdRun.report, fwdRun.empirical_random_null);
  }

  const spEmpiricalP = heldSP?.empirical_random_null?.p_value;
  const spCiStr = fmtCi(heldSP?.report?.net_alpha_ci95_low, heldSP?.report?.net_alpha_ci95_high);
  const cEmpiricalP = heldC?.empirical_random_null?.p_value;
  const cCiStr = fmtCi(heldC?.report?.net_alpha_ci95_low, heldC?.report?.net_alpha_ci95_high);
  const devCAlpha = devC?.report?.mean_net_alpha_vs_bench;

  const varianceEntries = Object.values(ev.run_variance || {});
  const varianceHtml = varianceEntries.length
    ? `
      <div style="margin-top:24px">
        <p class="band-copy" style="margin-bottom:8px"><strong>Run-to-run variance across repeated cells:</strong></p>
        <div class="table-scroll">
          <table class="data-table">
            <thead>
              <tr>
                <th scope="col">Arm / Split</th>
                <th scope="col" class="num">Repeats</th>
                <th scope="col" class="num">Shared Cells</th>
                <th scope="col" class="num">Rating Agreement</th>
                <th scope="col" class="num">Mean Net α Std</th>
              </tr>
            </thead>
            <tbody>
              ${varianceEntries
                .map(
                  (v) => `
                <tr>
                  <td><strong>Arm ${esc(v.arm)} (${esc(v.split)})</strong></td>
                  <td class="num">${v.n_repeats}x</td>
                  <td class="num">${v.n_shared_cells}</td>
                  <td class="num">${(Number(v.exact_rating_agreement) * 100).toFixed(1)}%</td>
                  <td class="num">${fmtPct(v.mean_alpha_std)}</td>
                </tr>
              `
                )
                .join("")}
            </tbody>
          </table>
        </div>
      </div>
    `
    : "";

  el.innerHTML = `
    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Scorecard</p>
          <h1 id="scorecard-heading" class="band-title">How every method performed on held-out dates.</h1>
          <p class="band-copy">
            Held-out dates (May–Oct 2026) were kept aside for the real test after the model's March 2026 training cutoff. Averages are per 20-trading-day window; charges and tax apply only to trades the method actually makes.
          </p>

          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Method</th>
                  <th scope="col" class="num">Average result</th>
                  <th scope="col" class="num">vs Nifty 50</th>
                  <th scope="col">Verdict in words</th>
                </tr>
              </thead>
              <tbody>
                ${leadRowsHtml}
                ${teamRowHtml}
                ${fwdLeadHtml}
              </tbody>
            </table>
          </div>

          <div class="modal-sections" style="margin-top:32px">
            <details class="dossier-section">
              <summary>Show technical details (all runs, confidence intervals, dev split, random null)</summary>
              <div class="dossier-content" style="max-width:100%">
                <p class="band-copy" style="margin-top:12px">
                  <strong>Development runs warning:</strong> Dev runs (Jan–Apr 2026) were used while building the pipeline and include dates before <code>gemini-3.5-flash-lite</code>'s 2026-03-31 training cutoff (<code>PRE_CUTOFF</code>: 30 of 40 calls). Only held-out and forward calls count as evidence.
                </p>
                <div class="table-scroll" style="margin-top:16px">
                  <table class="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Run / Split</th>
                        <th scope="col" class="num">Cells</th>
                        <th scope="col" class="num">Turnover</th>
                        <th scope="col" class="num">Gross vs Nifty</th>
                        <th scope="col" class="num">Net Result</th>
                        <th scope="col" class="num">Net vs Nifty</th>
                        <th scope="col" class="num">95% Bootstrap CI</th>
                        <th scope="col" class="num">Max Drawdown</th>
                        <th scope="col" class="num">Random Null (mean / p)</th>
                      </tr>
                    </thead>
                    <tbody>${techRows.join("")}</tbody>
                  </table>
                </div>
                ${varianceHtml}
              </div>
            </details>
          </div>
        </div>
      </div>
    </div>

    <div class="band band-tint">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Documented failures &amp; limits</p>
          <h2 class="band-title">Honest negatives we keep visible.</h2>
          <div class="failures-list">
            <div class="failure-row">
              <h3 class="failure-title">Single-prompt AI showed no edge over the Nifty 50</h3>
              <p class="failure-desc">Over ${heldSP?.n_settled ?? 60} held-out calls, net difference vs the Nifty 50 was ${fmtPct(heldSP?.report?.mean_net_alpha_vs_bench)} (95% CI: ${esc(spCiStr)}; empirical random-rating p = ${spEmpiricalP !== undefined && spEmpiricalP !== null ? Number(spEmpiricalP).toFixed(2) : "—"}). Results are indistinguishable from random selection.</p>
            </div>
            <div class="failure-row">
              <h3 class="failure-title">${
                cHeldDone
                  ? `Team of AI agents also showed no edge over the Nifty 50 (${heldC.n_settled} of 60)`
                  : `Multi-agent held-out test is still unfinished (${multiHeldSettled} of 60)`
              }</h3>
              <p class="failure-desc">${
                cHeldDone
                  ? `Over ${heldC.n_settled} held-out calls, the multi-agent debate returned ${fmtPct(heldC.report?.mean_net_return)} (${fmtPct(heldC.report?.mean_net_alpha_vs_bench)} vs Nifty 50; 95% CI: ${esc(cCiStr)}; empirical random-rating p = ${cEmpiricalP !== undefined && cEmpiricalP !== null ? Number(cEmpiricalP).toFixed(2) : "—"}). Adding multi-agent debate did not beat either the single-prompt baseline or the index.`
                  : `Free-tier request limits slow full multi-agent debates (~15–20 LLM calls per cell). In the finished 10-cell April development smoke, Arm C returned ${fmtPct(devC?.report?.mean_net_return)} vs Nifty's strong April rally (${fmtPct(devCAlpha)} vs Nifty 50).`
              }</p>
            </div>
            <div class="failure-row">
              <h3 class="failure-title">Social sentiment channel was disabled</h3>
              <p class="failure-desc">Auditing StockTwits and Reddit for Indian large caps found coverage too sparse and noisy; social sentiment was switched off rather than allowing models to hallucinate crowd mood.</p>
            </div>
            <div class="failure-row">
              <h3 class="failure-title">Forward calls (${fwdRun?.n_records ?? 0} logged) are still embargoed</h3>
              <p class="failure-desc">All 10 calls logged on 2026-12-28 remain inside the 20-trading-day holding window and 45-calendar-day public lag, so they show "No results yet".</p>
            </div>
          </div>
        </div>
      </div>
    </div>
  `;
}

function renderFinePrint() {
  const el = document.getElementById("view-fine-print");
  const ov = state.overview;
  const cm = state.commitments;
  const commitments = cm?.commitments || [];
  const bps = ov?.round_trip_cost_bps ?? 23.88;
  const stcgPct = ((ov?.stcg_tax_rate ?? 0.208) * 100).toFixed(1);

  const scoringDiffRows = [
    ["Nifty 50 B&H (Held-out, 60)", "-0.46%", "-0.46%", "0.00%", "0.00%", "-8.37%", "-8.37%"],
    ["Stock B&H (Held-out, 60)", "-0.72%", "-0.72%", "-0.27%", "-0.27%", "-10.38%", "-10.38%"],
    ["Momentum Rule (Held-out, 60)", "-0.80%", "-0.75%", "-0.34%", "-0.29%", "-10.51%", "-4.46%"],
    ["Single-prompt AI (Held-out, 60)", "-0.95%", "-0.96%", "-0.49%", "-0.50%", "-11.24%", "-5.81%"],
    ["Momentum Rule (Dev, 40)", "-2.64%", "-0.45%", "-0.15%", "+2.03%", "-16.02%", "-1.79%"],
    ["Single-prompt AI (Dev, 40)", "-2.74%", "-1.05%", "-0.26%", "+1.43%", "-16.26%", "-4.53%"],
    ["Team of AI agents (Dev, 10)", "+5.66%", "+2.11%", "-0.15%", "-3.70%", "0.00%", "0.00%"],
  ];

  const universeTechRows = (ov?.universe || [])
    .map(
      (u) => `
      <tr>
        <td><strong>${esc(u.company_name)}</strong></td>
        <td>${esc(u.nse_symbol)}</td>
        <td class="num">${esc(u.bse_code)}</td>
        <td><code>${esc(u.taxonomy)}</code></td>
      </tr>
    `
    )
    .join("");

  const hashRows = commitments
    .map((c) => {
      const fullHash = String(c.commitment_sha256 || "");
      const shortHash = fullHash.length > 16 ? `${fullHash.slice(0, 8)}...${fullHash.slice(-6)}` : fullHash;
      return `
        <tr>
          <td>${esc(c.date)}</td>
          <td>${esc(shortTicker(c.ticker))}</td>
          <td class="num">${c.age_days}d</td>
          <td>${c.released ? "Released" : "Held (<45d)"}</td>
          <td>
            <span class="hash-mono" title="${esc(fullHash)}">${esc(shortHash)}</span>
            <button type="button" class="copy-hash-btn" data-copy-hash="${esc(fullHash)}">Copy</button>
          </td>
        </tr>
      `;
    })
    .join("");

  el.innerHTML = `
    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Fine print</p>
          <h1 id="fineprint-heading" class="band-title">Methodology, scoring changes, and public rules.</h1>
          <div class="fine-prose">
            <p>
              <strong>Not Investment Advice.</strong> Every figure and summary on this website is part of a student research project published at least ${ov?.min_public_lag_days ?? 45} calendar days after the analysis date. Nothing here recommends buying, selling, or holding any security.
            </p>
            <p>
              Price targets are removed and long text is shortened. Winners and losers are both shown. As of ${esc(ov?.as_of_date ?? "today")}, ${ov?.n_published_analyses ?? 0} past calls are published and ${ov?.withheld_under_45d ?? 0} newer calls remain withheld under the 45-day rule.
            </p>
          </div>
        </div>
      </div>
    </div>

    <div class="band band-tint">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Protocol update &middot; 2026-12-30</p>
          <h2 class="band-title">Scoring fix (2026-12-30): old vs. new numbers.</h2>
          <div class="fine-prose">
            <p>
              Before 30 December 2026, <code>Hold</code>, <code>Underweight</code>, and <code>Sell</code> calls—plus the momentum rule's non-buy branch—received 100% of the stock's return without charges instead of sitting in 0.00% cash, while passive Nifty 50 and 10-stock buy-and-hold relied on <code>Hold</code> to stay invested.
            </p>
            <p>
              On <strong>2026-12-30</strong>, passive benchmarks were separated cleanly (always 100% invested, zero churn), while <code>Hold</code>, <code>Underweight</code>, and <code>Sell</code> were re-scored from the saved ratings (zero new LLM calls) as 0.00% cash with zero charges or STCG tax. Both old and new figures are preserved below.
            </p>
          </div>

          <div class="table-scroll">
            <table class="data-table">
              <thead>
                <tr>
                  <th scope="col">Method &amp; Split</th>
                  <th scope="col" class="num">Old Net Ret</th>
                  <th scope="col" class="num">New Net Ret</th>
                  <th scope="col" class="num">Old vs Nifty</th>
                  <th scope="col" class="num">New vs Nifty</th>
                  <th scope="col" class="num">Old Max DD</th>
                  <th scope="col" class="num">New Max DD</th>
                </tr>
              </thead>
              <tbody>
                ${scoringDiffRows
                  .map(
                    (row) => `
                  <tr>
                    <td><strong>${esc(row[0])}</strong></td>
                    <td class="num muted">${esc(row[1])}</td>
                    <td class="num"><strong>${esc(row[2])}</strong></td>
                    <td class="num muted">${esc(row[3])}</td>
                    <td class="num"><strong>${esc(row[4])}</strong></td>
                    <td class="num muted">${esc(row[5])}</td>
                    <td class="num"><strong>${esc(row[6])}</strong></td>
                  </tr>
                `
                  )
                  .join("")}
              </tbody>
            </table>
          </div>
        </div>
      </div>
    </div>

    <div class="band band-white">
      <div class="container grid-12">
        <div class="col-full">
          <p class="band-label">Technical records</p>
          <h2 class="band-title">Data sources, exchange codes, and SHA-256 commitments.</h2>
          <div class="modal-sections" style="margin-top:24px">
            <details class="dossier-section">
              <summary>Data sources, model cutoff, and cost assumptions</summary>
              <div class="dossier-content">
                <p><strong>Fundamentals &amp; Shareholding:</strong> Manually downloaded official exchange XBRL quarterly/annual filings and Regulation 31 shareholding files keyed by exact exchange broadcast timestamp.</p>
                <p><strong>Prices &amp; Macro:</strong> Daily NSE closes via Yahoo Finance (<code>.NS</code>) and RBI policy/CPI releases. Raw vendor feeds are never redistributed.</p>
                <p><strong>News &amp; Social:</strong> Date-bounded GDELT headlines. Indian StockTwits and Reddit channels were audited and disabled due to sparse coverage.</p>
                <p><strong>Model Cutoff:</strong> Primary model is <code>gemini-3.5-flash-lite</code> (verified training cutoff 2026-03-31). Held-out runs start May 2026 (strictly post-cutoff).</p>
                <p><strong>Charges &amp; Tax:</strong> ~${bps} bps statutory round-trip Indian delivery charges plus ${stcgPct}% STCG tax on positive net gains, applied only when a buying trade is taken.</p>
              </div>
            </details>

            <details class="dossier-section">
              <summary>Exchange codes and XBRL accounting templates (10 companies)</summary>
              <div class="dossier-content" style="max-width:100%">
                <div class="table-scroll" style="margin-top:12px">
                  <table class="data-table">
                    <thead>
                      <tr>
                        <th scope="col">Company</th>
                        <th scope="col">NSE</th>
                        <th scope="col" class="num">BSE Code</th>
                        <th scope="col">XBRL Taxonomy</th>
                      </tr>
                    </thead>
                    <tbody>${universeTechRows}</tbody>
                  </table>
                </div>
              </div>
            </details>

            <details class="dossier-section">
              <summary>Forward paper-trading SHA-256 commitments (${commitments.length})</summary>
              <div class="dossier-content" style="max-width:100%">
                <p style="margin-top:12px">Committed privately before trading and hashed publicly so calls cannot be edited retroactively. Call bodies release automatically once 45 calendar days have elapsed.</p>
                ${
                  commitments.length
                    ? `<div class="table-scroll" style="margin-top:12px">
                        <table class="data-table">
                          <thead>
                            <tr>
                              <th scope="col">Date</th>
                              <th scope="col">Ticker</th>
                              <th scope="col" class="num">Age</th>
                              <th scope="col">Status</th>
                              <th scope="col">SHA-256 Commitment</th>
                            </tr>
                          </thead>
                          <tbody>${hashRows}</tbody>
                        </table>
                      </div>`
                    : `<p class="muted">No forward commitments logged yet.</p>`
                }
              </div>
            </details>
          </div>
        </div>
      </div>
    </div>
  `;

  el.querySelectorAll("[data-copy-hash]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const fullHash = btn.dataset.copyHash || "";
      try {
        await navigator.clipboard.writeText(fullHash);
        btn.textContent = "Copied";
      } catch {
        btn.textContent = "Failed";
      }
      window.setTimeout(() => {
        btn.textContent = "Copy";
      }, 1500);
    });
  });
}

function activateViewFromHash() {
  const raw = (window.location.hash || "#home").replace(/^#/, "");
  const view = VALID_VIEWS.has(raw) ? raw : "home";
  document.querySelectorAll(".nav-link").forEach((link) => {
    const active = link.dataset.view === view;
    link.classList.toggle("active", active);
    if (active) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  document.querySelectorAll(".view").forEach((sec) => {
    sec.classList.toggle("active", sec.id === `view-${view}`);
  });
}

function setupEvents() {
  window.addEventListener("hashchange", activateViewFromHash);
  const modal = document.getElementById("dossier-modal");
  document.getElementById("modal-close").addEventListener("click", closeModal);
  modal.querySelector(".modal-backdrop").addEventListener("click", closeModal);
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeModal();
  });
}

async function init() {
  setupEvents();
  const loading = document.getElementById("loading-state");
  const errBox = document.getElementById("error-state");

  try {
    const [ov, ev, an, cm] = await Promise.all([
      fetch("data/overview.json").then((r) => {
        if (!r.ok) throw new Error(`overview.json HTTP ${r.status}`);
        return r.json();
      }),
      fetch("data/evaluation.json").then((r) => {
        if (!r.ok) throw new Error(`evaluation.json HTTP ${r.status}`);
        return r.json();
      }),
      fetch("data/analyses.json").then((r) => {
        if (!r.ok) throw new Error(`analyses.json HTTP ${r.status}`);
        return r.json();
      }),
      fetch("data/commitments.json").then((r) => {
        if (!r.ok) throw new Error(`commitments.json HTTP ${r.status}`);
        return r.json();
      }),
    ]);

    state.overview = ov;
    state.evaluation = ev;
    state.analyses = an;
    state.commitments = cm;

    loading.classList.add("hidden");
    renderHome();
    renderHowItWorks();
    renderPastCalls();
    renderScorecard();
    renderFinePrint();
    activateViewFromHash();
  } catch (err) {
    loading.classList.add("hidden");
    errBox.classList.remove("hidden");
    errBox.innerHTML = `<p><strong>Could not load site data:</strong> ${esc(err.message)}. Serve the <code>site/</code> folder over HTTP (for example <code>python -m http.server 8080 --directory site</code>).</p>`;
  }
}

init();
