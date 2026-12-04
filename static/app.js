const form = document.getElementById("question-form");
const questionInput = document.getElementById("question");
const askButton = document.getElementById("ask-button");
const loading = document.getElementById("loading");
const resultSection = document.getElementById("result-section");
const errorCard = document.getElementById("error-card");
const answerText = document.getElementById("answer-text");
const actionBadge = document.getElementById("action-badge");
const dataCard = document.getElementById("data-card");
const sqlCard = document.getElementById("sql-card");
const traceContent = document.getElementById("trace-content");
let latestResult = null;

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    questionInput.value = button.dataset.question || "";
    questionInput.focus();
    questionInput.setSelectionRange(questionInput.value.length, questionInput.value.length);
  });
});

async function checkHealth() {
  const status = document.getElementById("system-status");
  try {
    const response = await fetch("/health");
    const health = await response.json();
    if (health.status === "ok") {
      status.textContent = health.model_configured
        ? "پایگاه دادهٔ فقط‌خواندنی · مدل متصل"
        : "پایگاه متصل · کلید مدل تنظیم نشده";
    }
  } catch {
    status.textContent = "وضعیت سامانه نامشخص";
  }
}
checkHealth();

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  const question = questionInput.value.trim();
  if (question.length < 2) return;

  hide(errorCard);
  hide(resultSection);
  show(loading);
  askButton.disabled = true;

  try {
    const response = await fetch("/api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "در پردازش پرسش خطایی رخ داد.");
    latestResult = data;
    renderResult(data);
    show(resultSection);
    resultSection.scrollIntoView({ behavior: "smooth", block: "start" });
  } catch (error) {
    errorCard.textContent = error.message || "ارتباط با سامانه برقرار نشد.";
    show(errorCard);
  } finally {
    hide(loading);
    askButton.disabled = false;
  }
});

function renderResult(data) {
  answerText.textContent = data.answer || "پاسخی دریافت نشد.";
  const labels = {
    answer_from_query: "پاسخ از پایگاه داده",
    refuse_write: "درخواست غیرمجاز",
    refuse_out_of_scope: "خارج از محدودهٔ داده",
    ask_clarifying_question: "نیازمند شفاف‌سازی",
  };
  actionBadge.textContent = labels[data.action] || data.action;
  actionBadge.className = "action-badge";
  if (data.action === "refuse_write" || data.action === "refuse_out_of_scope") {
    actionBadge.classList.add("refusal");
  } else if (data.action === "ask_clarifying_question") {
    actionBadge.classList.add("clarify");
  }

  if (data.columns?.length) {
    renderTable(data.columns, data.rows || []);
    show(dataCard);
  } else {
    hide(dataCard);
  }

  if (data.sql) {
    document.getElementById("sql-text").textContent = data.sql;
    show(sqlCard);
  } else {
    hide(sqlCard);
  }
  renderTrace(data);
}

function renderTable(columns, rows) {
  const table = document.getElementById("result-table");
  const thead = table.querySelector("thead");
  const tbody = table.querySelector("tbody");
  thead.replaceChildren();
  tbody.replaceChildren();

  const headerRow = document.createElement("tr");
  columns.forEach((column) => {
    const th = document.createElement("th");
    th.textContent = column;
    th.dir = "auto";
    headerRow.appendChild(th);
  });
  thead.appendChild(headerRow);

  rows.forEach((row) => {
    const tr = document.createElement("tr");
    row.forEach((value) => {
      const td = document.createElement("td");
      td.textContent = value === null ? "—" : String(value);
      td.dir = "auto";
      tr.appendChild(td);
    });
    tbody.appendChild(tr);
  });

  document.getElementById("row-count").textContent =
    `${rows.length.toLocaleString("fa-IR")} ردیف بازگشتی`;
  document.getElementById("truncated-note").textContent =
    latestResult?.trace?.truncated ? "نتایج به سقف نمایش محدود شده‌اند." : "";
}

function renderTrace(data) {
  const trace = data.trace || {};
  traceContent.replaceChildren();

  const grid = document.createElement("div");
  grid.className = "trace-grid";
  addTraceItem(grid, "Intent", data.intent || "—");
  addTraceItem(grid, "Action", data.action || "—");
  addTraceItem(grid, "Generation source", data.source || "—");
  addTraceItem(grid, "SQL validation", statusText(trace.validation));
  addTraceItem(grid, "Dry-run", statusText(trace.dry_run));
  addTraceItem(grid, "Returned rows", trace.row_count ?? 0);
  traceContent.appendChild(grid);

  if (trace.tables_columns_used?.length) {
    addSubheading(traceContent, "Tables / views and columns accessed");
    const list = document.createElement("ul");
    list.className = "trace-list";
    trace.tables_columns_used.forEach((entry) => {
      const li = document.createElement("li");
      li.textContent = `${entry.object}: ${(entry.columns || []).join(", ")}`;
      list.appendChild(li);
    });
    traceContent.appendChild(list);
  }

  const explanation = document.createElement("p");
  explanation.className = "trace-message";
  explanation.textContent =
    `Validation: ${trace.validation?.message || "not run"} · ` +
    `Dry-run: ${trace.dry_run?.message || "not run"} · ` +
    `Request ID: ${data.request_id || "—"}`;
  traceContent.appendChild(explanation);
}

function addTraceItem(parent, label, value) {
  const item = document.createElement("div");
  item.className = "trace-item";
  const small = document.createElement("small");
  small.textContent = label;
  const strong = document.createElement("strong");
  strong.textContent = String(value);
  item.append(small, strong);
  parent.appendChild(item);
}

function addSubheading(parent, text) {
  const heading = document.createElement("div");
  heading.className = "trace-subheading";
  heading.textContent = text;
  parent.appendChild(heading);
}

function statusText(status) {
  if (status?.passed === true) return "Passed";
  if (status?.passed === false) return "Failed";
  return "Not run";
}
function show(element) { element.classList.remove("hidden"); }
function hide(element) { element.classList.add("hidden"); }

document.getElementById("copy-sql").addEventListener("click", async () => {
  if (!latestResult?.sql) return;
  try {
    await navigator.clipboard.writeText(latestResult.sql);
    const button = document.getElementById("copy-sql");
    button.textContent = "کپی شد ✓";
    setTimeout(() => button.textContent = "کپی SQL", 1300);
  } catch {
    alert("کپی خودکار ممکن نیست؛ SQL را انتخاب و کپی کنید.");
  }
});

document.getElementById("csv-button").addEventListener("click", () => {
  if (!latestResult?.columns) return;
  const cells = [latestResult.columns, ...(latestResult.rows || [])];
  const csv = "\uFEFF" + cells.map((row) => row.map(csvCell).join(",")).join("\r\n");
  const blob = new Blob([csv], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = "football-query-results.csv";
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
});

function csvCell(value) {
  const text = value === null || value === undefined ? "" : String(value);
  return `"${text.replaceAll('"', '""')}"`;
}
