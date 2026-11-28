(() => {
  const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
  document.querySelectorAll("[data-ad-click]").forEach((link) => {
    link.addEventListener("click", () => {
      fetch(`/api/ad-click/${link.dataset.adClick}`, {
        method: "POST",
        headers: { "X-CSRFToken": csrfToken },
        keepalive: true,
      }).then((response) => {
        if (!response.ok) throw new Error("Could not record sponsor click.");
      }).catch((error) => {
        console.error("Sponsor click tracking failed:", error);
      });
    });
  });
  const installButtons = [
    document.getElementById("install-app-header"),
    document.getElementById("install-app-footer"),
  ].filter(Boolean);
  const iosInstallTip = document.getElementById("ios-install-tip");
  const installPromptCard = document.getElementById("install-prompt-card");
  const installPromptAction = document.getElementById("install-prompt-action");
  const installPromptInstructions = document.getElementById("install-prompt-instructions");
  const installPromptDismiss = document.getElementById("install-prompt-dismiss");
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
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
    if (installPromptCard) installPromptCard.hidden = true;
  }

  if (isStandalone) {
    hideInstallOptions();
    recordPwaInstall();
  } else if (iosInstallTip && isIos) {
    iosInstallTip.hidden = false;
  }

  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferredInstallPrompt = event;
    if (installPromptAction) installPromptAction.textContent = "Install App";
    if (installPromptInstructions) installPromptInstructions.hidden = true;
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

  installPromptDismiss?.addEventListener("click", () => {
    try {
      window.localStorage.setItem("kazipro-install-prompt-dismissed", "true");
    } catch (error) {
      console.error("Could not save install prompt preference:", error);
    }
    if (installPromptCard) installPromptCard.hidden = true;
  });
  installPromptAction?.addEventListener("click", async () => {
    if (deferredInstallPrompt) {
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
      return;
    }
    if (installPromptInstructions) {
      installPromptInstructions.textContent = isIos
        ? "On iPhone Safari, tap Share → Add to Home Screen."
        : "Open your browser menu and choose Install KaziPro or Add to Home Screen.";
      installPromptInstructions.hidden = false;
    }
  });
  window.setTimeout(() => {
    if (isStandalone || !installPromptCard) return;
    try {
      if (window.localStorage.getItem("kazipro-install-prompt-dismissed") === "true") return;
    } catch (error) {
      console.error("Could not read install prompt preference:", error);
    }
    installPromptCard.hidden = false;
    if (!deferredInstallPrompt && installPromptInstructions) {
      installPromptInstructions.textContent = isIos
        ? "On iPhone Safari, tap Share → Add to Home Screen."
        : "Tap here to try one-tap install, or use your browser menu → Install KaziPro / Add to Home Screen.";
      installPromptInstructions.hidden = false;
      if (installPromptAction) {
        installPromptAction.textContent = isIos ? "How to install" : "Install / Add to Home Screen";
      }
    }
  }, 2000);

  window.addEventListener("appinstalled", () => {
    recordPwaInstall();
    hideInstallOptions();
  });
  if ("serviceWorker" in navigator) {
    navigator.serviceWorker.register("/sw.js").catch((error) => {
      console.error("Service worker registration failed:", error);
    });
  }

  const supportPanel = document.getElementById("support-chat-panel");
  const supportToggle = document.getElementById("support-chat-toggle");
  const adminWhatsAppPhone = (document.body.dataset.adminWhatsappPhone || "254729576473").replace(/\D/g, "");
  const sendSupportMessage = (message) => {
    const text = message.trim();
    if (!text) return;
    const url = `https://wa.me/${adminWhatsAppPhone}?text=${encodeURIComponent(text)}`;
    window.open(url, "_blank", "noopener,noreferrer");
  };
  supportToggle?.addEventListener("click", () => {
    const open = supportPanel?.hidden ?? true;
    if (supportPanel) supportPanel.hidden = !open;
    supportToggle.setAttribute("aria-expanded", String(open));
  });
  document.getElementById("support-chat-close")?.addEventListener("click", () => {
    if (supportPanel) supportPanel.hidden = true;
    supportToggle?.setAttribute("aria-expanded", "false");
  });
  document.querySelectorAll("[data-support-message]").forEach((button) => {
    button.addEventListener("click", () => sendSupportMessage(button.dataset.supportMessage || ""));
  });
  document.getElementById("support-custom-send")?.addEventListener("click", () => {
    sendSupportMessage(document.getElementById("support-custom-message")?.value || "");
  });

  const notificationBanner = document.querySelector("[data-local-notification-title]");
  if (notificationBanner) {
    if ("Notification" in window && Notification.permission === "granted") {
      try {
        new Notification(notificationBanner.dataset.localNotificationTitle, {
          body: notificationBanner.dataset.localNotificationBody || "",
          icon: "/static/icons/app-icon-192.png",
        });
      } catch (error) {
        console.error("Could not show request confirmation notification:", error);
      }
    }
    try {
      window.localStorage.removeItem("kazipro-followup-draft");
    } catch (error) {
      console.error("Could not clear the saved follow-up reminder:", error);
    }
  }

  const adminAlertsButton = document.getElementById("enable-admin-alerts");
  const adminAlertsStatus = document.getElementById("admin-alert-status");
  if (adminAlertsButton) {
    if (!("Notification" in window)) {
      adminAlertsButton.disabled = true;
      if (adminAlertsStatus) adminAlertsStatus.textContent = "This browser does not support notifications.";
    } else {
      adminAlertsButton.addEventListener("click", async () => {
        adminAlertsButton.disabled = true;
        try {
          const permission = Notification.permission === "granted"
            ? "granted"
            : Notification.permission === "denied"
              ? "denied"
              : await Notification.requestPermission();
          if (adminAlertsStatus) {
            adminAlertsStatus.textContent = permission === "granted"
              ? "Job and lead notifications are enabled for this browser."
              : "Allow notifications in your browser settings to receive alerts.";
          }
          if (permission === "granted") {
            try {
              window.localStorage.setItem("kazipro-admin-alerts-enabled", "true");
            } catch (error) {
              console.error("Could not save admin alert preference:", error);
            }
          }
        } catch (error) {
          console.error("Could not enable admin notifications:", error);
          if (adminAlertsStatus) adminAlertsStatus.textContent = "Notifications could not be enabled.";
        } finally {
          adminAlertsButton.disabled = false;
        }
      });
    }
  }

  const exitReminder = document.getElementById("exit-reminder");
  const closeExitReminder = document.getElementById("exit-reminder-close");
  const exitReminderBooking = document.getElementById("exit-reminder-booking");
  const exitReminderRegistration = document.getElementById("exit-reminder-registration");
  const exitReminderStorageKey = "kazipro-exit-reminder-shown";
  const followupDraftKey = "kazipro-followup-draft";
  const submittedFormKey = "kazipro-form-submitted";
  const safeStorageGet = (storage, key) => {
    try {
      return storage.getItem(key);
    } catch (error) {
      console.error("Could not read browser reminder settings:", error);
      return null;
    }
  };
  const safeStorageSet = (storage, key, value) => {
    try {
      storage.setItem(key, value);
    } catch (error) {
      console.error("Could not save browser reminder settings:", error);
    }
  };
  const safeStorageRemove = (storage, key) => {
    try {
      storage.removeItem(key);
    } catch (error) {
      console.error("Could not clear browser reminder settings:", error);
    }
  };
  let exitReminderShown = false;
  const hasSubmittedForm = () => safeStorageGet(window.sessionStorage, submittedFormKey) === "true";
  const exitReminderEligible = () =>
    !hasSubmittedForm() &&
    safeStorageGet(window.sessionStorage, exitReminderStorageKey) !== "true" &&
    window.location.pathname !== "/admin";
  const showExitReminder = () => {
    if (
      exitReminderShown ||
      !exitReminder ||
      !exitReminderEligible()
    ) return;
    exitReminderShown = true;
    safeStorageSet(window.sessionStorage, exitReminderStorageKey, "true");
    exitReminder.hidden = false;
    closeExitReminder?.focus();
  };
  const hideExitReminder = () => {
    if (exitReminder) exitReminder.hidden = true;
  };
  exitReminderBooking?.addEventListener("click", () => {
    safeStorageSet(window.localStorage, followupDraftKey, "booking");
  });
  exitReminderRegistration?.addEventListener("click", () => {
    safeStorageSet(window.localStorage, followupDraftKey, "registration");
  });
  closeExitReminder?.addEventListener("click", hideExitReminder);
  exitReminder?.addEventListener("click", (event) => {
    if (event.target === exitReminder) hideExitReminder();
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") hideExitReminder();
  });
  if (!isStandalone && exitReminderEligible() && window.matchMedia?.("(pointer: fine)").matches) {
    document.addEventListener("mouseout", (event) => {
      if (event.clientY <= 10 && !event.relatedTarget) showExitReminder();
    });
  }
  if (!isStandalone && exitReminderEligible() && window.matchMedia?.("(pointer: coarse)").matches) {
    let mobileHistoryGuardActive = false;
    const installMobileHistoryGuard = () => {
      if (mobileHistoryGuardActive || exitReminderShown || !exitReminderEligible()) return;
      try {
        window.history.pushState({ kaziproGuard: true }, "");
        mobileHistoryGuardActive = true;
      } catch (error) {
        console.error("Could not install mobile exit guard:", error);
      }
    };
    ["pointerdown", "touchstart", "keydown", "scroll"].forEach((eventName) => {
      window.addEventListener(eventName, installMobileHistoryGuard, {
        once: true,
        passive: true,
      });
    });

    window.addEventListener("popstate", () => {
      if (!mobileHistoryGuardActive || exitReminderShown || !exitReminderEligible()) return;
      try {
        window.history.pushState({ kaziproGuard: true }, "");
      } catch (error) {
        console.error("Could not restore mobile exit guard:", error);
      }
      showExitReminder();
    });

    let pageWasHidden = false;
    document.addEventListener("visibilitychange", () => {
      if (document.visibilityState === "hidden") {
        pageWasHidden = true;
      } else if (pageWasHidden) {
        pageWasHidden = false;
        showExitReminder();
      }
    });

    let previousScrollY = window.scrollY;
    let previousScrollTime = performance.now();
    let hasScrolledDown = previousScrollY > 160;
    window.addEventListener(
      "scroll",
      () => {
        const currentScrollY = window.scrollY;
        const currentTime = performance.now();
        const upwardDistance = previousScrollY - currentScrollY;
        const elapsed = currentTime - previousScrollTime;
        if (currentScrollY > 160) hasScrolledDown = true;
        if (
          hasScrolledDown &&
          previousScrollY > 120 &&
          currentScrollY <= 120 &&
          upwardDistance >= 50 &&
          elapsed <= 300
        ) {
          showExitReminder();
        }
        previousScrollY = currentScrollY;
        previousScrollTime = currentTime;
      },
      { passive: true },
    );
  }
  document.querySelectorAll("#booking-form, .callback-form, #fundi-register-form").forEach((form) => {
    form.addEventListener("submit", () => {
      safeStorageSet(window.sessionStorage, submittedFormKey, "true");
      hideExitReminder();
    });
  });

  const welcomeBackBar = document.getElementById("welcome-back-bar");
  if (document.getElementById("lead-board")) {
    safeStorageRemove(window.localStorage, followupDraftKey);
  }
  if (window.location.pathname === "/" && welcomeBackBar) {
    const draftType = safeStorageGet(window.localStorage, followupDraftKey);
    if (draftType) {
      const welcomeCopy = document.getElementById("welcome-back-copy");
      const welcomeAction = document.getElementById("welcome-back-action");
      if (draftType === "registration") {
        welcomeCopy.textContent = "Welcome back! Finish creating your KaziPro artisan profile and claim your trial credits.";
        welcomeAction.textContent = "Finish Artisan Registration";
        welcomeAction.href = "/fundis";
      } else {
        welcomeCopy.textContent = "Welcome back! Finish your booking or request a free callback from a local artisan.";
        welcomeAction.textContent = "Continue Booking";
        welcomeAction.href = "/#booking-form";
      }
      welcomeBackBar.hidden = false;
      document.getElementById("welcome-back-dismiss")?.addEventListener("click", () => {
        safeStorageRemove(window.localStorage, followupDraftKey);
        welcomeBackBar.hidden = true;
      });
    }
  }

  let selectedLeadId = null;
  let selectedTrade = "";
  const board = document.getElementById("lead-board");
  const jobAlertsButton = document.getElementById("enable-job-alerts");
  const jobAlertsStatus = document.getElementById("job-alert-status");
  const fundiId = board?.dataset.fundiId;
  const jobAlertsEnabledKey = fundiId ? `kazipro-job-alerts:${fundiId}:enabled` : "";
  const jobAlertsSeenKey = fundiId ? `kazipro-job-alerts:${fundiId}:seen` : "";
  let checkingJobAlerts = false;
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

  function jobAlertsEnabled() {
    try {
      return Boolean(jobAlertsEnabledKey) &&
        window.localStorage.getItem(jobAlertsEnabledKey) === "true";
    } catch (error) {
      console.error("Could not read browser job alert settings:", error);
      return false;
    }
  }

  function updateJobAlertsButton() {
    if (!jobAlertsButton) return;
    jobAlertsButton.textContent = jobAlertsEnabled()
      ? "Disable Job & Lead Alerts"
      : "Enable Job & Lead Alerts";
  }

  async function checkForNewJobAlerts(notifyExisting = false) {
    if (
      !jobAlertsEnabled() ||
      !("Notification" in window) ||
      Notification.permission !== "granted" ||
      !("serviceWorker" in navigator) ||
      checkingJobAlerts
    ) {
      return;
    }
    checkingJobAlerts = true;
    try {
      const response = await fetch("/api/leads?alerts=1");
      const data = await response.json();
      if (!response.ok) throw new Error(data.error || "Could not check for new jobs.");
      const jobs = data.leads || [];
      const previousRaw = window.localStorage.getItem(jobAlertsSeenKey);
      const previous = new Set(previousRaw ? JSON.parse(previousRaw) : []);
      const newJobs = previousRaw === null && notifyExisting
        ? jobs
        : jobs.filter((job) => !previous.has(String(job.id)));
      jobs.forEach((job) => previous.add(String(job.id)));
      if (newJobs.length) {
        const details = newJobs
          .slice(0, 3)
          .map((job) => `${job.category} · ${job.area}`)
          .join("\n");
        const extraJobs = newJobs.length > 3 ? `\n+ ${newJobs.length - 3} more` : "";
        const registration = await navigator.serviceWorker.ready;
        await registration.showNotification(
          newJobs.length === 1 ? "New KaziPro job near you" : `${newJobs.length} new KaziPro jobs`,
          {
            body: `${details}${extraJobs}`,
            icon: "/static/icons/app-icon-192.png",
            badge: "/static/icons/app-icon-192.png",
            tag: "kazipro-matching-jobs",
            data: { url: "/fundis" },
          },
        );
        if (jobAlertsStatus) {
          jobAlertsStatus.textContent = `${newJobs.length} new matching job${newJobs.length === 1 ? "" : "s"} found.`;
        }
      } else if (jobAlertsStatus) {
        jobAlertsStatus.textContent = "Browser alerts are on. New matching jobs are checked while this portal is open.";
      }
      window.localStorage.setItem(jobAlertsSeenKey, JSON.stringify([...previous].slice(-500)));
    } catch (error) {
      console.error("Browser job alert check failed:", error);
      if (jobAlertsStatus) jobAlertsStatus.textContent = "Could not check job alerts. Try refreshing the portal.";
    } finally {
      checkingJobAlerts = false;
    }
  }

  if (jobAlertsButton) {
    if (!("Notification" in window) || !("serviceWorker" in navigator)) {
      jobAlertsButton.disabled = true;
      if (jobAlertsStatus) jobAlertsStatus.textContent = "This browser does not support local job notifications.";
    } else {
      updateJobAlertsButton();
      jobAlertsButton.addEventListener("click", async () => {
        if (jobAlertsEnabled()) {
          try {
            window.localStorage.removeItem(jobAlertsEnabledKey);
            jobAlertsButton.textContent = "Enable Job & Lead Alerts";
            if (jobAlertsStatus) jobAlertsStatus.textContent = "Browser job alerts are disabled.";
          } catch (error) {
            console.error("Could not disable browser job alerts:", error);
          }
          return;
        }
        jobAlertsButton.disabled = true;
        try {
          if (Notification.permission === "denied") {
            if (jobAlertsStatus) jobAlertsStatus.textContent = "Notifications are blocked for this site. Allow them in your browser settings first.";
            return;
          }
          const permission = Notification.permission === "granted"
            ? "granted"
            : await Notification.requestPermission();
          if (permission !== "granted") {
            if (jobAlertsStatus) jobAlertsStatus.textContent = "Allow notifications in your browser settings to receive job alerts.";
            return;
          }
          window.localStorage.setItem(jobAlertsEnabledKey, "true");
          updateJobAlertsButton();
          if (jobAlertsStatus) jobAlertsStatus.textContent = "Browser alerts are on. Checking for matching jobs...";
          await checkForNewJobAlerts(true);
        } catch (error) {
          console.error("Could not enable browser job alerts:", error);
          if (jobAlertsStatus) jobAlertsStatus.textContent = "Browser job alerts could not be enabled.";
        } finally {
          jobAlertsButton.disabled = false;
        }
      });
      if (jobAlertsEnabled()) checkForNewJobAlerts();
      window.setInterval(() => {
        if (document.visibilityState === "visible") checkForNewJobAlerts();
      }, 60_000);
      document.addEventListener("visibilitychange", () => {
        if (document.visibilityState === "visible") checkForNewJobAlerts();
      });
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
      const domain = promoCanvas.dataset.domain || "https://kazipro.elysee.co.ke";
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
      context.fillText("KP", 540, 128);

      context.fillStyle = "#ffffff";
      context.font = "800 72px Arial, sans-serif";
      context.fillText("KaziPro", 540, 232);
      context.font = "800 27px Arial, sans-serif";
      context.fillText("OL KALOU & NYANDARUA", 540, 284);
      context.fillStyle = "#f5d68e";
      context.font = "700 25px Arial, sans-serif";
      context.fillText("CERTIFIED VTC & SITE-TRAINED ARTISANS", 540, 342, 980);

      context.fillStyle = "#203d30";
      context.font = "800 37px Arial, sans-serif";
      context.fillText("Trusted local skills. Work done with care.", 540, 476);
      context.fillStyle = "#69776e";
      context.font = "500 27px Arial, sans-serif";
      context.fillText("VTC graduates · NITA technicians · Hands-on artisans", 540, 526, 980);

      context.fillStyle = "#e8f3eb";
      context.fillRect(100, 570, 880, 165);
      context.fillStyle = "#176b4c";
      context.font = "800 28px Arial, sans-serif";
      context.fillText("PLUMBING  ·  ELECTRICAL & SOLAR  ·  WELDING", 540, 632);
      context.fillText("MECHANICS  ·  TAILORING  ·  FARM SUPPORT", 540, 683);

      context.fillStyle = "#6d7b72";
      context.font = "600 25px Arial, sans-serif";
      context.fillText("Ol Kalou Town · Rurii · Passenga · Gichungo · Captain", 540, 785, 980);
      context.fillText("Kaimbaga · Mirangine · Engineer · Nyahururu", 540, 823, 980);
      context.fillStyle = "#084d38";
      context.fillRect(0, 850, 1080, 230);
      context.fillStyle = "#ffffff";
      context.font = "800 29px Arial, sans-serif";
      context.fillText("NEED A TRUSTED ARTISAN? BOOK ON KAZIPRO", 540, 915, 980);
      context.fillStyle = "#f2bc50";
      context.font = "800 43px Arial, sans-serif";
      context.fillText(domain, 540, 982);
      context.fillStyle = "#d9e8dd";
      context.font = "600 23px Arial, sans-serif";
      context.fillText("OL KALOU & NYANDARUA · LOCAL ARTISANS", 540, 1035, 980);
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
        link.download = "kazipro-promo.png";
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
