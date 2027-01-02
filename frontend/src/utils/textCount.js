const n = (x) => x.toLocaleString("en-GB");
const ALWAYS_TO = 1500; // boxes up to this size show their counter from the start; bigger ones from half full
const SMALL = 200; // names and titles: only when nearly full

export function countLabel(length, max) {
  if (!(max > 0)) return null;
  const from = max < SMALL ? max * 0.8 : max <= ALWAYS_TO ? 0 : max / 2;
  if (length < from) return null;
  const text = `${n(length)} of ${n(max)} characters`;
  if (length > max) return { text: `${text}: ${n(length - max)} too many`, full: true };
  return { text: length === max ? `${text}: no room left` : text, full: length === max };
}

// How many characters of a paste the box will drop.
export function pasteCut({ length, selected = 0, pasted, max }) {
  return max > 0 ? Math.max(0, length - selected + pasted - max) : 0;
}

export const cutLabel = (cut, max) => `${n(cut)} ${cut === 1 ? "character was" : "characters were"} left out: this box holds ${n(max)}`;
