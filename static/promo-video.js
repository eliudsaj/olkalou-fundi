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
    [0, 0.12],
    [0.12, 0.30],
    [0.30, 0.48],
    [0.48, 0.68],
    [0.68, 0.85],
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
      JSON.stringify(promoConfig.durations) !== JSON.stringify([15, 30, 45, 60]) ||
      promoConfig.defaultDuration !== 60 ||
      !promoConfig.durations.includes(Number(durationSelect.value)) ||
      !promoConfig.domain ||
      !promoConfig.url ||
      promoConfig.trades?.length !== 11 ||
      promoConfig.areas?.length !== 9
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

  function drawStepHeader(context, step, title, route, dark = false) {
    const color = dark ? palette.white : palette.ink;
    drawText(context, `STEP ${step}`, width / 2, 95, "800 20px Arial, sans-serif", dark ? palette.gold : palette.green);
    drawText(context, title, width / 2, 155, "800 42px Arial, sans-serif", color, { maxWidth: 970 });
    drawCard(context, 420, 190, 240, 46, dark ? "#fff8e6" : palette.paleGreen, dark ? "#ead8a8" : "#cfe5d4", 18);
    drawText(context, route, width / 2, 213, "800 19px Arial, sans-serif", dark ? "#725513" : palette.green, { maxWidth: 220 });
  }

  function drawTapIndicator(context, x, y, phase) {
    const pulse = (Math.sin(phase * 7) + 1) / 2;
    context.save();
    context.globalAlpha = 0.65 + pulse * 0.3;
    context.beginPath();
    context.arc(x, y, 24 + pulse * 9, 0, Math.PI * 2);
    context.strokeStyle = palette.gold;
    context.lineWidth = 8;
    context.stroke();
    context.beginPath();
    context.moveTo(x, y);
    context.lineTo(x + 13, y + 34);
    context.lineTo(x + 22, y + 26);
    context.lineTo(x + 34, y + 44);
    context.lineTo(x + 42, y + 39);
    context.lineTo(x + 29, y + 21);
    context.lineTo(x + 45, y + 17);
    context.closePath();
    context.fillStyle = palette.white;
    context.strokeStyle = palette.deepGreen;
    context.lineWidth = 4;
    context.fill();
    context.stroke();
    context.restore();
  }

  function drawField(context, x, y, fieldWidth, label, value, accent = false) {
    drawCard(
      context,
      x,
      y,
      fieldWidth,
      108,
      accent ? "#f0f8f2" : "#f8faf8",
      accent ? "#b9d8c3" : "#dce9df",
      20,
    );
    drawText(context, label, x + 24, y + 30, "700 17px Arial, sans-serif", palette.muted, {
      align: "left",
      maxWidth: fieldWidth - 48,
    });
    drawText(context, value, x + 24, y + 74, "800 25px Arial, sans-serif", palette.ink, {
      align: "left",
      maxWidth: fieldWidth - 48,
    });
  }

  function drawHook(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, true);
    const reveal = easeOut(sceneProgress / 0.2);
    drawBrandMark(context, 225, true, 1.05);
    drawText(context, "STEP 1 · WELCOME & MISSION", width / 2, 480, "800 23px Arial, sans-serif", palette.paleGold, { alpha: reveal });
    drawText(context, "Certified VTC & Site-Trained", width / 2, 595, "800 57px Arial, sans-serif", palette.white, { alpha: reveal, maxWidth: 970 });
    drawText(context, "Artisans", width / 2, 690, "800 94px Arial, sans-serif", palette.gold, { alpha: reveal, maxWidth: 970 });
    drawText(context, "VTC Graduates · NITA Trade-Tested · Hands-On", width / 2, 805, "700 31px Arial, sans-serif", "#e7f2e9", { alpha: reveal, maxWidth: 950 });
    drawText(context, "A trusted local connection across Ol Kalou & Nyandarua.", width / 2, 875, "600 25px Arial, sans-serif", "#c5dfce", { alpha: reveal, maxWidth: 950 });

    const areaReveal = easeOut((sceneProgress - 0.24) / 0.36);
    context.save();
    context.globalAlpha = areaReveal;
    drawCard(context, 80, 1050, 920, 475, "#fffdf7", "#ead8a8", 34);
    drawText(context, "LOCAL ARTISANS · NINE SERVICE AREAS", width / 2, 1120, "800 25px Arial, sans-serif", "#8a6a22", { maxWidth: 850 });
    [0, 3, 6].map((start) => promoConfig.areas.slice(start, start + 3).join(" · ")).forEach((areaGroup, index) => {
      drawText(context, areaGroup, width / 2, 1210 + index * 86, "800 25px Arial, sans-serif", palette.ink, { maxWidth: 850 });
    });
    context.restore();
    drawText(context, "Skilled hands, close to home.", width / 2, 1640, "700 31px Arial, sans-serif", palette.gold, { alpha: reveal, maxWidth: 900 });
    if (sceneProgress > 0.62) drawTapIndicator(context, 875, 1640, elapsed);
  }

  function drawBookingDashboard(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    drawStepHeader(context, 2, "CUSTOMER TRADE & MAP BOOKING", "HOME · /");
    drawCard(context, 55, 270, 970, 1460, palette.white, "#dce9df", 36);
    drawText(context, "NO LOGIN REQUIRED · 11 VTC TRADES", width / 2, 335, "800 26px Arial, sans-serif", palette.green);
    drawText(context, "CHOOSE A SERVICE CATEGORY", 95, 400, "700 18px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 850 });
    drawCard(context, 88, 430, 904, 105, "#eaf4ec", "#b9d8c3", 22);
    drawText(context, "Plumbing & Pipe Fitting", 125, 475, "800 31px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 800 });
    drawText(context, "Electrical & Solar Installation  ·  +9 more trades", 125, 510, "600 18px Arial, sans-serif", palette.green, { align: "left", maxWidth: 800 });

    drawText(context, "OL KALOU & NYANDARUA SERVICE MAP", 100, 590, "800 19px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 850 });
    drawCard(context, 88, 620, 904, 420, "#e7efe4", "#cbdccf", 24);
    context.save();
    roundedRect(context, 102, 634, 876, 392, 18);
    context.clip();
    context.fillStyle = "#e7efe4";
    context.fillRect(102, 634, 876, 392);
    context.strokeStyle = "#fdfcf5";
    context.lineWidth = 18;
    context.beginPath();
    context.moveTo(90, 960);
    context.bezierCurveTo(300, 880, 360, 750, 565, 780);
    context.bezierCurveTo(740, 805, 800, 700, 1000, 680);
    context.stroke();
    context.lineWidth = 9;
    context.beginPath();
    context.moveTo(140, 660);
    context.bezierCurveTo(300, 820, 380, 860, 430, 1025);
    context.moveTo(580, 640);
    context.bezierCurveTo(570, 755, 720, 875, 940, 980);
    context.stroke();
    context.strokeStyle = "#a9c8d1";
    context.lineWidth = 12;
    context.beginPath();
    context.moveTo(115, 785);
    context.bezierCurveTo(340, 730, 665, 990, 970, 850);
    context.stroke();
    context.fillStyle = "#6c9e74";
    [
      [260, 730], [355, 910], [690, 880], [825, 765], [530, 945],
    ].forEach(([x, y]) => {
      context.beginPath();
      context.arc(x, y, 13, 0, Math.PI * 2);
      context.fill();
    });
    context.restore();
    drawCard(context, 575, 642, 380, 65, palette.white, "#cbdccf", 17);
    drawText(context, "📍 USE MY LOCATION", 765, 675, "800 18px Arial, sans-serif", palette.green, { maxWidth: 350 });
    drawCard(context, 128, 935, 305, 55, palette.deepGreen, palette.deepGreen, 16);
    drawText(context, "OL KALOU TOWN · PIN DROPPED", 280, 963, "800 14px Arial, sans-serif", palette.white, { maxWidth: 280 });

    drawField(context, 88, 1070, 904, "CUSTOMER PHONE · PRIVATE UNTIL UNLOCKED", "07XX XXX XXX");
    drawField(context, 88, 1200, 904, "DESCRIBE THE JOB", "Burst pipe near water tank · Needs repair today");
    drawCard(context, 170, 1360, 740, 112, palette.emerald, palette.emerald, 25);
    drawText(context, "REQUEST A LOCAL ARTISAN", width / 2, 1416, "800 30px Arial, sans-serif", palette.white, { maxWidth: 700 });
    drawText(context, "Your phone number stays private until a verified artisan unlocks the job.", width / 2, 1570, "600 20px Arial, sans-serif", palette.muted, { maxWidth: 850 });

    if (sceneProgress < 0.28) drawTapIndicator(context, 775, 465, elapsed);
    else if (sceneProgress < 0.70) drawTapIndicator(context, 790, 675, elapsed);
    else drawTapIndicator(context, 825, 1415, elapsed);
  }

  function drawDirectoryAndTracker(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    drawStepHeader(context, 3, "VERIFIED DIRECTORY & JOB TRACKER", "/DIRECTORY · /TRACK");
    drawCard(context, 55, 270, 970, 620, palette.white, "#dce9df", 34);
    drawText(context, "BROWSE VERIFIED LOCAL ARTISANS", 100, 335, "800 25px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 850 });
    drawCard(context, 88, 370, 904, 75, "#f7faf6", "#dce9df", 18);
    drawText(context, "FILTER BY TRADE  ·  PLUMBING", 120, 408, "800 19px Arial, sans-serif", palette.green, { align: "left", maxWidth: 820 });
    drawCard(context, 88, 465, 904, 145, "#ffffff", "#e5ebe6", 20);
    drawText(context, "✓ KAZIPRO VERIFIED", 130, 500, "800 16px Arial, sans-serif", palette.green, { align: "left", maxWidth: 800 });
    drawText(context, "Peter Maina · VTC Graduate / NITA Certified", 130, 545, "800 24px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 820 });
    drawText(context, "Plumbing & Pipe Fitting · Ol Kalou Town · Rurii", 130, 580, "600 17px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 820 });
    drawCard(context, 88, 630, 904, 145, "#ffffff", "#e5ebe6", 20);
    drawText(context, "✓ KAZIPRO VERIFIED", 130, 665, "800 16px Arial, sans-serif", palette.green, { align: "left", maxWidth: 800 });
    drawText(context, "Mary Wanjiku · On-Site / Apprenticeship Trained", 130, 710, "800 22px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 820 });
    drawText(context, "Electrical & Solar Installation · Passenga", 130, 745, "600 17px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 820 });
    drawText(context, "FILTER BY WARD  ·  RURII", 110, 835, "800 18px Arial, sans-serif", "#8a6a22", { align: "left", maxWidth: 800 });

    drawCard(context, 55, 930, 970, 790, palette.white, "#dce9df", 34);
    drawText(context, "TRACK YOUR REQUEST", 100, 1005, "800 25px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 850 });
    drawText(context, "Enter your booking phone and tracking code", 100, 1050, "600 18px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 850 });
    drawField(context, 88, 1085, 904, "BOOKING PHONE NUMBER", "07XX XXX XXX");
    drawField(context, 88, 1210, 904, "TRACKING CODE", "OK-4821");
    drawCard(context, 235, 1345, 610, 90, palette.emerald, palette.emerald, 22);
    drawText(context, "CHECK JOB STATUS", width / 2, 1390, "800 25px Arial, sans-serif", palette.white, { maxWidth: 580 });
    drawText(context, "LIVE REQUEST STATUS", 105, 1495, "800 17px Arial, sans-serif", palette.green, { align: "left", maxWidth: 800 });
    drawText(context, "Submitted     ✓ Artisan connected     ○ Completed", width / 2, 1550, "800 20px Arial, sans-serif", palette.ink, { maxWidth: 880 });
    drawText(context, "Plumbing · Rurii · Your number stays private until an artisan connects.", width / 2, 1630, "600 17px Arial, sans-serif", palette.muted, { maxWidth: 870 });

    if (sceneProgress < 0.48) drawTapIndicator(context, 850, 408, elapsed);
    else drawTapIndicator(context, 810, 1390, elapsed);
  }

  function drawKpi(context, x, y, label, value, accent) {
    drawCard(context, x, y, 300, 145, "#ffffff", "#dce9df", 24);
    drawText(context, value, x + 150, y + 59, "800 47px Arial, sans-serif", accent, { maxWidth: 260 });
    drawText(context, label, x + 150, y + 111, "700 19px Arial, sans-serif", palette.muted, { maxWidth: 260 });
  }

  function drawFundiPortal(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, true);
    drawStepHeader(context, 4, "ARTISAN PORTAL & LEAD UNLOCK", "/FUNDIS", true);
    drawKpi(context, 70, 270, "MATCHING JOB ALERTS", "08", palette.green);
    drawKpi(context, 390, 270, "FREE TRIAL CREDITS", "02", "#b68729");
    drawKpi(context, 710, 270, "UNLOCKED CONTACTS", "01", palette.green);

    drawCard(context, 58, 445, 964, 165, "#f2f8f3", "#b9d8c3", 28);
    drawText(context, "WELCOME BACK · PETER MAINA", 100, 493, "800 24px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 860 });
    drawText(context, "0700 000 000  ·  ✓ VERIFIED VTC / NITA ARTISAN", 100, 545, "700 19px Arial, sans-serif", palette.green, { align: "left", maxWidth: 860 });
    drawText(context, "Secure login with your phone number and 4-digit PIN.", 100, 580, "600 16px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 860 });

    drawCard(context, 58, 640, 964, 1010, "#ffffff", "#dce9df", 34);
    drawText(context, "NEW CUSTOMER LEAD · RURII", 100, 700, "800 22px Arial, sans-serif", palette.green, { align: "left", maxWidth: 870 });
    drawText(context, "Plumbing & Pipe Fitting", 100, 755, "800 36px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 870 });
    drawText(context, "Burst pipe near water tank · Needs repair today", 100, 805, "600 19px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 870 });
    drawCard(context, 90, 840, 900, 118, "#f7faf6", "#e0e9e1", 20);
    drawText(context, "CUSTOMER PHONE · PRIVATE UNTIL UNLOCKED", 125, 878, "700 16px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 820 });
    drawText(context, "07XX XXX XXX", 125, 922, "800 31px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 820 });

    drawCard(context, 90, 988, 425, 190, "#eff7f0", "#b9d8c3", 22);
    drawText(context, "OPTION 1 · TRIAL CREDIT", 125, 1030, "800 17px Arial, sans-serif", palette.green, { align: "left", maxWidth: 350 });
    drawText(context, "Use 1 of your 2 free credits", 125, 1085, "800 21px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 350 });
    drawText(context, "Unlock a customer contact", 125, 1130, "600 16px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 350 });
    drawCard(context, 535, 988, 455, 190, "#fff8e6", "#ead8a8", 22);
    drawText(context, "OPTION 2 · M-PESA TOP-UP", 570, 1030, "800 17px Arial, sans-serif", "#8a6a22", { align: "left", maxWidth: 370 });
    drawText(context, "Paybill 522522", 570, 1080, "800 25px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 370 });
    drawText(context, "Account 7971204", 570, 1124, "700 21px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 370 });
    drawText(context, "Submit receipt code for approval", 570, 1155, "600 14px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 370 });

    const unlockReveal = easeOut((sceneProgress - 0.58) / 0.25);
    context.save();
    context.globalAlpha = 1 - unlockReveal;
    drawCard(context, 170, 1220, 740, 100, palette.emerald, palette.emerald, 25);
    drawText(context, "UNLOCK CUSTOMER CONTACT", width / 2, 1270, "800 27px Arial, sans-serif", palette.white, { maxWidth: 700 });
    context.restore();
    context.save();
    context.globalAlpha = unlockReveal;
    drawCard(context, 90, 1235, 900, 340, "#eaf4ec", "#b9d8c3", 26);
    drawText(context, "CONTACT UNLOCKED · DEMO NUMBER", width / 2, 1285, "800 20px Arial, sans-serif", palette.green, { maxWidth: 820 });
    drawText(context, "0700 XXX XXX", width / 2, 1350, "800 43px Arial, sans-serif", palette.ink, { maxWidth: 820 });
    drawCard(context, 145, 1420, 360, 82, palette.green, palette.green, 18);
    drawCard(context, 575, 1420, 360, 82, "#fff8e6", "#ead8a8", 18);
    drawText(context, "CALL NOW", 325, 1461, "800 23px Arial, sans-serif", palette.white, { maxWidth: 320 });
    drawText(context, "WHATSAPP", 755, 1461, "800 23px Arial, sans-serif", "#725513", { maxWidth: 320 });
    context.restore();

    if (sceneProgress < 0.24) drawTapIndicator(context, 805, 540, elapsed);
    else if (sceneProgress < 0.67) drawTapIndicator(context, 525, 1270, elapsed);
    else if (unlockReveal > 0) drawTapIndicator(context, 800, 1460, elapsed);
  }

  function drawAdminDashboard(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    drawStepHeader(context, 5, "ADMIN CONTROL & LOCAL PARTNERS", "/ADMIN · /POSTER");
    drawKpi(context, 70, 270, "CUSTOMER LEADS", "08", palette.green);
    drawKpi(context, 390, 270, "VERIFIED ARTISANS", "06", "#b68729");
    drawKpi(context, 710, 270, "PWA APP INSTALLS", "12", palette.green);

    drawCard(context, 60, 445, 960, 365, palette.white, "#dce9df", 30);
    drawText(context, "PENDING M-PESA PAYBILL CONFIRMATION", 100, 495, "800 20px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 860 });
    drawCard(context, 90, 530, 900, 118, "#fff8e6", "#ead8a8", 20);
    drawText(context, "CODE · SL89K2M1P0", 125, 568, "800 21px Arial, sans-serif", "#8a6a22", { align: "left", maxWidth: 820 });
    drawText(context, "KES 500 · 5 lead credits · Account 7971204", 125, 610, "700 19px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 820 });
    drawCard(context, 105, 680, 400, 78, palette.emerald, palette.emerald, 18);
    drawCard(context, 575, 680, 400, 78, "#e2f5e8", "#b9d8c3", 18);
    drawText(context, "APPROVE & CREDIT", 305, 719, "800 19px Arial, sans-serif", palette.white, { maxWidth: 360 });
    drawText(context, "WHATSAPP ALERT", 775, 719, "800 19px Arial, sans-serif", palette.green, { maxWidth: 360 });

    drawCard(context, 60, 840, 960, 355, palette.white, "#dce9df", 30);
    drawText(context, "OL KALOU SHOP SPONSOR BANNERS", 100, 895, "800 23px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 860 });
    drawCard(context, 90, 930, 900, 150, "#f7faf6", "#dce9df", 20);
    drawText(context, "OL KALOU HARDWARE", 125, 975, "800 25px Arial, sans-serif", palette.ink, { align: "left", maxWidth: 820 });
    drawText(context, "Quality mabati, cement & plumbing supplies · ACTIVE", 125, 1020, "600 18px Arial, sans-serif", palette.muted, { align: "left", maxWidth: 820 });
    drawCard(context, 105, 1095, 400, 68, palette.green, palette.green, 18);
    drawCard(context, 575, 1095, 400, 68, "#f0f8f2", "#b9d8c3", 18);
    drawText(context, "MANAGE BANNER", 305, 1129, "800 18px Arial, sans-serif", palette.white, { maxWidth: 360 });
    drawText(context, "ADD LOCAL SPONSOR", 775, 1129, "800 18px Arial, sans-serif", palette.green, { maxWidth: 360 });

    drawCard(context, 60, 1225, 960, 380, "#eaf4ec", "#b9d8c3", 30);
    drawText(context, "TOOLS FOR THE WHOLE COMMUNITY", width / 2, 1280, "800 22px Arial, sans-serif", palette.green, { maxWidth: 860 });
    drawCard(context, 90, 1320, 420, 190, palette.white, "#dce9df", 22);
    drawText(context, "INSTALL KAZIPRO APP", 300, 1370, "800 22px Arial, sans-serif", palette.ink, { maxWidth: 380 });
    drawText(context, "Fast access · Progressive Web App", 300, 1415, "600 16px Arial, sans-serif", palette.muted, { maxWidth: 370 });
    drawText(context, "✓ Add to Home Screen", 300, 1465, "800 18px Arial, sans-serif", palette.green, { maxWidth: 370 });
    drawCard(context, 570, 1320, 420, 190, "#fff8e6", "#ead8a8", 22);
    drawText(context, "PRINT THE QR POSTER", 780, 1370, "800 22px Arial, sans-serif", palette.ink, { maxWidth: 380 });
    drawText(context, "Share trusted local skills offline", 780, 1415, "600 16px Arial, sans-serif", palette.muted, { maxWidth: 370 });
    drawText(context, "A4 · /poster · SCAN TO BOOK", 780, 1465, "800 18px Arial, sans-serif", "#8a6a22", { maxWidth: 370 });
    drawText(context, "Admins can approve receipt codes, manage sponsors, and notify customers in one tap.", width / 2, 1665, "600 19px Arial, sans-serif", palette.muted, { maxWidth: 900 });

    if (sceneProgress < 0.32) drawTapIndicator(context, 405, 720, elapsed);
    else if (sceneProgress < 0.64) drawTapIndicator(context, 790, 1129, elapsed);
    else drawTapIndicator(context, 855, 1465, elapsed);
  }

  function drawCallToAction(context, sceneProgress, elapsed) {
    drawBackground(context, elapsed, false);
    const reveal = easeOut(sceneProgress / 0.3);
    const cardY = 215 + (1 - reveal) * 55;
    context.save();
    context.globalAlpha = reveal;
    roundedRect(context, 65, cardY, 950, 1450, 54);
    context.fillStyle = palette.emerald;
    context.fill();
    context.restore();

    drawBrandMark(context, cardY + 155, true, 1.05);
    drawText(context, "STEP 6 · YOUR LOCAL CONNECTION STARTS HERE", width / 2, cardY + 365, "800 21px Arial, sans-serif", palette.paleGold, { alpha: reveal, maxWidth: 900 });
    drawText(context, "Trusted skills are", width / 2, cardY + 470, "700 43px Arial, sans-serif", "#e6f1e8", { alpha: reveal, maxWidth: 850 });
    drawText(context, "just a few taps away.", width / 2, cardY + 535, "800 57px Arial, sans-serif", palette.white, { alpha: reveal, maxWidth: 870 });

    const url = `${promoConfig.url.replace(/\/+$/, "")}/`;
    const urlSize = fitFont(context, url, 870, 52, 30);
    drawText(context, url, width / 2, cardY + 700, `800 ${urlSize}px Arial, sans-serif`, palette.gold, { alpha: reveal, maxWidth: 900 });

    const buttonPulse = 1 + Math.sin(elapsed * 4) * 0.009;
    const buttonWidth = 790 * buttonPulse;
    const buttonHeight = 136 * buttonPulse;
    roundedRect(context, (width - buttonWidth) / 2, cardY + 820, buttonWidth, buttonHeight, 32);
    context.fillStyle = palette.gold;
    context.fill();
    drawText(context, "BOOK A TRUSTED ARTISAN TODAY", width / 2, cardY + 888, "800 31px Arial, sans-serif", palette.deepGreen, { alpha: reveal, maxWidth: 740 });

    const artisanWidth = 790;
    roundedRect(context, (width - artisanWidth) / 2, cardY + 1000, artisanWidth, 136, 32);
    context.fillStyle = palette.white;
    context.fill();
    drawText(context, "VTC / SITE ARTISANS", width / 2, cardY + 1050, "800 27px Arial, sans-serif", palette.green, { alpha: reveal, maxWidth: 740 });
    drawText(context, "REGISTER FREE!", width / 2, cardY + 1100, "800 30px Arial, sans-serif", palette.deepGreen, { alpha: reveal, maxWidth: 740 });
    drawText(context, "Certified VTC · NITA · Site-Trained", width / 2, cardY + 1230, "700 22px Arial, sans-serif", "#d4e8d9", { alpha: reveal, maxWidth: 850 });
    drawText(context, "OL KALOU & NYANDARUA · LOCAL SKILLS, REAL CONNECTIONS", width / 2, cardY + 1320, "700 18px Arial, sans-serif", palette.gold, { alpha: reveal, maxWidth: 880 });
    if (sceneProgress > 0.55) drawTapIndicator(context, 885, cardY + 888, elapsed);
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
      (localProgress) => drawDirectoryAndTracker(context, localProgress, elapsed),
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

  function renderForDuration(context, startedAt, duration, onFrame) {
    return new Promise((resolve, reject) => {
      const frameRate = 24;
      const frameInterval = 1000 / frameRate;
      let nextFrameAt = performance.now();
      let lastFrameIndex = -1;
      const renderFrame = async () => {
        try {
          const elapsed = Math.min((performance.now() - startedAt) / 1000, duration);
          drawFrame(context, elapsed, duration);
          const frameIndex = Math.floor(elapsed * frameRate);
          if (onFrame && elapsed < duration && frameIndex > lastFrameIndex) {
            await onFrame(elapsed, frameIndex, Math.round(frameIndex * 1_000_000 / frameRate));
            lastFrameIndex = frameIndex;
          }
          updateProgress((elapsed / duration) * 100);
          if (elapsed >= duration) {
            resolve();
          } else {
            nextFrameAt += frameInterval;
            window.setTimeout(renderFrame, Math.max(0, nextFrameAt - performance.now()));
          }
        } catch (error) {
          reject(error);
        }
      };
      renderFrame();
    });
  }

  async function supportsBrowserMp4() {
    const muxerLibrary = window.Mp4Muxer;
    if (
      typeof window.VideoEncoder !== "function" ||
      typeof window.AudioEncoder !== "function" ||
      typeof window.VideoFrame !== "function" ||
      typeof window.MediaStreamTrackProcessor !== "function" ||
      typeof muxerLibrary?.Muxer !== "function" ||
      typeof muxerLibrary?.ArrayBufferTarget !== "function" ||
      typeof window.VideoEncoder.isConfigSupported !== "function" ||
      typeof window.AudioEncoder.isConfigSupported !== "function"
    ) {
      return false;
    }

    try {
      const [videoSupport, audioSupport] = await Promise.all([
        window.VideoEncoder.isConfigSupported({
          codec: "avc1.42001f",
          width: canvas.width,
          height: canvas.height,
          bitrate: 1_800_000,
          framerate: 24,
        }),
        window.AudioEncoder.isConfigSupported({
          codec: "mp4a.40.2",
          sampleRate: 48_000,
          numberOfChannels: 2,
          bitrate: 96_000,
        }),
      ]);
      return Boolean(videoSupport.supported && audioSupport.supported);
    } catch (error) {
      console.warn("Browser-native MP4 encoding is unavailable:", error);
      return false;
    }
  }

  function waitForEncoderQueue(encoder, maximumQueueSize = 8) {
    if (encoder.encodeQueueSize < maximumQueueSize) return Promise.resolve();
    return new Promise((resolve) => {
      encoder.addEventListener("dequeue", resolve, { once: true });
    });
  }

  async function encodeAudioTrack(track, encoder, encodingFailure) {
    const processor = new window.MediaStreamTrackProcessor({ track });
    const reader = processor.readable.getReader();
    try {
      while (true) {
        const { value: audioData, done } = await reader.read();
        if (done) return;
        try {
          await Promise.race([waitForEncoderQueue(encoder), encodingFailure]);
          encoder.encode(audioData);
        } finally {
          audioData.close();
        }
      }
    } finally {
      reader.releaseLock();
    }
  }

  async function encodeBrowserMp4(context, duration, audioSetup) {
    const muxerLibrary = window.Mp4Muxer;
    const audioTrack = audioSetup.audioDest.stream.getAudioTracks()[0];
    if (!audioTrack) throw new Error("The browser could not create an audio track for MP4 encoding.");

    const target = new muxerLibrary.ArrayBufferTarget();
    const audioChannels = audioSetup.audioDest.channelCount || 2;
    const muxer = new muxerLibrary.Muxer({
      target,
      video: {
        codec: "avc",
        width: canvas.width,
        height: canvas.height,
        frameRate: 24,
      },
      audio: {
        codec: "aac",
        numberOfChannels: audioChannels,
        sampleRate: 48_000,
      },
      fastStart: false,
      firstTimestampBehavior: "offset",
    });

    let encoderError = null;
    let rejectEncodingFailure;
    const encodingFailure = new Promise((_, reject) => {
      rejectEncodingFailure = reject;
    });
    encodingFailure.catch(() => {});
    const reportEncoderError = (error) => {
      if (encoderError) return;
      encoderError = error;
      rejectEncodingFailure(error);
    };
    const videoEncoder = new window.VideoEncoder({
      output: (chunk, metadata) => muxer.addVideoChunk(chunk, metadata),
      error: reportEncoderError,
    });
    const audioEncoder = new window.AudioEncoder({
      output: (chunk, metadata) => muxer.addAudioChunk(chunk, metadata),
      error: reportEncoderError,
    });
    const audioTracks = audioSetup.audioDest.stream.getAudioTracks();

    try {
      videoEncoder.configure({
        codec: "avc1.42001f",
        width: canvas.width,
        height: canvas.height,
        bitrate: 1_800_000,
        framerate: 24,
      });
      audioEncoder.configure({
        codec: "mp4a.40.2",
        sampleRate: 48_000,
        numberOfChannels: audioChannels,
        bitrate: 96_000,
      });

      const audioEncoding = encodeAudioTrack(audioTrack, audioEncoder, encodingFailure);
      audioEncoding.catch((error) => {
        reportEncoderError(error);
      });
      const startedAt = performance.now();
      audioSetup.start();
      await renderForDuration(context, startedAt, duration, async (_elapsed, frameIndex, timestamp) => {
        if (encoderError) throw encoderError;
        await Promise.race([waitForEncoderQueue(videoEncoder), encodingFailure]);
        const frame = new VideoFrame(canvas, {
          timestamp,
          duration: Math.round(1_000_000 / 24),
        });
        try {
          videoEncoder.encode(frame, {
            keyFrame: frameIndex === 0 || frameIndex % (24 * 5) === 0,
          });
        } finally {
          frame.close();
        }
      });

      audioTracks.forEach((track) => track.stop());
      await audioEncoding;
      await Promise.all([videoEncoder.flush(), audioEncoder.flush()]);
      if (encoderError) throw encoderError;
      muxer.finalize();
      if (!(target.buffer instanceof ArrayBuffer) || !target.buffer.byteLength) {
        throw new Error("The browser produced an empty MP4 file.");
      }
      return new Blob([target.buffer], { type: "video/mp4" });
    } finally {
      audioTracks.forEach((track) => track.stop());
      if (videoEncoder.state !== "closed") videoEncoder.close();
      if (audioEncoder.state !== "closed") audioEncoder.close();
    }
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

    const context = new AudioContextClass({ sampleRate: 48_000 });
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
    try {
      const context = canvas.getContext("2d", { alpha: false });
      if (!context) throw new Error("This browser could not create the video canvas.");
      context.setTransform(canvas.width / width, 0, 0, canvas.height / height, 0, 0);
      const browserMp4Supported = await supportsBrowserMp4();
      if (
        !browserMp4Supported &&
        (!window.MediaRecorder || typeof canvas.captureStream !== "function")
      ) {
        throw new Error("This browser cannot encode MP4 or record a compatible fallback video.");
      }

      audioSetup = await prepareAudio(duration);
      const totalDurationMs = audioSetup.totalDurationMs;
      const totalDuration = totalDurationMs / 1000;
      let videoBlob;
      let fileExtension;
      let conversionError = null;

      if (browserMp4Supported) {
        status.textContent = "Encoding browser-native H.264/AAC MP4...";
        videoBlob = await encodeBrowserMp4(context, totalDuration, audioSetup);
        fileExtension = "mp4";
      } else {
        status.textContent = "Browser-native H.264/AAC encoding unavailable; recording a compatible fallback video...";
        canvasStream = canvas.captureStream(24);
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
        if (!mimeType) {
          throw new Error("This browser does not support a compatible audio-and-video recording format.");
        }
        recorder = new MediaRecorder(combinedStream, {
          mimeType,
          videoBitsPerSecond: 1_800_000,
        });
        const chunks = [];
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
        videoBlob = recordedBlob;
        fileExtension = blobType.includes("webm") ? "webm" : "mp4";
        if (blobType.includes("webm")) {
          status.textContent = "Finalizing WhatsApp-ready MP4...";
          const formData = new FormData();
          formData.append("video", recordedBlob, "kazipro-olkalou-promo.webm");
          const csrfToken = document.querySelector('meta[name="csrf-token"]')?.content || "";
          const conversionController = typeof AbortController === "function"
            ? new AbortController()
            : null;
          const conversionTimeout = conversionController
            ? window.setTimeout(() => conversionController.abort(), 20_000)
            : null;
          try {
            const conversionResponse = await fetch("/api/convert-promo-mp4", {
              method: "POST",
              headers: { "X-CSRFToken": csrfToken },
              body: formData,
              signal: conversionController?.signal,
            });
            if (!conversionResponse.ok) {
              let errorMessage = `MP4 conversion failed (HTTP ${conversionResponse.status}).`;
              try {
                const errorBody = await conversionResponse.json();
                if (typeof errorBody.error === "string") errorMessage = errorBody.error;
                if (typeof errorBody.details === "string") {
                  errorMessage += ` ${errorBody.details}`;
                }
              } catch (error) {
                console.error("Could not read the MP4 conversion error response:", error);
              }
              throw new Error(errorMessage);
            }
            const convertedBlob = await conversionResponse.blob();
            if (!convertedBlob.size || !convertedBlob.type.includes("video/mp4")) {
              throw new Error("The converter returned an invalid MP4 file.");
            }
            videoBlob = convertedBlob;
            fileExtension = "mp4";
          } catch (error) {
            conversionError = error;
            fileExtension = "webm";
          } finally {
            if (conversionTimeout) window.clearTimeout(conversionTimeout);
          }
        }
      }

      videoUrl = URL.createObjectURL(videoBlob);
      preview.src = videoUrl;
      preview.hidden = false;
      preview.load();
      placeholder.hidden = true;
      const actualDuration = Math.ceil(totalDurationMs / 1000);
      download.href = videoUrl;
      download.download = `kazipro-olkalou-promo.${fileExtension}`;
      download.textContent =
        fileExtension === "mp4" ? "Download MP4" : "Download WebM";
      download.hidden = false;
      updateProgress(100);
      progressLabel.textContent = "Rendering video... 100%";
      if (fileExtension === "webm") {
        status.textContent = "Downloaded WebM video (MP4 server converter busy)";
        console.warn("MP4 conversion failed; using the recorded WebM video.", conversionError);
        download.click();
      } else {
        status.textContent = `Your ${actualDuration}-second H.264/AAC MP4, including the complete voiceover and ending hold, is ready to preview and download.`;
        download.click();
      }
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
    const duration = Number(durationSelect.value);
    placeholderDuration.textContent = duration === 60
      ? "Full Platform Walkthrough · Vertical 9:16"
      : `${duration}-second social highlight · Vertical 9:16`;
  });
})();
