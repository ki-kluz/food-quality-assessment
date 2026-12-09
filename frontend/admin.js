"use strict";

(() => {
  const open = document.querySelector("#open-admin");
  const view = document.querySelector("#admin-view");
  const back = document.querySelector("#admin-back");
  const status = document.querySelector("#admin-status");
  const rules = document.querySelector("#admin-rules");
  const upload = document.querySelector("#admin-import");
  const file = document.querySelector("#admin-file");
  const weights = document.querySelector("#admin-weights");
  const penalties = document.querySelector("#admin-penalties");
  const catalogPath = "/api/v1/admin/catalog";
  const jsonHeaders = { "Content-Type": "application/json" };
  let weightFields = [];
  let penaltyFields = [];

  function leave() {
    view.hidden = true;
    assessmentView.hidden = false;
    weights.replaceChildren();
    penalties.replaceChildren();
    weightFields = [];
    penaltyFields = [];
    upload.reset();
    (open.hidden ? input : open).focus();
  }

  function numberField(container, label, value) {
    const row = document.createElement("label");
    row.append(label);
    const field = document.createElement("input");
    field.type = "number";
    field.min = "0";
    field.max = "100";
    field.step = "any";
    field.required = true;
    field.value = value;
    row.append(field);
    container.append(row);
    return field;
  }

  function render(data) {
    weights.replaceChildren();
    penalties.replaceChildren();
    weightFields = data.categories.map(category => ({
      category, field: numberField(weights, category.name, category.weight)
    }));
    penaltyFields = data.ingredients.map(ingredient => ({
      ingredient, field: numberField(penalties, ingredient.name + " · " + ingredient.categories.join(", "), ingredient.base_penalty)
    }));
    rules.hidden = false;
    upload.hidden = false;
  }

  class AdminError extends Error {}

  async function checked(path, options = {}) {
    const response = await apiFetch(path, {cache: "no-store", ...options});
    if (response.status === 401 || response.status === 403) {
      open.hidden = true;
      if (!view.hidden) leave();
      throw new AdminError(response.status === 401
        ? "Откройте приложение заново из Telegram." : "Доступ к администрированию закрыт.");
    }
    if (response.ok) return response.json();
    const body = await response.json().catch(() => ({}));
    let message = body.error?.message || "Не удалось выполнить действие. Попробуйте ещё раз.";
    if (Number.isInteger(body.error?.line)) message += ". Строка " + body.error.line + ".";
    throw new AdminError(message);
  }

  function report(error) {
    (view.hidden ? statusMessage : status).textContent = error instanceof AdminError
      ? error.message : "Проверьте соединение и повторите действие.";
  }

  // The server checks the role on discovery, on entry and on every change.
  apiFetch(catalogPath, {cache: "no-store"}).then(response => {
    open.hidden = !response.ok;
  }).catch(() => {});
  open.addEventListener("click", async () => {
    assessmentView.inert = true;
    try {
      render(await checked(catalogPath));
      assessmentView.hidden = true;
      view.hidden = false;
      status.textContent = "";
      document.querySelector("#admin-title").focus();
    } catch (error) {
      report(error);
    } finally {
      assessmentView.inert = false;
    }
  });
  back.addEventListener("click", leave);

  async function save(path, options) {
    rules.inert = upload.inert = back.disabled = true;
    view.setAttribute("aria-busy", "true");
    status.textContent = "Сохраняем изменения…";
    try {
      const result = await checked(path, options);
      status.textContent = result.message;
      try {
        render(await checked(catalogPath));
        if (path.endsWith("/import")) upload.reset();
      } catch (error) {
        if (view.hidden) throw error;
        rules.hidden = upload.hidden = true;
        status.textContent += " Откройте раздел заново, чтобы увидеть актуальные правила.";
      }
    } catch (error) {
      report(error);
    } finally {
      rules.inert = upload.inert = back.disabled = false;
      view.setAttribute("aria-busy", "false");
    }
  }

  // Compare decimal values before converting the submitted JSON numbers to binary floats.
  function decimalKey(text) {
    const [coefficient, exponent = "0"] = text.toLowerCase().split("e");
    const [whole, fraction = ""] = coefficient.split(".");
    const digits = (whole + fraction).replace(/^[+-]?0*/, "");
    if (!digits) return "0";
    const significant = digits.replace(/0+$/, "");
    const power = Number(exponent) - fraction.length + (digits.length - significant.length);
    return (coefficient.startsWith("-") ? "-" : "") + significant + "e" + power;
  }

  rules.addEventListener("submit", event => {
    event.preventDefault();
    for (const {field} of [...weightFields, ...penaltyFields]) {
      if (decimalKey(field.value) !== decimalKey(String(field.valueAsNumber))) {
        status.textContent = "Значение слишком точное для сохранения. Укажите меньше значащих цифр.";
        field.focus();
        return;
      }
    }
    const categories = weightFields
      .filter(({field, category}) => field.valueAsNumber !== Number(category.weight))
      .map(({field, category}) => ({name: category.name, weight: field.valueAsNumber}));
    const ingredients = penaltyFields
      .filter(({field, ingredient}) => field.valueAsNumber !== Number(ingredient.base_penalty))
      .map(({field, ingredient}) => ({id: ingredient.id, base_penalty: field.valueAsNumber, categories: ingredient.categories}));
    if (!categories.length && !ingredients.length) {
      status.textContent = "Значения не изменились.";
      return;
    }
    save("/api/v1/admin/rules", {method: "PUT", headers: jsonHeaders, body: JSON.stringify({ingredients, categories})});
  });

  upload.addEventListener("submit", event => {
    event.preventDefault();
    save(catalogPath + "/import", {method: "POST", headers: jsonHeaders, body: file.files[0]});
  });
})();
