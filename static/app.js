const state = { cases: [], dashboard: { recent_runs: [] } };
const $ = (selector) => document.querySelector(selector);

function escapeHtml(value = "") {
  return String(value).replace(/[&<>'"]/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", "'": "&#039;", '"': "&quot;" }[char]));
}

async function api(path, options = {}) {
  const response = await fetch(path, { headers: { "Content-Type": "application/json" }, ...options });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) throw new Error(body.error || `请求失败（${response.status}）`);
  return body;
}

function latestRunFor(caseId) {
  return state.dashboard.recent_runs?.find((item) => item.case_id === caseId);
}

function renderMetrics() {
  const data = state.dashboard;
  $("#caseCount").textContent = data.case_count ?? "—";
  $("#executedCount").textContent = data.executed_count ?? "—";
  $("#passRate").textContent = data.executed_count ? `${data.pass_rate}%` : "—";
  $("#passDetail").textContent = data.executed_count ? `${data.pass_count} 条通过` : "等待运行";
  $("#failCount").textContent = data.fail_count ?? "—";
}

function renderCases() {
  const keyword = $("#searchInput").value.trim().toLowerCase();
  const visible = state.cases.filter((item) => [item.name, item.module, ...(item.tags || [])].join(" ").toLowerCase().includes(keyword));
  const tbody = $("#casesTable");
  if (!visible.length) {
    tbody.innerHTML = `<tr><td class="empty-state" colspan="5">没有找到匹配用例。<br />点击“新建用例”开始编写。</td></tr>`;
    return;
  }
  tbody.innerHTML = visible.map((item) => {
    const latest = latestRunFor(item.id);
    const status = latest?.result || "NEVER";
    const statusText = latest?.result || "未运行";
    return `<tr>
      <td><span class="case-name">${escapeHtml(item.name)}</span><span class="case-meta">${escapeHtml(item.module)} · ${(item.tags || []).map(escapeHtml).join(" / ") || "无标签"}</span></td>
      <td><span class="method">${item.method}</span><span class="url" title="${escapeHtml(item.url)}">${escapeHtml(item.url.replace(/^https?:\/\//, ""))}</span></td>
      <td><span class="priority ${item.priority}">${item.priority}</span></td>
      <td><span class="status ${status}">${statusText}</span>${latest ? `<span class="case-meta">${latest.duration_ms} ms</span>` : ""}</td>
      <td class="row-actions"><button class="icon-button" title="运行" data-action="run" data-id="${item.id}">▶</button><button class="icon-button" title="编辑" data-action="edit" data-id="${item.id}">✎</button><button class="icon-button" title="删除" data-action="delete" data-id="${item.id}">⌫</button></td>
    </tr>`;
  }).join("");
}

function renderRuns() {
  const list = $("#runList");
  const runs = state.dashboard.recent_runs || [];
  if (!runs.length) {
    list.innerHTML = `<p class="empty-state">还没有执行记录。<br />点击“运行全部”开始。</p>`;
    return;
  }
  list.innerHTML = runs.map((run) => `<div class="run-item">
    <i class="run-indicator ${run.result}"></i>
    <div><div class="run-name">${escapeHtml(run.case_name)} <span class="status ${run.result}">${run.result}</span></div>
    <div class="run-detail">${escapeHtml(run.reason)} · ${escapeHtml(run.ran_at)} · ${run.duration_ms} ms</div></div>
  </div>`).join("");
}

function render() { renderMetrics(); renderCases(); renderRuns(); }

async function load() {
  try {
    const [cases, dashboard] = await Promise.all([api("/api/cases"), api("/api/dashboard")]);
    state.cases = cases;
    state.dashboard = dashboard;
    render();
  } catch (error) {
    toast(`加载失败：${error.message}`);
  }
}

function toast(message) {
  const node = $("#toast");
  node.textContent = message;
  node.classList.add("show");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => node.classList.remove("show"), 2400);
}

function openDialog(caseData = null) {
  const dialog = $("#caseDialog");
  const isEdit = Boolean(caseData);
  $("#dialogTitle").textContent = isEdit ? "编辑测试用例" : "新建测试用例";
  $("#caseId").value = caseData?.id || "";
  $("#name").value = caseData?.name || "";
  $("#module").value = caseData?.module || "未分类";
  $("#method").value = caseData?.method || "GET";
  $("#url").value = caseData?.url || "";
  $("#body").value = caseData?.body || "";
  $("#expectedStatus").value = caseData?.expected_status || 200;
  $("#expectedBody").value = caseData?.expected_body || "";
  $("#priority").value = caseData?.priority || "P1";
  $("#tags").value = (caseData?.tags || []).join(", ");
  $("#formError").textContent = "";
  dialog.showModal();
}

async function saveCase(event) {
  event.preventDefault();
  if (event.submitter?.value === "cancel") { $("#caseDialog").close(); return; }
  const id = $("#caseId").value;
  const payload = {
    name: $("#name").value,
    module: $("#module").value,
    method: $("#method").value,
    url: $("#url").value,
    body: $("#body").value,
    expected_status: $("#expectedStatus").value,
    expected_body: $("#expectedBody").value,
    priority: $("#priority").value,
    tags: $("#tags").value,
  };
  try {
    $("#saveButton").disabled = true;
    await api(id ? `/api/cases/${id}` : "/api/cases", { method: id ? "PUT" : "POST", body: JSON.stringify(payload) });
    $("#caseDialog").close();
    toast(id ? "用例已更新" : "用例已创建");
    await load();
  } catch (error) {
    $("#formError").textContent = error.message;
  } finally {
    $("#saveButton").disabled = false;
  }
}

async function runOne(id, silent = false) {
  try {
    const run = await api(`/api/run/${id}`, { method: "POST", body: "{}" });
    if (!silent) toast(`${run.case_name}：${run.result}`);
    return run;
  } catch (error) {
    if (!silent) toast(`运行失败：${error.message}`);
    throw error;
  }
}

async function runAll() {
  const button = $("#runAllButton");
  if (!state.cases.length) return toast("请先新建一条用例");
  button.disabled = true;
  button.textContent = "正在执行…";
  let completed = 0;
  try {
    for (const testCase of state.cases) { await runOne(testCase.id, true); completed += 1; }
    await load();
    toast(`执行完成：${completed} 条用例已运行`);
  } catch (error) {
    await load();
    toast(`执行中断：${error.message}`);
  } finally {
    button.disabled = false;
    button.innerHTML = "<span>▶</span> 运行全部";
  }
}

async function handleTableAction(event) {
  const button = event.target.closest("[data-action]");
  if (!button) return;
  const testCase = state.cases.find((item) => item.id === button.dataset.id);
  if (!testCase) return;
  if (button.dataset.action === "edit") return openDialog(testCase);
  if (button.dataset.action === "run") { await runOne(testCase.id); return load(); }
  if (button.dataset.action === "delete") {
    if (!confirm(`确认删除“${testCase.name}”吗？`)) return;
    try { await api(`/api/cases/${testCase.id}`, { method: "DELETE" }); toast("用例已删除"); await load(); }
    catch (error) { toast(`删除失败：${error.message}`); }
  }
}

$("#newCaseButton").addEventListener("click", () => openDialog());
$("#caseForm").addEventListener("submit", saveCase);
$("#casesTable").addEventListener("click", handleTableAction);
$("#searchInput").addEventListener("input", renderCases);
$("#runAllButton").addEventListener("click", runAll);
$("#refreshButton").addEventListener("click", load);
load();
