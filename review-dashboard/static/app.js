"use strict";

const { board, scope } = document.body.dataset;

document.querySelector("#board-select")?.addEventListener("change", event => event.target.form.submit());

const picker = document.querySelector(".field-visibility");
if (picker) {
  const firstRow = document.querySelector(".rows tbody tr");
  document.querySelectorAll(".rows thead th").forEach((header, index) => {
    const field = firstRow?.cells[index]?.dataset.hideField;
    if (field) header.dataset.hideField = field;
  });
  const fields = new Map();
  for (const node of document.querySelectorAll("[data-hide-field]")) {
    const field = node.dataset.hideField;
    if (!fields.has(field)) fields.set(field, []);
    fields.get(field).push(node);
  }

  const storageKey = JSON.stringify(["评审看板隐藏字段", board, scope]);
  let hidden = new Set();
  try {
    hidden = new Set(JSON.parse(localStorage.getItem(storageKey) || "[]"));
  } catch { /* The page still works if the browser blocks local storage. */ }

  const boxes = new Map();
  for (const [field, nodes] of fields) {
    const label = document.createElement("label");
    const box = document.createElement("input");
    box.type = "checkbox";
    box.checked = !hidden.has(field);
    for (const node of nodes) node.hidden = !box.checked;
    box.addEventListener("change", () => {
      if (box.checked) hidden.delete(field);
      else hidden.add(field);
      for (const node of nodes) node.hidden = !box.checked;
      try {
        localStorage.setItem(storageKey, JSON.stringify([...hidden]));
      } catch { /* The current page still keeps the user's choice. */ }
    });
    boxes.set(field, box);
    label.append(box, document.createTextNode(field));
    picker.querySelector(".field-options").append(label);
  }
  picker.querySelector(".show-all-fields").addEventListener("click", () => {
    hidden.clear();
    for (const box of boxes.values()) box.checked = true;
    for (const nodes of fields.values()) {
      for (const node of nodes) node.hidden = false;
    }
    try {
      localStorage.removeItem(storageKey);
    } catch { /* The current page still keeps the user's choice. */ }
  });
}

const filterForm = document.querySelector("#field-filters");
if (filterForm) {
  const field = filterForm.querySelector("#fb-field");
  const operator = filterForm.querySelector("#fb-op");
  const value = filterForm.querySelector("#fb-value");
  const add = filterForm.querySelector("#fb-add");
  const list = filterForm.querySelector("#filter-list");
  const options = filterForm.querySelector("#filter-values");
  const state = filterForm.querySelector("#filter-state");
  let filters = [];
  try {
    const entries = JSON.parse(state.value || "[]");
    if (Array.isArray(entries)) filters = entries.filter(entry => Array.isArray(entry) && entry.length === 3);
  } catch { /* Invalid shared filters are reported by the server. */ }

  function drawFilters() {
    state.value = filters.length ? JSON.stringify(filters) : "";
    list.replaceChildren();
    filters.forEach(([name, op, input], index) => {
      const entry = document.createElement("li");
      const text = document.createElement("span");
      text.textContent = name + (op === "eq" ? " 等于 " : " 包含 ") + (input === "" ? "空字符串" : input);
      const remove = document.createElement("button");
      remove.type = "button";
      remove.textContent = "×";
      remove.setAttribute("aria-label", "移除条件 " + text.textContent);
      remove.addEventListener("click", () => {
        filters.splice(index, 1);
        drawFilters();
      });
      entry.append(text, remove);
      list.append(entry);
    });
  }

  async function loadOptions() {
    options.replaceChildren();
    const name = field.value;
    if (!name) return;
    try {
      const response = await fetch("filter-values?" + new URLSearchParams({ board, field: name }));
      if (!response.ok || name !== field.value) return;
      for (const choice of await response.json()) {
        const option = document.createElement("option");
        option.value = choice;
        options.append(option);
      }
    } catch { /* Users can still enter a value if suggestions are unavailable. */ }
  }

  add.disabled = !field.value;
  add.addEventListener("click", () => {
    if (!field.value) return;
    filters.push([field.value, operator.value, value.value]);
    value.value = "";
    drawFilters();
  });
  filterForm.addEventListener("submit", () => {
    if (field.value && value.value !== "") add.click();
  });
  field.addEventListener("change", loadOptions);
  drawFilters();
  loadOptions();
}

const editor = document.querySelector("#field-editor");
const editorForm = editor.querySelector(".field-edit");
const editorInput = editorForm.elements.value;
const editorButton = editorForm.querySelector("button[type=submit]");
const editorStatus = editorForm.querySelector("[role=status]");
let opening = 0;

document.addEventListener("click", async event => {
  const trigger = event.target.closest(".edit-trigger");
  if (!trigger) return;
  const ticket = ++opening;
  const { alias, row, parts, label } = trigger.dataset;
  editor.querySelector("h2").textContent = "编辑 " + label;
  const hint = editor.querySelector("#edit-hint");
  hint.textContent = "";
  editorStatus.textContent = "正在读取字段…";
  editorButton.disabled = true;
  editorInput.disabled = true;
  editorInput.value = "";
  editor.showModal();

  try {
    const response = await fetch("field-value?" + new URLSearchParams({ board, alias, row, parts }));
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.message);
    if (ticket !== opening || !editor.open) return;
    const isText = payload.value.startsWith('"');
    Object.assign(editorForm.dataset, { alias, row, parts, expected: payload.value, kind: isText ? "text" : "json" });
    editorInput.value = isText ? JSON.parse(payload.value) : payload.value;
    editorInput.required = !isText;
    hint.textContent = isText ? "按原样保存文本，可以换行。" : "请输入 JSON 值。数值、对象和数组会保留其类型。";
    editorStatus.textContent = "";
    editorInput.disabled = false;
    editorButton.disabled = false;
    editorInput.focus();
  } catch (error) {
    if (ticket === opening) editorStatus.textContent = error.message || "无法读取字段。";
  }
});

document.addEventListener("submit", async event => {
  const form = event.target;
  if (!form.matches(".field-edit")) return;
  event.preventDefault();
  const { alias, row, parts, expected, kind } = form.dataset;
  const button = form.querySelector("button[type=submit]");
  const status = form.querySelector("[role=status]");
  const fields = new FormData(form);
  let value;
  if (kind === "multi") value = JSON.stringify(fields.getAll("value"));
  else if (kind === "single") value = JSON.stringify(fields.get("value") || null);
  else if (kind === "json") value = fields.get("value");
  else value = JSON.stringify(fields.get("value"));

  button.disabled = true;
  status.classList.remove("save-error");
  status.textContent = "正在保存…";
  try {
    const response = await fetch("edit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ board, alias, row: Number(row), path: JSON.parse(parts), expected, value }),
    });
    const payload = await response.json();
    if (!response.ok) throw new Error(payload.message || "保存失败，请刷新后重试。");
    form.dataset.expected = value;
    status.textContent = form === editorForm ? "已写回源文件，刷新页面可查看。" : "已保存";
  } catch (error) {
    status.classList.add("save-error");
    status.textContent = error.message || "无法保存，请稍后重试。";
  } finally {
    button.disabled = false;
  }
});

const waveforms = document.querySelectorAll(".ws");
if (waveforms.length && window.WaveSurfer) {
  const loadWave = element => {
    const controls = element.nextElementSibling;
    const time = controls.querySelector(".ws-time");
    const button = controls.querySelector(".ws-play");
    const waves = WaveSurfer.create({
      container: element, height: element.closest(".media-compact") ? 46 : 72,
      waveColor: "#c9d4cb", progressColor: "#6f9c7a", cursorColor: "#1a1d1b", interact: false,
    });
    const guide = document.createElement("div");
    guide.className = "ws-guide";
    element.append(guide);
    let duration = 0;
    let hovering = false;

    function playback() {
      if (!hovering) time.textContent = waves.getCurrentTime().toFixed(3) + " / " + duration.toFixed(3) + " 秒";
    }

    function cursor(event) {
      const bounds = element.getBoundingClientRect();
      return Math.min(1, Math.max(0, (event.clientX - bounds.left) / bounds.width));
    }

    element.addEventListener("mousemove", event => {
      if (!duration) return;
      hovering = true;
      const fraction = cursor(event);
      guide.style.left = fraction * 100 + "%";
      guide.hidden = false;
      time.textContent = "游标 " + (fraction * duration).toFixed(3) + " / " + duration.toFixed(3) + " 秒";
    });
    guide.hidden = true;
    element.addEventListener("mouseleave", () => {
      hovering = false;
      guide.hidden = true;
      playback();
    });
    element.addEventListener("click", event => {
      if (duration) waves.setTime(cursor(event) * duration);
    });
    button.addEventListener("click", () => waves.playPause().catch(() => {
      time.textContent = "无法播放音频";
    }));
    waves.on("ready", () => {
      duration = waves.getDuration();
      button.disabled = false;
      playback();
    });
    waves.on("timeupdate", playback);
    waves.load(element.dataset.url).catch(() => {
      button.disabled = true;
      time.textContent = "音频加载失败";
      time.classList.add("save-error");
    });
  };

  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      observer.unobserve(entry.target);
      loadWave(entry.target);
    }
  });
  for (const element of waveforms) observer.observe(element);
}

const navigation = document.querySelector("[data-prev-key]");
if (navigation) {
  document.addEventListener("keydown", event => {
    if (editor.open || event.target.closest("input, textarea, select, button, [contenteditable]")) return;
    if (event.metaKey || event.ctrlKey || event.altKey) return;
    const { prevKey, nextKey } = navigation.dataset;
    const link = event.key === prevKey ? document.querySelector("#nav-prev")
      : event.key === nextKey ? document.querySelector("#nav-next") : null;
    if (link) {
      event.preventDefault();
      link.click();
    }
  });
}
