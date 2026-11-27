(() => {
  const button = document.getElementById("generate-promo-video");
  const canvas = document.getElementById("promo-video-canvas");
  const status = document.getElementById("promo-video-status");
  const progressWrap = document.getElementById("promo-video-progress-wrap");
  const progressTrack = progressWrap?.querySelector('[role="progressbar"]');
  const progressBar = document.getElementById("promo-video-progress-bar");
  const progressLabel = document.getElementById("promo-video-progress-label");
  const preview = document.getElementById("promo-video-preview");
  const placeholder = document.getElementById("promo-video-placeholder");
  const download = document.getElementById("download-promo-video");
  const configElement = document.getElementById("promo-video-config");
  if (!button || !canvas || !status || !progressWrap || !progressTrack || !progressBar || !progressLabel || !preview || !placeholder || !download || !configElement) return;

  const width = 1080;
  const height = 1920;
  const duration = 15;
  const scenes = [3.5, 8, 11.5];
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
    if (promoConfig.duration !== duration || !promoConfig.domain || !promoConfig.trades?.length || !promoConfig.areas?.length) {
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
    context.fillText("OK", width / 2, y + 1 * scale);
    context.restore();
    drawText(
      context,
      "OL KALOU · NYANDARUA",
      width / 2,
      y + 94 * scale,
      `700 ${20 * scale}px Arial, sans-serif`,
      dark ? "#e5f1e8" : palette.muted,
      { maxWidth: width - 120 },
    );
  }

  function drawHook(context, elapsed) {
    drawBackground(context, elapsed, true);
    drawBrandMark(context, 260, true, 1.15);
    const reveal = easeOut((elapsed - 0.25) / 0.65);
    const titleY = 680 + (1 - reveal) * 65;
    drawText(context, "Need a Trusted Fundi", width / 2, titleY, "800 82px Arial, sans-serif", palette.white, { alpha: reveal, maxWidth: 970 });
    drawText(context, "in Ol Kalou?", width / 2, titleY + 122, "800 100px Arial, sans-serif", palette.gold, { alpha: reveal, maxWidth: 970 });

    context.save();
    context.globalAlpha = reveal;
    context.fillStyle = palette.gold;
    roundedRect(context, 235, 900, 610, 12, 6);
    context.fill();
    context.restore();

    const subtitleReveal = easeOut((elapsed - 1.2) / 0.7);
    drawText(context, "Skilled VTC Artisans Near You", width / 2, 1030, "700 43px Arial, sans-serif", "#e7f2e9", { alpha: subtitleReveal, maxWidth: 950 });
    drawText(context, "Local skills. Trusted connections.", width / 2, 1510, "600 30px Arial, sans-serif", "#c5dfce", { alpha: subtitleReveal, maxWidth: 900 });
  }

  function drawTradeCard(context, label, index, elapsed) {
    const reveal = easeOut((elapsed - 0.14 - index * 0.16) / 0.42);
    if (reveal <= 0) return;
    const row = Math.floor(index / 2);
    const column = index % 2;
    const x = row === 3 ? 315 : 70 + column * 484;
    const y = 470 + row * 194 + (1 - reveal) * 55;
    const cardWidth = 450;
    const cardHeight = 160;

    context.save();
    context.globalAlpha = reveal;
    roundedRect(context, x, y, cardWidth, cardHeight, 26);
    context.fillStyle = palette.white;
    context.fill();
    context.strokeStyle = "#dce9df";
    context.lineWidth = 2;
    context.stroke();
    roundedRect(context, x + 24, y + 28, 68, 68, 20);
    context.fillStyle = index % 2 ? "#fff3d4" : palette.paleGreen;
    context.fill();
    context.fillStyle = index % 2 ? "#9c7118" : palette.green;
    context.font = "800 25px Arial, sans-serif";
    context.textAlign = "center";
    context.textBaseline = "middle";
    context.fillText(String(index + 1).padStart(2, "0"), x + 58, y + 62);

    const fontSize = fitFont(context, label, 320, 31, 25);
    context.fillStyle = palette.ink;
    context.textAlign = "left";
    context.font = `800 ${fontSize}px Arial, sans-serif`;
    context.fillText(label, x + 112, y + 74, 320);
    context.fillStyle = palette.muted;
    context.font = "600 17px Arial, sans-serif";
    context.fillText("LOCAL VTC TRADE", x + 112, y + 116, 300);
    context.restore();
  }

  function drawTrades(context, sceneElapsed) {
    drawBackground(context, sceneElapsed, false);
    drawBrandMark(context, 210, false, 0.82);
    drawText(context, "Skills you can count on", width / 2, 365, "800 55px Arial, sans-serif", palette.ink, { maxWidth: 960 });
    drawText(context, "Trusted local trades, ready to help.", width / 2, 420, "500 28px Arial, sans-serif", palette.muted, { maxWidth: 930 });
    promoConfig.trades.slice(0, 7).forEach((trade, index) => {
      drawTradeCard(context, trade, index, sceneElapsed);
    });
    drawText(context, "One local connection can make all the difference.", width / 2, 1430, "700 29px Arial, sans-serif", palette.green, { maxWidth: 940 });
  }

  function drawWardPill(context, area, index, elapsed) {
    const reveal = easeOut((elapsed - 0.2 - index * 0.2) / 0.45);
    if (reveal <= 0) return;
    const column = index % 3;
    const row = Math.floor(index / 3);
    const x = (row === 2 ? 390 : 70 + column * 320) + (1 - reveal) * 35;
    const y = 680 + row * 188;
    const pillWidth = 300;
    const pillHeight = 112;
    context.save();
    context.globalAlpha = reveal;
    roundedRect(context, x, y, pillWidth, pillHeight, 28);
    context.fillStyle = "#ffffff";
    context.fill();
    context.strokeStyle = "#e8d28f";
    context.lineWidth = 2;
    context.stroke();
    context.beginPath();
    context.arc(x + 42, y + pillHeight / 2, 9, 0, Math.PI * 2);
    context.fillStyle = palette.green;
    context.fill();
    const fontSize = fitFont(context, area, 225, 28, 22);
    context.fillStyle = palette.ink;
    context.textAlign = "left";
    context.textBaseline = "middle";
    context.font = `800 ${fontSize}px Arial, sans-serif`;
    context.fillText(area, x + 66, y + pillHeight / 2, 220);
    context.restore();
  }

  function drawCoverage(context, sceneElapsed) {
    drawBackground(context, sceneElapsed, true);
    drawBrandMark(context, 190, true, 0.8);
    drawText(context, "Ol Kalou, close to home", width / 2, 340, "800 54px Arial, sans-serif", palette.white, { maxWidth: 960 });
    drawText(context, "Local connections across our wards", width / 2, 400, "500 27px Arial, sans-serif", "#d0e6d6", { maxWidth: 940 });
    promoConfig.areas.slice(0, 7).forEach((area, index) => {
      drawWardPill(context, area, index, sceneElapsed);
    });
    drawText(context, "Ol Kalou Town · Rurii · Passenga · Gichungo", width / 2, 1320, "600 23px Arial, sans-serif", "#e6f1e8", { maxWidth: 950 });
    drawText(context, "Captain · Kaimbaga · Mirangine", width / 2, 1365, "600 23px Arial, sans-serif", "#e6f1e8", { maxWidth: 950 });

    roundedRect(context, 130, 1460, 820, 126, 28);
    context.fillStyle = palette.gold;
    context.fill();
    drawText(context, "Direct Connection", width / 2, 1505, "800 32px Arial, sans-serif", palette.deepGreen, { maxWidth: 760 });
    drawText(context, "M-Pesa Paybill 522522", width / 2, 1550, "700 26px Arial, sans-serif", palette.deepGreen, { maxWidth: 760 });
  }

  function drawCallToAction(context, elapsed) {
    drawBackground(context, elapsed, false);
    const reveal = easeOut((elapsed - 0.1) / 0.6);
    const cardY = 300 + (1 - reveal) * 60;
    context.save();
    context.globalAlpha = reveal;
    roundedRect(context, 75, cardY, 930, 1300, 54);
    context.fillStyle = palette.emerald;
    context.fill();
    context.restore();

    drawBrandMark(context, cardY + 190, true, 1.05);
    drawText(context, "Your trusted fundi is", width / 2, cardY + 470, "700 45px Arial, sans-serif", "#e6f1e8", { alpha: reveal, maxWidth: 850 });
    drawText(context, "just a few taps away.", width / 2, cardY + 540, "800 58px Arial, sans-serif", palette.white, { alpha: reveal, maxWidth: 870 });

    const url = promoConfig.domain;
    const urlSize = fitFont(context, url, 820, 56, 32);
    drawText(context, url, width / 2, cardY + 740, `800 ${urlSize}px Arial, sans-serif`, palette.gold, { alpha: reveal, maxWidth: 850 });

    const buttonPulse = 1 + Math.sin(elapsed * 4) * 0.012;
    const buttonWidth = 730 * buttonPulse;
    const buttonHeight = 160 * buttonPulse;
    roundedRect(context, (width - buttonWidth) / 2, cardY + 860, buttonWidth, buttonHeight, 36);
    context.fillStyle = palette.gold;
    context.fill();
    drawText(context, "Book a Fundi or", width / 2, cardY + 910, "800 42px Arial, sans-serif", palette.deepGreen, { alpha: reveal, maxWidth: 680 });
    drawText(context, "Register Today!", width / 2, cardY + 968, "800 46px Arial, sans-serif", palette.deepGreen, { alpha: reveal, maxWidth: 680 });
    drawText(context, "LOCAL SKILLS · TRUSTED CONNECTIONS", width / 2, cardY + 1130, "700 24px Arial, sans-serif", "#d4e8d9", { alpha: reveal, maxWidth: 850 });
    drawText(context, "OL KALOU · NYANDARUA", width / 2, 1740, "700 25px Arial, sans-serif", palette.green, { alpha: reveal, maxWidth: 850 });
  }

  function drawFrame(context, elapsed) {
    if (elapsed < scenes[0]) {
      drawHook(context, elapsed);
    } else if (elapsed < scenes[1]) {
      drawTrades(context, elapsed - scenes[0]);
    } else if (elapsed < scenes[2]) {
      drawCoverage(context, elapsed - scenes[1]);
    } else {
      drawCallToAction(context, elapsed - scenes[2]);
    }
  }

  function updateProgress(percent) {
    const value = Math.max(0, Math.min(100, Math.floor(percent)));
    progressWrap.hidden = false;
    progressBar.style.width = `${value}%`;
    progressTrack.setAttribute("aria-valuenow", String(value));
    progressLabel.textContent = `Rendering video... ${value}%`;
  }

  function renderForDuration(context, startedAt) {
    return new Promise((resolve, reject) => {
      const renderFrame = (now) => {
        try {
          const elapsed = Math.min((now - startedAt) / 1000, duration);
          drawFrame(context, elapsed);
          updateProgress((elapsed / duration) * 100);
          if (elapsed >= duration) {
            resolve();
          } else {
            window.requestAnimationFrame(renderFrame);
          }
        } catch (error) {
          reject(error);
        }
      };
      window.requestAnimationFrame(renderFrame);
    });
  }

  function supportedMimeType() {
    const candidates = [
      "video/mp4;codecs=avc1.42E01E",
      "video/mp4",
      "video/webm;codecs=vp9",
      "video/webm;codecs=vp8",
      "video/webm",
    ];
    if (typeof MediaRecorder.isTypeSupported !== "function") return "";
    return candidates.find((mimeType) => MediaRecorder.isTypeSupported(mimeType)) || "";
  }

  async function generateVideo() {
    if (!window.MediaRecorder || typeof canvas.captureStream !== "function") {
      status.textContent = "Video recording is not supported in this browser. Try a current version of Chrome, Edge, or Safari.";
      return;
    }

    button.disabled = true;
    download.hidden = true;
    status.textContent = "Preparing the 15-second animation...";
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

    let stream;
    let recorder;
    const chunks = [];
    try {
      const context = canvas.getContext("2d", { alpha: false });
      if (!context) throw new Error("This browser could not create the video canvas.");
      stream = canvas.captureStream(30);
      const mimeType = supportedMimeType();
      const options = mimeType ? { mimeType, videoBitsPerSecond: 4_000_000 } : undefined;
      recorder = new MediaRecorder(stream, options);
      let recorderError = null;
      const stopped = new Promise((resolve) => {
        recorder.onstop = resolve;
        recorder.onerror = (event) => {
          recorderError = event.error || new Error("The browser stopped recording unexpectedly.");
        };
        recorder.ondataavailable = (event) => {
          if (event.data?.size) chunks.push(event.data);
        };
      });

      drawFrame(context, 0);
      recorder.start(250);
      status.textContent = "Rendering your vertical Ol Kalou promo...";
      const startedAt = performance.now();
      await renderForDuration(context, startedAt);
      if (recorder.state !== "inactive") recorder.stop();
      await stopped;
      if (recorderError) throw recorderError;

      const blobType = recorder.mimeType || mimeType || "video/webm";
      const videoBlob = new Blob(chunks, { type: blobType });
      if (!videoBlob.size) throw new Error("The browser produced an empty video. Please try again.");
      videoUrl = URL.createObjectURL(videoBlob);
      preview.src = videoUrl;
      preview.hidden = false;
      preview.load();
      placeholder.hidden = true;
      const extension = blobType.includes("mp4") ? "mp4" : "webm";
      download.href = videoUrl;
      download.download = `ol-kalou-fundi-promo-15s.${extension}`;
      download.hidden = false;
      updateProgress(100);
      progressLabel.textContent = "Rendering video... 100%";
      status.textContent = `Your 15-second ${extension.toUpperCase()} video is ready to preview and download.`;
    } catch (error) {
      if (recorder && recorder.state !== "inactive") recorder.stop();
      status.textContent = error.message || "Video generation failed. Please try again.";
      console.error("Promo video generation failed:", error);
    } finally {
      stream?.getTracks().forEach((track) => track.stop());
      button.disabled = false;
    }
  }

  button.addEventListener("click", generateVideo);
})();
