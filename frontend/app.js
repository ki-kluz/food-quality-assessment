"use strict";

const form = document.querySelector("form");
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

function updateButton() {
  submit.disabled = input.readOnly || input.value.trim() === "";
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
  document.querySelector("progress").value = score;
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
    await telegramReady;
    const headers = { "Content-Type": "application/json" };
    const initData = window.Telegram?.WebApp?.initData;
    if (typeof initData === "string" && initData.length > 0) {
      headers["X-Telegram-Init-Data"] = initData;
    }
    const response = await fetch("/api/v1/scans/text", {
      method: "POST",
      headers,
      redirect: "error",
      body: JSON.stringify({ text: input.value }),
      signal: AbortSignal.timeout(30000)
    });
    const data = await response.json();
    if (response.status === 401) {
      statusMessage.textContent = "Откройте приложение заново из Telegram и повторите проверку.";
    } else if (response.status === 422 && typeof data.error?.message === "string") {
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
