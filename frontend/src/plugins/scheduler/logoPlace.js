const clamp = (v, lo, hi) => Math.min(Math.max(v, lo), hi);
const LOGO_CAP = 0.6;
export const SIZE_RANGE = [3, 60];
export const OPACITY_RANGE = [10, 100];

// The logo's box as a share (0 to 1) of the picture. Same sums as _logo_spot in services/brand_kit.py.
export function logoBox(place, shape) {
  const aspect = shape.width / shape.height;
  const tall = clamp((place.size / 100) * shape.logoRatio * aspect, 0, LOGO_CAP);
  const wide = tall / aspect / shape.logoRatio;
  const pad = place.backed ? tall * 0.14 : 0;
  const w = wide + (2 * pad) / aspect;
  const h = tall + 2 * pad;
  return { w, h, pad: pad / aspect, left: (Math.max(1 - w, 0) * place.x) / 100, top: (Math.max(1 - h, 0) * place.y) / 100 };
}

// Moves by a share of the picture and stays inside it.
export function movePlace(place, shape, dx, dy) {
  const b = logoBox(place, shape);
  const to = (at, room) => (room > 0 ? clamp((at / room) * 100, 0, 100) : 0);
  return { ...place, x: to(b.left + dx, 1 - b.w), y: to(b.top + dy, 1 - b.h) };
}
