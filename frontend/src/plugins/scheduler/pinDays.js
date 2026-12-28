// The pinned days still to come, earliest first.
export const comingPins = (pins, today) => [...new Set(pins || [])].filter((d) => d >= today).sort();

// The pinned days that new posts have just been put on.
export const usedPins = (pins, created) => comingPins(pins, "").filter((d) => (created || []).some((p) => p.date === d));

export const listDays = (names) => (names.length > 1 ? names.slice(0, -1).join(", ") + " and " + names[names.length - 1] : names[0] || "");
