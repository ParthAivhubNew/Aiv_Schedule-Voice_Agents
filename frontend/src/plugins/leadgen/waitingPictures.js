const TURNS_BACK = 2;

// Pictures sent a moment ago that no card has used yet, so answering the assistant's question does not lose them.
export function waitingPictures(messages) {
  let turns = 0;
  for (let i = messages.length - 1; i >= 0 && turns < TURNS_BACK; i -= 1) {
    const m = messages[i];
    if (m.proposals?.length) return [];
    if (m.role === "user") {
      if (m.pictures?.length) return m.pictures;
      turns += 1;
    }
  }
  return [];
}
