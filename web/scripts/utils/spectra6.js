const inks = [
  [0, 0, 0], [255, 255, 255], [255, 255, 0],
  [255, 0, 0], [0, 0, 255], [0, 255, 0],
];

function nearest(red, green, blue) {
  let best = Infinity;
  let match;
  for (const ink of inks) {
    const distance = (red - ink[0]) ** 2 + (green - ink[1]) ** 2 + (blue - ink[2]) ** 2;
    if (distance < best) {
      best = distance;
      match = ink;
    }
  }
  return match;
}

function quantize({ data, width, height }, dither) {
  // Padding on both sides discards diffusion beyond the paper edges.
  let current = new Float32Array((width + 2) * 3);
  let next = new Float32Array(current.length);
  for (let y = 0; y < height; y++) {
    for (let x = 0; x < width; x++) {
      const i = (y * width + x) * 4;
      const j = (x + 1) * 3;
      const ink = nearest(data[i] + current[j], data[i + 1] + current[j + 1], data[i + 2] + current[j + 2]);
      for (let channel = 0; channel < 3; channel++) {
        const k = j + channel;
        if (dither) {
          const error = (data[i + channel] + current[k] - ink[channel]) / 16;
          current[k + 3] += error * 7;
          next[k - 3] += error * 3;
          next[k] += error * 5;
          next[k + 3] += error;
        }
        data[i + channel] = ink[channel];
      }
    }
    [current, next] = [next, current];
    next.fill(0);
  }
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
  quantize(pixels, dither);
  ctx.putImageData(pixels, 0, 0);
}

export function png(canvas) {
  return new Promise((resolve, reject) => {
    canvas.toBlob(blob => blob ? resolve(blob) : reject(new Error("Could not encode PNG.")), "image/png");
  });
}
