(() => {
  initializePollingFallback();

  const form = document.querySelector("#application-form");
  if (form) {
    initializeApplicationForm(form);
  }

  const decisionForm = document.querySelector("#decision-form");
  if (decisionForm) {
    initializeCompliancePage(decisionForm);
  }
})();

function initializePollingFallback() {
  if (window.htmx) return;
  document.querySelectorAll("[hx-get]").forEach((element) => {
    const selector = element.id ? `#${CSS.escape(element.id)}` : null;
    if (!selector) return;
    const refresh = async () => {
      const current = document.querySelector(selector);
      if (!current) return;
      const response = await fetch(current.getAttribute("hx-get"));
      if (!response.ok) return;
      const content = await response.text();
      if (current.getAttribute("hx-swap") === "outerHTML") {
        current.outerHTML = content;
      } else {
        current.innerHTML = content;
      }
    };
    refresh();
    window.setInterval(refresh, 3000);
    if (element.id === "compliance-tasks") {
      window.refreshComplianceQueue = refresh;
    }
  });
}

function initializeApplicationForm(form) {
  const countriesSelects = document.querySelectorAll(".country-code");
  const documentsSelect = document.querySelector("#document-type");
  const currencySelect = document.querySelector("#income-currency");
  const result = document.querySelector("#submission-result");
  const requestState = document.querySelector("#request-state");
  const replayButton = document.querySelector("#replay-button");
  const scenarioButtons = document.querySelector("#scenario-buttons");
  let countries = [];
  let idempotencyKey = crypto.randomUUID();
  let lastSubmission = null;

  const loadJson = async (url) => {
    const response = await fetch(url);
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
    return body;
  };

  const setOptions = (select, values, selected) => {
    select.replaceChildren();
    for (const value of values) {
      const option = document.createElement("option");
      option.value = value.code || value;
      option.textContent = value.label || value.name || value;
      if (option.value === selected) option.selected = true;
      select.append(option);
    }
  };

  const selectedCountry = () => document.querySelector("#residence-country").value;
  const updateDocumentTypes = () => {
    const country = countries.find((item) => item.code === selectedCountry());
    setOptions(documentsSelect, country ? country.accepted_documents : []);
    const issuingCountry = document.querySelector("#issuing-country");
    issuingCountry.value = selectedCountry();
  };

  const collectPayload = () => {
    const values = new FormData(form);
    return {
      applicant: {
        full_name: values.get("full_name"),
        date_of_birth: values.get("date_of_birth"),
        nationality: values.get("nationality"),
        residence_country: values.get("residence_country"),
        tax_id: values.get("tax_id"),
        income: Number(values.get("income")),
        income_currency: values.get("income_currency"),
        occupation: values.get("occupation"),
        is_pep: values.has("is_pep"),
      },
      documents: [
        {
          document_type: values.get("document_type"),
          document_number: values.get("document_number"),
          issuing_country: values.get("issuing_country"),
          issue_date: values.get("issue_date"),
          expiry_date: values.get("expiry_date"),
        },
      ],
    };
  };

  const showSubmission = (application, replayed) => {
    result.replaceChildren();
    const heading = document.createElement("h2");
    heading.textContent = replayed ? "Idempotent replay" : "Application submitted";
    const summary = document.createElement("p");
    summary.textContent =
      `Process ${application.id} · ${application.status.replaceAll("_", " ")} · ` +
      `risk ${application.risk_assessment.score}/100 (${application.risk_assessment.level})`;
    const decision = document.createElement("p");
    decision.textContent =
      `Decision: ${application.decision.status.replaceAll("_", " ")} — ${application.decision.reason}`;
    const link = document.createElement("a");
    link.href = `/applications/${encodeURIComponent(application.id)}/view`;
    link.textContent = "Open process details";
    result.append(heading, summary, decision, link);
    replayButton.disabled = false;
  };

  const submitPayload = async (payload, replayed = false) => {
    requestState.textContent = "Submitting…";
    try {
      const response = await fetch("/applications", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Idempotency-Key": idempotencyKey,
        },
        body: JSON.stringify(payload),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
      lastSubmission = payload;
      showSubmission(body, replayed);
      requestState.textContent = `Request key: ${idempotencyKey}`;
    } catch (error) {
      requestState.textContent = "Submission failed";
      result.replaceChildren();
      const heading = document.createElement("h2");
      heading.textContent = "Could not submit application";
      const message = document.createElement("p");
      message.textContent = error.message;
      result.append(heading, message);
    }
  };

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!form.reportValidity()) return;
    submitPayload(collectPayload());
  });
  replayButton.addEventListener("click", () => {
    if (lastSubmission) submitPayload(lastSubmission, true);
  });

  const load = async () => {
    try {
      [countries, window.demoCurrencies] = await Promise.all([
        loadJson("/countries"),
        loadJson("/currencies"),
      ]);
      const countryOptions = countries.map((country) => ({
        code: country.code,
        label: `${country.name} (${country.code})`,
      }));
      countriesSelects.forEach((select) => setOptions(select, countryOptions, "BR"));
      setOptions(currencySelect, window.demoCurrencies, "BRL");
      updateDocumentTypes();

      const scenarios = await loadJson("/demo/scenarios");
      scenarioButtons.replaceChildren();
      Object.entries(scenarios).forEach(([key, scenario]) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = "button scenario-button";
        button.textContent = scenario.label;
        button.dataset.scenario = key;
        button.addEventListener("click", () => {
          fillScenario(scenario.application);
          idempotencyKey = crypto.randomUUID();
          lastSubmission = null;
          replayButton.disabled = true;
          requestState.textContent = "Scenario loaded. A new idempotency key is ready.";
        });
        scenarioButtons.append(button);
      });
    } catch (error) {
      scenarioButtons.textContent = `Could not load form options: ${error.message}`;
    }
  };

  const fillScenario = (application) => {
    const applicant = application.applicant;
    for (const [field, value] of Object.entries(applicant)) {
      const input = form.elements.namedItem(field);
      if (!input) continue;
      if (input.type === "checkbox") input.checked = value;
      else input.value = value;
    }
    const identityDocument = application.documents[0];
    form.elements.namedItem("document_type").value = identityDocument.document_type;
    form.elements.namedItem("document_number").value = identityDocument.document_number;
    form.elements.namedItem("issuing_country").value = identityDocument.issuing_country;
    form.elements.namedItem("issue_date").value = identityDocument.issue_date;
    form.elements.namedItem("expiry_date").value = identityDocument.expiry_date;
    updateDocumentTypes();
    form.elements.namedItem("document_type").value = identityDocument.document_type;
  };

  document.querySelector("#residence-country").addEventListener("change", updateDocumentTypes);
  load();
}

function initializeCompliancePage(decisionForm) {
  const selectedLabel = document.querySelector("#selected-task-label");
  const result = document.querySelector("#decision-result");
  const failureMode = document.querySelector("#failure-mode");
  const failureState = document.querySelector("#failure-mode-state");

  document.body.addEventListener("click", (event) => {
    const button = event.target.closest(".select-task");
    if (!button) return;
    decisionForm.elements.namedItem("task_id").value = button.dataset.taskId;
    selectedLabel.textContent = `${button.dataset.applicant} · task ${button.dataset.taskId}`;
  });

  decisionForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!decisionForm.reportValidity()) return;
    const taskId = decisionForm.elements.namedItem("task_id").value;
    if (!taskId) {
      result.textContent = "Select a pending task first.";
      return;
    }
    result.textContent = "Recording decision…";
    try {
      const response = await fetch(`/compliance/tasks/${encodeURIComponent(taskId)}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          decision: decisionForm.elements.namedItem("decision").value,
          reason: decisionForm.elements.namedItem("reason").value,
        }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail || `Request failed (${response.status})`);
      result.textContent = `Decision recorded: ${body.decision.status}. Process ${body.id}.`;
      if (window.htmx) htmx.trigger("#compliance-tasks", "load");
      else if (window.refreshComplianceQueue) window.refreshComplianceQueue();
    } catch (error) {
      result.textContent = error.message;
    }
  });

  let failureModeSeq = 0;

  const refreshFailureMode = async () => {
    const seq = ++failureModeSeq;
    const response = await fetch("/demo/mock/failure-mode");
    const body = await response.json();
    if (seq !== failureModeSeq) return;
    if (!response.ok) throw new Error(body.detail || "Could not read mock settings");
    // Só sincroniza o select se ainda estiver no valor padrão/servidor
    if (failureMode.value === "none" || failureMode.value === body.failure_mode) {
      failureMode.value = body.failure_mode;
    }
    failureState.textContent = body.one_time_failures_remaining
      ? `${body.one_time_failures_remaining} one-time failure queued`
      : `Current mode: ${body.failure_mode}`;
  };

  document.querySelector("#save-failure-mode").addEventListener("click", async () => {
    const seq = ++failureModeSeq; // invalida GETs em andamento
    failureState.textContent = "Updating mock…";
    try {
      const response = await fetch("/demo/mock/failure-mode", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ failure_mode: failureMode.value }),
      });
      const body = await response.json();
      if (seq !== failureModeSeq) return;
      if (!response.ok) throw new Error(body.detail || "Could not update mock settings");
      failureState.textContent = body.one_time_failures_remaining
        ? "One HTTP 500 is queued; next Sydle request will retry."
        : `Current mode: ${body.failure_mode}`;
    } catch (error) {
      if (seq !== failureModeSeq) return;
      failureState.textContent = error.message;
    }
  });

  refreshFailureMode().catch((error) => {
    failureState.textContent = error.message;
  });
}