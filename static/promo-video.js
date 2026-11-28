(() => {
  const button = document.getElementById("generate-promo-video");
  const durationSelect = document.getElementById("promo-video-duration");
  const canvas = document.getElementById("promo-video-canvas");
  const status = document.getElementById("promo-video-status");
  const progressWrap = document.getElementById("promo-video-progress-wrap");
  const progressTrack = progressWrap?.querySelector('[role="progressbar"]');
  const progressBar = document.getElementById("promo-video-progress-bar");
  const progressLabel = document.getElementById("promo-video-progress-label");
  const preview = document.getElementById("promo-video-preview");
  const placeholder = document.getElementById("promo-video-placeholder");
  const placeholderDuration = document.getElementById("promo-video-placeholder-duration");
  const download = document.getElementById("download-promo-video");
  const configElement = document.getElementById("promo-video-config");
  if (!button || !durationSelect || !canvas || !status || !progressWrap || !progressTrack || !progressBar || !progressLabel || !preview || !placeholder || !placeholderDuration || !download || !configElement) return;

  const width = 1080;
  const height = 1920;
  const sceneRanges = [
    [0, 0.15],
    [0.15, 0.38],
    [0.38, 0.65],
    [0.65, 0.85],
    [0.85, 1],
  ];
  const palette = {
    emerald: "#065f46",
    deepGreen: "#064b38",
    green: "#147a55",
    gold: "#f2bc50",
    paleGold: "#f8dfa0",
    cream: "#f8f6ef",
    ink: "#18382b",
    muted: "#6d7e73",
    white: "#ffffff",
    paleGreen: "#eaf4ec",
  };
  let videoUrl = "";
  let promoConfig;

  try {
    promoConfig = JSON.parse(configElement.textContent);
    if (
      JSON.stringify(promoConfig.durations) !== JSON.stringify([15, 30, 45]) ||
      !promoConfig.durations.includes(Number(durationSelect.value)) ||
      !promoConfig.domain ||
      !promoConfig.url ||
      promoConfig.trades?.length !== 11 ||
      promoConfig.areas?.length !== 5
    ) {
      throw new Error("Promo video settings are incomplete.");
    }
  } catch (error) {
    button.disabled = true;
    status.textContent = "The video settings could not be loaded.";
    console.error("Promo video settings error:", error);
    return;
  }

  function clamp(value, minimum = 0, maximum = 1) {
    return Math.max(minimum, Math.min(maximum, value));
  }

  function easeOut(value) {
    const progress = clamp(value);
    return 1 - (1 - progress) ** 3;
  }

  function roundedRect(context, x, y, boxWidth, boxHeight, radius) {
    const r = Math.min(radius, boxWidth / 2, boxHeight / 2);
    context.beginPath();
    context.moveTo(x + r, y);
    context.arcTo(x + boxWidth, y, x + boxWidth, y + boxHeight, r);
    context.arcTo(x + boxWidth, y + boxHeight, x, y + boxHeight, r);
    context.arcTo(x, y + boxHeight, x, y, r);
    context.arcTo(x, y, x + boxWidth, y, r);
    context.closePath();
  }

  function fitFont(context, text, maxWidth, startingSize, minimumSize = 24) {
    let size = startingSize;
    context.font = `800 ${size}px Arial, sans-serif`;
    while (context.measureText(text).width > maxWidth && size > minimumSize) {
      size -= 2;
      context.font = `800 ${size}px Arial, sans-serif`;
    }
    return size;
  }

  function drawText(context, text, x, y, font, color, options = {}) {
    context.save();
    context.globalAlpha = options.alpha ?? 1;
    context.fillStyle = color;
    context.textAlign = options.align || "center";
    context.textBaseline = "middle";
    context.font = font;
    context.fillText(text, x, y, options.maxWidth || width - 100);
    context.restore();
  }

  function drawBackground(context, elapsed, dark) {
    const gradient = context.createLinearGradient(0, 0, width, height);
    if (dark) {
      gradient.addColorStop(0, palette.emerald);
      gradient.addColorStop(1, palette.deepGreen);
    } else {
      gradient.addColorStop(0, "#fffdf7");
      gradient.addColorStop(1, "#eaf4ec");
    }
    context.fillStyle = gradient;
    context.fillRect(0, 0, width, height);

    context.save();
    context.globalAlpha = dark ? 0.12 : 0.23;
    for (let index = 0; index < 8; index += 1) {
      const x = (index * 197 + elapsed * (18 + index * 3)) % (width + 100) - 50;
      const y = 250 + (index * 233) % 1400;
      context.beginPath();
      context.arc(x, y, 24 + (index % 3) * 13, 0, Math.PI * 2);
      context.fillStyle = index % 2 ? palette.gold : palette.green;
      context.fill();
    }
    context.restore();
  }

  function drawBrandMark(context, y, dark = true, scale = 1) {
    context.save();
    context.beginPath();
    context.arc(width / 2, y, 57 * scale, 0, Math.PI * 2);
    context.fillStyle = palette.gold;
    context.fill();
    context.fillStyle = palette.deepGreen;
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.font = `800 ${32 * scale}px Arial, sans-serif`;
    context.fillText("KP", width / 2, y + 1 * scale);
    context.restore();
    drawText(
      context,
      "KAZIPRO · OL KALOU & NYANDARUA",
      width / 2,
      y + 94 * scale,
      `700 ${20 * scale}px Arial, sans-serif`,
      dark ? "#e5f1e8" : palette.muted,
      { maxWidth: width - 120 },
    );
  }

  function drawCard(context, x, y, cardWidth, cardHeight, fill = palette.white, stroke = "#dce9df", radius = 26) {
    roundedRect(context, x, y, cardWidth, cardHeight, radius);
    context.fillStyle = fill;
    context.fill();
    context.strokeStyle = stroke;
    context.lineWidth = 2;
    context.stroke();
  }

  function drawHook(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, true);
    drawBrandMark(context, 260, true, 1.15);
    const reveal = easeOut(sceneProgress / 0.3);
    const titleY = 680 + (1 - reveal) * 65;
    drawText(context, "Certified VTC & Site-Trained", width / 2, titleY, "800 58px Arial, sans-serif", palette.white, { alpha: reveal, maxWidth: 970 });
    drawText(context, "Artisans", width / 2, titleY + 112, "800 96px Arial, sans-serif", palette.gold, { alpha: reveal, maxWidth: 970 });

    context.save();
    context.globalAlpha = reveal;
    context.fillStyle = palette.gold;
    roundedRect(context, 235, 900, 610, 12, 6);
    context.fill();
    context.restore();

    const subtitleReveal = easeOut((sceneProgress - 0.25) / 0.35);
    drawText(context, "VTC Graduates · NITA Trade-Tested · Hands-On", width / 2, 1040, "700 35px Arial, sans-serif", "#e7f2e9", { alpha: subtitleReveal, maxWidth: 950 });
    drawText(context, "Ol Kalou & Nyandarua", width / 2, 1105, "700 42px Arial, sans-serif", palette.gold, { alpha: subtitleReveal, maxWidth: 950 });
    drawText(context, "Local job-site and workshop experience.", width / 2, 1510, "600 30px Arial, sans-serif", "#c5dfce", { alpha: subtitleReveal, maxWidth: 900 });
  }

  function drawTradeCard(context, label, index, sceneProgress) {
    const reveal = easeOut((sceneProgress - 0.12 - index * 0.041) / 0.24);
    if (reveal <= 0) return;
    const row = Math.floor(index / 2);
    const column = index % 2;
    const x = row === 5 ? 315 : 75 + column * 482;
    const y = 650 + row * 120 + (1 - reveal) * 35;
    const cardWidth = 450;
    const cardHeight = 100;

    context.save();
    context.globalAlpha = reveal;
    drawCard(context, x, y, cardWidth, cardHeight, palette.white, "#dce9df", 22);
    roundedRect(context, x + 20, y + 20, 60, 60, 18);
    context.fillStyle = index % 2 ? "#fff3d4" : palette.paleGreen;
    context.fill();
    context.fillStyle = index % 2 ? "#9c7118" : palette.green;
    context.font = "800 25px Arial, sans-serif";
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.fillText(String(index + 1).padStart(2, "0"), x + 50, y + 50);

    const fontSize = fitFont(context, label, 330, 29, 22);
    context.fillStyle = palette.ink;
    context.textAlign = "left";
    context.font = `800 ${fontSize}px Arial, sans-serif`;
    context.fillText(label, x + 98, y + 52, 330);
    context.fillStyle = palette.muted;
    context.font = "600 15px Arial, sans-serif";
    context.fillText("VTC · NITA · SITE-TRAINED ARTISAN", x + 98, y + 79, 330);
    context.restore();
  }

  function drawBookingDashboard(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    drawBrandMark(context, 145, false, 0.72);
    drawText(context, "CUSTOMER BOOKING", width / 2, 270, "800 48px Arial, sans-serif", palette.ink, { maxWidth: 960 });
    drawText(context, "Choose an artisan in Ol Kalou or Nyandarua", width / 2, 320, "500 27px Arial, sans-serif", palette.muted, { maxWidth: 930 });

    drawCard(context, 45, 370, 990, 1190, palette.white, "#dce9df", 36);
    drawText(context, "11 SKILLED TRADES · NO LOGIN REQUIRED", width / 2, 435, "800 29px Arial, sans-serif", palette.green, { maxWidth: 900 });
    drawText(context, "SELECT YOUR COUNTY / TOWN", 105, 520, "700 20px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 850 });
    drawCard(context, 82, 550, 916, 75, "#f7faf6", "#dce9df", 18);
    drawText(context, "Ol Kalou Town · Nyandarua  ▾", 115, 588, "800 29px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 820 });
    promoConfig.trades.forEach((trade, index) => {
      drawTradeCard(context, trade, index, sceneProgress);
    });
    const wardReveal = easeOut((sceneProgress - 0.46) / 0.3);
    context.save();
    context.globalAlpha = wardReveal;
    drawCard(context, 82, 1380, 916, 160, "#fff8e6", "#ead8a8", 22);
    drawText(context, "LOCAL ARTISANS SERVING", 120, 1415, "700 16px Arial, sans-serif", "#8a6a22", { align: "left", maxWidth: 800 });
    drawText(context, "Ol Kalou Town · Rurii · Passenga · Gichungo · Captain", width / 2, 1460, "800 19px Arial, sans-serif", palette.ink, { maxWidth: 850 });
    drawText(context, "Kaimbaga · Mirangine · Engineer · Nyahururu", width / 2, 1500, "800 19px Arial, sans-serif", palette.ink, { maxWidth: 850 });
    context.restore();
  }

  function drawKpi(context, x, y, label, value, accent) {
    drawCard(context, x, y, 300, 145, "#ffffff", "#dce9df", 24);
    drawText(context, value, x + 150, y + 59, "800 47px Arial, sans-serif", accent, { maxWidth: 260 });
    drawText(context, label, x + 150, y + 111, "700 19px Arial, sans-serif", palette.muted, { maxWidth: 260 });
  }

  function drawFundiPortal(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, true);
    drawBrandMark(context, 140, true, 0.72);
    drawText(context, "LOCAL ARTISAN PORTAL", width / 2, 260, "800 48px Arial, sans-serif", palette.white, { maxWidth: 960 });
    drawKpi(context, 70, 315, "OL KALOU JOB LEADS", "08", palette.green);
    drawKpi(context, 390, 315, "TRIAL CREDITS", "02", "#b68729");
    drawKpi(context, 710, 315, "CONTACTS UNLOCKED", "01", palette.green);

    drawCard(context, 58, 495, 964, 1060, "#ffffff", "#dce9df", 36);
    drawText(context, "NEW CUSTOMER LEAD", 105, 555, "800 25px Arial, sans-serif", palette.green, { align: "left", maxWidth: 870 });
    drawText(context, "Plumbing · Rurii", 105, 615, "800 39px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 850 });
    drawText(context, "Burst pipe near water tank. Needs urgent repair today.", 105, 680, "600 25px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 850 });
    drawCard(context, 95, 735, 890, 145, "#f7faf6", "#e0e9e1", 22);
    drawText(context, "CUSTOMER PHONE · PRIVATE UNTIL UNLOCKED", 135, 780, "700 19px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 810 });
    drawText(context, "07XX XXX XXX", 135, 832, "800 36px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 810 });

    drawCard(context, 95, 915, 890, 180, "#fff8e6", "#ead8a8", 22);
    drawText(context, "SAFARICOM M-PESA PAYBILL", 135, 955, "800 20px Arial, sans-serif", "#8a6a22", { align: "left", maxWidth: 810 });
    drawText(context, "Paybill 522522  ·  Account 7971204", 135, 1010, "800 27px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 810 });
    drawText(context, "Unlock with a trial credit or M-Pesa", 135, 1055, "600 20px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 810 });

    const unlockReveal = easeOut((sceneProgress - 0.48) / 0.2);
    context.save();
    context.globalAlpha = 1 - unlockReveal;
    roundedRect(context, 170, 1130, 740, 100, 25);
    context.fillStyle = palette.emerald;
    context.fill();
    drawText(context, "UNLOCK CUSTOMER · KES 50", width / 2, 1180, "800 28px Arial, sans-serif", palette.white, { maxWidth: 680 });
    context.restore();
    context.save();
    context.globalAlpha = unlockReveal;
    drawCard(context, 95, 1140, 890, 290, "#eaf4ec", "#b9d8c3", 26);
    drawText(context, "CONTACT UNLOCKED · DEMO CONTACT", 540, 1185, "800 20px Arial, sans-serif", palette.green, { maxWidth: 800 });
    drawText(context, "0700 000 000", 540, 1245, "800 39px Arial, sans-serif", palette.ink, { maxWidth: 800 });
    drawCard(context, 140, 1300, 365, 82, palette.green, palette.green, 18);
    drawCard(context, 575, 1300, 365, 82, "#fff8e6", "#ead8a8", 18);
    drawText(context, "CALL NOW", 322, 1341, "800 23px Arial, sans-serif", palette.white, { maxWidth: 300 });
    drawText(context, "WHATSAPP", 757, 1341, "800 23px Arial, sans-serif", "#725513", { maxWidth: 300 });
    context.restore();
  }

  function drawTradeBar(context, y, label, percent, sceneProgress) {
    drawText(context, label, 120, y, "700 22px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 450 });
    drawCard(context, 120, y + 20, 840, 25, "#e8eee8", "#e8eee8", 13);
    roundedRect(context, 120, y + 20, 840 * percent * easeOut(sceneProgress), 25, 13);
    context.fillStyle = palette.green;
    context.fill();
    drawText(context, `${Math.round(percent * 100)}%`, 970, y + 12, "800 19px Arial, sans-serif", palette.green, { align: "right", maxWidth: 70 });
  }

  function drawAdminDashboard(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    drawBrandMark(context, 145, false, 0.72);
    drawText(context, "ADMIN ANALYTICS", width / 2, 270, "800 48px Arial, sans-serif", palette.ink, { maxWidth: 960 });
    drawKpi(context, 70, 325, "VERIFIED LOCAL ARTISANS", "06", palette.green);
    drawKpi(context, 390, 325, "ACTIVE LOCAL LEADS", "08", "#b68729");
    drawKpi(context, 710, 325, "VTC TRADES", "11", palette.green);

    drawCard(context, 65, 510, 950, 690, palette.white, "#dce9df", 34);
    drawText(context, "TOP REQUESTED TRADES", 115, 570, "800 31px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 850 });
    drawTradeBar(context, 665, "Plumbing & Water", 0.28, sceneProgress);
    drawTradeBar(context, 785, "Electrical & Solar", 0.24, sceneProgress);
    drawTradeBar(context, 905, "Welding & Fabrication", 0.19, sceneProgress);
    drawTradeBar(context, 1025, "Construction & Mechanics", 0.16, sceneProgress);

    const badgeReveal = easeOut((sceneProgress - 0.48) / 0.3);
    context.save();
    context.globalAlpha = badgeReveal;
    drawCard(context, 170, 1285, 740, 145, "#eaf4ec", "#b9d8c3", 30);
    drawText(context, "✓  INSTALLABLE MOBILE APP (PWA)", width / 2, 1358, "800 30px Arial, sans-serif", palette.green, { maxWidth: 690 });
    context.restore();
    drawText(context, "Serving Ol Kalou & Nyandarua, from any device.", width / 2, 1510, "600 24px Arial, sans-serif", palette.muted, { maxWidth: 900 });
  }

  function drawCallToAction(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    const reveal = easeOut(sceneProgress / 0.34);
    const cardY = 300 + (1 - reveal) * 60;
    context.save();
    context.globalAlpha = reveal;
    roundedRect(context, 75, cardY, 930, 1300, 54);
    context.fillStyle = palette.emerald;
    context.fill();
    context.restore();

    drawBrandMark(context, cardY + 190, true, 1.05);
    drawText(context, "Your trusted local artisan is", width / 2, cardY + 470, "700 42px Arial, sans-serif", "#e6f1e8", { alpha: reveal, maxWidth: 850 });
    drawText(context, "just a few taps away.", width / 2, cardY + 540, "800 58px Arial, sans-serif", palette.white, { alpha: reveal, maxWidth: 870 });

    const url = promoConfig.url;
    const urlSize = fitFont(context, url, 820, 56, 32);
    drawText(context, url, width / 2, cardY + 740, `800 ${urlSize}px Arial, sans-serif`, palette.gold, { alpha: reveal, maxWidth: 850 });

    const buttonPulse = 1 + Math.sin(elapsed * 4) * 0.012;
    const buttonWidth = 730 * buttonPulse;
    const buttonHeight = 160 * buttonPulse;
    roundedRect(context, (width - buttonWidth) / 2, cardY + 860, buttonWidth, buttonHeight, 36);
    context.fillStyle = palette.gold;
    context.fill();
    drawText(context, "Book an artisan or", width / 2, cardY + 910, "800 39px Arial, sans-serif", palette.deepGreen, { alpha: reveal, maxWidth: 680 });
    drawText(context, "Register Today!", width / 2, cardY + 968, "800 46px Arial, sans-serif", palette.deepGreen, { alpha: reveal, maxWidth: 680 });
    drawText(context, "CERTIFIED VTC · NITA · SITE-TRAINED", width / 2, cardY + 1130, "700 24px Arial, sans-serif", "#d4e8d9", { alpha: reveal, maxWidth: 850 });
    drawText(context, "OL KALOU & NYANDARUA", width / 2, 1740, "700 25px Arial, sans-serif", palette.green, { alpha: reveal, maxWidth: 850 });
  }

  function drawFrame(context, elapsed, duration) {
    const progress = clamp(elapsed / duration);
    const sceneIndex = sceneRanges.findIndex(([, end]) => progress < end);
    const index = sceneIndex < 0 ? sceneRanges.length - 1 : sceneIndex;
    const [start, end] = sceneRanges[index];
    const sceneProgress = clamp((progress - start) / (end - start));
    const scenes = [
      (localProgress) => drawHook(context, localProgress, elapsed),
      (localProgress) => drawBookingDashboard(context, localProgress, elapsed),
      (localProgress) => drawFundiPortal(context, localProgress, elapsed),
      (localProgress) => drawAdminDashboard(context, localProgress, elapsed),
      (localProgress) => drawCallToAction(context, localProgress, elapsed),
    ];
    scenes[index](sceneProgress);
  }

  function updateProgress(percent) {
    const value = Math.max(0, Math.min(100, Math.floor(percent)));
    progressWrap.hidden = false;
    progressBar.style.width = `${value}%`;
    progressTrack.setAttribute("aria-valuenow", String(value));
    progressLabel.textContent = `Rendering video... ${value}%`;
  }

  function renderForDuration(context, startedAt, duration) {
    return new Promise((resolve, reject) => {
      const frameInterval = 1000 / 30;
      const renderFrame = () => {
        try {
          const elapsed = Math.min((performance.now() - startedAt) / 1000, duration);
          drawFrame(context, elapsed, duration);
          updateProgress((elapsed / duration) * 100);
          if (elapsed >= duration) {
            resolve();
          } else {
            window.setTimeout(renderFrame, frameInterval);
          }
        } catch (error) {
          reject(error);
        }
      };
      renderFrame();
    });
  }

  function supportedMimeType() {
    const candidates = [
      "video/mp4;codecs=avc1,mp4a.40.2",
      "video/mp4",
      "video/webm;codecs=vp9,opus",
      "video/webm;codecs=vp8,opus",
      "video/webm",
    ];
    if (typeof MediaRecorder.isTypeSupported !== "function") return "";
    // Generic MP4 can select VP9/Opus, which is not a valid MP4 codec pair.
    const explicitMp4Supported = MediaRecorder.isTypeSupported(candidates[0]);
    return candidates.find((mimeType) => {
      if (mimeType === "video/mp4" && !explicitMp4Supported) return false;
      return MediaRecorder.isTypeSupported(mimeType);
    }) || "";
  }

  async function prepareAudio(duration) {
    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    if (!AudioContextClass) throw new Error("This browser cannot mix the required voiceover and music.");

    const context = new AudioContextClass();
    try {
      const response = await fetch(`/api/promo-voiceover?duration=${duration}`, {
        cache: "force-cache",
      });
      if (!response.ok) throw new Error("The Kenyan voiceover is unavailable. Please try again later.");
      const voiceBuffer = await context.decodeAudioData(await response.arrayBuffer());
      if (!Number.isFinite(voiceBuffer.duration) || voiceBuffer.duration <= 0) {
        throw new Error("The Kenyan voiceover audio is empty or invalid.");
      }
      const totalDurationMs = Math.max(
        duration * 1000,
        Math.ceil(voiceBuffer.duration * 1000) + 1200,
      );
      await context.resume();
      if (context.state !== "running") {
        throw new Error("Audio playback could not be started. Please interact with the page and try again.");
      }

      const audioDest = context.createMediaStreamDestination();
      const voiceSource = context.createBufferSource();
      const voiceGain = context.createGain();
      voiceSource.buffer = voiceBuffer;
      voiceGain.gain.value = 1.0;
      voiceSource.connect(voiceGain).connect(audioDest);

      const totalDuration = totalDurationMs / 1000;
      const musicGain = context.createGain();
      musicGain.connect(audioDest);

      const chords = [
        [130.81, 164.81, 196.0],
        [110.0, 164.81, 220.0],
        [123.47, 155.56, 185.0],
      ];
      const musicSources = [];
      for (let note = 0; note < 3; note += 1) {
        const oscillator = context.createOscillator();
        const noteGain = context.createGain();
        oscillator.type = "sine";
        noteGain.gain.value = 0.24;
        oscillator.connect(noteGain).connect(musicGain);
        musicSources.push(oscillator);
      }

      return {
        context,
        audioDest,
        voiceSource,
        totalDurationMs,
        start() {
          const startAt = context.currentTime;
          musicGain.gain.setValueAtTime(0, startAt);
          musicGain.gain.linearRampToValueAtTime(0.08, startAt + 0.8);
          musicGain.gain.setValueAtTime(0.08, startAt + totalDuration - 0.8);
          musicGain.gain.linearRampToValueAtTime(0, startAt + totalDuration);
          voiceSource.start(startAt);
          musicSources.forEach((source, note) => {
            source.frequency.setValueAtTime(chords[0][note], startAt);
            for (let chordIndex = 1, elapsed = 4; elapsed < totalDuration; chordIndex += 1, elapsed += 4) {
              source.frequency.setTargetAtTime(
                chords[chordIndex % chords.length][note],
                startAt + elapsed,
                0.65,
              );
            }
            source.start(startAt);
            source.stop(startAt + totalDuration);
          });
        },
      };
    } catch (error) {
      if (context.state !== "closed") await context.close();
      throw error;
    }
  }

  async function generateVideo() {
    if (!window.MediaRecorder || typeof canvas.captureStream !== "function") {
      status.textContent = "Video recording is not supported in this browser. Try a current version of Chrome, Edge, or Safari.";
      return;
    }

    const duration = Number(durationSelect.value);
    if (!promoConfig.durations.includes(duration)) {
      status.textContent = "Choose a supported video duration.";
      return;
    }

    button.disabled = true;
    durationSelect.disabled = true;
    download.hidden = true;
    status.textContent = `Preparing the ${duration}-second voiceover and animation...`;
    updateProgress(0);
    preview.pause();
    preview.removeAttribute("src");
    preview.load();
    preview.hidden = true;
    placeholder.hidden = false;
    if (videoUrl) {
      URL.revokeObjectURL(videoUrl);
      videoUrl = "";
    }

    let canvasStream;
    let audioSetup;
    let recorder;
    let safetyTimer;
    let voiceEndTimer;
    const chunks = [];
    try {
      const context = canvas.getContext("2d", { alpha: false });
      if (!context) throw new Error("This browser could not create the video canvas.");
      audioSetup = await prepareAudio(duration);
      const totalDurationMs = audioSetup.totalDurationMs;
      const totalDuration = totalDurationMs / 1000;
      canvasStream = canvas.captureStream(30);
      const videoTracks = canvasStream.getVideoTracks();
      const audioTracks = audioSetup.audioDest.stream.getAudioTracks();
      if (!videoTracks.length || !audioTracks.length) {
        throw new Error("The browser could not create both video and audio tracks.");
      }
      const combinedStream = new MediaStream([
        ...videoTracks,
        ...audioTracks,
      ]);
      const mimeType = supportedMimeType();
      if (!mimeType) throw new Error("This browser does not support a compatible audio-and-video recording format.");
      recorder = new MediaRecorder(combinedStream, {
        mimeType,
        videoBitsPerSecond: 4_000_000,
      });
      let recorderError = null;
      let renderComplete = false;
      let durationReached = false;
      const stopRecorder = () => {
        if (recorder && recorder.state !== "inactive") recorder.stop();
      };
      const stopWhenReady = () => {
        if (renderComplete && durationReached) stopRecorder();
      };
      const stopped = new Promise((resolve) => {
        recorder.onstop = resolve;
        recorder.onerror = (event) => {
          recorderError = event.error || new Error("The browser stopped recording unexpectedly.");
          stopRecorder();
        };
        recorder.ondataavailable = (event) => {
          if (event.data?.size) chunks.push(event.data);
        };
      });

      drawFrame(context, 0, totalDuration);
      recorder.start(250);
      const recordingStartedAt = performance.now();
      audioSetup.voiceSource.onended = () => {
        const remainingMs = Math.max(
          0,
          totalDurationMs - (performance.now() - recordingStartedAt),
        );
        voiceEndTimer = window.setTimeout(() => {
          durationReached = true;
          stopWhenReady();
        }, remainingMs);
      };
      audioSetup.start();
      safetyTimer = window.setTimeout(() => {
        durationReached = true;
        stopWhenReady();
      }, totalDurationMs);
      status.textContent = "Rendering your vertical KaziPro promo with synchronized voiceover and music...";
      await renderForDuration(context, recordingStartedAt, totalDuration);
      renderComplete = true;
      stopWhenReady();
      await stopped;
      if (recorderError) throw recorderError;

      const blobType = recorder.mimeType || mimeType || "video/webm";
      const recordedBlob = new Blob(chunks, { type: blobType });
      if (!recordedBlob.size) throw new Error("The browser produced an empty video. Please try again.");
      let videoBlob = recordedBlob;
      if (blobType.includes("webm")) {
        status.textContent = "Finalizing WhatsApp-ready MP4...";
        const formData = new FormData();
        formData.append("video", recordedBlob, "kazipro-olkalou-promo.webm");
        const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
        const conversionResponse = await fetch("/api/convert-promo-mp4", {
          method: "POST",
          headers: { "X-CSRFToken": csrfToken },
          body: formData,
        });
        if (!conversionResponse.ok) {
          let errorMessage = "The video could not be finalized as MP4. Please try again.";
          try {
            const errorBody = await conversionResponse.json();
            if (typeof errorBody.error === "string") errorMessage = errorBody.error;
          } catch (error) {
            console.error("Could not read the MP4 conversion error response:", error);
          }
          throw new Error(errorMessage);
        }
        videoBlob = await conversionResponse.blob();
        if (!videoBlob.size || !videoBlob.type.includes("video/mp4")) {
          throw new Error("The converter returned an invalid MP4 file. Please try again.");
        }
      } else if (!blobType.includes("mp4")) {
        throw new Error("The browser produced an unsupported video format.");
      }

      videoUrl = URL.createObjectURL(videoBlob);
      preview.src = videoUrl;
      preview.hidden = false;
      preview.load();
      placeholder.hidden = true;
      const actualDuration = Math.ceil(totalDurationMs / 1000);
      download.href = videoUrl;
      download.download = "kazipro-olkalou-promo.mp4";
      download.hidden = false;
      updateProgress(100);
      progressLabel.textContent = "Rendering video... 100%";
      status.textContent = `Your ${actualDuration}-second H.264/AAC MP4, including the complete voiceover and ending hold, is ready to preview and download.`;
    } catch (error) {
      if (recorder && recorder.state !== "inactive") recorder.stop();
      status.textContent = error.message || "Video generation failed. Please try again.";
      console.error("Promo video generation failed:", error);
    } finally {
      window.clearTimeout(safetyTimer);
      window.clearTimeout(voiceEndTimer);
      canvasStream?.getTracks().forEach((track) => track.stop());
      if (audioSetup?.audioDest) {
        audioSetup.audioDest.stream.getTracks().forEach((track) => track.stop());
      }
      if (audioSetup?.context && audioSetup.context.state !== "closed") {
        await audioSetup.context.close();
      }
      button.disabled = false;
      durationSelect.disabled = false;
    }
  }

  button.addEventListener("click", generateVideo);
  durationSelect.addEventListener("change", () => {
    placeholderDuration.textContent = `Minimum ${durationSelect.value} seconds · Vertical 9:16`;
  });
})();
