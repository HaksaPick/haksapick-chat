// Native wheel scrolling remains in charge until the chat reaches a boundary.
// Explicitly forward only a new outward vertical delta to the nearest scrollable
// ancestor (or document), including when the app is embedded in a scrolling shell.
export function canScrollInDirection(top: number, max: number, delta: number): boolean {
  return delta > 0 ? top < max - 1 : delta < 0 ? top > 1 : false;
}
export function boundaryWheelDelta(deltaX: number, deltaY: number, deltaMode: number,
  lineHeight: number, pageHeight: number, top: number, max: number, ctrlKey: boolean, shiftKey: boolean): number {
  if (ctrlKey || shiftKey || !Number.isFinite(deltaY) || deltaY === 0 || Math.abs(deltaX) >= Math.abs(deltaY)) return 0;
  if (canScrollInDirection(top, max, deltaY)) return 0;
  return deltaY * (deltaMode === 1 ? lineHeight : deltaMode === 2 ? pageHeight : 1);
}
export function attachBoundaryWheel(viewport: HTMLElement): () => void {
  const doc = viewport.ownerDocument;
  const win = doc.defaultView;
  if (!win) return () => {};
  const onWheel = (event: WheelEvent) => {
    if (event.defaultPrevented || !event.cancelable) return;
    const delta = boundaryWheelDelta(event.deltaX, event.deltaY, event.deltaMode,
      parseFloat(win.getComputedStyle(viewport).lineHeight) || 16, viewport.clientHeight,
      viewport.scrollTop, viewport.scrollHeight - viewport.clientHeight, event.ctrlKey, event.shiftKey);
    if (!delta) return;
    // Preserve native scrolling for any nested scrollable region inside a message.
    for (let node = event.target instanceof Element ? event.target : null;
      node && node !== viewport; node = node.parentElement) {
      if (/^(auto|scroll|overlay)$/.test(win.getComputedStyle(node).overflowY)
        && canScrollInDirection(node.scrollTop, node.scrollHeight - node.clientHeight, delta)) return;
    }
    const page = doc.scrollingElement;
    for (let node = viewport.parentElement; node; node = node.parentElement) {
      if (node === page) break;
      if (/^(auto|scroll|overlay)$/.test(win.getComputedStyle(node).overflowY)
        && canScrollInDirection(node.scrollTop, node.scrollHeight - node.clientHeight, delta)) {
        event.preventDefault();
        node.scrollTop += delta;
        return;
      }
    }
    if (page && canScrollInDirection(page.scrollTop, page.scrollHeight - page.clientHeight, delta)) {
      event.preventDefault();
      page.scrollTop += delta;
    }
  };
  viewport.addEventListener('wheel', onWheel, { passive: false });
  return () => viewport.removeEventListener('wheel', onWheel);
}
