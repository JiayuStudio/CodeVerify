// Optional adapters for an approved test page. No injection, navigation, submission or file access.
export function layout(selectors) {
  const nodes = Object.create(null);
  for (const [key, selector] of Object.entries(selectors)) {
    const matches = document.querySelectorAll(selector);
    if (matches.length !== 1) throw Error("Selector must match once: " + key);
    const el = matches[0];
    const rect = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    const rgb = style.color.match(/^rgb\((\d+),\s*(\d+),\s*(\d+)\)$/);
    const color = rgb ? "#" + rgb.slice(1).map(v => Number(v).toString(16).padStart(2, "0")).join("") : style.color;
    const top = [0.25, 0.5, 0.75].every(x =>
      [0.25, 0.5, 0.75].every(y => el.contains(document.elementFromPoint(
        rect.left + x * rect.width, rect.top + y * rect.height))));
    nodes[key] = {
      box: [rect.left, rect.top, rect.width, rect.height].map(Math.round),
      font: Math.round(parseFloat(style.fontSize)), color,
      top: top && style.visibility === "visible" && Number(style.opacity) > 0 &&
        (!el.checkVisibility || el.checkVisibility({opacityProperty: true, visibilityProperty: true}))
    };
  }
  return {viewport: [innerWidth, innerHeight], nodes};
}

// Record only whitelisted test observations passed back by the operator's test runner.
export function recorder() {
  const events = [], requests = [];
  return {
    step(action, target, result) { events.push(structuredClone({action, target, result})); },
    response(method, path, key, status, body, ms) {
      if (!path.startsWith("/") || /[?#]/.test(path)) throw Error("Use a route without query data");
      requests.push(structuredClone({method, path, key, status, body, ms: Math.ceil(ms)}));
    },
    flow(reopened) { return structuredClone({events, reopened}); },
    api(readback) { return structuredClone({requests, readback}); }
  };
}
