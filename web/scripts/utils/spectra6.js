// Both arrays use the hardware signal order, including the gap at nibble 4.
const CANONICAL_PALETTE = [
  [0, 0, 0], [255, 255, 255], [255, 255, 0],
  [255, 0, 0], [0, 0, 255], [0, 255, 0]
];
const MEASURED_PALETTE = [
  [18, 12, 34], [223, 232, 238], [239, 226, 33],
  [116, 33, 19], [42, 89, 189], [86, 112, 107]
];

const rgbKey = (r, g, b) => (r << 16) | (g << 8) | b;
const signals = new Map(CANONICAL_PALETTE.map((ink, index) => [rgbKey(...ink), index]));

function readSignals(data, indices) {
  for (let i = 0; i < indices.length; i++) {
    const offset = i * 4;
    const index = signals.get(rgbKey(data[offset], data[offset + 1], data[offset + 2]));
    if (index === undefined) return false;
    indices[i] = index;
  }
  return true;
}

function nearest(red, green, blue) {
  let best = Infinity;
  let match;
  for (let index = 0; index < MEASURED_PALETTE.length; index++) {
    const ink = MEASURED_PALETTE[index];
    const distance = (red - ink[0]) ** 2 + (green - ink[1]) ** 2 + (blue - ink[2]) ** 2;
    if (distance < best) {
      best = distance;
      match = index;
    }
  }
  return match;
}

function quantize({ data, width, height }, dither) {
  const indices = new Uint8Array(width * height);
  if (readSignals(data, indices)) return indices;
  // Padding on both sides discards diffusion beyond the paper edges.
  let current = new Float32Array((width + 2) * 3);
  let next = new Float32Array(current.length);
  const rgb = new Float32Array(3);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = y * width + x;
      const j = (x + 1) * 3;
      for (let c = 0; c < 3; c++) {
        rgb[c] = Math.max(0, Math.min(255, data[i * 4 + c] + current[j + c]));
      }
      indices[i] = nearest(rgb[0], rgb[1], rgb[2]);
      if (!dither) continue;
      const ink = MEASURED_PALETTE[indices[i]];
      for (let c = 0; c < 3; c++) {
        const k = j + c;
        const error = (rgb[c] - ink[c]) / 16;
        current[k + 3] += error * 7;
        next[k - 3] += error * 3;
        next[k] += error * 5;
        next[k + 3] += error;
      }
    }
    [current, next] = [next, current];
    next.fill(0);
  }
  return indices;
}

function colorize(ctx, pixels, indices, palette) {
  const { data } = pixels;
  for (let i = 0; i < indices.length; i++) {
    const ink = palette[indices[i]];
    data[i * 4] = ink[0];
    data[i * 4 + 1] = ink[1];
    data[i * 4 + 2] = ink[2];
    data[i * 4 + 3] = 255;
  }
  ctx.putImageData(pixels, 0, 0);
}

export function paint(canvas, image, { fit, x, y, dither }) {
  const { width, height } = canvas;
  const ctx = canvas.getContext("2d", { willReadFrequently: true });
  const cover = fit === "cover";
  const scale = (cover ? Math.max : Math.min)(width / image.width, height / image.height);
  const w = image.width * scale;
  const h = image.height * scale;
  ctx.fillStyle = "white";
  ctx.fillRect(0, 0, width, height);
  ctx.drawImage(image, (width - w) * (cover ? x : 0.5), (height - h) * (cover ? y : 0.5), w, h);
  const pixels = ctx.getImageData(0, 0, width, height);
  const indices = quantize(pixels, dither);
  colorize(ctx, pixels, indices, MEASURED_PALETTE);
  return indices;
}

export function png(canvas, indices) {
  // Use the preview's exact decisions without repainting the visible canvas.
  const output = canvas.cloneNode(false);
  const ctx = output.getContext("2d");
  colorize(ctx, ctx.createImageData(output.width, output.height), indices, CANONICAL_PALETTE);
  return new Promise((resolve, reject) => {
    output.toBlob(blob => blob ? resolve(blob) : reject(new Error("Could not encode PNG.")), "image/png");
  });
}
