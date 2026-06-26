const state = {
  polling: null,
};

const els = {
  generatedAt: document.querySelector("#generatedAt"),
  okCount: document.querySelector("#okCount"),
  staleCount: document.querySelector("#staleCount"),
  unconfirmedCount: document.querySelector("#unconfirmedCount"),
  updateStatus: document.querySelector("#updateStatus"),
  updateMeta: document.querySelector("#updateMeta"),
  marketRows: document.querySelector("#marketRows"),
  sourceDetails: document.querySelector("#sourceDetails"),
  refreshButton: document.querySelector("#refreshButton"),
  updateButton: document.querySelector("#updateButton"),
};

async function api(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.error || `HTTP ${response.status}`);
  return data;
}

function statusLabel(status) {
  const labels = {
    ok: "正常",
    stale: "過舊",
    unconfirmed: "未確認",
    source_error: "來源錯誤",
    running: "更新中",
    completed: "完成",
    failed: "失敗",
    idle: "待命",
  };
  return labels[status] || status || "-";
}

function todayText(item) {
  const local = item.is_local_today ? "本地今天" : `本地 ${item.local_today}`;
  const market = item.is_market_today ? "市場今天" : `市場 ${item.market_today}`;
  return `${local} / ${market}`;
}

function statusClass(status) {
  if (status === "ok") return "pill ok";
  if (status === "stale") return "pill stale";
  if (status === "source_error") return "pill error";
  return "pill muted";
}

function distanceClass(value) {
  const numeric = Number(value);
  if (!Number.isFinite(numeric)) return "distance muted-text";
  if (numeric >= -0.01) return "distance near";
  if (numeric <= -0.15) return "distance deep";
  return "distance";
}

function renderRows(markets) {
  if (!markets.length) {
    els.marketRows.innerHTML = `<tr><td colspan="10">沒有市場設定</td></tr>`;
    return;
  }
  els.marketRows.innerHTML = markets
    .map((item) => {
      const source = [item.source, item.source_symbol].filter(Boolean).join(" / ") || "-";
      return `
        <tr>
          <td data-label="市場">
            <strong>${item.name_zh}</strong>
            <span>${item.name_en}</span>
          </td>
          <td data-label="地區">${item.region || "-"}</td>
          <td data-label="最新可用日">${item.latest_date || "-"}</td>
          <td data-label="今天判定">${todayText(item)}</td>
          <td data-label="最新收盤">${item.latest_close_display || "-"}</td>
          <td data-label="歷史盤中高點">${item.historical_high_display || "-"}</td>
          <td data-label="高點日">${item.historical_high_date || "-"}</td>
          <td data-label="距高點" class="${distanceClass(item.distance_ratio)}">${item.distance_percent || "-"}</td>
          <td data-label="來源">${source}</td>
          <td data-label="狀態"><span class="${statusClass(item.status)}" title="${item.status_message || ""}">${statusLabel(item.status)}</span></td>
        </tr>
      `;
    })
    .join("");
}

function renderSources(data) {
  const update = data.update || {};
  const lines = [
    `generated_at: ${data.generated_at || "-"}`,
    `update_status: ${update.status || "-"}`,
    `manifest_path: ${update.manifest_path || "-"}`,
    `cache_change_count: ${update.cache_change_count ?? 0}`,
  ];
  for (const item of data.markets || []) {
    lines.push(
      `${item.id}: status=${item.status}, latest=${item.latest_date || "-"}, high=${item.historical_high_date || "-"}, cache=${item.cache_path || "-"}`
    );
  }
  els.sourceDetails.textContent = lines.join("\n");
}

function render(data) {
  const summary = data.summary || {};
  const update = data.update || {};
  els.generatedAt.textContent = `資料時間：${data.generated_at || "-"}`;
  els.okCount.textContent = summary.ok || 0;
  els.staleCount.textContent = summary.stale || 0;
  els.unconfirmedCount.textContent = (summary.unconfirmed || 0) + (summary.source_error || 0);
  els.updateStatus.textContent = statusLabel(update.status);
  els.updateMeta.textContent = update.started_at
    ? `更新：${statusLabel(update.status)} / ${update.started_at}${update.finished_at ? ` -> ${update.finished_at}` : ""}`
    : "更新：尚未啟動";
  els.updateButton.disabled = update.status === "running";
  renderRows(data.markets || []);
  renderSources(data);
}

async function loadMarkets() {
  const data = await api("/api/markets");
  render(data);
  if (data.update?.status === "running") {
    schedulePolling();
  } else {
    stopPolling();
  }
}

function schedulePolling() {
  if (state.polling) return;
  state.polling = window.setInterval(loadMarkets, 3000);
}

function stopPolling() {
  if (!state.polling) return;
  window.clearInterval(state.polling);
  state.polling = null;
}

async function updateData() {
  els.updateButton.disabled = true;
  await api("/api/update", { method: "POST", body: "{}" });
  await loadMarkets();
}

els.refreshButton.addEventListener("click", () => {
  loadMarkets().catch((error) => {
    els.sourceDetails.textContent = `讀取失敗：${error.message}`;
  });
});

els.updateButton.addEventListener("click", () => {
  updateData().catch((error) => {
    els.sourceDetails.textContent = `更新失敗：${error.message}`;
    els.updateButton.disabled = false;
  });
});

loadMarkets().catch((error) => {
  els.marketRows.innerHTML = `<tr><td colspan="10">讀取失敗：${error.message}</td></tr>`;
});
