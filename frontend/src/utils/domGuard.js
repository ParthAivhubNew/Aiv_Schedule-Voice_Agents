// Browser translators (Edge, Google Translate) and some extensions swap React's text nodes for
// their own <font> wrappers. React then asks to remove or insert next to a node that is no longer
// where it left it, the browser throws "The node to be removed is not a child of this node", and
// the whole section falls over. This guard turns those two calls into no-ops / plain appends when
// the node has moved, and logs it so we can see how often it happens.
// See https://github.com/facebook/react/issues/11538.

const MARK = "__outreachDomGuard";

export function installDomGuard(NodeClass = typeof Node === "function" ? Node : null, log = console.warn) {
  if (!NodeClass || !NodeClass.prototype || NodeClass.prototype[MARK]) return false;
  const proto = NodeClass.prototype;
  const originalRemoveChild = proto.removeChild;
  const originalInsertBefore = proto.insertBefore;

  proto.removeChild = function removeChild(child) {
    if (child && child.parentNode !== this) {
      log("[domGuard] removeChild skipped: the node was moved by something outside the app (often a translator).", child);
      return child;
    }
    return originalRemoveChild.call(this, child);
  };

  proto.insertBefore = function insertBefore(newNode, referenceNode) {
    if (referenceNode && referenceNode.parentNode !== this) {
      log("[domGuard] insertBefore fell back to append: the reference node was moved by something outside the app (often a translator).", referenceNode);
      return originalInsertBefore.call(this, newNode, null);
    }
    return originalInsertBefore.call(this, newNode, referenceNode);
  };

  Object.defineProperty(proto, MARK, { value: true });
  return true;
}

// The errors a moved node produces, so an error boundary can redraw instead of giving up.
export function isDomMoveError(error) {
  const msg = String(error?.message || "");
  return error?.name === "NotFoundError"
    || (/(removeChild|insertBefore)/.test(msg) && /not a child of this node/i.test(msg));
}
