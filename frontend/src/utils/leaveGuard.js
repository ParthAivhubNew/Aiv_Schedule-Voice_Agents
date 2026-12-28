// A screen with unsaved changes asks before anything takes the person away from it.
let guard = null; // { ask, waiting }

export function guardLeaving(ask) {
  const mine = { ask, waiting: [] };
  guard = mine;
  const here = window.location.href;
  const onUnload = (e) => { e.preventDefault(); e.returnValue = ""; };
  // Runs before the app's own Back handling, puts the address back and asks first.
  const onPop = (e) => {
    if (guard !== mine || window.location.href === here) return;
    e.stopImmediatePropagation();
    window.history.pushState(null, "", here);
    leaveFirst(() => window.history.back());
  };
  window.addEventListener("beforeunload", onUnload);
  window.addEventListener("popstate", onPop, true);
  return () => {
    if (guard === mine) guard = null;
    window.removeEventListener("beforeunload", onUnload);
    window.removeEventListener("popstate", onPop, true);
  };
}

// Runs go now, or once the person has chosen to leave. One click can ask for several moves, so they wait in order.
export function leaveFirst(go) {
  if (!guard) { go(); return; }
  guard.waiting.push(go);
  if (guard.waiting.length === 1) guard.ask();
}

// Drops the waiting moves and hands them back, so a save can finish before they are made.
export function stay() {
  const list = guard ? guard.waiting : [];
  if (guard) guard.waiting = [];
  return list;
}

export function leaveNow(list = stay()) {
  guard = null;
  list.forEach((go) => go());
}
