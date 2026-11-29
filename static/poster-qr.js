(() => {
  const posterTool = document.querySelector(".poster-tool");
  const poster = document.querySelector(".a4-poster[data-qr-url]");
  const qrContainer = document.getElementById("poster-qr");
  const printButton = document.getElementById("print-poster");
  const stickerQrContainers = document.querySelectorAll(".sticker-qr");
  const layoutButtons = document.querySelectorAll("[data-poster-layout-select]");
  if (!posterTool || !poster || !qrContainer || !printButton) return;

  document.documentElement.dataset.posterLayout = posterTool.dataset.posterLayout || "wall";
  layoutButtons.forEach((button) => {
    button.addEventListener("click", () => {
      const layout = button.dataset.posterLayoutSelect;
      if (layout !== "wall" && layout !== "stickers") return;
      posterTool.dataset.posterLayout = layout;
      document.documentElement.dataset.posterLayout = layout;
      layoutButtons.forEach((item) => {
        item.setAttribute("aria-pressed", String(item === button));
      });
    });
  });

  const version = 5;
  const size = version * 4 + 17;

  function appendBits(bits, value, count) {
    for (let index = count - 1; index >= 0; index -= 1) {
      bits.push((value >>> index) & 1);
    }
  }

  function multiplyField(a, b) {
    let result = 0;
    for (let index = 7; index >= 0; index -= 1) {
      result = (result << 1) ^ (((result >>> 7) & 1) * 0x11d);
      result ^= ((b >>> index) & 1) * a;
    }
    return result;
  }

  function makeDataCodewords(text) {
    const bytes = Array.from(new TextEncoder().encode(text));
    const dataCapacity = 108;
    if (bytes.length > 106) throw new Error("The poster URL is too long for its QR code.");

    const bits = [];
    appendBits(bits, 0b0100, 4);
    appendBits(bits, bytes.length, 8);
    bytes.forEach((byte) => appendBits(bits, byte, 8));
    appendBits(bits, 0, Math.min(4, dataCapacity * 8 - bits.length));
    while (bits.length % 8) bits.push(0);

    const data = [];
    for (let index = 0; index < bits.length; index += 8) {
      data.push(bits.slice(index, index + 8).reduce((value, bit) => (value << 1) | bit, 0));
    }
    for (let pad = 0; data.length < dataCapacity; pad += 1) {
      data.push(pad % 2 === 0 ? 0xec : 0x11);
    }
    return data;
  }

  function makeErrorCorrection(data, degree) {
    let generator = [1];
    let root = 1;
    for (let index = 0; index < degree; index += 1) {
      const next = new Array(generator.length + 1).fill(0);
      generator.forEach((coefficient, position) => {
        next[position] ^= coefficient;
        next[position + 1] ^= multiplyField(coefficient, root);
      });
      generator = next;
      root = multiplyField(root, 2);
    }

    const remainder = new Array(degree).fill(0);
    data.forEach((codeword) => {
      const factor = codeword ^ remainder.shift();
      remainder.push(0);
      remainder.forEach((value, index) => {
        remainder[index] = value ^ multiplyField(generator[index + 1], factor);
      });
    });
    return remainder;
  }

  function setFunctionModule(modules, reserved, x, y, dark) {
    if (x < 0 || y < 0 || x >= size || y >= size) return;
    modules[y][x] = dark;
    reserved[y][x] = true;
  }

  function addFinder(modules, reserved, centerX, centerY) {
    for (let dy = -4; dy <= 4; dy += 1) {
      for (let dx = -4; dx <= 4; dx += 1) {
        const distance = Math.max(Math.abs(dx), Math.abs(dy));
        setFunctionModule(
          modules,
          reserved,
          centerX + dx,
          centerY + dy,
          distance !== 2 && distance !== 4,
        );
      }
    }
  }

  function addAlignment(modules, reserved, centerX, centerY) {
    for (let dy = -2; dy <= 2; dy += 1) {
      for (let dx = -2; dx <= 2; dx += 1) {
        setFunctionModule(
          modules,
          reserved,
          centerX + dx,
          centerY + dy,
          Math.max(Math.abs(dx), Math.abs(dy)) !== 1,
        );
      }
    }
  }

  function formatCodewords(mask) {
    const data = (0b01 << 3) | mask;
    let remainder = data << 10;
    for (let index = 14; index >= 10; index -= 1) {
      if ((remainder >>> index) & 1) remainder ^= 0x537 << (index - 10);
    }
    return ((data << 10) | remainder) ^ 0x5412;
  }

  function makeMatrix(text) {
    const modules = Array.from({ length: size }, () => new Array(size).fill(false));
    const reserved = Array.from({ length: size }, () => new Array(size).fill(false));

    addFinder(modules, reserved, 3, 3);
    addFinder(modules, reserved, size - 4, 3);
    addFinder(modules, reserved, 3, size - 4);
    addAlignment(modules, reserved, 30, 30);

    for (let index = 8; index < size - 8; index += 1) {
      setFunctionModule(modules, reserved, index, 6, index % 2 === 0);
      setFunctionModule(modules, reserved, 6, index, index % 2 === 0);
    }

    for (let index = 0; index <= 5; index += 1) {
      setFunctionModule(modules, reserved, 8, index, false);
    }
    setFunctionModule(modules, reserved, 8, 7, false);
    setFunctionModule(modules, reserved, 8, 8, false);
    setFunctionModule(modules, reserved, 7, 8, false);
    for (let index = 9; index < 15; index += 1) {
      setFunctionModule(modules, reserved, 14 - index, 8, false);
    }
    for (let index = 0; index < 8; index += 1) {
      setFunctionModule(modules, reserved, size - 1 - index, 8, false);
    }
    for (let index = 8; index < 15; index += 1) {
      setFunctionModule(modules, reserved, 8, size - 15 + index, false);
    }
    setFunctionModule(modules, reserved, 8, size - 8, true);

    const data = makeDataCodewords(text);
    const codewords = data.concat(makeErrorCorrection(data, 26));
    const bits = [];
    codewords.forEach((codeword) => appendBits(bits, codeword, 8));
    let bitIndex = 0;
    for (let right = size - 1; right >= 1; right -= 2) {
      if (right === 6) right = 5;
      const upward = ((right + 1) & 2) === 0;
      for (let vertical = 0; vertical < size; vertical += 1) {
        const y = upward ? size - 1 - vertical : vertical;
        for (let offset = 0; offset < 2; offset += 1) {
          const x = right - offset;
          if (reserved[y][x]) continue;
          const value = bitIndex < bits.length ? bits[bitIndex] : 0;
          modules[y][x] = Boolean(value ^ Number((x + y) % 2 === 0));
          bitIndex += 1;
        }
      }
    }

    const format = formatCodewords(0);
    const formatBit = (index) => Boolean((format >>> index) & 1);
    for (let index = 0; index <= 5; index += 1) {
      modules[index][8] = formatBit(index);
    }
    modules[7][8] = formatBit(6);
    modules[8][8] = formatBit(7);
    modules[8][7] = formatBit(8);
    for (let index = 9; index < 15; index += 1) {
      modules[8][14 - index] = formatBit(index);
    }
    for (let index = 0; index < 8; index += 1) {
      modules[8][size - 1 - index] = formatBit(index);
    }
    for (let index = 8; index < 15; index += 1) {
      modules[size - 15 + index][8] = formatBit(index);
    }
    modules[size - 8][8] = true;
    return modules;
  }

  function drawQrCode(text) {
    const matrix = makeMatrix(text);
    const quietZone = 4;
    const svgSize = size + quietZone * 2;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", `0 0 ${svgSize} ${svgSize}`);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Scan to open KaziPro booking form");
    svg.setAttribute("shape-rendering", "crispEdges");
    const background = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    background.setAttribute("width", String(svgSize));
    background.setAttribute("height", String(svgSize));
    background.setAttribute("fill", "#ffffff");
    const path = document.createElementNS("http://www.w3.org/2000/svg", "path");
    const darkModules = [];
    matrix.forEach((row, y) => {
      row.forEach((dark, x) => {
        if (dark) darkModules.push(`M${x + quietZone} ${y + quietZone}h1v1h-1z`);
      });
    });
    path.setAttribute("d", darkModules.join(""));
    path.setAttribute("fill", "#10251c");
    svg.append(background, path);
    qrContainer.replaceChildren(svg);
  }

  try {
    drawQrCode(poster.dataset.qrUrl);
    const qrCode = qrContainer.querySelector("svg");
    if (qrCode) {
      stickerQrContainers.forEach((container) => {
        container.replaceChildren(qrCode.cloneNode(true));
      });
    }
  } catch (error) {
    qrContainer.textContent = "QR code could not be generated. Use the link below to book.";
    stickerQrContainers.forEach((container) => {
      container.textContent = "Open kazipro.elysee.co.ke/get-help";
    });
    console.error("Poster QR generation failed:", error);
  }
  printButton.addEventListener("click", () => window.print());
})();
