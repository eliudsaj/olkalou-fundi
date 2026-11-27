(() => {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
  let selectedLeadId = null;
  let selectedTrade = "";
  const board = document.getElementById("lead-board");
  const modal = document.getElementById("unlock-modal");
  const creditCount = document.getElementById("credit-count");

  document.querySelectorAll("[data-demo-login]").forEach((button) => {
    button.addEventListener("click", () => {
      const form = document.getElementById(
        button.dataset.demoLogin === "admin" ? "admin-login-form" : "fundi-login-form",
      );
      if (!form) return;
      if (button.dataset.demoLogin === "admin") {
        form.elements.password.value = "admin1234";
        form.elements.demo_login.value = "true";
      } else {
        form.elements.phone.value = "0700000000";
        form.elements.pin.value = "1234";
      }
      form.requestSubmit();
    });
  });

  async function postJson(url, payload) {
    const response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
      body: JSON.stringify(payload),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");
    return data;
  }

  function showUnlockError(message) {
    const error = document.getElementById("unlock-error");
    if (!error) return;
    error.textContent = message;
    error.classList.remove("hidden");
  }

  function makeLeadCard(lead) {
    const card = document.createElement("article");
    card.className = "lead-card";
    const heading = document.createElement("div");
    heading.className = "flex items-start justify-between gap-3";
    const category = document.createElement("span");
    category.className = "category-badge";
    category.textContent = lead.category;
    const urgency = document.createElement("span");
    urgency.className = `urgency-badge ${lead.urgency.startsWith("Emergency") ? "urgent" : ""}`;
    urgency.textContent = lead.urgency;
    heading.append(category, urgency);

    const meta = document.createElement("p");
    meta.className = "lead-meta";
    meta.textContent = `${lead.sub_service ? `${lead.sub_service} · ` : ""}${lead.area} · ${new Date(lead.created_at).toLocaleString("en-KE", { dateStyle: "medium", timeStyle: "short" })}`;
    const description = document.createElement("p");
    description.className = "lead-description";
    description.textContent = lead.description;
    const bottom = document.createElement("div");
    bottom.className = "lead-bottom";
    const spots = document.createElement("span");
    spots.className = "spots";
    spots.textContent = lead.spots_left ? `${lead.spots_left} of 3 spots left` : "No spots left";
    const actions = document.createElement("div");

    if (lead.unlocked) {
      actions.className = "unlocked-actions";
      const phone = lead.customer_phone;
      const call = document.createElement("a");
      call.className = "button button-primary";
      call.href = `tel:${phone}`;
      call.textContent = "Call now";
      const whatsapp = document.createElement("a");
      whatsapp.className = "button button-whatsapp";
      whatsapp.href = `https://wa.me/254${phone.slice(1)}`;
      whatsapp.target = "_blank";
      whatsapp.rel = "noopener noreferrer";
      whatsapp.textContent = "WhatsApp";
      const number = document.createElement("strong");
      number.className = "unlocked-number";
      number.textContent = phone;
      actions.append(number, call, whatsapp);
    } else {
      const masked = document.createElement("span");
      masked.className = "masked-phone";
      masked.textContent = lead.customer_phone;
      const button = document.createElement("button");
      button.className = "button button-dark";
      button.type = "button";
      button.textContent = "Unlock · KES 100";
      button.disabled = !lead.can_unlock || lead.spots_left < 1;
      button.addEventListener("click", () => openUnlockModal(lead.id));
      actions.className = "locked-actions";
      actions.append(masked, button);
    }
    bottom.append(spots, actions);
    card.append(heading, meta, description, bottom);
    return card;
  }

  async function loadLeads() {
    if (!board) return;
    const params = new URLSearchParams();
    const area = document.getElementById("filter-area")?.value;
    if (selectedTrade) params.set("category", selectedTrade);
    if (area) params.set("area", area);
    const error = document.getElementById("lead-error");
    const empty = document.getElementById("lead-empty");
    error.classList.add("hidden");
    board.replaceChildren();
    try {
      const response = await fetch(`/api/leads?${params.toString()}`);
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not load jobs.");
      if (creditCount) creditCount.textContent = data.credits;
      document.getElementById("lead-count").textContent = `${data.leads.length} ${data.leads.length === 1 ? "job" : "jobs"}`;
      empty.classList.toggle("hidden", data.leads.length > 0);
      data.leads.forEach((lead) => board.append(makeLeadCard(lead)));
    } catch (exception) {
      error.textContent = exception.message;
      error.classList.remove("hidden");
    }
  }

  function openUnlockModal(leadId) {
    selectedLeadId = leadId;
    document.getElementById("unlock-error").classList.add("hidden");
    modal.classList.remove("hidden");
    document.getElementById("use-credit")?.focus();
  }

  function closeUnlockModal() {
    modal?.classList.add("hidden");
    selectedLeadId = null;
  }

  document.getElementById("apply-filters")?.addEventListener("click", loadLeads);
  document.getElementById("filter-area")?.addEventListener("change", loadLeads);
  document.getElementById("modal-close")?.addEventListener("click", closeUnlockModal);
  modal?.addEventListener("click", (event) => {
    if (event.target === modal) closeUnlockModal();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") closeUnlockModal();
  });

  document.getElementById("use-credit")?.addEventListener("click", async (event) => {
    const button = event.currentTarget;
    button.disabled = true;
    try {
      await postJson(`/api/leads/${selectedLeadId}/unlock`, {});
      closeUnlockModal();
      await loadLeads();
    } catch (exception) {
      showUnlockError(exception.message);
    } finally {
      button.disabled = false;
    }
  });

  async function startPayment(simulate) {
    const phone = document.getElementById("mpesa-phone").value.trim();
    const button = document.getElementById(simulate ? "simulate-payment" : "pay-button");
    if (!simulate && !/^(07|01)\d{8}$/.test(phone)) {
      showUnlockError("Enter a valid Kenyan M-Pesa number, such as 0712 345 678.");
      return;
    }
    button.disabled = true;
    try {
      const result = await postJson("/api/pay/stk-push", {
        lead_id: selectedLeadId,
        mpesa_phone: phone,
        simulate,
      });
      if (!simulate) {
        showUnlockError(result.message || "Check your phone for the M-Pesa prompt.");
        document.getElementById("unlock-error").classList.remove("notice-error");
        document.getElementById("unlock-error").classList.add("notice-success");
        window.setTimeout(async () => {
          closeUnlockModal();
          await loadLeads();
        }, 5000);
      } else {
        closeUnlockModal();
        await loadLeads();
      }
    } catch (exception) {
      showUnlockError(exception.message);
    } finally {
      button.disabled = false;
    }
  }

  document.getElementById("pay-button")?.addEventListener("click", () => startPayment(false));
  document.getElementById("simulate-payment")?.addEventListener("click", () => startPayment(true));
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) event.preventDefault();
    });
  });

  const bookingForm = document.getElementById("booking-form");
  const selectedCategory = document.getElementById("selected-category");
  const subService = document.getElementById("sub-service");
  const categoryError = document.getElementById("category-error");
  document.querySelectorAll(".category-card").forEach((card) => {
    card.addEventListener("click", () => {
      document.querySelectorAll(".category-card").forEach((item) => {
        item.classList.remove("selected");
        item.setAttribute("aria-pressed", "false");
      });
      card.classList.add("selected");
      card.setAttribute("aria-pressed", "true");
      selectedCategory.value = card.dataset.category;
      categoryError?.classList.add("hidden");
      subService.replaceChildren(new Option("Choose a specific service", ""));
      card.dataset.subservices.split("|").forEach((service) => {
        subService.add(new Option(service, service));
      });
      subService.disabled = false;
    });
  });
  bookingForm?.addEventListener("submit", (event) => {
    if (!selectedCategory.value) {
      event.preventDefault();
      categoryError?.classList.remove("hidden");
      document.querySelector(".category-card")?.focus();
    }
  });

  document.querySelectorAll(".trade-pill").forEach((pill) => {
    pill.addEventListener("click", () => {
      selectedTrade = pill.dataset.category || "";
      document.querySelectorAll(".trade-pill").forEach((item) => item.classList.remove("active"));
      pill.classList.add("active");
      loadLeads();
    });
  });

  const shareText = document.getElementById("share-text");
  const shareMessage = shareText?.value || "";
  const encodedShareMessage = encodeURIComponent(shareMessage);
  const whatsappShare = document.getElementById("share-whatsapp");
  const smsShare = document.getElementById("share-sms");
  if (whatsappShare) whatsappShare.href = `https://wa.me/?text=${encodedShareMessage}`;
  if (smsShare) smsShare.href = `sms:?body=${encodedShareMessage}`;
  document.getElementById("copy-share")?.addEventListener("click", async () => {
    const feedback = document.getElementById("share-feedback");
    try {
      await navigator.clipboard.writeText(shareMessage);
      feedback.textContent = "Profile message copied. Share it with your neighbours.";
    } catch (error) {
      feedback.textContent = "Copy is unavailable here. Select and copy the message above.";
    }
  });

  loadLeads();
})();
