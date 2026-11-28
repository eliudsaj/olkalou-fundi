(() => {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const installButtons = [
    document.getElementById("install-app-header"),
    document.getElementById("install-app-footer"),
  ].filter(Boolean);
  const iosInstallTip = document.getElementById("ios-install-tip");
  let deferredInstallPrompt = null;
  const isStandalone =
    window.matchMedia?.("(display-mode: standalone)").matches || Boolean(navigator.standalone);

  async function recordPwaInstall() {
    try {
      if (window.localStorage.getItem("olkalou-pwa-install-recorded")) return;
      const response = await fetch("/api/analytics/pwa-install", {
        method: "POST",
        headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
        body: "{}",
      });
      if (!response.ok) throw new Error("Could not record the app install event.");
      window.localStorage.setItem("olkalou-pwa-install-recorded", "true");
    } catch (error) {
      console.error("PWA install analytics failed:", error);
    }
  }

  function hideInstallOptions() {
    installButtons.forEach((button) => {
      button.hidden = true;
    });
    if (iosInstallTip) iosInstallTip.hidden = true;
  }

  if (isStandalone) {
    hideInstallOptions();
    recordPwaInstall();
  } else if (iosInstallTip && /iphone|ipad|ipod/i.test(navigator.userAgent)) {
    iosInstallTip.hidden = false;
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
    installButtons.forEach((button) => {
      button.hidden = false;
    });
    if (iosInstallTip) iosInstallTip.hidden = true;
  });

  installButtons.forEach((button) => {
    button.addEventListener("click", async () => {
      if (!deferredInstallPrompt) return;
      try {
        await deferredInstallPrompt.prompt();
        const choice = await deferredInstallPrompt.userChoice;
        if (choice.outcome === "accepted") await recordPwaInstall();
      } catch (error) {
        console.error("Could not start app installation:", error);
      } finally {
        deferredInstallPrompt = null;
        hideInstallOptions();
      }
    });
  });

  window.addEventListener("appinstalled", recordPwaInstall);
  if ("serviceWorker" in navigator) {
    window.addEventListener("load", () => {
      navigator.serviceWorker.register("/sw.js").catch((error) => {
        console.error("Service worker registration failed:", error);
      });
    });
  }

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
  if (bookingForm?.dataset.preselectedCategory) {
    [...document.querySelectorAll(".category-card")]
      .find((card) => card.dataset.category === bookingForm.dataset.preselectedCategory)
      ?.click();
  }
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

  document.querySelectorAll("[data-copy-value]").forEach((button) => {
    button.addEventListener("click", async () => {
      const feedback = document.getElementById(button.dataset.copyStatus);
      if (!feedback) return;
      try {
        await navigator.clipboard.writeText(button.dataset.copyValue);
        feedback.textContent = "Copied";
      } catch (error) {
        feedback.textContent = "Copy unavailable";
      }
    });
  });

  document.querySelectorAll("[data-copy-target]").forEach((button) => {
    button.addEventListener("click", async () => {
      const caption = document.getElementById(button.dataset.copyTarget);
      const feedback = document.getElementById(button.dataset.copyStatus);
      if (!caption || !feedback) return;
      try {
        await navigator.clipboard.writeText(caption.textContent.trim());
        feedback.textContent = "Caption copied. Paste it into your post or group.";
      } catch (error) {
        feedback.textContent = "Copy is unavailable here. Select the caption above to copy it.";
      }
    });
  });

  const promoCanvas = document.getElementById("promo-flyer");
  const flyerStatus = document.getElementById("flyer-download-status");
  const flyerContext = promoCanvas?.getContext("2d");
  if (promoCanvas && flyerContext) {
    const drawFlyer = () => {
      const context = flyerContext;
      const domain = promoCanvas.dataset.domain || "olkalou-fundis.elysee.co.ke";
      context.fillStyle = "#f8f6ef";
      context.fillRect(0, 0, 1080, 1080);
      context.fillStyle = "#0d6b4c";
      context.fillRect(0, 0, 1080, 390);
      context.fillStyle = "#e9b64d";
      context.fillRect(0, 0, 1080, 18);

      context.beginPath();
      context.arc(540, 116, 55, 0, Math.PI * 2);
      context.fillStyle = "#f2bc50";
      context.fill();
      context.fillStyle = "#12422f";
      context.font = "800 34px Arial, sans-serif";
      context.textAlign = "center";
      context.fillText("OK", 540, 128);

      context.fillStyle = "#ffffff";
      context.font = "800 72px Arial, sans-serif";
      context.fillText("Ol Kalou", 540, 232);
      context.font = "800 31px Arial, sans-serif";
      context.fillText("FUNDI & SERVICES", 540, 284);
      context.fillStyle = "#f5d68e";
      context.font = "700 27px Arial, sans-serif";
      context.fillText("TRUSTED VTC ARTISANS NEAR YOU", 540, 342);

      context.fillStyle = "#203d30";
      context.font = "800 37px Arial, sans-serif";
      context.fillText("Skilled hands. Work done with care.", 540, 476);
      context.fillStyle = "#69776e";
      context.font = "500 27px Arial, sans-serif";
      context.fillText("Get connected with a local professional in minutes.", 540, 526);

      context.fillStyle = "#e8f3eb";
      context.fillRect(100, 570, 880, 165);
      context.fillStyle = "#176b4c";
      context.font = "800 28px Arial, sans-serif";
      context.fillText("PLUMBING  ·  ELECTRICAL & SOLAR  ·  WELDING", 540, 632);
      context.fillText("MECHANICS  ·  TAILORING  ·  FARM SUPPORT", 540, 683);

      context.fillStyle = "#6d7b72";
      context.font = "600 25px Arial, sans-serif";
      context.fillText("Post a job or join the local fundi network", 540, 795);
      context.fillStyle = "#084d38";
      context.fillRect(0, 835, 1080, 245);
      context.fillStyle = "#ffffff";
      context.font = "800 29px Arial, sans-serif";
      context.fillText("LOCAL SKILLS. TRUSTED CONNECTIONS.", 540, 902);
      context.fillStyle = "#f2bc50";
      context.font = "800 43px Arial, sans-serif";
      context.fillText(domain, 540, 976);
      context.fillStyle = "#d9e8dd";
      context.font = "600 23px Arial, sans-serif";
      context.fillText("OL KALOU  ·  NYANDARUA", 540, 1024);
    };

    drawFlyer();
    document.getElementById("download-promo-flyer")?.addEventListener("click", () => {
      promoCanvas.toBlob((blob) => {
        if (!blob) {
          flyerStatus.textContent = "The flyer could not be created. Please try again.";
          return;
        }
        const downloadUrl = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = downloadUrl;
        link.download = "ol-kalou-fundi-promo.png";
        document.body.append(link);
        link.click();
        link.remove();
        window.setTimeout(() => URL.revokeObjectURL(downloadUrl), 1000);
        flyerStatus.textContent = "Your 1080 × 1080 PNG flyer is downloading.";
      }, "image/png");
    });
  } else if (promoCanvas && flyerStatus) {
    flyerStatus.textContent = "Canvas is unavailable in this browser.";
  }

  loadLeads();
})();
