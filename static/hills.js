// Soft moving hills behind the whole page, drawn with a small WebGL program. They start
// behind the top panel and settle along the bottom of the window as the page scrolls.
// Returns a function that says whether a question is running. Without WebGL, the still
// version in style.css is shown.

const VERTEX = `
attribute vec2 corner;
void main() { gl_Position = vec4(corner, 0.0, 1.0); }`;

const FRAGMENT = `
precision highp float;
uniform vec2 size;     // the window, in pixels of the page
uniform float scale;   // pixels of the canvas for each pixel of the page
uniform float tall;    // height of the hills
uniform vec4 bases;    // where each hill stands, from the bottom of the window
uniform vec2 pointer;
uniform float time;
uniform float energy;

float random(vec2 p) { return fract(sin(dot(p, vec2(12.99, 78.23))) * 43758.55); }

void main() {
  vec2 spot = gl_FragCoord.xy / scale;
  float across = spot.x / size.x;
  float wide = spot.x / 284.0 * 0.32;
  vec4 color = vec4(0.0);
  for (int i = 0; i < 4; i++) {
    float n = float(i);
    float base = i == 0 ? bases.x : i == 1 ? bases.y : i == 2 ? bases.z : bases.w;
    float y = (spot.y - base) / tall;
    float x = wide * (1.0 + n * 0.22) + n * 2.4 + pointer.x * 0.05 * (n + 1.0);
    float hill = 0.76 - n * 0.14
      + 0.15 * sin(x * 2.1 + time * (0.10 + n * 0.03))
      + 0.06 * sin(x * 4.3 - time * 0.13 + n);
    float near = across - pointer.x;
    hill += 0.05 * pointer.y * exp(-near * near * 14.0);
    vec3 paint = vec3(0.44, 0.53, 0.66);
    if (i == 1) paint = vec3(0.33, 0.58, 0.47);
    if (i == 2) paint = vec3(0.80, 0.93, 0.38);
    if (i == 3) paint = vec3(0.42, 0.62, 0.36);
    float light = 0.5 + 0.5 * sin(x * 3.0 + y * 4.0 + n * 1.7 + time * 0.08);
    paint = mix(paint, vec3(0.90, 0.97, 0.80), light * (0.22 + 0.30 * energy));
    float cover = smoothstep(hill + 0.05, hill - 0.13, y) * 0.9;
    cover *= smoothstep(1.0, 0.78, y) * smoothstep(0.0, 0.24, y);
    color = mix(color, vec4(paint, 1.0), cover);
  }
  float grain = (random(gl_FragCoord.xy) - 0.5) * 0.09;
  gl_FragColor = vec4(color.rgb + grain * color.a, color.a);
}`;

const FRAME = 1000 / 30; // milliseconds, so 30 pictures a second at most

const SCALE = 0.6; // the hills are blurred, so fewer pixels than the screen has are enough
const START_TALL = 284;

const smooth = (part) => part * part * (3 - 2 * part);
const limit = (value) => Math.min(Math.max(value, 0), 1);
const between = (from, to, part) => from + (to - from) * part;

export function startHills(canvas, panel, still) {
  const gl = canvas.getContext("webgl", { antialias: false, powerPreference: "low-power" });
  const program = gl && buildProgram(gl);
  if (!program) return () => {};

  const box = canvas.parentElement;
  box.classList.add("live");
  const place = (name) => gl.getUniformLocation(program, name);
  const names = ["size", "scale", "tall", "bases", "pointer", "time", "energy"];
  const places = Object.fromEntries(names.map((name) => [name, place(name)]));
  const goal = { x: 0.5, y: 0, energy: 0, scroll: 0 };
  const now = { x: 0.5, y: 0, energy: 0, scroll: 0, time: 8 };
  let [width, height, start] = [1, 1, 1];
  let lost = false;
  let request = 0;
  let last = 0;
  let drawn = 0;

  function resize() {
    [width, height, start] = [canvas.clientWidth, canvas.clientHeight, panel.offsetHeight];
    canvas.width = Math.max(1, Math.round(width * SCALE));
    canvas.height = Math.max(1, Math.round(height * SCALE));
    readScroll();
    now.scroll = goal.scroll;
    draw();
  }

  // 0 at the top of the page, 1 once the hills have settled.
  function readScroll() {
    goal.scroll = still.matches ? 1 : limit(window.scrollY / (start * 0.9));
  }

  function draw() {
    const tall = between(START_TALL, height * 0.52, smooth(now.scroll));
    // Each hill sets off a little later than the one behind it.
    const bases = [0, 1, 2, 3].map((number) => {
      const part = smooth(limit(now.scroll * 1.3 - number * 0.1));
      return between(height - start, -0.24 * tall, part);
    });
    gl.viewport(0, 0, canvas.width, canvas.height);
    gl.disable(gl.SCISSOR_TEST);
    gl.clear(gl.COLOR_BUFFER_BIT);
    // Only the strip with the hills is drawn, the rest stays clear.
    const bottom = Math.max(Math.floor(Math.min(...bases) * SCALE), 0);
    const top = Math.ceil((Math.max(...bases) + tall) * SCALE);
    gl.enable(gl.SCISSOR_TEST);
    gl.scissor(0, bottom, canvas.width, Math.max(top - bottom, 0));
    gl.uniform2f(places.size, width, height);
    gl.uniform1f(places.scale, SCALE);
    gl.uniform1f(places.tall, tall);
    gl.uniform4f(places.bases, ...bases);
    gl.uniform2f(places.pointer, now.x, now.y);
    gl.uniform1f(places.time, now.time);
    gl.uniform1f(places.energy, now.energy);
    gl.drawArrays(gl.TRIANGLE_STRIP, 0, 4);
  }

  function step(clock) {
    request = requestAnimationFrame(step);
    const seconds = Math.min(clock - last, 100) / 1000;
    last = clock;
    readScroll();
    const moving = Math.abs(goal.scroll - now.scroll) > 0.0005;
    now.scroll = moving ? between(now.scroll, goal.scroll, 1 - Math.exp(-seconds * 14)) : goal.scroll;
    const ease = 1 - Math.exp(-seconds * 2.5);
    for (const name of ["x", "y", "energy"]) now[name] += (goal[name] - now[name]) * ease;
    now.time += seconds * (1 + 2.5 * now.energy);
    if (!moving && clock - drawn < FRAME - 4) return;
    drawn = clock;
    draw();
  }

  function update() {
    cancelAnimationFrame(request);
    request = 0;
    if (lost) return;
    readScroll();
    if (still.matches) {
      now.scroll = goal.scroll;
      draw();
    } else if (!document.hidden) {
      request = requestAnimationFrame(step);
    }
  }

  const sizes = new ResizeObserver(resize);
  sizes.observe(canvas);
  sizes.observe(panel);
  document.addEventListener("visibilitychange", update);
  still.addEventListener("change", update);
  document.addEventListener("pointermove", (event) => {
    goal.x = event.clientX / window.innerWidth;
    goal.y = 1;
  });
  document.documentElement.addEventListener("pointerleave", () => { goal.y = 0; });
  canvas.addEventListener("webglcontextlost", () => {
    lost = true;
    update();
    box.classList.remove("live");
    canvas.hidden = true;
  });
  update();
  return (busy) => { goal.energy = busy ? 1 : 0; };
}

function buildProgram(gl) {
  const program = gl.createProgram();
  for (const [type, text] of [[gl.VERTEX_SHADER, VERTEX], [gl.FRAGMENT_SHADER, FRAGMENT]]) {
    const shader = gl.createShader(type);
    gl.shaderSource(shader, text);
    gl.compileShader(shader);
    gl.attachShader(program, shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) return null;
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER, new Float32Array([-1, -1, 1, -1, -1, 1, 1, 1]), gl.STATIC_DRAW);
  const corner = gl.getAttribLocation(program, "corner");
  gl.enableVertexAttribArray(corner);
  gl.vertexAttribPointer(corner, 2, gl.FLOAT, false, 0, 0);
  return program;
}
