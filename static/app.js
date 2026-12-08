const el = (id) => document.getElementById(id);
const selected = new Set();
const copies = {a: null, b: null};
const missingId = 2147483647;

function feedback(id, message, error = false) {
  const node = el(id);
  node.textContent = message;
  node.classList.toggle("error", error);
}

async function request(method, path, body, tag) {
  const headers = {};
  if (body !== undefined) headers["Content-Type"] = "application/json";
  if (tag) headers["If-Match"] = tag;
  const response = await fetch(path, {method, headers, body: JSON.stringify(body)});
  const raw = await response.text();
  const data = raw ? JSON.parse(raw) : null;
  const version = response.headers.get("etag");
  const location = response.headers.get("location");
  const entry = document.createElement("details");
  entry.open = method !== "GET" || path.startsWith("/tasks/");
  const summary = document.createElement("summary");
  summary.className = response.ok ? "status" : "failed";
  summary.textContent = `${method} ${path} → ${response.status}`;
  const detail = document.createElement("pre");
  detail.textContent = [
    tag && `If-Match: ${tag}`, body !== undefined && JSON.stringify(body),
    version && `ETag: ${version}`, location && `Location: ${location}`,
    raw ? JSON.stringify(data, null, 2) : "Пустое тело ответа"
  ].filter(Boolean).join("\n");
  entry.append(summary, detail);
  el("log").querySelector(".placeholder")?.remove();
  el("log").prepend(entry);
  while (el("log").children.length > 30) el("log").lastElementChild.remove();
  if (!response.ok) {
    const error = new Error(typeof data?.detail === "string" ? data.detail : data?.detail?.message || "Проверь данные запроса");
    error.status = response.status;
    throw error;
  }
  return {data, version};
}

function action(button, handler, output = "batch-result") {
  return async (event) => {
    event.preventDefault();
    button.disabled = true;
    try { await handler(); }
    catch (error) { feedback(output, `${error.status || "Ошибка"} — ${error.message}`, true); }
    finally { button.disabled = false; }
  };
}

function button(text, style, handler) {
  const node = document.createElement("button");
  node.textContent = text;
  node.className = style;
  node.onclick = action(node, handler);
  return node;
}

async function openEditors(task) {
  const path = `/tasks/${task.id}`;
  const [a, b] = await Promise.all([request("GET", path), request("GET", path)]);
  for (const [key, record] of Object.entries({a, b})) {
    copies[key] = {...record, path};
    el(`tag-${key}`).textContent = record.version;
    el(`save-${key}`).disabled = false;
  }
  el("save-a").textContent = a.data.done ? "Вернуть в работу" : "Отметить выполненной";
  el("save-b").textContent = b.data.done ? "Сохранить «выполнено»" : "Сохранить «в работе»";
  feedback("version-result", `Задача №${task.id} открыта дважды. Сначала сохрани изменение в A.`);
}

async function refresh() {
  const [{data: tasks}, {data: report}] = await Promise.all([
    request("GET", "/tasks"), request("GET", "/reports/progress")
  ]);
  el("counts").textContent = `Выполнено ${report.completed} из ${report.total}`;
  el("percent").textContent = `${report.percent.toLocaleString("ru-RU")}%`;
  el("bar").value = report.percent;
  const existing = new Set(tasks.map((task) => task.id));
  for (const id of selected) if (!existing.has(id)) selected.delete(id);
  el("tasks").replaceChildren(...tasks.map((task) => {
    const row = document.createElement("li");
    row.className = task.done ? "task done" : "task";
    const check = document.createElement("input");
    check.type = "checkbox";
    check.checked = selected.has(task.id);
    check.setAttribute("aria-label", `Выбрать задачу ${task.title}`);
    check.onchange = () => check.checked ? selected.add(task.id) : selected.delete(task.id);
    const title = document.createElement("span");
    title.className = "task-name";
    title.textContent = `#${task.id} ${task.title}`;
    row.append(check, title, button("В редакторы", "quiet", () => openEditors(task)),
      button("Удалить", "danger", async () => {
        await request("DELETE", `/tasks/${task.id}`);
        await refresh();
      }));
    return row;
  }));
  if (!tasks.length) {
    const empty = document.createElement("li");
    empty.textContent = "Список пуст. Добавь задачу или загрузи примеры.";
    el("tasks").append(empty);
  }
}

el("create").onsubmit = action(el("create").querySelector("button"), async () => {
  await request("POST", "/tasks", {title: el("title").value});
  el("title").value = "";
  await refresh();
});
el("samples").onclick = action(el("samples"), async () => {
  for (const title of ["Подготовить доклад", "Проверить API", "Собрать выводы"]) {
    await request("POST", "/tasks", {title});
  }
  await refresh();
});
el("batch").onclick = action(el("batch"), async () => {
  const ids = [...selected];
  if (!ids.length) return feedback("batch-result", "Выбери хотя бы одну задачу.", true);
  if (el("broken").checked) ids.push(missingId);
  try {
    const {data} = await request("POST", "/tasks/batch-status", {task_ids: ids, done: true});
    selected.clear();
    feedback("batch-result", `Сохранён весь пакет. Задач в пакете: ${data.total}.`);
  } catch (error) {
    if (error.status !== 404) throw error;
    feedback("batch-result", "404 — пакет отменён. Все задачи сохранили прежний статус.", true);
  }
  await refresh();
});
for (const key of ["a", "b"]) {
  const save = el(`save-${key}`);
  save.onclick = action(save, async () => {
    const record = copies[key];
    const done = key === "a" ? !record.data.done : record.data.done;
    const updated = await request("PATCH", record.path, {done}, record.version);
    copies[key] = {...updated, path: record.path};
    el(`tag-${key}`).textContent = updated.version;
    if (key === "a") save.textContent = updated.data.done ? "Вернуть в работу" : "Отметить выполненной";
    feedback("version-result", "200 — изменение принято. Сравни версии редакторов.");
    await refresh();
  }, "version-result");
}
el("clear").onclick = () => el("log").replaceChildren();
refresh().catch((error) => feedback("batch-result", error.message, true));
