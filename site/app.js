const state = {
  overview: null,
  evaluation: null,
  analyses: [],
  commitments: null,
};

const fmtPct = (v) => {
  if (v === null || v === undefined || Number.isNaN(v)) return "N/A";
  const pct = (v * 100).toFixed(2);
  return (v > 0 ? "+" : "") + pct + "%";
};

const clsSign = (v) => {
  if (v === null || v === undefined) return "neu";
  return v > 0 ? "pos" : v < 0 ? "neg" : "neu";
};

const ratingBadgeClass = (r) => {
  const low = (r || "hold").toLowerCase();
  return `badge badge-${low}`;
};

const esc = (s) =>
  String(s ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");

async function loadData() {
  const [ov, ev, an, cm] = await Promise.all([
    fetch("data/overview.json").then((r) => r.json()),
    fetch("data/evaluation.json").then((r) => r.json()),
    fetch("data/analyses.json").then((r) => r.json()),
    fetch("data/commitments.json").then((r) => r.json()),
  ]);
  state.overview = ov;
  state.evaluation = ev;
  state.analyses = an;
  state.commitments = cm;
}

function renderOverview() {
  const el = document.getElementById("view-overview");
  const ov = state.overview;
  const ev = state.evaluation;
  const held = ev.baselines?.held_out?.reports || {};
  const niftyHeld = held.nifty_buy_and_hold;
  const devC = (ev.llm_runs || []).find((x) => x.arm === "C" && x.split === "dev");
  const devSP = (ev.llm_runs || []).find((x) => x.arm === "single_prompt" && x.split === "dev");
  const heldSP = (ev.llm_runs || []).find((x) => x.arm === "single_prompt" && x.split === "held_out");

  el.innerHTML = `
    <h1>Testing Multi-Agent AI Research on Indian Equities</h1>
    <p class="lead">
      <strong>Hypothesis under test:</strong> Do multi-agent LLM debates grounded in official point-in-time Indian exchange filings beat simple Indian baselines (Nifty 50, stock buy-and-hold, momentum, and a single prompt) after Indian brokerage taxes and capital gains tax? <em>Good calls are a hypothesis to test—not a claim to assume.</em>
    </p>

    <div class="kpi-grid">
      <div class="card">
        <div class="kpi-label">Published Past Runs (&ge;45d)</div>
        <div class="kpi-value">${ov.n_published_analyses}</div>
        <div class="kpi-sub">As of ${esc(ov.as_of_date)} (${ov.withheld_under_45d} newer withheld)</div>
      </div>
      <div class="card">
        <div class="kpi-label">20-Day Indian Cost Model</div>
        <div class="kpi-value">${ov.round_trip_cost_bps} bps</div>
        <div class="kpi-sub">+ ${(ov.stcg_tax_rate * 100).toFixed(1)}% STCG tax on positive net gains</div>
      </div>
      <div class="card">
        <div class="kpi-label">Dev Arm C Smoke Alpha</div>
        <div class="kpi-value ${clsSign(devC?.report?.mean_net_alpha_vs_bench)}">${fmtPct(devC?.report?.mean_net_alpha_vs_bench)}</div>
        <div class="kpi-sub">vs Nifty 50 (n=${devC?.n_settled ?? 0}; null p=${devC?.empirical_random_null?.p_value ?? "N/A"})</div>
      </div>
      <div class="card">
        <div class="kpi-label">${heldSP ? "Held-Out Single-Prompt Alpha" : "Dev Single-Prompt Alpha"}</div>
        <div class="kpi-value ${clsSign((heldSP || devSP)?.report?.mean_net_alpha_vs_bench)}">${fmtPct((heldSP || devSP)?.report?.mean_net_alpha_vs_bench)}</div>
        <div class="kpi-sub">vs Nifty 50 (n=${(heldSP || devSP)?.n_settled ?? 0}; null p=${(heldSP || devSP)?.empirical_random_null?.p_value ?? "N/A"})</div>
      </div>
      <div class="card">
        <div class="kpi-label">Held-Out Nifty 50 Baseline</div>
        <div class="kpi-value ${clsSign(niftyHeld?.mean_net_return)}">${fmtPct(niftyHeld?.mean_net_return)}</div>
        <div class="kpi-sub">Mean 20d return across May–Oct 2026 (n=${niftyHeld?.n_cells ?? 0})</div>
      </div>
    </div>

    <h2>Fixed 10-Stock NSE Large-Cap Universe</h2>
    <p class="lead">Chosen upfront across sectors and accounting taxonomies (Ind-AS General, Banking, NBFC) before running any backtest.</p>
    <div class="table-wrap">
      <table>
        <thead><tr><th>NSE Ticker</th><th>Company</th><th>Sector</th><th>BSE Code</th><th>XBRL Taxonomy</th></tr></thead>
        <tbody>
          ${ov.universe.map((u) => `
            <tr>
              <td><strong>${esc(u.yf_ticker)}</strong></td>
              <td>${esc(u.company_name)}</td>
              <td>${esc(u.sector)}</td>
              <td class="num">${esc(u.bse_code)}</td>
              <td>${esc(u.taxonomy)}</td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>
  `;
}

function renderHowItWorks() {
  const el = document.getElementById("view-how-it-works");
  el.innerHTML = `
    <h1>How It Works (Plain English)</h1>
    <p class="lead">Most AI stock bots leak future data when tested on past dates. Here is how this pipeline prevents time-travel leakage and accounts for real Indian costs.</p>

    <div class="flow-steps">
      <div class="card"><div class="step-num">1. OFFICIAL INBOX</div><strong>BSE / NSE XBRL Filings</strong><p class="kpi-sub">Quarterly results &amp; shareholding CSV/XMLs stored with exact exchange dissemination time.</p></div>
      <div class="card"><div class="step-num">2. 15:30 IST WALL</div><strong>No Future Leakage</strong><p class="kpi-sub">An analysis dated T can only read filings, RBI rates, and prices released on or before T at 15:30 IST.</p></div>
      <div class="card"><div class="step-num">3. ANALYSTS</div><strong>Market, News, XBRL</strong><p class="kpi-sub">Three parallel specialists read ₹ crore statements, technicals, and macro (social disabled due to 0/10 Indian coverage).</p></div>
      <div class="card"><div class="step-num">4. DEBATE &amp; RISK</div><strong>Bull vs Bear &rarr; Decision</strong><p class="kpi-sub">Two researchers debate opposing cases; three risk views review liquidity, pledge risk, and volatility before rating.</p></div>
      <div class="card"><div class="step-num">5. 45-DAY EMBARGO</div><strong>Public Export</strong><p class="kpi-sub">Only runs &ge;45 calendar days old are exported here, with realized 20-day outcomes and price targets scrubbed.</p></div>
    </div>

    <h2>Jargon Glossary</h2>
    <div class="glossary-grid">
      <div class="card"><strong>Point-in-Time (PIT)</strong><p class="kpi-sub">Filtering records by when the public actually saw them (exchange broadcast timestamp), not when the quarter ended.</p></div>
      <div class="card"><strong>POST_CUTOFF vs PRE_CUTOFF</strong><p class="kpi-sub">Dates after the LLM's training cutoff (March 2026) cannot rely on model memory; only post-cutoff and forward calls count as evidence.</p></div>
      <div class="card"><strong>STT + 20.8% STCG Tax</strong><p class="kpi-sub">Indian equity delivery incurs ~23.8 bps statutory charges (STT, stamp duty, exchange/SEBI fees, GST, DP) plus 20.8% tax on short-term gains.</p></div>
      <div class="card"><strong>Date-Clustered Bootstrap CI</strong><p class="kpi-sub">Confidence intervals resampled by whole rebalance dates rather than individual stocks, since Nifty stocks tend to move together on the same day.</p></div>
      <div class="card"><strong>Empirical Random Null</strong><p class="kpi-sub">Shuffling the model's own rating frequencies 1,000 times to test whether alpha comes from skill or simply saying Overweight in a rising market.</p></div>
      <div class="card"><strong>SHA-256 Forward Log</strong><p class="kpi-sub">Cryptographic fingerprint committed to Git immediately on live runs so past predictions cannot be altered before their 45-day public release.</p></div>
    </div>
  `;
}

function renderAnalyses() {
  const el = document.getElementById("view-analyses");
  const tickers = [...new Set(state.analyses.map((a) => a.ticker))].sort();
  const arms = [...new Set(state.analyses.map((a) => a.arm))].sort();
  const dates = [...new Set(state.analyses.map((a) => a.trade_date))].sort().reverse();

  el.innerHTML = `
    <h1>Past Analyses (&ge;45 Days Old)</h1>
    <p class="lead">Every completed cell in the published grid—both winners and losers—showing the Bull vs Bear debate, Risk view, sources, and what happened over the next 20 trading days.</p>

    <div class="filters">
      <select id="f-ticker"><option value="">All Stocks (${tickers.length})</option>${tickers.map((t) => `<option value="${esc(t)}">${esc(t)}</option>`).join("")}</select>
      <select id="f-arm"><option value="">All Arms</option>${arms.map((a) => `<option value="${esc(a)}">${esc(a === "single_prompt" ? "Single-Prompt Baseline" : `Arm ${a}`)}</option>`).join("")}</select>
      <select id="f-date"><option value="">All Dates</option>${dates.map((d) => `<option value="${esc(d)}">${esc(d)}</option>`).join("")}</select>
      <select id="f-rating"><option value="">All Ratings</option><option>Buy</option><option>Overweight</option><option>Hold</option><option>Underweight</option><option>Sell</option></select>
    </div>

    <div id="analyses-list" class="analysis-grid"></div>
  `;

  const applyFilter = () => {
    const ft = document.getElementById("f-ticker").value;
    const fa = document.getElementById("f-arm").value;
    const fd = document.getElementById("f-date").value;
    const fr = document.getElementById("f-rating").value;
    const filtered = state.analyses.filter(
      (a) => (!ft || a.ticker === ft) && (!fa || a.arm === fa) && (!fd || a.trade_date === fd) && (!fr || a.rating === fr)
    );
    const box = document.getElementById("analyses-list");
    if (!filtered.length) {
      box.innerHTML = `<div class="card">No published analyses match these filters yet (all cells &lt;45 days old remain embargoed).</div>`;
      return;
    }
    box.innerHTML = filtered
      .map(
        (a) => `
      <div class="card analysis-card" data-id="${esc(a.id)}">
        <div class="card-top">
          <div>
            <div class="ticker-title">${esc(a.ticker)}</div>
            <div class="kpi-sub">${esc(a.company_name)}</div>
          </div>
          <span class="${ratingBadgeClass(a.rating)}">${esc(a.rating)}</span>
        </div>
        <div class="meta-line">
          ${esc(a.trade_date)} &middot; ${esc(a.arm === "single_prompt" ? "Single-Prompt" : `Arm ${a.arm}`)} &middot;
          <span class="badge ${a.cutoff_status === "POST_CUTOFF" ? "badge-post" : ""}">${esc(a.cutoff_status)}</span>
        </div>
        <div class="outcome-row">
          <span>20d Stock: <strong class="${clsSign(a.outcome?.gross_return)}">${fmtPct(a.outcome?.gross_return)}</strong></span>
          <span>Nifty 50: <strong>${fmtPct(a.outcome?.bench_return)}</strong></span>
          <span>Net &alpha;: <strong class="${clsSign(a.outcome?.net_alpha_vs_bench)}">${fmtPct(a.outcome?.net_alpha_vs_bench)}</strong></span>
        </div>
      </div>`
      )
      .join("");

    box.querySelectorAll(".analysis-card").forEach((card) => {
      card.addEventListener("click", () => openDossier(card.dataset.id));
    });
  };

  ["f-ticker", "f-arm", "f-date", "f-rating"].forEach((id) => {
    document.getElementById(id).addEventListener("change", applyFilter);
  });
  applyFilter();
}

function openDossier(id) {
  const a = state.analyses.find((x) => x.id === id);
  if (!a) return;
  const body = document.getElementById("modal-body");
  body.innerHTML = `
    <h2 id="modal-title" style="border:none;margin:0 0 6px">${esc(a.ticker)} — ${esc(a.trade_date)}</h2>
    <p class="kpi-sub" style="margin-bottom:14px">
      ${esc(a.company_name)} &middot; ${esc(a.sector)} &middot;
      <span class="${ratingBadgeClass(a.rating)}">${esc(a.rating)}</span> &middot;
      <span class="badge badge-post">${esc(a.cutoff_status)}</span> &middot;
      Age: ${a.age_days} days
    </p>

    <div class="kpi-grid">
      <div class="card"><div class="kpi-label">20d Stock Return</div><div class="kpi-value ${clsSign(a.outcome?.gross_return)}">${fmtPct(a.outcome?.gross_return)}</div><div class="kpi-sub">Exit: ${esc(a.exit_date)}</div></div>
      <div class="card"><div class="kpi-label">20d Nifty 50 Return</div><div class="kpi-value ${clsSign(a.outcome?.bench_return)}">${fmtPct(a.outcome?.bench_return)}</div><div class="kpi-sub">Benchmark (^NSEI)</div></div>
      <div class="card"><div class="kpi-label">Net Return (Post-Tax)</div><div class="kpi-value ${clsSign(a.outcome?.net_return)}">${fmtPct(a.outcome?.net_return)}</div><div class="kpi-sub">After 23.8bps + 20.8% STCG</div></div>
      <div class="card"><div class="kpi-label">Net Alpha vs Nifty</div><div class="kpi-value ${clsSign(a.outcome?.net_alpha_vs_bench)}">${fmtPct(a.outcome?.net_alpha_vs_bench)}</div><div class="kpi-sub">LLM calls: ${a.llm_calls ?? 1}</div></div>
    </div>

    <h3>Decision Summary (Price Targets Scrubbed)</h3>
    <div class="prose-box">${esc(a.summary?.decision || "No decision prose recorded.")}</div>

    ${(a.summary?.bull_case || a.summary?.bear_case) ? `
      <h3>Bull vs. Bear Debate</h3>
      <div class="debate-cols">
        <div><strong>Bull Researcher</strong><div class="prose-box">${esc(a.summary?.bull_case || "N/A")}</div></div>
        <div><strong>Bear Researcher</strong><div class="prose-box">${esc(a.summary?.bear_case || "N/A")}</div></div>
      </div>` : ""}

    ${a.summary?.risk_view ? `<h3>Risk Management Judge</h3><div class="prose-box">${esc(a.summary.risk_view)}</div>` : ""}

    <h3>Cited PIT Sources</h3>
    <div class="prose-box">${a.sources?.length ? a.sources.map(esc).join("\n") : "No explicit [Source: ...] tags captured (see analyst summaries)."}</div>
  `;
  document.getElementById("dossier-modal").classList.remove("hidden");
}

function renderEvaluation() {
  const el = document.getElementById("view-evaluation");
  const ev = state.evaluation;
  const rows = [];

  for (const split of ["dev", "held_out"]) {
    const b = ev.baselines?.[split];
    if (!b?.reports) continue;
    for (const [key, r] of Object.entries(b.reports)) {
      if (key === "random_uniform_null") {
        rows.push({
          name: `Random Uniform Null (1,000x)`,
          split,
          cells: r.n_cells,
          cutoff: "-",
          netRet: "-",
          netAlpha: fmtPct(r.mean_net_alpha),
          ci: `[${fmtPct(r.p05_net_alpha)}, ${fmtPct(r.p95_net_alpha)}] (p5-p95)`,
          dd: "-",
          turn: "-",
        });
        continue;
      }
      rows.push({
        name: r.label,
        split,
        cells: r.n_cells,
        cutoff: Object.keys(r.cutoff_counts || {}).join("/"),
        netRet: fmtPct(r.mean_net_return),
        netAlpha: fmtPct(r.mean_net_alpha_vs_bench),
        ci: r.net_alpha_ci95_low != null ? `[${fmtPct(r.net_alpha_ci95_low)}, ${fmtPct(r.net_alpha_ci95_high)}]` : "n=1 date",
        dd: fmtPct(r.max_drawdown),
        turn: `${((r.turnover || 0) * 100).toFixed(1)}%`,
      });
    }
  }

  for (const run of ev.llm_runs || []) {
    const r = run.report || {};
    rows.push({
      name: `${r.label} [${run.run_id}]`,
      split: run.split,
      cells: r.n_cells,
      cutoff: Object.entries(r.cutoff_counts || {}).map(([k, v]) => `${k}:${v}`).join(", "),
      netRet: fmtPct(r.mean_net_return),
      netAlpha: fmtPct(r.mean_net_alpha_vs_bench),
      ci: r.net_alpha_ci95_low != null ? `[${fmtPct(r.net_alpha_ci95_low)}, ${fmtPct(r.net_alpha_ci95_high)}]` : "n=1 date",
      dd: fmtPct(r.max_drawdown),
      turn: `${((r.turnover || 0) * 100).toFixed(1)}%`,
    });
  }

  el.innerHTML = `
    <h1>Full Evaluation Table (All Baselines &amp; Runs)</h1>
    <p class="lead">Showing every completed grid run transparently—without filtering losers. Only <code>POST_CUTOFF</code> and <code>FORWARD</code> cells qualify as causal evidence.</p>

    <div class="table-wrap">
      <table>
        <thead><tr><th>Model / Baseline</th><th>Split</th><th class="num">Cells</th><th>Cutoff</th><th class="num">Net Ret</th><th class="num">Net &alpha; vs Nifty</th><th>95% Bootstrap CI</th><th class="num">Max DD</th><th class="num">Turnover</th></tr></thead>
        <tbody>
          ${rows.map((r) => `
            <tr>
              <td><strong>${esc(r.name)}</strong></td>
              <td>${esc(r.split)}</td>
              <td class="num">${esc(r.cells)}</td>
              <td>${esc(r.cutoff)}</td>
              <td class="num">${esc(r.netRet)}</td>
              <td class="num">${esc(r.netAlpha)}</td>
              <td>${esc(r.ci)}</td>
              <td class="num">${esc(r.dd)}</td>
              <td class="num">${esc(r.turn)}</td>
            </tr>`).join("")}
        </tbody>
      </table>
    </div>

    <h2>Documented Failures &amp; Negative Results</h2>
    <div class="kpi-grid">
      <div class="card">
        <strong>0/10 Indian Social Coverage</strong>
        <p class="kpi-sub">Phase 2 live audit hit 100% HTTP 404/429 on <code>.NS</code> StockTwits &amp; Indian Reddit RSS; bare <code>TCS</code>/<code>ITC</code> matched US companies. Social sentiment disabled rather than letting models hallucinate mood.</p>
      </div>
      <div class="card">
        <strong>No Alpha Yet Over Passive Hold</strong>
        <p class="kpi-sub">On the completed Dev runs, neither <code>single_prompt</code> (-0.26% net alpha vs Nifty; empirical null p=0.244) nor the 10-stock <code>Arm C</code> smoke (-0.15% net alpha; p=0.258) beat passive buy-and-hold after STT + 20.8% STCG.</p>
      </div>
      <div class="card">
        <strong>GDELT Shared-IP Rate Limits</strong>
        <p class="kpi-sub">GDELT DOC 2.0 returned HTTP 429 throttles during batched sweeps and fell back to local Yahoo news (which itself returns no articles on some symbols like <code>ITC.NS</code> for older windows).</p>
      </div>
    </div>
  `;
}

function renderLimitations() {
  const el = document.getElementById("view-limitations");
  const comms = state.commitments?.commitments || [];
  el.innerHTML = `
    <h1>Limitations, Compliance &amp; SHA-256 Commitments</h1>
    <p class="lead">Methodological boundaries and cryptographic verification records.</p>

    <div class="kpi-grid">
      <div class="card"><strong>SEBI 45-Day Public Embargo</strong><p class="kpi-sub">Circular <code>HO/47/17/12(11)2025-MRD-POD3/I/11107/2026</code> requires &ge;30-day lag on price data for education. This exporter enforces a strict <strong>45-day</strong> floor plus price-target scrubbing.</p></div>
      <div class="card"><strong>Corporate Action &amp; Banking Quirks</strong><p class="kpi-sub">Yahoo prices use <code>auto_adjust=True</code> while historical XBRL EPS stays as-reported unless re-scaled. Consolidated banking XBRL reports 0.00% NPA and is flagged as N/A in favor of standalone filings.</p></div>
      <div class="card"><strong>Free-Tier Model Constraints</strong><p class="kpi-sub">Evaluated on <code>gemini-3.5-flash-lite</code> (500 RPD free quota, March 2026 cutoff; fixed sampling ignores temperature=0.0). Multi-agent runs cost ~24x more LLM calls than single-prompt.</p></div>
    </div>

    <h2>Forward Paper-Trading Commitments (${comms.length})</h2>
    ${comms.length ? `
      <div class="table-wrap">
        <table>
          <thead><tr><th>Date</th><th>Ticker</th><th>Model</th><th>Age (Days)</th><th>Status</th><th>SHA-256 Digest</th></tr></thead>
          <tbody>
            ${comms.map((c) => `
              <tr>
                <td>${esc(c.date)}</td>
                <td>${esc(c.ticker)}</td>
                <td>${esc(c.model)}</td>
                <td class="num">${esc(c.age_days)}</td>
                <td>${c.released ? "Published" : "Embargoed (<45d)"}</td>
                <td style="font-family:var(--mono);font-size:0.78rem">${esc(c.commitment_sha256)}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>` : `<div class="card">No forward live commitments logged yet; SHA-256 hashes will appear here immediately after the first post-15:30 IST live run.</div>`}
  `;
}

function setupNav() {
  document.querySelectorAll(".nav-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".nav-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".view").forEach((v) => v.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(`view-${btn.dataset.view}`).classList.add("active");
    });
  });

  const modal = document.getElementById("dossier-modal");
  document.getElementById("modal-close").addEventListener("click", () => modal.classList.add("hidden"));
  modal.querySelector(".modal-backdrop").addEventListener("click", () => modal.classList.add("hidden"));
}

(async () => {
  setupNav();
  try {
    await loadData();
    renderOverview();
    renderHowItWorks();
    renderAnalyses();
    renderEvaluation();
    renderLimitations();
  } catch (err) {
    document.getElementById("view-overview").innerHTML = `<div class="card">Failed to load site/data/*.json: ${esc(err)}. Run <code>python -m scripts.export_site</code> and serve over HTTP.</div>`;
  }
})();
