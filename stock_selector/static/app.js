const statusLabels = {
  high_certainty_candidate: "高确定性",
  watch_candidate: "观察",
  needs_verification: "需验证",
  reject: "放弃"
};

const els = {
  scanButton: document.querySelector("#scanButton"),
  dataMode: document.querySelector("#dataMode"),
  source: document.querySelector("#source"),
  generatedAt: document.querySelector("#generatedAt"),
  recordPath: document.querySelector("#recordPath"),
  scannerStatus: document.querySelector("#scannerStatus"),
  nextScanAt: document.querySelector("#nextScanAt"),
  totalCount: document.querySelector("#totalCount"),
  highCount: document.querySelector("#highCount"),
  watchCount: document.querySelector("#watchCount"),
  verifyCount: document.querySelector("#verifyCount"),
  warnings: document.querySelector("#warnings"),
  candidateBody: document.querySelector("#candidateBody"),
  watchlistForm: document.querySelector("#watchlistForm"),
  watchlistText: document.querySelector("#watchlistText"),
  riskForm: document.querySelector("#riskForm"),
  capitalInput: document.querySelector("#capitalInput"),
  riskPercentInput: document.querySelector("#riskPercentInput"),
  entryInput: document.querySelector("#entryInput"),
  stopInput: document.querySelector("#stopInput"),
  riskResult: document.querySelector("#riskResult"),
  recordsButton: document.querySelector("#recordsButton"),
  recordsList: document.querySelector("#recordsList"),
  simButton: document.querySelector("#simButton"),
  simAccount: document.querySelector("#simAccount")
};

async function scan() {
  els.scanButton.disabled = true;
  els.scanButton.textContent = "扫描中";

  try {
    const response = await fetch("/api/scan");
    if (!response.ok) {
      throw new Error(`HTTP ${response.status}`);
    }
    render(await response.json());
    await loadHealth();
    await loadSim();
  } catch (error) {
    els.candidateBody.innerHTML = `<tr><td colspan="10" class="empty">扫描失败：${escapeHtml(error.message)}</td></tr>`;
  } finally {
    els.scanButton.disabled = false;
    els.scanButton.textContent = "刷新扫描";
  }
}

async function loadHealth() {
  const response = await fetch("/api/health");
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  const payload = await response.json();
  const scanner = payload.scanner || {};
  els.scannerStatus.textContent = scanner.enabled
    ? `${Math.round((scanner.interval_seconds || 300) / 60)} 分钟`
    : "未启用";
  els.nextScanAt.textContent = scanner.next_scan_at || "-";
}

function render(payload) {
  els.dataMode.textContent = payload.data_mode === "live" ? "实时" : "样例/非实时";
  els.source.textContent = payload.source || "-";
  els.generatedAt.textContent = payload.generated_at || "-";
  els.recordPath.textContent = payload.record_path || "未写入";
  els.totalCount.textContent = payload.summary.total;
  els.highCount.textContent = payload.summary.high_certainty;
  els.watchCount.textContent = payload.summary.watch;
  els.verifyCount.textContent = payload.summary.needs_verification;

  if (payload.warnings && payload.warnings.length) {
    els.warnings.hidden = false;
    els.warnings.textContent = payload.warnings.join("；");
  } else {
    els.warnings.hidden = true;
    els.warnings.textContent = "";
  }

  if (!payload.candidates.length) {
    els.candidateBody.innerHTML = `<tr><td colspan="10" class="empty">没有候选结果</td></tr>`;
    return;
  }

  els.candidateBody.innerHTML = payload.candidates.map(renderCandidate).join("");
}

async function loadWatchlist() {
  const response = await fetch("/api/watchlist");
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  const payload = await response.json();
  els.watchlistText.value = payload.items
    .map((item) => `${item.code},${item.name},${item.sector}`)
    .join("\n");
}

async function saveWatchlist(event) {
  event.preventDefault();
  const items = els.watchlistText.value
    .split("\n")
    .map((line) => line.trim())
    .filter(Boolean)
    .map((line) => {
      const [code = "", name = "", sector = ""] = line.split(",").map((part) => part.trim());
      return { code, name, sector };
    });

  const response = await fetch("/api/watchlist", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items })
  });
  const payload = await response.json();
  if (!response.ok) {
    throw new Error(payload.error || `HTTP ${response.status}`);
  }
  els.watchlistText.value = payload.items
    .map((item) => `${item.code},${item.name},${item.sector}`)
    .join("\n");
  await scan();
}

async function calculateRisk(event) {
  event.preventDefault();
  const response = await fetch("/api/position-size", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      capital: Number(els.capitalInput.value),
      risk_percent: Number(els.riskPercentInput.value),
      entry_price: Number(els.entryInput.value),
      stop_price: Number(els.stopInput.value)
    })
  });
  const payload = await response.json();
  if (!response.ok) {
    els.riskResult.textContent = payload.error || "计算失败";
    return;
  }
  els.riskResult.innerHTML = `
    <strong>${payload.shares.toLocaleString("zh-CN")} 股</strong>，
    仓位 ${formatNumber(payload.position_value)}，
    单股暴露 ${formatNumber(payload.exposure_percent)}%，
    最大亏损 ${formatNumber(payload.max_loss)}。
    <br>${payload.notes.map(escapeHtml).join("<br>")}
  `;
}

async function loadRecords() {
  const response = await fetch("/api/records");
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  const payload = await response.json();
  if (!payload.records.length) {
    els.recordsList.textContent = "暂无记录";
    return;
  }
  els.recordsList.innerHTML = payload.records.map((record) => `
    <div class="record-item">
      <strong>${escapeHtml(record.generated_at || "-")}</strong>
      <div class="muted">${escapeHtml(record.data_mode || "-")} / ${escapeHtml(record.source || "-")} / 候选 ${record.summary.total || 0}</div>
      <div class="muted">${escapeHtml(record.path)}</div>
    </div>
  `).join("");
}

async function loadSim() {
  const response = await fetch("/api/sim");
  if (!response.ok) {
    throw new Error(`HTTP ${response.status}`);
  }
  const payload = await response.json();
  const accounts = payload.accounts || {};
  els.simAccount.innerHTML = Object.entries(accounts).map(([name, item]) => renderSimAccount(name, item)).join("");
}

function renderSimAccount(name, item) {
  const account = item.account;
  const latestNotifications = (item.notifications || []).slice(-2).reverse();
  return `
    <div class="record-item">
      <strong>${escapeHtml(name)}</strong>
      <div class="muted">权益 ${formatNumber(account.equity)} / 现金 ${formatNumber(account.cash)} / 暴露 ${formatNumber(account.exposure_percent)}%</div>
      <div class="muted">持仓 ${account.positions.length} 只 / 订单 ${(item.orders || []).length} 笔 / 通知 ${(item.notifications || []).length} 条</div>
      ${latestNotifications.map((notice) => `
        <div class="muted">${escapeHtml(notice.time)} ${escapeHtml(notice.message)}</div>
      `).join("")}
    </div>
  `;
}

function renderCandidate(item) {
  const pctClass = item.pct_change >= 0 ? "positive" : "negative";
  return `
    <tr>
      <td><strong>${escapeHtml(item.name)}</strong><span class="muted">${escapeHtml(item.code)}</span></td>
      <td>${escapeHtml(item.sector)}</td>
      <td>${formatNumber(item.price)}</td>
      <td class="${pctClass}">${formatNumber(item.pct_change)}%</td>
      <td>${formatNumber(item.volume_ratio)}</td>
      <td><span class="score">${item.score.total}</span><br><span class="muted">技${item.score.technical} 资${item.score.funds} 情${item.score.sentiment} 消${item.score.news}</span></td>
      <td><span class="status ${item.status}">${statusLabels[item.status] || item.status}</span></td>
      <td>${renderList(item.reasons)}</td>
      <td>${renderList(item.risks)}</td>
      <td>${escapeHtml(item.next_validation)}</td>
    </tr>
  `;
}

function renderList(values) {
  if (!values || !values.length) {
    return '<span class="muted">-</span>';
  }
  return `<ul class="list">${values.map((value) => `<li>${escapeHtml(value)}</li>`).join("")}</ul>`;
}

function formatNumber(value) {
  return Number(value || 0).toLocaleString("zh-CN", { maximumFractionDigits: 2 });
}

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

els.scanButton.addEventListener("click", scan);
els.watchlistForm.addEventListener("submit", (event) => {
  saveWatchlist(event).catch((error) => {
    els.warnings.hidden = false;
    els.warnings.textContent = `观察池保存失败：${error.message}`;
  });
});
els.riskForm.addEventListener("submit", calculateRisk);
els.recordsButton.addEventListener("click", () => {
  loadRecords().catch((error) => {
    els.recordsList.textContent = `记录加载失败：${error.message}`;
  });
});
els.simButton.addEventListener("click", () => {
  loadSim().catch((error) => {
    els.simAccount.textContent = `模拟盘加载失败：${error.message}`;
  });
});

Promise.all([loadWatchlist(), scan(), loadRecords(), loadHealth(), loadSim()]).catch((error) => {
  els.warnings.hidden = false;
  els.warnings.textContent = `初始化失败：${error.message}`;
});
