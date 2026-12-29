// Connects light.wasm (Blood: ../light) to the page. The drawing and the reading of programs happen there.
const $ = id => document.getElementById(id);
const canvas = $("board"), code = $("code"), line = $("line"), pen = canvas.getContext("2d");
const still = matchMedia("(prefers-reduced-motion: reduce)");
const HOME = 3.75;                 // the side the light is on
let blood, page, picture, size, seen = true, turn = HOME, tip = 0, aim = [HOME, 0], last = 0, bad = 0, tints = [], shown = 0;

for (const b of document.querySelectorAll(".copy")) {
  if (!navigator.clipboard) break;
  b.hidden = false;
  b.onclick = async () => {
    await navigator.clipboard.writeText(b.previousElementSibling.textContent);
    b.textContent = "Copied";
    setTimeout(() => b.textContent = "Copy", 1500);
  };
}

// Text goes over as bytes in Blood's own memory.
function send(text, use) {
  const bytes = new TextEncoder().encode(text), at = blood.blood_alloc(bytes.length || 1, 8);
  new Uint8Array(blood.memory.buffer, at, bytes.length).set(bytes);
  const result = use(at, bytes.length);
  blood.blood_free(at, bytes.length || 1);
  return result;
}

function program(run) {            // "" if the program is fine, else what is wrong with it
  const why = blood.blood_alloc(200, 8);
  const n = send(code.value, (at, len) => blood.light_program(page, at, len, performance.now(), run, why, 200));
  const words = new TextDecoder().decode(new Uint8Array(blood.memory.buffer, why, n));
  blood.blood_free(why, 200);
  return words;
}

const safe = text => text.replace(/&/g, "&amp;").replace(/</g, "&lt;");
function colour() {                // the same colours as in the real editor
  const rows = code.value.split("\n");
  tints = rows.map(row => send(row, blood.light_tint));
  shown = -1;
  $("look").innerHTML = rows.map((row, i) => {
    let html = safe(row).replace(/\b(while|true)\b|\b(\d+)\b|\b(\w+)(?=\()/g, (w, k, n, f) => `<i class="${k ? "k" : n ? "n" : "f"}">${w}</i>`);
    if (i + 1 === bad) html = html.replace(/\S.*/, "<u>$&</u>");
    const tint = tints[i];
    return tint < 0 ? html : `${html}<b style="background:#${tint.toString(16).padStart(6, "0")}"></b>`;
  }).join("\n");
  $("rows").innerHTML = rows.map((_, i) => `<span>${i + 1}</span>`).join("\n");
  code.rows = Math.min(12, Math.max(6, rows.length + 1));
}

function check() {
  const words = program(false);
  bad = +(/^Line (\d+)/.exec(words) || [])[1] || 0;
  line.className = words ? "bad" : "";
  line.textContent = words || "Press Run or Ctrl+S.";
  colour();
}

function run() {
  const words = program(true);
  line.className = words ? "bad" : "good";
  line.textContent = words ? `${words} The board keeps running the last version.` : "Running on this drawing. A real board does the same.";
}

function fit() {                   // the board stands on the right, or above the words on a small screen
  const box = canvas.getBoundingClientRect(), dpr = Math.min(devicePixelRatio || 1, 1600 / box.width, 2);
  const w = Math.round(box.width * dpr), h = Math.round(box.height * dpr), wide = box.width > 992;
  if (w !== canvas.width || h !== canvas.height) {
    canvas.width = w; canvas.height = h;
    if (picture) blood.blood_free(picture, size);
    size = w * h * 4;
    picture = blood.blood_alloc(size, 8);
  }
  const big = wide ? Math.min(box.width * .245, box.height * .42) : Math.min(box.width * .40, 200);
  blood.light_view(page, w, h, (wide ? 6.5 : 4.6) * dpr, (wide ? box.width * .735 : box.width * .5) * dpr,
                   (wide ? box.height * .5 : big * 1.12 + 62) * dpr, big * dpr, turn, tip);
}

function draw(now) {
  requestAnimationFrame(draw);
  if (!seen || document.hidden || now - last < 30) return;
  last = now;
  if (Math.hypot(aim[0] - turn, aim[1] - tip) > .004) {      // lean towards the pointer
    turn += (aim[0] - turn) * .14; tip += (aim[1] - tip) * .14;
    fit();
  }
  blood.light_frame(page, now, still.matches, picture, size);
  pen.putImageData(new ImageData(new Uint8ClampedArray(blood.memory.buffer, picture, size), canvas.width), 0, 0);
  const at = blood.light_now(page);
  if (at === shown) return;                                  // the rest only changes with the line
  shown = at;
  [...$("rows").children].forEach((s, i) => s.className = i + 1 === bad ? "bad" : i + 1 === at ? "now" : "");
  const tint = tints[at - 1];
  if (tint > 0) document.documentElement.style.setProperty("--light", `${tint >> 16} ${tint >> 8 & 255} ${tint & 255}`);
}

async function start() {
  const got = await fetch("light.wasm");
  blood = (await WebAssembly.instantiate(await got.arrayBuffer(), {})).instance.exports;
  blood.__wasm_call_ctors();
  page = blood.light_open();
  code.oninput = check;
  code.onscroll = () => $("look").style.transform = `translateX(${-code.scrollLeft}px)`;
  $("try").onsubmit = e => { e.preventDefault(); run(); };
  addEventListener("keydown", e => { if ((e.ctrlKey || e.metaKey) && e.key === "s" && $("try").contains(document.activeElement)) { e.preventDefault(); run(); } });
  addEventListener("resize", fit);
  document.querySelector(".hero").onpointermove = e => {
    if (e.pointerType === "mouse" && !still.matches) aim = [HOME + (e.clientX / innerWidth - .7) * .5, (e.clientY / innerHeight - .5) * -.16];
  };
  new IntersectionObserver(([e]) => seen = e.isIntersecting).observe(canvas);
  program(true); colour(); fit();
  requestAnimationFrame(draw);
}
start().catch(e => {
  console.error(e);
  code.style.color = "inherit";
  line.textContent = "This drawing doesn't work in your browser. The rest of the page does.";
});
