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
  const navInstallButton = document.getElementById("nav-install-btn");
  const installButtons = [document.getElementById("install-app-footer")].filter(Boolean);
  const iosInstallTip = document.getElementById("ios-install-tip");
  const installPromptCard = document.getElementById("install-prompt-card");
  const installPromptAction = document.getElementById("install-prompt-action");
  const installPromptInstructions = document.getElementById("install-prompt-instructions");
  const installPromptDismiss = document.getElementById("install-prompt-dismiss");
  const installGuideDialog = document.getElementById("install-guide-dialog");
  const isIos = /iphone|ipad|ipod/i.test(navigator.userAgent);
  const installSessionKey = "kazipro-install-prompt-hidden-session";
  const installDismissedKey = "kazipro-install-prompt-dismissed-at";
  const installDismissalDuration = 7 * 24 * 60 * 60 * 1000;
  let deferredInstallPrompt = null;
  let installAutoHideTimer = null;
  let installInstructionsTimer = null;
  let installFadeTimer = null;
  const standaloneDisplayMode = window.matchMedia?.("(display-mode: standalone)");
  const isStandalone =
    standaloneDisplayMode?.matches ||
    window.navigator.standalone === true;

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

  function canShowInstallCard() {
    try {
      if (window.sessionStorage.getItem(installSessionKey) === "true") return false;
      const dismissedAt = Number(window.localStorage.getItem(installDismissedKey));
      if (dismissedAt && Date.now() - dismissedAt < installDismissalDuration) return false;
      if (dismissedAt) window.localStorage.removeItem(installDismissedKey);
    } catch (error) {
      console.error("Could not read install prompt preferences:", error);
    }
    return true;
  }

  function markInstallPromptHidden(dismissed = false) {
    try {
      window.sessionStorage.setItem(installSessionKey, "true");
      if (dismissed) {
        window.localStorage.setItem(installDismissedKey, String(Date.now()));
      }
    } catch (error) {
      console.error("Could not save install prompt preferences:", error);
    }
  }

  function hideInstallCard({ dismissed = false, installed = false } = {}) {
    window.clearTimeout(installAutoHideTimer);
    window.clearTimeout(installInstructionsTimer);
    markInstallPromptHidden(dismissed || installed);
    if (installPromptCard && !installPromptCard.hidden) {
      installPromptCard.classList.add("is-hiding");
      installPromptCard.setAttribute("aria-hidden", "true");
      window.clearTimeout(installFadeTimer);
      installFadeTimer = window.setTimeout(() => {
        installPromptCard.hidden = true;
        installPromptCard.classList.remove("is-hiding");
      }, 220);
    } else if (installPromptCard) {
      installPromptCard.hidden = true;
    }
    installButtons.forEach((button) => {
      button.hidden = true;
    });
    if (iosInstallTip) iosInstallTip.hidden = true;
  }

  function showInstallCard() {
    if (!installPromptCard || !canShowInstallCard()) return;
    window.clearTimeout(installAutoHideTimer);
    window.clearTimeout(installFadeTimer);
    installPromptCard.hidden = false;
    installPromptCard.classList.remove("is-hiding");
    installPromptCard.setAttribute("aria-hidden", "false");
    installAutoHideTimer = window.setTimeout(() => hideInstallCard(), 10_000);
  }

  function syncNavInstallVisibility() {
    if (navInstallButton) {
      navInstallButton.hidden =
        standaloneDisplayMode?.matches || window.navigator.standalone === true;
    }
  }

  async function triggerInstallPrompt(source = "popup") {
    if (!deferredInstallPrompt && source === "header") {
      if (installGuideDialog) {
        if (typeof installGuideDialog.showModal === "function") {
          installGuideDialog.showModal();
        } else {
          installGuideDialog.setAttribute("open", "");
        }
      }
      return;
    }

    window.clearTimeout(installAutoHideTimer);
    if (!deferredInstallPrompt) {
      if (installPromptInstructions) {
        installPromptInstructions.textContent = isIos
          ? "Tap Share → Add to Home Screen."
          : "Tap browser menu (⋮ or Share) → Add to Home Screen.";
        installPromptInstructions.hidden = false;
      }
      window.clearTimeout(installInstructionsTimer);
      installInstructionsTimer = window.setTimeout(() => hideInstallCard(), 5_000);
      return;
    }

    const promptEvent = deferredInstallPrompt;
    deferredInstallPrompt = null;
    try {
      await promptEvent.prompt();
      const choice = await promptEvent.userChoice;
      if (choice.outcome === "accepted") await recordPwaInstall();
    } catch (error) {
      console.error("Could not start app installation:", error);
    } finally {
      hideInstallCard({ dismissed: true });
    }
  }

  syncNavInstallVisibility();
  if (isStandalone) {
    hideInstallCard({ installed: true });
    recordPwaInstall();
  } else if (canShowInstallCard()) {
    if (installPromptInstructions) {
      installPromptInstructions.textContent = isIos
        ? "Tap Share → Add to Home Screen."
        : "Tap Install App to add KaziPro to your home screen.";
      installPromptInstructions.hidden = false;
    }
    showInstallCard();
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
    if (!isStandalone && canShowInstallCard()) showInstallCard();
  });

  installButtons.forEach((button) => {
    button.addEventListener("click", () => triggerInstallPrompt());
  });

  navInstallButton?.addEventListener("click", () => triggerInstallPrompt("header"));
  if (standaloneDisplayMode?.addEventListener) {
    standaloneDisplayMode.addEventListener("change", syncNavInstallVisibility);
  } else {
    standaloneDisplayMode?.addListener?.(syncNavInstallVisibility);
  }
  installPromptDismiss?.addEventListener("click", () => {
    hideInstallCard({ dismissed: true });
  });
  installPromptAction?.addEventListener("click", () => triggerInstallPrompt());
  window.addEventListener("appinstalled", () => {
    recordPwaInstall();
    syncNavInstallVisibility();
    hideInstallCard({ installed: true });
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

  const localServiceAreas = [
    "Ol Kalou Town",
    "Rurii",
    "Passenga",
    "Gichungo",
    "Captain",
    "Kaimbaga",
    "Mirangine",
    "Engineer",
    "Nyahururu",
  ];
  const normalizePlace = (value) => (value || "").toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
  const updateLocationStatus = (element, message) => {
    if (element) element.textContent = message;
  };
  const resetLocationButton = (button, originalText) => {
    button.disabled = false;
    button.textContent = originalText;
  };
  const bookingAreaInput = document.getElementById("booking-area");
  const bookingMapStatus = document.getElementById("booking-map-status");
  let bookingMap = null;
  let bookingPin = null;

  function labelForCoordinates(result, latitude, longitude) {
    const address = result.address || {};
    const addressText = normalizePlace([
      result.display_name,
      address.neighbourhood,
      address.suburb,
      address.village,
      address.hamlet,
      address.town,
      address.city,
      address.county,
      address.state_district,
    ].filter(Boolean).join(" "));
    const localArea = addressText.includes("ol kalou")
      ? "Ol Kalou Town"
      : localServiceAreas.find((area) => addressText.includes(normalizePlace(area)));
    const place = [
      address.village,
      address.town,
      address.city,
      address.suburb,
      address.hamlet,
      address.neighbourhood,
      address.county,
      address.state_district,
    ].find(Boolean);
    const county = address.county || address.state;
    const placeAndCounty = [place, county].filter((value, index, list) => (
      value && list.findIndex((entry) => normalizePlace(entry) === normalizePlace(value)) === index
    )).join(", ");
    return {
      value: localArea || placeAndCounty || `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`,
      localArea,
    };
  }

  async function reverseGeocodeCoordinates(latitude, longitude) {
    const query = new URLSearchParams({
      format: "jsonv2",
      lat: String(latitude),
      lon: String(longitude),
      zoom: "16",
      addressdetails: "1",
    });
    const response = await fetch(`https://nominatim.openstreetmap.org/reverse?${query}`, {
      headers: { "Accept-Language": "en" },
    });
    if (!response.ok) throw new Error("Reverse geocoding request failed.");
    return labelForCoordinates(await response.json(), latitude, longitude);
  }

  function setBookingPin(latitude, longitude, label = "Selected location") {
    if (!bookingMap || !window.L) return;
    const position = [latitude, longitude];
    if (!bookingPin) {
      bookingPin = window.L.marker(position, { draggable: true, title: "Your job location" })
        .addTo(bookingMap);
      bookingPin.on("dragend", () => {
        const point = bookingPin.getLatLng();
        void resolveBookingPin(point.lat, point.lng);
      });
    } else {
      bookingPin.setLatLng(position);
    }
    bookingPin.bindPopup(label);
  }

  async function resolveBookingPin(latitude, longitude) {
    setBookingPin(latitude, longitude, "Looking up this location…");
    if (bookingMapStatus) bookingMapStatus.textContent = "Looking up the selected location…";
    if (!bookingAreaInput) return;
    try {
      const location = await reverseGeocodeCoordinates(latitude, longitude);
      bookingAreaInput.value = location.value;
      bookingAreaInput.dispatchEvent(new Event("input", { bubbles: true }));
      bookingAreaInput.dispatchEvent(new Event("change", { bubbles: true }));
      setBookingPin(
        latitude,
        longitude,
        `${location.value}${location.localArea ? "" : " (approximate)"}`,
      );
      if (bookingMapStatus) {
        bookingMapStatus.textContent = location.localArea
          ? `Selected ${location.localArea}. You can edit the location above.`
          : "Location added from OpenStreetMap. Please confirm or edit the town / ward above.";
      }
    } catch (error) {
      console.error("Could not reverse-geocode selected map pin:", error);
      const coordinates = `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`;
      bookingAreaInput.value = coordinates;
      bookingAreaInput.dispatchEvent(new Event("input", { bubbles: true }));
      bookingAreaInput.dispatchEvent(new Event("change", { bubbles: true }));
      setBookingPin(latitude, longitude, coordinates);
      if (bookingMapStatus) {
        bookingMapStatus.textContent = "Address lookup failed; coordinates added. Enter the nearest town or ward if known.";
      }
    }
  }

  const mapElement = document.getElementById("kazipro-map");
  if (mapElement) {
    if (window.L) {
      const mapCenter = [-0.2714, 36.3788];
      bookingMap = window.L.map(mapElement, { scrollWheelZoom: false }).setView(mapCenter, 12);
      window.L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>',
      }).addTo(bookingMap);

      const wardMarkers = [
        ["Ol Kalou Town", -0.2714, 36.3788],
        ["Rurii", -0.3140, 36.4010],
        ["Passenga", -0.2310, 36.3510],
        ["Gichungo", -0.2110, 36.4050],
        ["Captain", -0.3220, 36.3430],
        ["Kaimbaga", -0.2540, 36.4590],
        ["Mirangine", -0.1690, 36.3910],
        ["Engineer", -0.6670, 36.1500],
        ["Nyahururu", -0.0380, 36.3630],
      ];
      wardMarkers.forEach(([ward, latitude, longitude]) => {
        window.L.circleMarker([latitude, longitude], {
          radius: 7,
          color: "#075c40",
          weight: 2,
          fillColor: "#20a36f",
          fillOpacity: 0.9,
        })
          .addTo(bookingMap)
          .bindTooltip(ward)
          .bindPopup(ward)
          .on("click", () => {
            if (bookingAreaInput) {
              bookingAreaInput.value = ward;
              bookingAreaInput.dispatchEvent(new Event("input", { bubbles: true }));
              bookingAreaInput.dispatchEvent(new Event("change", { bubbles: true }));
            }
            if (bookingMapStatus) bookingMapStatus.textContent = `${ward} selected.`;
          });
      });
      bookingMap.on("click", (event) => {
        void resolveBookingPin(event.latlng.lat, event.latlng.lng);
      });
    } else if (bookingMapStatus) {
      bookingMapStatus.textContent = "The map could not load. Type your town or ward above to continue.";
    }
  }

  document.querySelectorAll("[data-use-my-location]").forEach((button) => {
    button.addEventListener("click", () => {
      const locationInput = document.getElementById(button.dataset.locationTarget);
      const status = document.getElementById(button.dataset.locationStatus);
      const originalText = button.textContent;
      if (!locationInput) return;
      if (!navigator.geolocation) {
        updateLocationStatus(status, "Location is unavailable in this browser. Enter your town or ward.");
        return;
      }

      button.disabled = true;
      button.textContent = "Finding location…";
      updateLocationStatus(status, "Requesting your location. You can still type your area manually.");
      navigator.geolocation.getCurrentPosition(async (position) => {
        const { latitude, longitude } = position.coords;
        if (button.dataset.locationTarget === "booking-area" && bookingMap) {
          bookingMap.flyTo([latitude, longitude], Math.max(bookingMap.getZoom(), 14), {
            animate: true,
            duration: 0.8,
          });
          setBookingPin(latitude, longitude, "Your current location");
        }
        try {
          const location = await reverseGeocodeCoordinates(latitude, longitude);
          locationInput.value = location.value;
          locationInput.dispatchEvent(new Event("input", { bubbles: true }));
          locationInput.dispatchEvent(new Event("change", { bubbles: true }));
          updateLocationStatus(
            status,
            location.localArea
              ? `Found ${location.localArea}. Please check the location before submitting.`
              : "Location filled from OpenStreetMap. Please check the town or ward before submitting.",
          );
          if (button.dataset.locationTarget === "booking-area") {
            setBookingPin(latitude, longitude, location.value);
            if (bookingMapStatus) bookingMapStatus.textContent = "Current GPS location selected. You can adjust the pin or edit the area.";
          }
          locationInput.focus();
        } catch (error) {
          console.error("Could not reverse-geocode current location:", error);
          locationInput.value = `${latitude.toFixed(5)}, ${longitude.toFixed(5)}`;
          updateLocationStatus(status, "Address lookup failed; coordinates added. Please edit to your town or ward.");
        } finally {
          resetLocationButton(button, originalText);
        }
      }, (error) => {
        const message = error.code === error.PERMISSION_DENIED
          ? "Location permission was denied. Allow location access or type your town or ward."
          : error.code === error.POSITION_UNAVAILABLE
            ? "Your location could not be determined. Type your town or ward instead."
            : "Location request timed out. Type your town or ward instead.";
        updateLocationStatus(status, message);
        resetLocationButton(button, originalText);
      }, {
        enableHighAccuracy: false,
        timeout: 12000,
        maximumAge: 300000,
      });
    });
  });

  const reviewDialog = document.getElementById("customer-review-dialog");
  document.getElementById("write-review-button")?.addEventListener("click", () => {
    if (!reviewDialog) return;
    if (typeof reviewDialog.showModal === "function") {
      reviewDialog.showModal();
    } else {
      reviewDialog.setAttribute("open", "");
    }
  });
  reviewDialog?.addEventListener("click", (event) => {
    if (event.target === reviewDialog && typeof reviewDialog.close === "function") {
      reviewDialog.close();
    }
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
  document.querySelectorAll("#admin-dashboard form").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (event.defaultPrevented || form.matches("[data-ajax-form]")) return;
      const submitter = event.submitter;
      if (!submitter || submitter.disabled) {
        if (submitter?.disabled) event.preventDefault();
        return;
      }
      submitter.disabled = true;
      submitter.dataset.originalLabel = submitter.textContent;
      submitter.textContent = form.dataset.confirm ? "Deleting…" : "Saving…";
      form.setAttribute("aria-busy", "true");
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
      showSmartAlertToast({
        ok: false,
        message: "Choose a trade to see the services available before submitting.",
      });
    }
  });

  let smartAlertRegion = document.getElementById("smart-alert-toast-region");
  function showSmartAlertToast({ ok, message, whatsappUrl = "", pending = false }) {
    if (!smartAlertRegion) {
      smartAlertRegion = document.createElement("div");
      smartAlertRegion.id = "smart-alert-toast-region";
      smartAlertRegion.className = "smart-alert-toast-region";
      smartAlertRegion.setAttribute("aria-live", "polite");
      smartAlertRegion.setAttribute("aria-relevant", "additions");
      document.body.append(smartAlertRegion);
    }

    const toast = document.createElement("section");
    toast.className = `smart-alert-toast ${pending ? "pending" : ok ? "success" : "error"}`;
    toast.setAttribute("role", pending || ok ? "status" : "alert");
    const copy = document.createElement("p");
    copy.className = "smart-alert-toast-message";
    copy.textContent = message;
    const dismiss = document.createElement("button");
    dismiss.className = "popup-close smart-alert-toast-dismiss";
    dismiss.type = "button";
    dismiss.setAttribute("aria-label", "Dismiss notification");
    dismiss.textContent = "×";
    let dismissTimer = null;
    dismiss.addEventListener("click", () => {
      if (dismissTimer) window.clearTimeout(dismissTimer);
      toast.remove();
    });

    let whatsappButton = null;
    if (!pending && ok && whatsappUrl) {
      try {
        const destination = new URL(whatsappUrl);
        if (destination.protocol === "https:" && destination.hostname === "wa.me") {
          whatsappButton = document.createElement("a");
          whatsappButton.className = "button button-whatsapp smart-alert-whatsapp";
          whatsappButton.href = destination.href;
          whatsappButton.target = "_blank";
          whatsappButton.rel = "noopener noreferrer";
          whatsappButton.textContent = "Open WhatsApp Alert";
        }
      } catch (error) {
        console.error("Could not validate the admin WhatsApp alert URL:", error);
      }
    }

    toast.append(copy);
    if (whatsappButton) toast.append(whatsappButton);
    toast.append(dismiss);
    smartAlertRegion.append(toast);
    if (!pending) {
      const dismissDelay = ok ? 10000 : 12000;
      const pauseReasons = new Set();
      let remainingDelay = dismissDelay;
      let timerStartedAt = 0;
      let resetDelayAfterPause = false;

      function startDismissTimer() {
        if (dismissTimer || pauseReasons.size || !toast.isConnected) return;
        timerStartedAt = Date.now();
        dismissTimer = window.setTimeout(() => toast.remove(), remainingDelay);
      }

      function pauseDismiss(reason) {
        if (pauseReasons.has(reason)) return;
        pauseReasons.add(reason);
        if (dismissTimer) {
          window.clearTimeout(dismissTimer);
          dismissTimer = null;
          remainingDelay = Math.max(0, remainingDelay - (Date.now() - timerStartedAt));
        }
      }

      function resumeDismiss(reason, restartDelay = false) {
        if (!pauseReasons.delete(reason)) return;
        if (restartDelay) resetDelayAfterPause = true;
        if (!pauseReasons.size) {
          if (resetDelayAfterPause) remainingDelay = dismissDelay;
          resetDelayAfterPause = false;
          startDismissTimer();
        }
      }

      toast.addEventListener("pointerenter", () => pauseDismiss("hover"));
      toast.addEventListener("pointerleave", () => resumeDismiss("hover"));
      toast.addEventListener("focusin", () => pauseDismiss("focus"));
      toast.addEventListener("focusout", (event) => {
        if (!toast.contains(event.relatedTarget)) resumeDismiss("focus");
      });
      toast.addEventListener("pointerdown", () => {
        pauseDismiss("pointer");
        const releasePointer = () => {
          resumeDismiss("pointer", true);
          document.removeEventListener("pointerup", releasePointer);
          document.removeEventListener("pointercancel", releasePointer);
        };
        document.addEventListener("pointerup", releasePointer, { once: true });
        document.addEventListener("pointercancel", releasePointer, { once: true });
      });
      startDismissTimer();
    }
    return toast;
  }

  document.querySelectorAll('select[name="interest"]').forEach((select) => {
    select.addEventListener("change", () => {
      if (select.selectedOptions[0]?.hasAttribute("data-training-route")) {
        window.location.assign("/training");
      }
    });
  });

  document.querySelectorAll("form[data-ajax-form]").forEach((form) => {
    let validationToastShown = false;
    form.addEventListener("invalid", (event) => {
      if (validationToastShown) return;
      validationToastShown = true;
      showSmartAlertToast({
        ok: false,
        message: event.target.validationMessage || "Please check the required form fields.",
      });
      window.setTimeout(() => {
        validationToastShown = false;
      }, 12000);
    }, true);
    form.addEventListener("submit", async (event) => {
      if (event.defaultPrevented) return;
      event.preventDefault();
      const submitter = event.submitter;
      const originalLabel = submitter?.textContent;
      if (submitter) {
        submitter.disabled = true;
        submitter.textContent = "Saving…";
      }
      form.setAttribute("aria-busy", "true");
      const pendingToast = showSmartAlertToast({
        ok: true,
        message: "Sending your request securely…",
        pending: true,
      });
      try {
        const response = await fetch(form.action, {
          method: form.method || "POST",
          body: new FormData(form),
          credentials: "same-origin",
          headers: {
            "X-Requested-With": "XMLHttpRequest",
            "Accept": "application/json",
          },
        });
        const result = await response.json();
        pendingToast.remove();
        if (!response.ok || !result.ok) {
          showSmartAlertToast({
            ok: false,
            message: result.error || "We couldn’t submit the form. Please check your details and try again.",
          });
          return;
        }

        showSmartAlertToast({
          ok: true,
          message: result.message || "Your form was submitted successfully.",
          whatsappUrl: form.matches("[data-training-form]") ? "" : result.whatsapp_url || "",
        });
        if (form.matches("[data-training-form]")) {
          const confirmation = document.getElementById("training-registration-confirmed");
          const confirmationMessage = confirmation?.querySelector(
            "[data-training-confirmation-message]"
          );
          const confirmationLink = confirmation?.querySelector(
            "[data-training-confirmation-link]"
          );
          if (confirmation && confirmationMessage && confirmationLink) {
            form.hidden = true;
            confirmationMessage.textContent =
              result.message || "Registration Confirmed. Your training details have been saved.";
            confirmationLink.href = result.confirmation_url || "";
            confirmationLink.textContent =
              result.confirmation_label || "Continue on WhatsApp";
            confirmation.hidden = false;
            confirmation.scrollIntoView({ behavior: "smooth", block: "center" });
          }
        }
        if (form.matches("[data-get-help-form]")) {
          const confirmation = document.getElementById("get-help-success");
          const trackingCode = document.getElementById("get-help-success-code");
          const trackLink = document.getElementById("get-help-success-track");
          if (confirmation && trackingCode && trackLink && result.tracking_code) {
            form.hidden = true;
            trackingCode.textContent = result.tracking_code;
            if (result.track_url) trackLink.href = result.track_url;
            confirmation.hidden = false;
            confirmation.scrollIntoView({ behavior: "smooth", block: "center" });
          }
        }
        form.reset();
        if (form === bookingForm) {
          document.querySelectorAll(".category-card").forEach((card) => {
            card.classList.remove("selected");
            card.setAttribute("aria-pressed", "false");
          });
          selectedCategory.value = "";
          subService.replaceChildren(new Option("Choose a trade first", ""));
          subService.disabled = true;
          categoryError?.classList.add("hidden");
          if (bookingPin) {
            bookingPin.remove();
            bookingPin = null;
          }
          if (bookingMap) bookingMap.setView([-0.2714, 36.3788], 12);
        }
        if (form.classList.contains("review-form") && reviewDialog?.open) {
          reviewDialog.close();
        }
      } catch (error) {
        pendingToast.remove();
        console.error("AJAX form submission failed:", error);
        showSmartAlertToast({
          ok: false,
          message: "We couldn’t reach KaziPro. Check your connection and try again.",
        });
      } finally {
        form.removeAttribute("aria-busy");
        if (submitter) {
          submitter.disabled = false;
          submitter.textContent = originalLabel;
        }
      }
    });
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

  document.querySelectorAll("[data-native-share]").forEach((link) => {
    link.addEventListener("click", async (event) => {
      if (typeof navigator.share !== "function") return;
      event.preventDefault();
      try {
        await navigator.share({
          title: link.dataset.shareTitle || "KaziPro",
          text: link.dataset.shareText || "",
        });
      } catch (error) {
        if (error?.name === "AbortError") return;
        console.error("Native sharing failed; opening the WhatsApp share link:", error);
        window.location.assign(link.href);
      }
    });
  });

  document.querySelectorAll("[data-copy-text]").forEach((button) => {
    button.addEventListener("click", async () => {
      const feedback = document.getElementById(button.dataset.copyFeedback);
      if (!feedback) return;
      const text = button.dataset.copyText || "";
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(text);
        } else {
          const temporaryInput = document.createElement("textarea");
          temporaryInput.value = text;
          temporaryInput.setAttribute("readonly", "");
          temporaryInput.style.position = "fixed";
          temporaryInput.style.opacity = "0";
          document.body.append(temporaryInput);
          temporaryInput.select();
          const copied = document.execCommand("copy");
          temporaryInput.remove();
          if (!copied) throw new Error("Clipboard access is unavailable.");
        }
        feedback.textContent = "KaziPro link copied. Share it with your neighbour.";
      } catch (error) {
        console.error("Could not copy the KaziPro sharing message:", error);
        feedback.textContent = "Copy unavailable. Use the WhatsApp share button instead.";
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

  const trainingTabs = document.querySelectorAll("[data-training-tab]");
  trainingTabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const selectedTab = tab.dataset.trainingTab;
      trainingTabs.forEach((item) => {
        const selected = item === tab;
        item.classList.toggle("is-active", selected);
        item.setAttribute("aria-selected", String(selected));
      });
      document.querySelectorAll("[data-training-panel]").forEach((panel) => {
        panel.hidden = panel.dataset.trainingPanel !== selectedTab;
      });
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
