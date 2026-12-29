// Draws a chart as SVG. The server sends the numbers and the scales it used for the saved
// image, so nothing is calculated again here, only placed.
import { add, animate } from "./motion.js";

const TIP_SPACE = 34; // room above the plot, so the hover text never covers a label
const LETTER = 6.7; // about the width of one letter in pixels

const color = (number) => `var(--chart-${number + 1})`;
const cut = (text, length) => (text.length > length ? text.slice(0, length - 1) + "…" : text);

function svg(parent, tag, attributes = {}, text = "") {
  const element = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) element.setAttribute(name, value);
  element.textContent = text;
  parent.append(element);
  return element;
}

export function showChart(parent, chart) {
  const box = add(parent, "div", "", "chart");
  box.tabIndex = 0;
  box.setAttribute("role", "group");
  box.setAttribute("aria-label", `${chart.alt} Use the arrow keys to read each value.`);
  const picture = svg(box, "svg", { "aria-hidden": "true" });
  const tip = add(box, "div", "", "tip");
  tip.setAttribute("role", "status");
  addLegend(parent, chart);

  let points = [];
  let width = 0;
  let current = -1;

  function redraw() {
    if (!box.clientWidth || box.clientWidth === width) return;
    const first = width === 0;
    width = box.clientWidth;
    picture.replaceChildren();
    points = chart.type === "pie"
      ? drawPie(picture, chart, width, first)
      : drawAxes(picture, chart, width, first);
    hide();
  }

  function show(number) {
    current = number;
    const point = points[number];
    clearPointer();
    tip.textContent = point.text;
    const pointer = svg(picture, "g", { class: "pointer" });
    svg(pointer, "circle", { cx: point.x, cy: point.y, r: 7 });
    const [wide, tall] = [tip.offsetWidth, tip.offsetHeight];
    let left = point.x - wide / 2;
    let top = point.y > tall + 14 ? point.y - tall - 14 : point.y + 14;
    if (chart.view.sideways) {
      const after = point.x + 60;
      left = after + wide <= width ? after : point.x - wide - 14;
      top = point.y - tall / 2;
    } else if (["bar", "line"].includes(chart.type)) {
      top = 18;
      const end = point.y - 26;
      if (end > top + tall) {
        svg(pointer, "line", { x1: point.x, x2: point.x, y1: top + tall, y2: end });
      }
    }
    left = Math.min(Math.max(left, 0), width - wide);
    tip.style.transform = `translate(${left}px, ${top}px)`;
    tip.classList.add("shown");
  }

  function clearPointer() {
    picture.querySelector(".pointer")?.remove();
  }

  function hide() {
    current = -1;
    clearPointer();
    tip.classList.remove("shown");
  }

  function showNearest(event) {
    const area = box.getBoundingClientRect();
    const x = event.clientX - area.left;
    const y = event.clientY - area.top;
    // For bars and lines, the place along the names matters most.
    const [acrossWeight, upWeight] = ["pie", "scatter"].includes(chart.type) ? [1, 1]
      : chart.view.sideways ? [1, 40] : [40, 1];
    let best = 0;
    let shortest = Infinity;
    points.forEach((point, number) => {
      const distance = acrossWeight * (point.x - x) ** 2 + upWeight * (point.y - y) ** 2;
      if (distance < shortest) [best, shortest] = [number, distance];
    });
    if (best !== current) show(best);
  }

  box.addEventListener("pointermove", showNearest);
  box.addEventListener("pointerdown", showNearest);
  box.addEventListener("pointerleave", hide);
  box.addEventListener("blur", hide);
  box.addEventListener("keydown", (event) => {
    const step = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[event.key];
    if (event.key === "Escape") hide();
    if (!step) return;
    event.preventDefault();
    show(current < 0 ? 0 : (current + step + points.length) % points.length);
  });
  redraw();
  new ResizeObserver(redraw).observe(box);
}

function addLegend(parent, chart) {
  const names = Object.keys(chart.series);
  const items = chart.type === "pie"
    ? slices(chart).map((slice) => `${slice.name} (${slice.share})`)
    : names.length > 1 ? names : [];
  if (!items.length) return;
  const legend = add(parent, "ul", "", "legend");
  items.forEach((text, number) => {
    const item = add(legend, "li");
    add(item, "i").style.background = color(number);
    item.append(text);
  });
}

function drawAxes(picture, chart, width, first) {
  const { view } = chart;
  const sideways = view.sideways;
  const [below, beside] = sideways ? [view.values, view.names] : [view.names, view.values];
  const names = Object.keys(chart.series);
  const longest = (texts) => Math.max(...texts.map((text) => text.length)) * LETTER;

  const besideTexts = sideways ? view.labels : beside.ticks.map((tick) => tick.text);
  const left = Math.min(longest(besideTexts) + 12, width * 0.4);
  const right = 16;
  const top = sideways ? 26 : 34 + TIP_SPACE;
  const inside = width - left - right;

  // Labels that do not fit are turned for bars, and thinned out for lines.
  const band = inside / view.labels.length;
  const belowTexts = chart.type === "bar" && !sideways ? view.labels : below.ticks.map((t) => t.text);
  const gap = chart.type === "bar" && !sideways ? band : inside / Math.max(below.ticks.length, 1);
  const tight = longest(belowTexts) + 4 > gap;
  const turned = tight && chart.type === "bar" && !sideways;
  const every = turned ? Math.ceil(16 / band) : tight ? Math.ceil((longest(belowTexts) + 4) / gap) : 1;
  const labelSpace = turned ? Math.min(longest(belowTexts), 16 * LETTER) * 0.65 + 18 : 24;

  const lines = below.name.split("\n").filter(Boolean);
  const bottom = labelSpace + lines.length * 18 + 4;
  const tall = sideways
    ? view.labels.length * (names.length > 1 ? 16 * names.length + 10 : 32)
    : Math.min(Math.max(width * 0.34, 210), 330);
  const height = top + tall + bottom;
  picture.setAttribute("viewBox", `0 0 ${width} ${height}`);
  picture.style.height = `${height}px`;

  const across = (value) => left + ((value - below.low) / (below.high - below.low)) * inside;
  const up = (value) => top + (1 - (value - beside.low) / (beside.high - beside.low)) * tall;

  svg(picture, "text", { class: "axis-name", x: 0, y: 12 }, beside.name);
  lines.forEach((line, number) => svg(picture, "text", {
    class: "axis-name", x: left + inside / 2, y: top + tall + labelSpace + 14 + number * 18,
    "text-anchor": "middle",
  }, line));

  if (sideways) {
    for (const tick of below.ticks) {
      const x = across(tick.value);
      svg(picture, "line", { class: "grid", x1: x, x2: x, y1: top, y2: top + tall });
      svg(picture, "text", { x, y: top + tall + 18, "text-anchor": "middle" }, tick.text);
    }
  } else {
    for (const tick of beside.ticks) {
      const y = up(tick.value);
      svg(picture, "line", { class: "grid", x1: left, x2: left + inside, y1: y, y2: y });
      svg(picture, "text", { x: left - 8, y: y + 4, "text-anchor": "end" }, tick.text);
    }
    const ticks = chart.type === "bar"
      ? view.labels.map((text, number) => ({ x: left + band * (number + 0.5), text }))
      : below.ticks.map((tick) => ({ x: across(tick.value), text: tick.text }));
    ticks.forEach(({ x, text }, number) => {
      if (number % every) return;
      const y = top + tall + 18;
      const turn = turned ? { "text-anchor": "end", transform: `rotate(-40 ${x} ${y})` } : {};
      svg(picture, "text", { x, y, "text-anchor": "middle", ...turn }, turned ? cut(text, 16) : text);
    });
  }

  const draw = { bar: drawBars, line: drawLines, scatter: drawPoints }[chart.type];
  const points = draw(picture, chart, { across, up, band, left, top, tall, inside }, first);
  if (!sideways) {
    svg(picture, "line", { class: "base", x1: left, x2: left + inside, y1: top + tall, y2: top + tall });
  }
  return points;
}

function pointText(chart, name, number) {
  const label = name ? `${chart.view.labels[number]}, ${name}` : chart.view.labels[number];
  return `${label}: ${chart.view.texts[name][number]}`;
}

function drawBars(picture, chart, place, first) {
  const { view } = chart;
  const names = Object.keys(chart.series);
  const count = view.labels.length;
  const band = view.sideways ? place.tall / count : place.band;
  const thick = (band * 0.76) / names.length;
  const points = [];

  names.forEach((name, order) => {
    const values = chart.series[name];
    const highest = Math.max(...values);
    const lowest = Math.min(...values);
    values.forEach((value, number) => {
      const paint = names.length > 1 ? color(order)
        : value === highest ? "var(--teal)" : "var(--teal-soft)";
      const side = number * band + band * 0.12 + order * thick;
      const from = view.sideways ? place.across(0) : place.up(0);
      const to = view.sideways ? place.across(value) : place.up(value);
      const start = Math.min(from, to);
      const long = Math.abs(to - from);
      const middle = side + thick / 2;
      const shape = view.sideways
        ? { x: start, y: place.top + side, width: long, height: thick }
        : { x: place.left + side, y: start, width: thick, height: long };
      const bar = svg(picture, "rect", { ...shape, "data-value": value });
      bar.style.fill = paint;
      bar.style.transformOrigin = view.sideways ? `${from}px 0` : `0 ${from}px`;
      if (first) {
        const flat = view.sideways ? "scaleX(0)" : "scaleY(0)";
        animate(bar, [{ transform: flat }, { transform: "none" }], 600, Math.min(number * 35, 400));
      }

      const point = view.sideways
        ? { x: to, y: place.top + middle } : { x: place.left + middle, y: to };
      points.push({ ...point, text: pointText(chart, name, number) });

      const short = view.short[name][number];
      const fits = view.sideways || short.length * LETTER < band + 24;
      if (names.length === 1 && [highest, lowest].includes(value) && fits) {
        const at = view.sideways
          ? { x: point.x + (value < 0 ? -6 : 6), y: point.y + 4, "text-anchor": value < 0 ? "end" : "start" }
          : { x: point.x, y: point.y + (value < 0 ? 16 : -7), "text-anchor": "middle" };
        const label = svg(picture, "text", at, short);
        if (first) animate(label, [{ opacity: 0 }, { opacity: 1 }], 300, 450);
      }
    });
  });
  if (names.length > 1) points.sort((a, b) => (view.sideways ? a.y - b.y : a.x - b.x));
  return points;
}

function drawLines(picture, chart, place, first) {
  const { view } = chart;
  const names = Object.keys(chart.series);
  const points = [];
  names.forEach((name, order) => {
    const values = chart.series[name];
    const spots = values.map((value, number) => [place.across(view.places[number]), place.up(value)]);
    const path = "M" + spots.map((spot) => spot.join(" ")).join("L");

    // Shading is only honest when the axis starts at zero.
    if (names.length === 1 && view.values.low === 0) {
      const ground = place.up(0);
      const area = svg(picture, "path", {
        d: `${path}L${spots.at(-1)[0]} ${ground}L${spots[0][0]} ${ground}Z`, "fill-opacity": 0.25,
      });
      area.style.fill = "var(--teal-soft)";
      if (first) animate(area, [{ opacity: 0 }, { opacity: 1 }], 500, 500);
    }

    const line = svg(picture, "path", { class: "line", d: path });
    line.style.stroke = color(order);
    if (first) {
      const long = line.getTotalLength();
      const dashes = { strokeDasharray: `${long} ${long}` };
      animate(line, [
        { ...dashes, strokeDashoffset: long }, { ...dashes, strokeDashoffset: 0 },
      ], 700);
    }

    const high = values.indexOf(Math.max(...values));
    const low = values.indexOf(Math.min(...values));
    spots.forEach(([x, y], number) => {
      points.push({ x, y, text: pointText(chart, name, number) });
      const isHigh = names.length === 1 && number === high;
      if (values.length > 31 && !isHigh) return;
      const dot = svg(picture, "circle", { cx: x, cy: y, r: isHigh ? 6 : 3.5, "data-value": values[number] });
      dot.style.fill = color(order);
      if (first) animate(dot, [{ opacity: 0 }, { opacity: 1 }], 250, (600 * number) / values.length);
    });
    if (names.length > 1) return;
    for (const number of new Set([high, low])) {
      const [x, y] = spots[number];
      const label = svg(picture, "text", {
        x, y: number === high ? y - 12 : y + 20, "text-anchor": "middle",
      }, view.short[name][number]);
      if (first) animate(label, [{ opacity: 0 }, { opacity: 1 }], 300, 600);
    }
  });
  if (names.length > 1) points.sort((a, b) => a.x - b.x);
  return points;
}

function drawPoints(picture, chart, place, first) {
  const group = svg(picture, "g", { "fill-opacity": 0.5 });
  group.style.fill = color(0);
  const values = Object.values(chart.series)[0];
  const points = values.map((value, number) => {
    const point = { x: place.across(chart.x[number]), y: place.up(value) };
    svg(group, "circle", { cx: point.x, cy: point.y, r: 3.5 });
    return { ...point, text: `${chart.view.labels[number]}, ${Object.values(chart.view.texts)[0][number]}` };
  });
  if (first) animate(group, [{ opacity: 0 }, { opacity: 1 }], 600);
  return points;
}

function slices(chart) {
  const [name] = Object.keys(chart.series);
  const values = chart.series[name];
  const total = values.reduce((sum, value) => sum + value, 0);
  return chart.x
    .map((label, number) => ({
      name: label, value: values[number], text: chart.view.texts[name][number],
      part: values[number] / total, share: `${((100 * values[number]) / total).toFixed(1)}%`,
    }))
    .sort((a, b) => b.value - a.value || (a.name < b.name ? 1 : -1));
}

function drawPie(picture, chart, width, first) {
  const size = Math.min(width, 300);
  const radius = size / 2 - 8;
  const middle = { x: width / 2, y: size / 2 };
  picture.setAttribute("viewBox", `0 0 ${width} ${size}`);
  picture.style.height = `${size}px`;
  const at = (turn, distance) => [
    middle.x + distance * Math.sin(turn * 2 * Math.PI),
    middle.y - distance * Math.cos(turn * 2 * Math.PI),
  ];

  let start = 0;
  return slices(chart).map((slice, number) => {
    const end = start + slice.part;
    const shape = slice.part > 0.9999
      ? svg(picture, "circle", { cx: middle.x, cy: middle.y, r: radius })
      : svg(picture, "path", {
        d: `M${middle.x} ${middle.y}L${at(start, radius).join(" ")}`
          + `A${radius} ${radius} 0 ${slice.part > 0.5 ? 1 : 0} 1 ${at(end, radius).join(" ")}Z`,
        stroke: "#fff", "stroke-width": 2,
      });
    shape.style.fill = color(number);
    if (first) {
      shape.style.transformOrigin = `${middle.x}px ${middle.y}px`;
      const small = { opacity: 0, transform: "scale(0.85)" };
      animate(shape, [small, { opacity: 1, transform: "none" }], 500, number * 60);
    }
    const [x, y] = at((start + end) / 2, radius * 0.65);
    start = end;
    return { x, y, text: `${slice.name}: ${slice.text} (${slice.share})` };
  });
}
