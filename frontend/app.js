"use strict";

const form = document.querySelector("#assessment-view form");
const input = document.querySelector("#composition");
const submit = form.querySelector("button");
const statusMessage = document.querySelector("#status");
const result = document.querySelector("#result");
const penaltyFormat = new Intl.NumberFormat("ru-RU", { maximumSignificantDigits: 8 });

// Published Mini Apps use HTTPS. Local HTTP runs do not need the Telegram SDK.
const telegramReady = location.protocol === "https:" && !window.Telegram?.WebApp
  ? new Promise(resolve => {
      const script = document.createElement("script");
      script.src = "https://telegram.org/js/telegram-web-app.js?65";
      const timeout = setTimeout(resolve, 10000);
      script.onload = script.onerror = () => {
        clearTimeout(timeout);
        resolve();
      };
      document.head.append(script);
    })
  : Promise.resolve();

const openHistory = document.querySelector("#open-history");

async function apiFetch(path, options = {}) {
  await telegramReady;
  const headers = new Headers(options.headers);
  const initData = window.Telegram?.WebApp?.initData;
  if (typeof initData === "string" && initData.length > 0) {
    headers.set("X-Telegram-Init-Data", initData);
  }
  return fetch(path, {
    ...options,
    headers,
    redirect: "error",
    signal: AbortSignal.timeout(30000)
  });
}

function updateButton() {
  submit.disabled = input.readOnly || input.value.trim() === "";
  openHistory.disabled = input.readOnly;
  document.querySelector("#open-admin").disabled = input.readOnly;
}

function showList(selector, items) {
  const list = document.querySelector(selector);
  const nodes = items.map(text => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  });
  if (nodes.length === 0) {
    const empty = document.createElement("li");
    empty.className = "empty";
    empty.textContent = "Отсутствуют";
    nodes.push(empty);
  }
  list.replaceChildren(...nodes);
}

function showResult(assessment) {
  const { score, reasons, ingredients, unknown_ingredients, partial_match } = assessment;
  const [band, grade] = score >= 80 ? ["high", "Высокая оценка"]
    : score >= 50 ? ["middle", "Средняя оценка"] : ["low", "Низкая оценка"];
  result.dataset.band = band;
  document.querySelector("#score").textContent = score + "/100";
  result.querySelector("progress").value = score;
  document.querySelector("#grade").textContent = "Итог: " + grade;
  document.querySelector("#partial").hidden = !partial_match;
  document.querySelector("#reason-label").textContent = score < 100 ? "Оценка снижена:" : "";
  showList("#reasons", reasons.map(reason =>
    reason.ingredient + " · " + reason.category + " · −" + penaltyFormat.format(reason.penalty)
  ));
  showList("#unknown", unknown_ingredients);
  showList("#ingredients", ingredients);
  result.hidden = false;
  document.querySelector("#result-title").focus();
}

input.addEventListener("input", () => {
  result.hidden = true;
  statusMessage.textContent = "";
  updateButton();
});

document.querySelector("#edit").addEventListener("click", () => input.focus());

form.addEventListener("submit", async event => {
  event.preventDefault();
  if (submit.disabled) return;
  result.hidden = true;
  input.readOnly = true;
  updateButton();
  form.setAttribute("aria-busy", "true");
  statusMessage.textContent = "Оцениваем состав…";
  try {
    const response = await apiFetch("/api/v1/scans/text", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: input.value })
    });
    const data = await response.json();
    if (response.status === 401) {
      statusMessage.textContent = "Откройте приложение заново из Telegram и повторите проверку.";
    } else if ([422, 503].includes(response.status) && typeof data.error?.message === "string") {
      statusMessage.textContent = data.error.message;
    } else if (response.ok) {
      showResult(data);
      statusMessage.textContent = "";
    } else {
      throw new Error("Assessment request failed");
    }
  } catch {
    statusMessage.textContent = "Не удалось получить оценку. Проверьте соединение и повторите отправку.";
  } finally {
    input.readOnly = false;
    form.setAttribute("aria-busy", "false");
    updateButton();
  }
});
updateButton();

const MAX_PHOTO_BYTES = 10_000_000;
const largePhotoMessage = "Размер фото превышает 10 МБ. Выберите другое изображение.";
const photoStatus = document.querySelector("#photo-status");
const photoProgress = document.querySelector("#photo-progress");
const retryPhoto = document.querySelector("#retry-photo");
const photoPickers = [
  [document.querySelector("#take-photo"), document.querySelector("#camera-file")],
  [document.querySelector("#choose-photo"), document.querySelector("#gallery-file")]
];
let photoToRetry = null;

const rejectedPhotoMessages = {
  401: "Откройте приложение заново из Telegram и повторите проверку.",
  413: largePhotoMessage,
  415: "Поддерживаются только JPEG и PNG. Выберите другое изображение.",
  422: "Не удалось прочитать фото. Сделайте новый снимок или выберите другое изображение."
};

async function uploadPhoto(photo) {
  if (!photo || !photoProgress.hidden) return;
  photoToRetry = null;
  retryPhoto.hidden = true;
  if (photo.size > MAX_PHOTO_BYTES) {
    photoStatus.textContent = largePhotoMessage;
    return;
  }

  photoProgress.hidden = false;
  for (const [button] of photoPickers) button.disabled = true;
  photoStatus.textContent = "Загружаем фото…";
  try {
    const body = new FormData();
    body.append("photo", photo);
    const response = await apiFetch("/api/v1/scans/photo", { method: "POST", body });
    if (response.ok) {
      photoStatus.textContent = "Фото принято и обработано.";
    } else if (rejectedPhotoMessages[response.status]) {
      photoStatus.textContent = rejectedPhotoMessages[response.status];
    } else {
      photoToRetry = photo;
      photoStatus.textContent = "Не удалось обработать фото. Повторите загрузку или введите состав вручную.";
    }
  } catch {
    photoToRetry = photo;
    photoStatus.textContent = "Не удалось загрузить фото. Проверьте соединение и повторите загрузку.";
  } finally {
    photoProgress.hidden = true;
    for (const [button] of photoPickers) button.disabled = false;
    retryPhoto.hidden = !photoToRetry;
  }
}

for (const [button, picker] of photoPickers) {
  button.addEventListener("click", () => picker.click());
  picker.addEventListener("change", () => {
    const [photo] = picker.files;
    picker.value = "";
    uploadPhoto(photo);
  });
  picker.addEventListener("cancel", () => {
    if (!photoToRetry) photoStatus.textContent = "Выбор фото отменён.";
  });
}
retryPhoto.addEventListener("click", () => uploadPhoto(photoToRetry));

const assessmentView = document.querySelector("#assessment-view");
const historyView = document.querySelector("#history-view");
const historyTitle = document.querySelector("#history-title");
const historyItems = document.querySelector("#history-items");
const historyStatus = document.querySelector("#history-status");
const historyMore = document.querySelector("#history-more");
const historyClear = document.querySelector("#history-clear");
const backToAssessment = document.querySelector("#back-to-assessment");
const confirmation = document.querySelector("#history-confirm");
const historyDateFormat = new Intl.DateTimeFormat("ru-RU", {
  dateStyle: "medium",
  timeStyle: "short"
});
let nextHistoryCursor = null;

function updateHistoryControls() {
  historyMore.hidden = !nextHistoryCursor;
  historyClear.hidden = historyItems.childElementCount === 0 && !nextHistoryCursor;
}

function historyCard(entry) {
  const card = document.createElement("article");
  card.className = "history-card";
  const details = document.createElement("details");
  const summary = document.createElement("summary");
  const time = document.createElement("time");
  time.dateTime = entry.created_at;
  time.textContent = historyDateFormat.format(new Date(entry.created_at));
  const toggle = document.createElement("span");
  toggle.textContent = "Развернуть";
  details.addEventListener("toggle", () => {
    toggle.textContent = details.open ? "Свернуть" : "Развернуть";
  });
  summary.append(time, toggle);
  const score = document.createElement("p");
  score.className = "history-score";
  score.textContent = entry.score + "/100";
  const note = document.createElement("p");
  note.className = "hint";
  note.textContent = "Оценка рассчитывается по методике системы, не является медицинским заключением и не заменяет консультацию со специалистом.";
  const title = document.createElement("h2");
  title.textContent = "Состав";
  const ingredients = document.createElement("ol");
  for (const ingredient of entry.ingredients) {
    const item = document.createElement("li");
    item.textContent = ingredient;
    ingredients.append(item);
  }
  details.append(summary, score, note, title, ingredients);
  const remove = document.createElement("button");
  remove.type = "button";
  remove.className = "danger";
  remove.textContent = "Удалить";
  remove.setAttribute("aria-label", "Удалить проверку за " + time.textContent);
  remove.addEventListener("click", () => {
    confirmHistory("Удалить эту проверку?", "Удалить", () => deleteHistory(entry.id, card));
  });
  card.append(details, remove);
  return card;
}

async function historyRequest(path, options, onSuccess, onMissing) {
  historyView.setAttribute("aria-busy", "true");
  historyView.querySelectorAll("button").forEach(button => { button.disabled = true; });
  historyStatus.textContent = "Подождите…";
  try {
    const response = await apiFetch(path, options);
    if (response.status === 401) {
      historyStatus.textContent = "Откройте приложение заново из Telegram и повторите проверку.";
      return;
    }
    if (response.status === 404 && onMissing) {
      onMissing();
      historyStatus.textContent = "Эта проверка уже удалена.";
      if (!historyItems.childElementCount && !nextHistoryCursor) {
        historyStatus.textContent += " История проверок пуста.";
      }
      return;
    }
    if (response.status === 503) {
      const data = await response.json();
      if (typeof data.error?.message === "string" && data.error.message) {
        historyStatus.textContent = data.error.message;
        return;
      }
    }
    if (!response.ok) throw new Error("History request failed");
    await onSuccess(response);
    historyStatus.textContent = historyItems.childElementCount || nextHistoryCursor
      ? "" : "История проверок пуста.";
  } catch {
    historyStatus.textContent = "Не удалось выполнить действие. Попробуйте ещё раз.";
  } finally {
    historyView.setAttribute("aria-busy", "false");
    historyView.querySelectorAll("button").forEach(button => { button.disabled = false; });
    updateHistoryControls();
  }
}

function loadHistory() {
  const query = nextHistoryCursor ? "?" + new URLSearchParams(nextHistoryCursor) : "";
  return historyRequest("/api/v1/history" + query, {}, async response => {
    const page = await response.json();
    historyItems.append(...page.items.map(historyCard));
    nextHistoryCursor = page.next_cursor;
  });
}

function deleteHistory(id, card) {
  const path = id ? "/api/v1/history/" + encodeURIComponent(id) : "/api/v1/history";
  const removeFromList = () => {
    if (card) {
      card.remove();
    } else {
      historyItems.replaceChildren();
      nextHistoryCursor = null;
    }
    historyTitle.focus();
  };
  return historyRequest(path, { method: "DELETE" }, removeFromList, card ? removeFromList : null);
}

let confirmedAction = null;
function confirmHistory(title, label, action) {
  document.querySelector("#history-confirm-title").textContent = title;
  document.querySelector("#history-confirm-action").textContent = label;
  confirmedAction = action;
  confirmation.showModal();
}

confirmation.querySelector("form").addEventListener("submit", event => {
  event.preventDefault();
  const action = confirmedAction;
  confirmedAction = null;
  confirmation.close();
  if (event.submitter?.value === "confirm") action?.();
});
confirmation.addEventListener("cancel", () => { confirmedAction = null; });

openHistory.addEventListener("click", () => {
  assessmentView.hidden = true;
  historyView.hidden = false;
  historyItems.replaceChildren();
  nextHistoryCursor = null;
  updateHistoryControls();
  historyTitle.focus();
  loadHistory();
});
backToAssessment.addEventListener("click", () => {
  historyView.hidden = true;
  assessmentView.hidden = false;
  openHistory.focus();
});
historyMore.addEventListener("click", loadHistory);
historyClear.addEventListener("click", () => {
  confirmHistory("Очистить всю историю проверок?", "Очистить историю", () => deleteHistory());
});
