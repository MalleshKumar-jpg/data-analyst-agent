// Shared timings, so everything on the page moves in the same way.

export const still = matchMedia("(prefers-reduced-motion: reduce)");
export const EASE = "cubic-bezier(0.2, 0.7, 0.2, 1)";

export function animate(element, frames, duration, delay = 0) {
  if (still.matches || document.hidden) return Promise.resolve();
  const options = { duration, delay, easing: EASE, fill: "backwards" };
  // An animation stops early if its element is removed, which is not a problem.
  return element.animate(frames, options).finished.catch(() => {});
}

export function fadeUp(element, delay = 0) {
  const frames = [{ opacity: 0, transform: "translateY(10px)" }, { opacity: 1, transform: "none" }];
  return animate(element, frames, 500, delay);
}

// Make an element, put text in it, and add it to its parent.
export function add(parent, tag, text = "", className = "") {
  const element = document.createElement(tag);
  element.textContent = text;
  if (className) element.className = className;
  parent.append(element);
  return element;
}
