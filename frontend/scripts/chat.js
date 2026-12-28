(function(){
  var cfg = __CONFIG__;
  var provider = cfg.codex ? "Codex" : "Claude";
  function $(id){ return document.getElementById(id); }
  var log = $("chat-log"), input = $("chat-input"), sendBtn = $("chat-send"), stopBtn = $("chat-stop"),
      statusEl = $("chat-status"), titleEl = $("chat-title"), banner = $("chat-banner");
  var render = mdviewChatRenderer(cfg.dir);
  var tools = {}, cards = {}, streams = new Map(), source = null, following = false, offset = 0, busy = false,
      retry = 2000, replaying = false;

  function el(tag, cls, text){
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }
  function atBottom(){ return window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 200; }
  function toEnd(){ window.scrollTo(0, document.documentElement.scrollHeight); }
  function add(node, queued){
    var stick = atBottom();
    // Leave pending messages below the active reply until the server accepts them.
    if (cfg.codex && !queued && waiting.length) log.insertBefore(node, waiting[0].node);
    else log.appendChild(node);
    if (stick && !replaying) toEnd();
    return node;
  }
  function setMd(node, text){
    try { node.innerHTML = render(text); }
    catch (e) { node.textContent = text; }
  }
  var dotsTimer = null;
  // The status line and the button row take room at the bottom when they appear. If the end of the chat
  // was in view, it stays in view: otherwise they would cover the last message.
  function keepEnd(change){
    var stick = atBottom();
    change();
    if (stick && !replaying) { toEnd(); setTimeout(toEnd, 60); }
  }
  function status(text){ keepEnd(function(){ setStatus(text); }); }
  // Whatever grows after the scroll (a Waiting row added to a message, a status line that wraps, a reply
  // being painted) keeps the end in view as long as the reader was at the end. Scrolling up releases it.
  var pinned = true;
  window.addEventListener("scroll", function(){ pinned = atBottom(); }, { passive: true });
  if (window.ResizeObserver) {
    var pinObserver = new ResizeObserver(function(){ if (pinned && !replaying) toEnd(); });
    pinObserver.observe(log);
    pinObserver.observe($("composer"));
  }
  function setStatus(text){
    clearInterval(dotsTimer);
    var active = /^(Responding|Waiting for .+|Compacting the conversation|답변 작성 중|.+ 대기 중|대화 요약 중)…$/.exec(text || ""), dots = 1;
    statusEl.classList.toggle("shimmer", !!active);
    // The dots not shown yet still take their room, so the centered text does not shift.
    function paint(){
      statusEl.textContent = active[1] + "...".slice(0, dots);
      var rest = document.createElement("span");
      rest.style.visibility = "hidden";
      rest.textContent = "...".slice(dots);
      statusEl.appendChild(rest);
    }
    if (!active) { statusEl.textContent = text || ""; return; }
    paint();
    dotsTimer = setInterval(function(){ dots = dots % 3 + 1; paint(); }, 400);
  }
  // ---------- meter ----------
  // Show this turn’s output count beside the horse. Usage limits live in the sidebar.
  var HORSE = __HORSE__.map(function(f){ return f.split(" "); });
  var HW = HORSE[0][0].length, HH = HORSE[0].length;
  // Finish the last step from either foreleg (4) or hindleg (10) contact.
  // Keep the same torso, lower the tail and plant the lifted hooves.
  function landingPose(contact, legs, tail) {
    return HORSE[contact].map((row, y) => {
      if (y < 8) return row;
      const body = y < 16 ? row.slice(0, 35) : "            " + legs[y - 16];
      return (body.padEnd(35) + (tail[y - 10] || "")).padEnd(HW).replace(/ /g, "0");
    });
  }
  const landingTail = ["22","2222"," 22222","  22222","    2222","     222","       2"];
  const poses = {
    front: landingPose(4, [
      "   21111222222  21112",
      "   21112        21112",
      "   21212        21112",
      "   21212         21112",
      "   22 212        21112",
      "   22  22         21212",
      "   22  22         22 212",
      "   22  22         22  22",
      "  212  212       212  22",
      "  222  222       222", ""
    ], landingTail),
    rear: landingPose(10, [
      "  211111222222  21112",
      "  211112        21112",
      "  21112         21112",
      "  212112        21112",
      "  22 212         21112",
      "  22  212        21212",
      "  22   22        22 22",
      "  22   22        22  22",
      "  212 212        22  22",
      "  222           212  212",
      "                222  222"
    ], landingTail),
    stand: landingPose(4, [
      "   21111222222  21112",
      "   21112        21112",
      "   21212        21112",
      "   21212        21212",
      "   22 22        22 212",
      "   22 22         22 22",
      "   22 22         22 22",
      "   22 22         22 22",
      "   22 22         22 22",
      "   22 22         22 22",
      "  22 22         22 22"
    ], ["22","222"," 222","  222","  222","   222","   222","    22","    22","     2"])
  };
  var FONT = { "0":[14,17,19,21,25,17,14], "1":[4,12,4,4,4,4,14], "2":[14,17,1,2,4,8,31], "3":[30,1,1,14,1,1,30],
    "4":[2,6,10,18,31,2,2], "5":[31,16,30,1,1,17,14], "6":[6,8,16,30,17,17,14], "7":[31,1,2,4,8,8,8],
    "8":[14,17,17,14,17,17,14], "9":[14,17,17,15,1,2,12], "K":[17,18,20,24,20,18,17], "M":[17,27,21,21,17,17,17], " ":[0,0,0,0,0,0,0] };
  var meterEl = $("meter"),
      meter = { target: 0, shown: 0, at: 0, rate: 0, phase: 0, ground: 0, timer: null, look: null, flick: 0, counted: false, drawn: "" };
  meter.pose = "stand"; meter.landing = 0;
  // lit(x, y) gives 0 (off), 1 (faint) or 2 (lit). Dots that are off are drawn only where `grid` asks.
  // Claude follows the model, Codex the running turn's effort. Ground and digits stay blue.
  // Dots: 0 off, 1 body, 2 outline, 3 flame base, 4 middle, 5 ground, 6 tip or flash.
  // Prepare bright LED cores once per palette. The glow keeps the original flame colours.
  function horseLook(body, outline, glow, base, middle, tip){
    function mix(a, b, weight){
      const from = parseInt(a.slice(1), 16), to = parseInt(b.slice(1), 16);
      return "#" + [16, 8, 0].map(shift => {
        const channel = ((from >> shift) & 255) * (1 - weight) + ((to >> shift) & 255) * weight;
        return Math.round(channel).toString(16).padStart(2, "0");
      }).join("");
    }
    const flame = colour => colour && mix(colour, "#fffcc6", .30);
    return {
      glow,
      dots: [null, mix(body, glow, .89), mix(outline, "#ffffff", .58),
             flame(base), flame(middle), "#8bbafa", flame(tip)],
      shadows: [null, glow + "97", glow + "d1", base && base + "d1", middle && middle + "d1",
                "#649bff2a", tip && tip + "d1"]
    };
  }
  const digitLook = { dots: ["#0c1b31", null, "#dcf7ff"], shadows: [null, null, "#369dff96"] };
  var LOOKS = {
    blue: horseLook("#1f3c8c", "#bcd3ff", "#3d7dff"),
    opus: { ...horseLook("#7a5a08", "#ffe48a", "#ffb300", "#ffc814", "#fff6c4", "#ffffff"), storm: true },
    fable: { ...horseLook("#7c1e10", "#ffb196", "#ff3d14", "#ff4a0a", "#ff9a1a", "#fff08a"), fire }
  };
  // A model with a newer version that this account cannot use (behind) keeps its colour but has no fire
  // or lightning: those are for the newest model of the family.
  LOOKS.fable_plain = { ...LOOKS.fable, fire: null };
  LOOKS.opus_plain = { ...LOOKS.opus, storm: false };
  // A model can offer just a subset of levels. Match names, never slider positions.
  const codexLooks = new Map([["low", LOOKS.blue], ["xhigh", LOOKS.fable]]);
  function addFlame(effort, body, outline, glow, base, middle, tip){
    codexLooks.set(effort, { ...horseLook(body, outline, glow, base, middle, tip),
      fire: (f, t) => effortFire(f, Math.floor(t / 2), effort) });
  }
  addFlame("medium",     "#48377b", "#e0d5ff", "#9f6efb", "#ff4c14", "#ff9f23", "#ffe998");
  addFlame("high",       "#662951", "#ffc6d5", "#e8699f", "#ff4514", "#ff972a", "#fff0a1");
  addFlame("max",        "#b34015", "#fff5c6", "#ffa120", "#ff4615", "#ffbb17", "#fffdf2");
  for (const effort of ["ultra", "persistent"])
    codexLooks.set(effort, { ...codexLooks.get("max"), pair: true, watch: effort === "persistent" });
  meter.look = LOOKS.blue;  // blue until the model is known, and for Sonnet and Haiku
  function previewCodexLook(){
    // The slider edits the next request. Keep the current horse through queue
    // transitions and the final count-up, even if the stream has already closed.
    if (cfg.codex && !busy && !following && !sending && !meter.timer)
      setLook(codexLooks.get(tuning.effort) || LOOKS.blue);
  }
  function setModelLook(model, behind){
    if (cfg.codex) return;  // Codex model events carry no effort
    var name = /fable/.test(model || "") ? "fable" : /opus/.test(model || "") ? "opus" : "blue";
    if (behind && LOOKS[name + "_plain"]) name += "_plain";
    setLook(LOOKS[name]);
  }
  function setLook(look){
    if (meter.look === look) return;
    meterEl.classList.toggle("pair", !!look.pair);
    meterEl.classList.toggle("watch", !!look.watch);
    if (look.watch) prepareWatch();
    meter.look = look;
    meter.drawn = "";
    drawMeter();
  }
  function fire(f, t){
    // The burning mane (behind the ears) and tail of frame f at step t, as "x,y" -> level. The fire
    // stands on the top line of each, highest over the middle of the mane and toward the end of the
    // tail, leans back as it rises, and flickers every other step.
    var out = {}, c, y, k, top, h, r, x, level, key;
    t = Math.floor(t / 2);
    for (c = 9; c < HW; c++) {
      if (c > 20 && c < 31) continue;
      for (top = -1, y = 0; y < HH - 1; y++) if (f[y].charAt(c) === "2") { top = y; break; }
      if (top < 0) continue;
      r = Math.sin(c * 12.9898 + t * 78.233) * 43758.5453;
      r = Math.floor((r - Math.floor(r)) * 3);
      h = c <= 20 ? 2 + Math.round(2 * Math.sin(Math.PI * (c - 9) / 11)) + r : 1 + Math.min(3, Math.floor((c - 31) / 3)) + r;
      out[c + "," + top] = 3;
      for (k = 1; k <= h; k++) {
        x = c + (k >> 1); y = top - k;
        if (x >= HW || y < 0 || f[y].charAt(x) !== "0") continue;
        level = k === h && h > 1 ? 6 : k * 2 > h ? 4 : 3;
        key = x + "," + y;
        if (!(out[key] >= level)) out[key] = level;
      }
    }
    return out;
  }
  // Locate the mane, the hanging or streaming tail and the tips of the hooves once per pose.
  const flameAnchors = new Map();
  function anchorsFor(f){
    if (flameAnchors.has(f)) return flameAnchors.get(f);
    const still = f === poses.stand, landing = still || f === poses.front || f === poses.rear;
    const top = Array(HW).fill(-1), bottom = Array(HW).fill(-1), feet = [];
    let end = 0;
    for (let x = 0; x < HW; x++) {
      for (let y = 0; y < HH; y++) {
        if (f[y][x] !== "2") continue;
        if (top[x] < 0) top[x] = y;
        bottom[x] = y;
        end = x;
      }
      const y = bottom[x];
      // Ignore the lowered tail. A hoof forms a local low point several dots wide.
      if (y < 18 || (landing && x >= 35)) continue;
      if (feet.length && x - feet[feet.length - 1][0] < 3) continue;
      if (!f.slice(y + 1).some(row => row[x-1] !== "0" || row[x+1] !== "0")) feet.push([x, y]);
    }
    const anchors = { top, end, feet, still, landing };
    flameAnchors.set(f, anchors);
    return anchors;
  }
  function effortFire(f, t, effort){
    const { top, end, feet, still, landing } = anchorsFor(f);
    const out = {};
    function rnd(seed){
      const r = Math.sin(seed * 129.13 + t * 78.233) * 43758.5;
      return r - Math.floor(r);
    }
    function put(x, y, level, onHorse = false){
      if (x < 0 || x >= HW || y < 0 || y >= HH) return;
      if (!onHorse && (y === HH - 1 || f[y][x] !== "0")) return;
      const key = x + "," + y;
      out[key] = Math.max(out[key] || 0, level);
    }
    // Ultra and Persistent reuse Max's fire on both horses.
    const gold = effort === "max";
    function flame(c, height){
      if (top[c] < 0 || height <= 0) return;
      const lean = gold ? .75 : .53;
      put(c, top[c], gold ? 4 : 3, true);
      for (let k = 1; k <= height; k++) {
        // The brightest dots form the core of the gold flames, not their tips.
        const level = gold ? (k <= height * .48 ? 6 : k < height * .86 ? 4 : 3) :
          (k === height && height > 1 ? 6 : k * 2 > height ? 4 : 3);
        put(c + Math.floor(k * lean), top[c] - k, level);
      }
    }
    if (!gold) {
      const mane = effort === "high";
      for (let x = mane ? 32 : 34; x <= end; x++) {
        const h = Math.ceil((x - 33) / 4 + rnd(x) * 2);
        flame(x, Math.max(1, Math.min(mane ? 5 : 4, h)));
      }
      if (mane) for (let x = 12; x <= 18; x++)
        flame(x, 1 + Math.round(Math.sin((x - 11) * Math.PI / 8) * 1.4 + rnd(x) * .5));
      return out;
    }
    // Join the mane and tail with a lower crest across the back.
    for (let x = 10; x <= end; x++) {
      const u = rnd(x * .9);
      let h = x <= 21 ? Math.round(2 + 2.5 * Math.sin((x - 9) * .25) + u * 2.2) + 1 :
        x >= 31 ? Math.round(2.7 + Math.min(3, (x - 31) * .35) + u * 2.3) + 1 :
        Math.round(2 + 1.7 * Math.sin((x - 18) * .73) + u * 2.2);
      if (x >= 40) h = Math.min(h, Math.ceil((HW - x) * .95));
      if (still) h = Math.max(2, h - 1);
      flame(x, Math.min(h, top[x] - (rnd(x * 6) > .73 ? 1 : 0)));
    }
    for (let k = 0; k < 9; k++) {
      const x = 18 + Math.floor(rnd(k * 71 + 3) * 27), y = Math.floor(rnd(k * 32 + 7) * 6);
      if (y < top[x] - 1) put(x, y, k % 3 ? 4 : 3);
    }
    const trail = landing ? 4 : 6;
    for (const [x, y] of feet) {
      for (let i = x - 1; i <= x + 2; i++) if (f[y][i] === "2") put(i, y, 6, true);
      for (let k = 1; k <= trail; k++) {
        const row = y - Math.floor(k / 2);
        if (k !== trail - 1) put(x + k, row, k <= 2 ? 4 : 3);
        if (k < 4) put(x + k, row - 1, k === 1 ? 6 : 4);
      }
      if (!landing) put(x + trail + 1, y - Math.round(1 + rnd(x) * 3), 4);
    }
    if (!landing) {
      for (let x = 36; x < HW - 1; x++) {
        const y = 12 + Math.round(.8 * Math.sin((x + t) * .5));
        if (x !== 43) put(x, y, x < 40 ? 4 : 3);
        if (x < 40) put(x, y - 1, 4);
      }
    }
    return out;
  }
  function spark(f, t, pace){
    // The lightning of Opus on frame f at step t, as "x,y" -> level. The mane rises in jagged spikes that
    // lean back like a row of bolts, and their tips crackle; now and then a short zigzag bolt jumps up from
    // the mane or the tail, and one shoots back from the tip of the tail. 3 is the blue of the spark, 4 its
    // white core and 6 the flash of a fresh bolt. pace (0..1) makes the bolts come more often; all of it
    // holds still when t stops.
    var out = {}, c, y, k, top, x, key, mane = [], tail = [], s = Math.floor(t / 2), first = -1;
    function rnd(a, b){ var r = Math.sin(a * 12.9898 + b * 78.233) * 43758.5453; return r - Math.floor(r); }
    function put(x, y, level){
      if (x < 0 || x >= HW || y < 0 || y >= HH - 1 || f[y].charAt(x) !== "0") return false;
      key = x + "," + y; if (!(out[key] >= level)) out[key] = level; return true;
    }
    for (c = 9; c < HW; c++) {
      if (c > 21 && c < 31) continue;
      for (top = -1, y = 0; y < HH - 1; y++) if (f[y].charAt(c) === "2") { top = y; break; }
      if (top < 0) continue;
      (c <= 21 ? mane : tail).push([c, top]);
    }
    // the mane: a row of jagged spikes, each a short bolt leaning back from the crest, longest over the
    // middle of the mane; the tips flicker between white and the flash, and the crest under them crackles
    if (mane.length) first = mane[0][0];
    mane.forEach(function(p, i){
      out[p[0] + "," + p[1]] = rnd(p[0] + 0.5, s) < 0.3 ? 4 : 3;
      var j = p[0] - first - 1;
      if (j < 0 || j % 4) return;
      // a sawtooth: the front edge climbs back to the point, the back edge drops straight down
      var len = 2 + Math.round(1.6 * Math.sin(Math.PI * (i + 0.5) / mane.length));
      for (k = 1; k <= len; k++)
        for (y = p[1] - k; y < p[1] + k; y++) put(p[0] + k, y, k === len && y === p[1] - k ? (rnd(p[0], s) < 0.3 ? 6 : 4) : 3);
    });
    // the tail: the same sawtooth on its top line, growing toward the tip
    tail.forEach(function(p, i){
      var r = rnd(p[0], s);
      if (r < 0.4) out[p[0] + "," + p[1]] = r < 0.12 ? 4 : 3;
      var j = p[0] - tail[0][0] - 2;
      if (j < 0 || j % 4) return;
      var len = 1 + Math.min(2, Math.floor(2.5 * i / tail.length));
      for (k = 1; k <= len; k++)
        for (y = p[1] - k; y < p[1] + k; y++) put(p[0] + k, y, k === len && y === p[1] - k ? (rnd(p[0] + 1, s) < 0.3 ? 6 : 4) : 3);
    });
    var tops = mane.concat(tail);
    if (!tops.length) return out;
    var bolts = rnd(s, 3.7) < 0.3 + 0.45 * pace ? 1 + (rnd(s, 5.1) < 0.4 * pace ? 1 : 0) : 0;
    for (var b = 0; b < bolts; b++) {
      var p = tops[Math.floor(rnd(s + b * 17, 9.3) * tops.length)], len = 4 + Math.floor(rnd(s, b + 1.9) * 3);
      x = p[0]; y = p[1] - 2;
      for (k = 1; k <= len; k++) {
        x += rnd(s + k, b + 4.4) < 0.5 ? -1 : 1; y -= 1;
        if (!put(x, y, k === 1 ? 6 : k === len ? 3 : 4)) break;
        put(x + 1, y, k === 1 ? 4 : 3);  // two dots wide
      }
    }
    if (tail.length && rnd(s, 7.7) < 0.2 + 0.3 * pace) {
      var tip = tail[tail.length - 1]; x = tip[0]; y = tip[1] + 1;
      for (k = 1; k <= 4 + Math.floor(rnd(s, 2.2) * 3); k++) {
        x += 1; y += rnd(s + k, 6.6) < 0.5 ? -1 : 1;
        if (!put(x, y, k <= 2 ? 6 : 4)) break;
        put(x, y + 1, k <= 2 ? 4 : 3);  // two dots thick
      }
    }
    return out;
  }
  function dots(canvas, cols, rows, look, lit){
    // Fixed backing grids preserve a gap between LEDs at the meter's small display size.
    const grid = look === digitLook, pitch = grid ? 6 : 4;
    const size = grid ? pitch * .79 : 3, pad = grid ? (pitch - size) / 2 : 0;
    if (canvas.width !== cols * pitch || canvas.height !== rows * pitch) {
      canvas.width = cols * pitch; canvas.height = rows * pitch;
    }
    const c = canvas.getContext("2d");
    c.clearRect(0, 0, canvas.width, canvas.height);
    // Blur once per colour, drawing the bright outline last.
    const cells = [];
    for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
      const level = +lit(x, y) || 0;
      if (!level && !grid) continue;
      (cells[level] ||= new Path2D()).rect(x * pitch + pad, y * pitch + pad, size, size);
    }
    c.save();
    c.shadowBlur = pitch * (grid ? 1.25 : 1.6);
    for (const level of [0, 1, 5, 3, 4, 6, 2]) {
      if (!cells[level]) continue;
      c.fillStyle = look.dots[level];
      c.shadowColor = look.shadows[level] || "transparent";
      c.fill(cells[level]);
    }
    c.restore();
  }
  // Build the 24 LED positions once. CSS keeps time between token batches.
  function prepareWatch(){
    const strip = $("watch-frames");
    if (strip.width === 24 * 64) return;
    strip.width = 24 * 64; strip.height = 64;
    const c = strip.getContext("2d"), mint = "#4affcd", ice = "#ebffff";
    function led(x, y, color){
      c.fillStyle = color;
      c.fillRect(x - .44, y - .44, .88, .88);
    }
    for (let frame = 0; frame < 24; frame++) {
      c.setTransform(4, 0, 0, 4, frame * 64 + 32, 32);
      const turn = 2 * Math.PI, a = turn * frame / 24 - Math.PI / 2;
      c.shadowBlur = 0;
      c.fillStyle = "#041921";
      for (let y = -6; y <= 6; y++) {
        const w = Math.floor(Math.sqrt(39 - y*y));
        c.fillRect(-w - .5, y - .5, 2*w + 1, 1);
      }
      c.fillRect(-1.5, -7.5, 3, 2);
      c.fillRect(3.5, -5.5, 2, 2);
      c.shadowColor = "#00ffc4"; c.shadowBlur = 4;
      for (let j = -1; j <= 1; j++) led(j, -7, ice);
      led(0, -6, mint); led(4, -4, mint); led(5, -5, ice); led(4, -5, mint); led(5, -4, mint);
      for (let y = -5; y <= 5; y++) for (let x = -5; x <= 5; x++) {
        const r = Math.hypot(x, y);
        if (r >= 4.22 && r < 5.72) led(x, y, (a - Math.atan2(y, x) + turn) % turn < .85 ? ice : mint);
      }
      for (const d of [-4, 4]) { led(d, 0, "#27a993"); led(0, d, "#27a993"); }
      const dx = Math.cos(a), dy = Math.sin(a), step = 1 / Math.max(Math.abs(dx), Math.abs(dy));
      for (let j = 0; j * step <= 3.5; j++)
        led(Math.round(j * step * dx), Math.round(j * step * dy), ice);
    }
  }

  let horseLayer;
  function drawPair(canvas, f, burning, ground){
    if (!horseLayer) horseLayer = document.createElement("canvas");
    if (canvas.width !== 256) { canvas.width = 256; canvas.height = 136; }
    const c = canvas.getContext("2d");
    c.setTransform(4, 0, 0, 4, 0, 0);
    c.clearRect(0, 0, 64, 34);
    function track(x, y, count, offset, color){
      c.fillStyle = color;
      for (let j = 0; j < count; j++)
        if ((j + ground + offset) % 9 < 5) c.fillRect(x + j * 1.17, y, .85, .8);
    }
    function horse(x, y, width, fire, front){
      // Hide the rear LEDs through the gaps in the foreground silhouette.
      const mask = front && new Path2D();
      dots(horseLayer, HW, HH, meter.look, (col, row) => {
        const level = fire[col + "," + row] || +f[row][col];
        if (mask && level) mask.rect(col - 1.05, row - 1.05, 3.1, 3.1);
        return level;
      });
      c.save();
      c.translate(x, y);
      if (mask) { c.fillStyle = "#170f11"; c.fill(mask); }
      else c.globalAlpha = .79;
      c.shadowBlur = 6; c.shadowColor = meter.look.glow + "ea";
      c.drawImage(horseLayer, 0, 0, width, width * HH / HW);
      c.restore();
    }
    const shift = meter.look.watch ? 3 : 0;
    horse(2 + shift, 1.6, 44, burning, false);
    track(3 + shift, 26.6, 44, 4, "#6997d5");
    horse(15 + shift, 5.5, 46, meter.look.fire(f, meter.flick + 5), true);
    track(6, 32, 46, 0, "#8bbafa");
  }

  function drawMeter(){
    var frame = meter.pose || Math.floor(meter.phase) % HORSE.length, ground = Math.floor(meter.ground);
    var key = frame + " " + ground + " " + meter.shown + " " + meter.flick;
    if (key === meter.drawn) return;
    meter.drawn = key;
    var f = poses[frame] || HORSE[frame], burning = meter.look.fire ? meter.look.fire(f, meter.flick) :
      meter.look.storm ? spark(f, meter.flick, Math.min(1, meter.rate / 100)) : null;
    if (meter.glow !== meter.look.glow) {
      meter.glow = meter.look.glow;
      meterEl.style.setProperty("--meter-glow", meter.glow + "e5");
      meterEl.style.setProperty("--meter-halo", meter.glow + "66");
      meterEl.style.setProperty("--meter-glass", meter.glow + "37");
    }
    if (meter.look.pair) drawPair($("meter-horse"), f, burning, ground);
    else dots($("meter-horse"), HW, HH, meter.look, function(x, y){
      return (burning && burning[x + "," + y]) || +f[y].charAt(x) ||
        (y === HH - 1 && (x + ground) % 9 < 5 ? 5 : 0);  // the ground rushing by
    });
    const n = meter.shown, thousands = Math.round(n / 1000);
    const text = (n < 10000 ? String(n) : thousands < 1000 ? thousands + "K" :
      Math.round(n / 1000000) + "M").padStart(4, " ");
    var digits = $("meter-digits"), cols = text.length * 6 - 1;
    dots(digits, cols, 7, digitLook, function(x, y){
      var g = FONT[text.charAt(Math.floor(x / 6))];
      return x % 6 < 5 && g && (g[y] >> (4 - x % 6)) & 1 ? 2 : 0;
    });
    meterEl.title = ui("{0} output tokens this turn", n);
    meterEl.setAttribute("aria-label", meterEl.title);
  }
  var METER_STEP = 40;  // ms
  // Codex sends batches, sometimes only with the final answer. Animate each
  // confirmed increment and the horse on one clock, independent of the spinner.
  function setCodexMeter(n) {
    if (n === meter.target && !replaying) return;
    clearInterval(meter.timer);
    meter.timer = null;
    meter.target = n;
    if (n <= meter.shown || replaying || document.hidden || document.documentElement.classList.contains("mdv-phone") ||
        (window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches)) {
      meter.shown = n;
      meter.pose = "stand";
      drawMeter();
      return;
    }
    if (meter.pose === "stand") meter.phase = 4;
    const start = meter.shown, delta = n - start, since = performance.now();
    // Small batches count up briefly. Larger batches move faster, with a bounded
    // delay even if a long model call reports thousands of tokens at once.
    const duration = Math.min(1400, 100 * Math.sqrt(delta));
    let landing = 0, coast = 0.9;
    meter.timer = setInterval(() => {
      if (meter.shown === n) {
        // Only the legs finish their stride. Freeze the ground and counter.
        const frame = Math.floor(meter.phase) % HORSE.length;
        if (frame !== 4 && frame !== 10) {
          meter.phase += coast;
          coast = Math.max(0.55, coast - 0.08);
        } else if (++landing === 2) {
          meter.pose = frame === 4 ? "front" : "rear";
        } else if (landing >= 5) {
          meter.pose = "stand";
          clearInterval(meter.timer);
          meter.timer = null;
          previewCodexLook();
        }
        drawMeter();
        return;
      }
      const progress = Math.min(1, (performance.now() - since) / duration);
      const shown = start + Math.floor(delta * progress);
      const added = shown - meter.shown;
      if (!added) return;
      meter.pose = null;
      meter.shown = shown;
      // Four displayed tokens per tick give half speed. Stay below one frame
      // per tick so that even the largest burst keeps the gait in sequence.
      const stride = added / (added + 4);
      meter.phase += stride;
      meter.flick++;  // advance fire only with the counter, then freeze through landing
      meter.ground += 1.5 * stride;
      drawMeter();
    }, METER_STEP);
  }
  function meterOn(){ return !$("chat-spin").hidden && !document.documentElement.classList.contains("mdv-phone"); }
  function meterTick(){
    // The pace follows the tokens per second, up to a full gallop from about 100 a second. With no tokens
    // (Claude waits for a tool, or the reply ended) the legs finish their stride and the horse stands,
    // as the Codex horse does between batches.
    var on = meterOn();
    if (!on) meter.rate = 0;
    else if (Date.now() - meter.at > 1500) meter.rate *= 0.9;
    if (meter.rate < 3) meter.rate = 0;
    var fps = meter.rate ? 8 + 18 * Math.min(1, meter.rate / 100) : 0;
    if (on && !meter.counted) fps = 10;  // older Claude processes send no counts
    if (fps) {
      if (meter.pose === "stand") meter.phase = 4;  // set off from the contact the stand was drawn from
      meter.pose = null; meter.landing = 0;
      meter.phase += fps * METER_STEP / 1000;
      meter.flick++;  // the fire flickers while the horse runs, and stands still with it
      meter.ground += fps * METER_STEP / 1000 * 1.5;
    } else if (meter.pose !== "stand") {
      // Only the legs finish their stride, to a foreleg (4) or hindleg (10) contact. The ground is still.
      var frame = Math.floor(meter.phase) % HORSE.length;
      if (!meter.pose && frame !== 4 && frame !== 10) meter.phase += 0.6;
      else if (++meter.landing === 2) meter.pose = frame === 4 ? "front" : "rear";
      else if (meter.landing >= 5) meter.pose = "stand";
    }
    if (!on) meter.shown = meter.target;
    else if (meter.shown < meter.target) meter.shown += Math.ceil((meter.target - meter.shown) / 6);
    if (!on && meter.pose === "stand") { clearInterval(meter.timer); meter.timer = null; }
    drawMeter();
  }
  function meterRun(){
    // The meter is always there; the horse and the running digits move only while a reply runs.
    var on = meterOn();
    if (on && !meter.timer) {
      if (!(window.matchMedia && matchMedia("(prefers-reduced-motion: reduce)").matches)) meter.timer = setInterval(meterTick, METER_STEP);
    } else if (!on && meter.timer && (cfg.codex || document.hidden || document.documentElement.classList.contains("mdv-phone"))) {
      clearInterval(meter.timer); meter.timer = null;
      if (!cfg.codex) meter.pose = "stand";
    }  // otherwise the tick lets the horse land, then stops itself
    if (!on) meter.shown = meter.target;  // the reply ended: the count it ended on stays
    drawMeter();
  }
  drawMeter();
  if (!cfg.codex && window.MutationObserver) new MutationObserver(meterRun).observe($("chat-spin"), { attributes: true, attributeFilter: ["hidden"] });
  function setMeter(n, own){
    if (cfg.codex) return setCodexMeter(n);
    var now = Date.now();
    meter.counted = !own;  // own: the page's reset at the start of a turn, not a count from the process
    if (n > meter.target && !replaying) {
      // tokens per second since the count before, smoothed
      var pace = (n - meter.target) / Math.max(0.5, (now - (meter.at || now)) / 1000);
      meter.rate = meter.rate ? 0.6 * meter.rate + 0.4 * pace : pace;
      meter.at = now;
    }
    if (n === 0) { meter.rate = 0; meter.at = now; }  // the first count of a turn is paced from its start
    meter.target = n;
    if (n < meter.shown || replaying || !meter.timer) meter.shown = n;
    if (!meter.timer) drawMeter();
  }

  function setBusy(on, effort){
    busy = on;
    meterEl.classList.toggle("responding", on);
    compact();
    stopBtn.hidden = !on;
    if (cfg.codex) {
      // Older turn_start records have no effort. A recorded null means CLI default.
      if (on) setLook(codexLooks.get(effort === undefined ? tuning.effort : effort) || LOOKS.blue);
      else previewCodexLook();
      sendBtn.textContent = on ? ui("Queue") : ui("Send");
      sendBtn.title = on ? ui("Enter queues for the next turn · Ctrl+Enter steers this turn") : ui("Send");
    }
    $("chat-spin").hidden = !on;
    if (on) status(ui("Responding…"));
  }

  // Pasted blocks and attached files travel inside the message text; show them folded.
  var SPECIAL = /<mdview-paste lines="(\d+)">\n?([\s\S]*?)\n?<\/mdview-paste>|<mdview-file name="([^"]*)" size="([^"]*)">([^<]*)<\/mdview-file>/g;
  function userText(node, text){
    var last = 0, m;
    function plain(t){ t = t.replace(/^\s+|\s+$/g, ""); if (t) node.appendChild(el("div", "", t)); }
    SPECIAL.lastIndex = 0;
    while ((m = SPECIAL.exec(text))) {
      plain(text.slice(last, m.index));
      if (m[1] !== undefined) {
        var block = el("details", "paste");
        block.appendChild(el("summary", "", ui("Pasted text · {0} lines", m[1])));
        block.appendChild(el("pre", "source", m[2]));
        node.appendChild(block);
      } else {
        var chip = el("span", "filechip", m[3] + " · " + m[4]);
        chip.title = m[5];
        node.appendChild(chip);
      }
      last = SPECIAL.lastIndex;
    }
    plain(text.slice(last));
  }
  function addUser(ev, queued){
    if (!ev.t && !(ev.images || []).length) return;
    var node = el("div", "msg user");
    if (ev.t) userText(node, ev.t);
    (ev.images || []).forEach(function(ref){
      var img = el("img", "chatimg");
      img.alt = ui("Attached image");
      img.src = cfg.image + "?sid=" + cfg.sid + "&ref=" + encodeURIComponent(ref);
      node.appendChild(img);
    });
    add(node, queued);
    return node;
  }
  var waiting = [];  // bubbles of messages that wait for the current turn to end
  function addWaiting(ev){
    var node = addUser(ev, true);
    if (!node) return;
    // Codex keeps a visible pending row until turn/steer is acknowledged.
    if (!cfg.codex && ev.now) { waiting.push({ id: ev.id, node: node, row: null }); liftAboveWaiting(node); return; }
    node.classList.add("pending");
    var row = el("div", "pendingrow");
    row.appendChild(el("span", "pendinglabel", ui("Waiting")));
    var button = el("button", "", ui("Steer⏎"));
    button.title = ui("Send this message to {0} in the current turn", provider);
    if (cfg.codex && ev.now) {
      row.firstChild.textContent = ui("Steering…");
      button.disabled = true;
    }
    button.addEventListener("click", function(){
      if (cfg.codex) { steerCodex(ev.id); return; }
      button.disabled = true;
      post({ sid: cfg.sid, kind: "sendnow", id: ev.id }).then(function(j){
        if (!j.ok || j.old_runner) button.disabled = false;
        else markSent(ev.id);
        status(j.old_runner ? ui("This chat's process is an older version. Use End Process, then try again.")
                            : j.ok ? ui("Sending this message now.") : ui("Could not send."));
      }).catch(function(){ button.disabled = false; status(ui("Could not send. Check the connection.")); });
    });
    row.appendChild(button);
    node.appendChild(row);
    waiting.push({ id: ev.id, node: node, row: row });
  }
  function steerCodex(id){
    var item = waiting.find(function(w){ return w.id === id; });
    if (!item || !item.row || item.row.lastChild.disabled) return;
    var row = item.row;
    row.lastChild.disabled = true;
    row.firstChild.textContent = ui("Steering…");
    post({ sid: cfg.sid, kind: "sendnow", id: id }).then(function(j){
      if (!j.ok && item.row) {
        row.lastChild.disabled = false;
        row.firstChild.textContent = j.error === "different_mode" ? ui("Queued · different permission mode") : ui("Waiting");
      }
    }).catch(function(){
      if (item.row) { row.lastChild.disabled = false; row.firstChild.textContent = ui("Check connection"); }
    });
  }
  function clearWaitingLook(item){
    item.node.classList.remove("pending");
    if (item.row) { item.node.removeChild(item.row); item.row = null; }
  }
  // A message that goes to Claude now moves above the bubbles that still wait, in the order Claude reads them.
  function liftAboveWaiting(node){
    for (var i = 0; i < waiting.length; i++) {
      var other = waiting[i];
      if (other.row && other.node !== node && (other.node.compareDocumentPosition(node) & Node.DOCUMENT_POSITION_FOLLOWING)) {
        other.node.parentNode.insertBefore(node, other.node);
        return;
      }
    }
  }
  function markSent(id){
    waiting.forEach(function(item){ if (item.id === id) { clearWaitingLook(item); liftAboveWaiting(item.node); } });
  }
  function promoteWaiting(ev){
    for (var i = 0; i < waiting.length; i++) {
      if (waiting[i].id !== ev.id) continue;
      var item = waiting.splice(i, 1)[0];
      if (cfg.codex) liftAboveWaiting(item.node);
      if (ev.k === "unsent" || ev.k === "unconfirmed") {
        item.row.textContent = ev.k === "unsent" ? ui("Not sent") : ui("Delivery unknown · check before resending");
        item.row = null;
      } else clearWaitingLook(item);
      return;
    }
  }
  function dropWaiting(ids){
    waiting = waiting.filter(function(item){
      if (ids.indexOf(item.id) < 0) return true;
      if (item.node.parentNode) item.node.parentNode.removeChild(item.node);
      return false;
    });
  }
  var proposal = null;
  function startTurn(ev){
    if (proposal) { proposal.actions.remove(); proposal = null; }
    if (ev.ids) dropWaiting(ev.ids);
    else if (ev.t || (ev.images || []).length) dropWaiting(waiting.length ? [waiting[0].id] : []);
    addUser(ev);
    if (!ev.keep) setMeter(0, true);  // a message sent with Ctrl+Enter goes on from the count before
    setBusy(true, ev.effort);
  }

  // ---------- streaming text ----------
  // Codex can interleave items. Claude uses a single stream (undefined id).
  function delta(t, id){
    var live = streams.get(id);
    if (!live) {
      live = { node: add(el("div", "msg")), text: "", timer: null };
      streams.set(id, live);
    }
    live.text += t;
    if (!live.timer) live.timer = setTimeout(function(){
      live.timer = null;
      var stick = atBottom();
      setMd(live.node, live.text);
      if (stick && !replaying) toEnd();
    }, 90);
  }
  function finalText(t, id){
    var live = streams.get(id), stick = atBottom();
    if (live) { clearTimeout(live.timer); streams.delete(id); }
    var node = live ? live.node : add(el("div", "msg"));
    setMd(node, t);
    if (stick && !replaying) toEnd();
    return node;
  }
  function finishStreams(){
    streams.forEach(function(live, id){ finalText(live.text, id); });
  }

  // ---------- tools ----------
  function toolLine(input){
    input = input || {};
    var s = input.command || input.file_path || input.notebook_path || input.pattern || input.url || input.query || input.description || "";
    return String(s).split("\n")[0].slice(0, 140);
  }
  var running = {}, background = 0;
  function cardStatus(){
    const question = cfg.codex && Object.values(cards).some(c => c.classList.contains("question"));
    status(question ? ui("Question from Codex") : ui("Waiting for your permission answer."));
  }
  function showActivity(){
    if (!busy || replaying) return;
    if (cfg.codex && Object.keys(cards).length) { cardStatus(); return; }
    var ids = Object.keys(running);
    status(ids.length ? ui("Waiting for {0}…", running[ids[ids.length - 1]]) : ui("Responding…"));
  }
  function showBackground(){
    if (busy || !background) return;
    $("chat-spin").hidden = false;
    status(ui(background > 1 ? "Waiting for {0} background tasks…" : "Waiting for {0} background task…", background));
  }
  function labelToolGroup(group){
    const count = group.childElementCount - 1;
    const failed = Number(group.dataset.failed || 0);
    group.firstElementChild.textContent = ui(count === 1 ? "{0} tool call" : "{0} tool calls", count) +
      (failed ? " · " + ui("{0} failed", failed) : "");
  }
  function addTool(ev){
    running[ev.id] = ev.name || ui("Tool");
    showActivity();
    var d = el("details", "tool"), s = el("summary");
    s.appendChild(el("strong", "", ev.name || ui("Tool")));
    s.appendChild(document.createTextNode(" " + toolLine(ev.input)));
    d.appendChild(s);
    d.appendChild(el("pre", "source", JSON.stringify(ev.input, null, 2)));
    tools[ev.id] = d;
    // Only adjacent tools share a disclosure. Messages and approval cards
    // stay at the top level, even when results arrive out of order.
    let group = cfg.codex && waiting.length ? waiting[0].node.previousElementSibling : log.lastElementChild;
    if (!group || !group.classList.contains("tool-group")) {
      group = el("details", "tool-group");
      group.appendChild(el("summary"));
    }
    const stick = group.open && !replaying && atBottom();
    group.appendChild(d);
    labelToolGroup(group);
    if (!group.parentElement) add(group);
    else if (stick) toEnd();
  }
  function addResult(ev){
    delete running[ev.id];
    showActivity();
    var d = tools[ev.id];
    if (!d) return;
    if (ev.err && !d.classList.contains("err")) {
      d.classList.add("err");
      const group = d.parentElement;
      group.dataset.failed = String(Number(group.dataset.failed || 0) + 1);
      labelToolGroup(group);
    }
    d.appendChild(el("pre", "source", ev.t || ui("(no output)")));
  }

  // ---------- permission prompts ----------
  var destination = { session: ui("this session"), localSettings: ui("this project, only me"), projectSettings: ui("this project, shared"),
                      userSettings: ui("all projects"), cliArg: ui("this run") };
  function suggestionLabel(s){
    var where = destination[s.destination] ? " (" + destination[s.destination] + ")" : "";
    if (s.type === "setMode") {
      return (s.mode === "acceptEdits" ? ui("Allow file edits automatically") : ui("Change permission mode: ") + s.mode) + where;
    }
    if (s.type === "addRules" || s.type === "replaceRules") {
      var rules = (s.rules || []).map(function(r){
        return r.toolName + (r.ruleContent ? "(" + r.ruleContent + ")" : "");
      }).join(", ");
      return ui("Don't ask again: ") + rules + where;
    }
    if (s.type === "addDirectories") return ui("Allow folder access: ") + (s.directories || []).join(", ") + where;
    return JSON.stringify(s);
  }
  function diffView(oldText, newText){
    var pre = el("pre", "source");
    String(oldText || "").split("\n").forEach(function(l){ pre.appendChild(el("span", "del", "- " + l + "\n")); });
    String(newText || "").split("\n").forEach(function(l){ pre.appendChild(el("span", "add", "+ " + l + "\n")); });
    return pre;
  }
  function permBody(card, ev){
    var inp = ev.input || {};
    if (cfg.codex) {
      if (inp.cwd) card.appendChild(el("div", "hint", inp.cwd));
      if (inp.command) card.appendChild(el("pre", "source", inp.command));
      if (inp.actions) card.appendChild(el("pre", "source", JSON.stringify(inp.actions, null, 2)));
      if (inp.network) card.appendChild(el("pre", "source", JSON.stringify(inp.network, null, 2)));
      if (inp.permissions) card.appendChild(el("pre", "source", JSON.stringify(inp.permissions, null, 2)));
      if (inp.grantRoot) card.appendChild(el("div", "hint", ui("Write access under {0}", inp.grantRoot)));
      (inp.changes || []).forEach(change => {
        const kind = change.kind || {};
        const dest = kind.move_path ? " → " + kind.move_path : "";
        card.appendChild(el("div", "hint", (kind.type || ui("Edit")) + " · " + change.path + dest));
        const pre = el("pre", "source");
        (change.diff || "").split("\n").forEach(line => {
          const cls = line.startsWith("+") ? "add" : line.startsWith("-") ? "del" : "";
          pre.appendChild(el("span", cls, line + "\n"));
        });
        card.appendChild(pre);
      });
      return;
    }
    if (inp.file_path) card.appendChild(el("div", "hint", inp.file_path));
    if (inp.description) card.appendChild(el("div", "hint", inp.description));
    if (ev.tool === "Bash") card.appendChild(el("pre", "source", inp.command || ""));
    else if (ev.tool === "Edit") card.appendChild(diffView(inp.old_string, inp.new_string));
    else if (ev.tool === "Write") card.appendChild(el("pre", "source", inp.content || ""));
    else if (inp.plan) { var p = el("div"); setMd(p, inp.plan); card.appendChild(p); }
    else card.appendChild(el("pre", "source", JSON.stringify(inp, null, 2)));
  }
  function answerCard(ev, card, body){
    var buttons = card.querySelectorAll("button");
    function lock(on){ Array.prototype.forEach.call(buttons, function(b){ b.disabled = on; }); }
    lock(true);
    if (ev.k === "question") {
      // Async answers are user messages. Steer a running turn, or resume after it finishes.
      const text = ev.input.questions.map(q => q.question + "\n" +
        (body.behavior === "skip" ? "(Skipped)" : body.answers[q.id])).join("\n\n");
      post({sid:cfg.sid, kind:"user", text, answerTo:ev.id, now:true, model:modelEl.value || "default",
            effort:tuning.effort, fast:tuning.fast, mode:modeEl.value}).then(j => {
        if (!j.ok) {
          if (j.error === "closed") closePerm({id:ev.id, behavior:"cancelled"});
          else { lock(false); status(ui("Could not send the answer.")); }
          return;
        }
        closePerm({id:ev.id, behavior:body.behavior});
        if (!j.queued || (!following && j.offset >= offset)) follow(j.offset);
      }).catch(() => { lock(false); status(ui("Could not confirm the answer.")); });
      return;
    }
    body.sid = cfg.sid; body.kind = "perm"; body.id = ev.id;
    post(body).then(function(j){
      if (j.ok) return;
      if (j.error === "closed" || j.error === "not_running") {
        status(ui("This request has already closed."));
      } else if (j.error === "viewer_restarted") {
        status(ui("Viewer restarted. Stop this turn and send the message again."));
      } else {
        lock(false);
        status(ui("Could not send the answer."));
      }
    }).catch(function(){ lock(false); status(ui("Could not send the answer. Check the connection.")); });
  }
  function questionCard(ev, card){
    if (cfg.codex) card.classList.add("question");
    var groups = ((ev.input || {}).questions || []).map(function(q, i){
      var f = el("fieldset"), type = q.multiSelect ? "checkbox" : "radio";
      if (cfg.codex && q.header) f.appendChild(el("legend", "hint", q.header));
      f.appendChild(el("div", "", q.question));
      (q.options || []).forEach(function(o){
        var label = el("label"), box = el("input");
        box.type = type; box.name = "q" + ev.id + i; box.value = o.label;
        label.appendChild(box);
        label.appendChild(document.createTextNode(" " + o.label));
        if (o.description) label.appendChild(el("span", "hint", " — " + o.description));
        f.appendChild(label);
      });
      var other = el("input"); other.type = "text"; other.placeholder = ui("Other (type your own)");
      if (cfg.codex) {
        if (q.isSecret) { other.type = "password"; other.autocomplete = "off"; }
        if (!q.options || !q.options.length) other.placeholder = ui("Your answer");
        f.addEventListener("change", e => { if (e.target.type === "radio") other.value = ""; });
        other.addEventListener("input", () => f.querySelectorAll("input:checked").forEach(b => b.checked = false));
      }
      f.appendChild(other);
      card.appendChild(f);
      return { q: q, f: f, other: other };
    });
    var row = el("div", "buttons"), ok = el("button", "ok", ui("Send answer")), no = el("button", "", ui("Skip"));
    ok.addEventListener("click", function(){
      var answers = Object.create(null), missing = false;
      groups.forEach(function(g){
        var picked = Array.prototype.slice.call(g.f.querySelectorAll("input:checked")).map(function(b){ return b.value; });
        if (g.other.value.trim()) picked.push(g.other.value.trim());
        if (!picked.length) missing = true;
        answers[cfg.codex ? g.q.id : g.q.question] = picked.join(", ");
      });
      if (missing) { status(ui("Please answer every question.")); return; }
      answerCard(ev, card, { behavior: cfg.codex ? "answer" : "allow", answers: answers });
    });
    no.addEventListener("click", function(){ answerCard(ev, card, { behavior: cfg.codex ? "skip" : "deny", message: ui("The user skipped the question.") }); });
    row.appendChild(ok); row.appendChild(no);
    card.appendChild(row);
  }
  // The panel is shown, and the window holding it is the active one.
  function isLooking(){
    try {
      const frame = window.frameElement;
      return (!frame || (frame.getClientRects().length && frame.offsetWidth > 0)) &&
        window.innerWidth > 0 && document.visibilityState === "visible" && window.top.document.hasFocus();
    }
    catch (e) { return false; }
  }
  function markSeen(id){
    if (cfg.trashed) return;
    fetch(cfg.seen, { method: "POST",
      headers: { "Content-Type": "application/json", "X-Mdview-Token": cfg.token },
      body: JSON.stringify({ sid: cfg.sid, id: id }) }).catch(function(){});
  }
  function addPerm(ev){
    var card = el("div", "perm");
    cards[ev.id] = card;
    card.asyncQuestion = ev.k === "question";
    if (ev.tool === "AskUserQuestion") {
      card.appendChild(el("h4", "", ui("Question from {0}", provider)));
      questionCard(ev, card);
    } else {
      card.appendChild(el("h4", "", ui("Permission request: ") + (ev.label || ev.tool)));
      if (ev.desc && !(ev.input || {}).file_path && ev.desc !== (ev.input || {}).description) card.appendChild(el("div", "hint", ev.desc));
      permBody(card, ev);
      const row = el("div", "buttons");
      const reason = el("input");
      if (!cfg.codex) {
        reason.type = "text";
        reason.placeholder = ui("Message to Claude if you deny (optional)");
        card.appendChild(reason);
      }
      const choices = ev.choices || ["allow", "deny"];
      function decision(value, label) {
        if (!choices.includes(value)) return;
        const button = el("button", value === "allow" ? "ok" : "", label);
        button.addEventListener("click", () => {
          const answer = {behavior:value};
          if (!cfg.codex && value === "deny") answer.message = reason.value.trim();
          answerCard(ev, card, answer);
        });
        row.appendChild(button);
      }
      decision("allow", cfg.codex ? (ev.turnGrant ? ui("Allow for this turn") : ui("Allow once")) : ui("Allow"));
      decision("similar", ui("Allow similar this turn"));
      if ((ev.sugg || []).length) {
        var always = el("button", "", ev.sugg.map(suggestionLabel).join(" · "));
        always.addEventListener("click", function(){ answerCard(ev, card, { behavior: "allow", always: true }); });
        row.appendChild(always);
      }
      decision("deny", ui("Deny"));
      decision("cancel", ui("Deny and stop"));
      card.appendChild(row);
    }
    add(card);
    if (!replaying) {
      cardStatus();
      if (isLooking()) markSeen(ev.id);
    }
  }
  function closePerm(ev){
    var card = cards[ev.id];
    if (!card) return;
    delete cards[ev.id];
    card.classList.add("closed");
    Array.prototype.forEach.call(card.querySelectorAll("button, input"), function(b){ b.disabled = true; });
    var word = { answer: ui("Answer sent."), skip: ui("Skipped."), allow: ui("Allowed."), similar: ui("Allowed similar actions this turn."), deny: ui("Denied."),
                 cancel: ui("Denied and stopped."), cancelled: ui("The request was cancelled.") }[ev.behavior] || "";
    card.appendChild(el("div", "hint", word));
    showActivity();
  }

  // ---------- events ----------
  function apply(ev){
    switch (ev.k) {
      case "user": addUser(ev); break;
      case "turn_start": startTurn(ev); break;
      case "queued": addWaiting(ev); break;
      case "deferred":
        waiting.forEach(function(item){
          if (item.id === ev.id && item.row) {
            item.row.firstChild.textContent = ui("Waiting for next turn");
            item.row.lastChild.disabled = false;
          }
        });
        break;
      case "unsent": case "unconfirmed":
      case "promoted": promoteWaiting(ev); if (cfg.codex) showActivity(); break;
      case "unqueued":
        dropWaiting(ev.ids || []);
        if (!replaying && (ev.texts || []).length) {
          input.value = ev.texts.join("\n") + (input.value ? "\n" + input.value : "");
          input.focus();
          status(ui("Queued messages are back in the input."));
        }
        break;
      case "tasks":
        background = ev.n;
        if (background) showBackground();
        else if (!busy) { $("chat-spin").hidden = true; status(""); }
        break;
      case "status":
        if (ev.s === "compacting") status(ui("Compacting the conversation…"));
        else if (busy && /^(Compacting|대화 요약 중)/.test(statusEl.textContent)) status(ui("Responding…"));
        break;
      case "meter": setMeter(ev.n); break;
      case "model": $("chat-model-now").textContent = ev.name; setModelLook(ev.name, ev.behind); nameModel(ev.name); break;
      case "mode": modeEl.value = ev.name; saveMode(); break;
      case "d": delta(ev.t, ev.id); break;
      case "text": {
        const node = finalText(ev.t, ev.id);
        if (cfg.codex && !cfg.starter && ev.plan && ev.t.trim()) planCard(node, ev.t);
        break;
      }
      case "tool": addTool(ev); break;
      case "result": addResult(ev); break;
      case "question": {
        const live = streams.get(ev.id);
        if (live) { clearTimeout(live.timer); live.node.remove(); streams.delete(ev.id); }
        addPerm(ev);
        break;
      }
      case "perm": addPerm(ev); break;
      case "perm_done": closePerm(ev); break;
      case "conflict": {
        const warning = el("div", "banner edit-conflict", ev.t);
        warning.setAttribute("role", "alert");
        add(warning);
        break;
      }
      case "note": add(el("div", "chatnote", ev.t)); break;
      case "done":
        if (cfg.codex && ev.err) waiting.slice().forEach(item => promoteWaiting({k:"unsent", id:item.id}));
        if (cfg.codex) Object.keys(cards).forEach(id => {
          if (!cards[id].asyncQuestion) closePerm({id, behavior:"cancelled"});
        });
        finishStreams();
        setBusy(false);
        if (proposal && !ev.err && ev.subtype === "success" && !waiting.length)
          proposal.node.appendChild(proposal.actions);
        if (ev.subtype === "error_during_execution") status(ui("Stopped."));
        else if (ev.err) { add(el("div", "chatnote error", ev.text || ui("An error occurred."))); status(ui("An error occurred.")); }
        else status("");
        running = {};
        showBackground();
        break;
      case "exit":
        stopFollow();
        if (busy) setBusy(false);
        if (ev.stopped) {
          waiting.splice(0).forEach(function(item){
            if (!item.row) return;
            item.row.textContent = "";
            item.row.appendChild(el("span", "pendinglabel", ui("Not sent")));
          });
          finishStreams();
          add(el("div", "chatnote", ui("Process ended. Send a message to continue.")));
          status("");
        } else if (ev.code) { add(el("div", "chatnote error", ui("CLI exited unexpectedly. ") + (ev.detail || ""))); status(ui("Exited unexpectedly")); }
        break;
      case "dead":
        if (cfg.codex) waiting.slice().forEach(item => promoteWaiting({k:"unconfirmed", id:item.id}));
        finishStreams();
        stopFollow();
        if (busy) setBusy(false);
        add(el("div", "chatnote error", ui("Lost contact with the CLI process. Send a message to continue.")));
        break;
    }
  }
  // The End Process button is in the panel header, outside this frame.
  var ending = false;
  function reportProcess(live){ window.parent.postMessage({ mdview: "process", live: live }, location.origin); }
  window.addEventListener("pagehide", function(){ reportProcess(false); });
  window.addEventListener("message", function(e){
    if (e.source !== window.parent || e.origin !== location.origin || !e.data) return;
    if (e.data.mdview === "stop") { if (busy) stop(); return; }  // Ctrl+C pressed elsewhere in the window
    if (e.data.mdview !== "end-process" || ending) return;
    if (busy && !window.confirm(cfg.codex && waiting.length
        ? ui("Stop this turn and cancel all queued messages?")
        : ui("Stop the running turn and end this chat's process?"))) return;
    ending = true;
    post({ sid: cfg.sid, kind: "shutdown" }).then(function(j){
      if (j.old_runner) { ending = false; status(ui("This chat's process is an older version, so this button cannot end it. It ends by itself after 20 minutes without input.")); }
      else if (!j.ok) { ending = false; status(ui("The process has already ended.")); }
      else status(ui("Ending the process…"));
    }).catch(function(){ ending = false; status(ui("Could not send the request to end the process.")); });
  });
  function stopFollow(){
    following = false;
    previewCodexLook();
    reportProcess(false);
    running = {};
    background = 0;
    if (!busy) $("chat-spin").hidden = true;
    if (source) { source.close(); source = null; }
  }
  function follow(from){
    offset = from;
    following = true;
    ending = false;
    reportProcess(true);
    if (source) source.close();
    source = new EventSource(cfg.events + "?sid=" + cfg.sid + "&offset=" + offset);
    source.onopen = function(){ retry = 2000; if (cfg.codex && busy) showActivity(); };
    source.onmessage = function(e){
      var m;
      try { m = JSON.parse(e.data); } catch (err) { return; }
      if (m.reset) { location.reload(); return; }
      if (!m.e || (cfg.codex && m.o <= offset && m.e.k !== "dead")) return;
      offset = m.o;
      apply(m.e);
    };
    source.onerror = function(){
      if (!following) return;
      source.close(); source = null;
      status(ui("Reconnecting to the server…"));
      setTimeout(function(){ if (following) follow(offset); }, retry);
      retry = Math.min(retry * 2, 15000);
    };
  }

  // ---------- input ----------
  function post(body, again){
    if (cfg.trashed) return Promise.resolve({ok:false, error:"trashed"});
    body.dir = cfg.dir;
    body.connection = cfg.connection;
    return fetch(cfg.send, { method: "POST",
      headers: { "Content-Type": "application/json", "X-Mdview-Token": cfg.token },
      body: JSON.stringify(body) }).then(function(r){ return r.json(); }).then(function(j){
        // The viewer was restarted after this page loaded: take the new page token and send once more.
        if (j.error !== "stale_page" || again) return j;
        return fetch(location.href, { cache: "no-store" }).then(function(r){ return r.text(); }).then(function(t){
          var m = /"token": "([^"]+)"/.exec(t);
          if (!m) return j;
          cfg.token = m[1];
          return post(body, true);
        });
      });
  }
  // An attachment is an image (sent as a picture), a file (saved on the server for Claude to read),
  // or a long paste (sent with the message and shown folded).
  var attachments = [], attachBox = $("chat-attach"), MAX_IMAGES = 5, MAX_FILES = 5, MAX_SIDE = 2000,
      MAX_BASE64 = 5000000, MAX_FILE = 15 * 1024 * 1024, LONG_PASTE_CHARS = 1000, LONG_PASTE_LINES = 15;
  function countOf(kind){ return attachments.filter(function(a){ return a.kind === kind; }).length; }
  function lineCount(t){ return t.split("\n").length; }
  function sizeText(n){ return n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB"; }
  function showAttachments(){
    attachBox.textContent = "";
    attachments.forEach(function(a, i){
      var wrap, remove = el("button", "", "×");
      if (a.kind === "image") {
        wrap = el("span", "thumb");
        var img = el("img");
        img.src = "data:" + a.media + ";base64," + a.data;
        img.alt = ui("Pasted image");
        wrap.appendChild(img);
      } else if (a.kind === "paste") {
        wrap = el("span", "thumb chip", ui("Pasted text · {0} lines", lineCount(a.text)));
        wrap.title = a.text.slice(0, 400);
      } else {
        wrap = el("span", "thumb chip", a.name + " · " + sizeText(a.size));
        wrap.title = a.name;
      }
      remove.title = ui("Remove");
      remove.addEventListener("click", function(){ attachments.splice(i, 1); showAttachments(); });
      wrap.appendChild(remove);
      attachBox.appendChild(wrap);
    });
  }
  // Large screenshots are scaled down here, so they fit the size the API accepts.
  function addImage(file){
    function fail(){ status(ui("Could not read the image.")); }
    var reader = new FileReader();
    reader.onerror = fail;
    reader.onload = function(){
      var img = new Image();
      img.onerror = fail;
      img.onload = function(){
        var scale = Math.min(1, MAX_SIDE / Math.max(img.naturalWidth, img.naturalHeight)),
            canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.round(img.naturalWidth * scale));
        canvas.height = Math.max(1, Math.round(img.naturalHeight * scale));
        var ctx = canvas.getContext("2d");
        ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
        var url = canvas.toDataURL("image/png"), media = "image/png";
        if (url.length > MAX_BASE64) {
          ctx.globalCompositeOperation = "destination-over";
          ctx.fillStyle = "#fff";
          ctx.fillRect(0, 0, canvas.width, canvas.height);
          url = canvas.toDataURL("image/jpeg", 0.9);
          media = "image/jpeg";
        }
        if (url.length > MAX_BASE64) { status(ui("The image is too large to attach.")); return; }
        if (countOf("image") >= MAX_IMAGES) { status(ui("You can send up to {0} images at once.", MAX_IMAGES)); return; }
        attachments.push({ kind: "image", media: media, data: url.slice(url.indexOf(",") + 1) });
        showAttachments();
      };
      img.src = reader.result;
    };
    reader.readAsDataURL(file);
  }
  function addFile(file){
    if (file.type.indexOf("image/") === 0) { addImage(file); return; }
    if (countOf("file") >= MAX_FILES) { status(ui("You can attach up to {0} files at once.", MAX_FILES)); return; }
    if (file.size > MAX_FILE) { status(ui("{0} is larger than 15 MB.", file.name)); return; }
    var reader = new FileReader();
    reader.onerror = function(){ status(ui("Could not read {0}.", file.name || ui("the file"))); };
    reader.onload = function(){
      var url = String(reader.result);
      attachments.push({ kind: "file", name: file.name || "file", size: file.size, data: url.slice(url.indexOf(",") + 1) });
      showAttachments();
    };
    reader.readAsDataURL(file);
  }
  document.addEventListener("paste", function(e){
    var data = e.clipboardData;
    if (!data) return;
    var plain = data.getData("text/plain") || "";
    var files = Array.prototype.slice.call(data.items || []).filter(function(item){ return item.kind === "file"; })
      .map(function(item){ return item.getAsFile(); }).filter(Boolean);
    // Office apps and web pages offer a picture of copied text too; that paste should stay text.
    var richText = Array.prototype.indexOf.call(data.types, "text/html") >= 0 && plain.trim();
    if (files.length && !richText) {
      e.preventDefault();
      files.forEach(addFile);
      input.focus();
    } else if (e.target === input && !(cfg.pasteInterview && !input.value) &&
               (plain.length > LONG_PASTE_CHARS || lineCount(plain) > LONG_PASTE_LINES)) {
      // Keep the initial interview prompt editable, even when it is several pages long.
      e.preventDefault();
      attachments.push({ kind: "paste", text: plain });
      showAttachments();
    }
  });
  var composer = $("composer");
  function hasFiles(e){ return e.dataTransfer && Array.prototype.indexOf.call(e.dataTransfer.types, "Files") >= 0; }
  document.addEventListener("dragover", function(e){
    if (!hasFiles(e)) return;
    e.preventDefault();
    if (cfg.trashed) return;
    e.dataTransfer.dropEffect = "copy";
    composer.classList.add("dropping");
  });
  document.addEventListener("dragleave", function(e){ if (!e.relatedTarget) composer.classList.remove("dropping"); });
  document.addEventListener("drop", function(e){
    if (!hasFiles(e)) return;
    e.preventDefault();
    if (cfg.trashed) return;
    composer.classList.remove("dropping");
    var files = Array.prototype.slice.call(e.dataTransfer.files);
    if (!files.length) return;
    files.forEach(addFile);
    input.focus();
  });
  var modelEl = $("chat-model"), MODEL_KEY = "mdview-chat-model-" + provider;
  try {
    var savedModel = localStorage.getItem(MODEL_KEY + "-" + cfg.sid) || cfg.defaultModel;
    if (!cfg.codex && !savedModel) savedModel = localStorage.getItem(MODEL_KEY);
    if (savedModel && Array.from(modelEl.options).some(function(o){ return o.value === savedModel; }))
      modelEl.value = savedModel;
  } catch (e) {}
  if (cfg.codex && !modelEl.options.length) modelEl.hidden = true;
  modelEl.addEventListener("change", function(){
    try { localStorage.setItem(MODEL_KEY + "-" + cfg.sid, modelEl.value); if (!cfg.codex) localStorage.setItem(MODEL_KEY, modelEl.value); } catch (e) {}
  });
  var tuning = {};
  function bindPanel(btn, panel, focusTarget) {
    function place(){
      const row = btn.parentElement;
      const left = btn.offsetLeft + (btn.offsetWidth - panel.offsetWidth) / 2;
      panel.style.left = Math.max(0, Math.min(left, row.clientWidth - panel.offsetWidth)) + "px";
    }
    function toggle(open) {
      panel.hidden = !open;
      btn.setAttribute("aria-expanded", String(open));
      if (open) {
        place();
        focusTarget().focus({preventScroll:true});
      }
    }
    function close() {
      toggle(false);
      btn.focus({preventScroll:true});
    }
    function dismiss(e) {
      if (!panel.hidden && !panel.contains(e.target) && !btn.contains(e.target)) toggle(false);
    }
    btn.addEventListener("click", () => toggle(panel.hidden));
    panel.addEventListener("keydown", e => {
      if (e.key === "Escape") { e.stopPropagation(); close(); }
    });
    document.addEventListener("click", dismiss);
    document.addEventListener("focusin", dismiss);
    window.addEventListener("resize", () => { if (!panel.hidden) place(); });
    return {place, toggle, close};
  }
  if (cfg.codex) {
    const btn = $("effort-btn"), panel = $("effort-panel"), slider = $("effort-range"), fast = $("fast-btn");
    let levels = [];
    const label = s => s === "xhigh" ? ui("XHigh") : s.charAt(0).toUpperCase() + s.slice(1);
    const key = () => "mdview-tuning-" + cfg.sid + "-" + modelEl.value;
    const effortPanel = bindPanel(btn, panel, () => slider.disabled ? modelEl : slider);
    function update(save) {
      const index = Number(slider.value), effort = levels[index];
      const name = modelEl.selectedOptions[0]?.textContent || "Codex";
      const value = effort ? ui(label(effort)) : ui("Default");
      if (effort) tuning.effort = effort;
      previewCodexLook();
      $("effort-model").textContent = $("effort-choice").textContent = name;
      $("effort-current").textContent = $("effort-value").textContent = value;
      slider.setAttribute("aria-valuetext", value);
      const portion = index / Math.max(1, levels.length-1);
      $("effort-track").style.setProperty("--fill", "calc(" + (100*portion) + "% + " + (14-28*portion) + "px)");
      Array.from($("effort-stops").children).forEach((dot,i) => dot.classList.toggle("on", i < index));
      fast.setAttribute("aria-pressed", String(!!tuning.fast));
      btn.setAttribute("data-fast", tuning.fast ? "on" : "off");
      btn.setAttribute("aria-label", name + ", " + value + (tuning.fast ? ui(", Fast on") : ui(", Fast off")));
      if (!panel.hidden) effortPanel.place();
      if (save) try { localStorage.setItem(key(), JSON.stringify(tuning)); } catch (e) {}
    }
    function restoreTuning(reset=false) {
      const info = cfg.controls[modelEl.value] || {};
      let saved = {};
      try {
        if (reset === true) localStorage.removeItem(key());
        else saved = JSON.parse(localStorage.getItem(key())) || {};
      } catch (e) {}
      levels = info.levels || [];
      tuning = {};
      btn.disabled = !modelEl.options.length;
      fast.disabled = !info.fast;
      if (info.levels) tuning.fast = !!info.fast && (typeof saved.fast === "boolean" ? saved.fast : info.enabled);
      slider.disabled = levels.length < 2;
      slider.max = Math.max(0, levels.length - 1);
      slider.value = Math.max(0, levels.indexOf(levels.includes(saved.effort) ? saved.effort : info.effort));
      $("effort-stops").replaceChildren(...levels.map(() => document.createElement("i")));
      update(false);
    }
    slider.addEventListener("input", () => update(true));
    fast.addEventListener("click", () => { tuning.fast = !tuning.fast; update(true); });
    $("effort-reset").addEventListener("click", () => restoreTuning(true));
    modelEl.addEventListener("change", () => restoreTuning());
    restoreTuning();
  }
  // The menu names each family with its version (Opus 5.5). The versions in the page are the ones known
  // when it was written; the name of the model a reply really came from (claude-opus-5-5) corrects its
  // family's entry, and the correction is kept for the next page.
  var NAMES_KEY = "mdview-model-names", modelNames = {};
  function showModelNames(){
    for (var i = 0; i < modelEl.options.length; i++) {
      var o = modelEl.options[i];
      if (modelNames[o.value]) o.textContent = modelNames[o.value];
    }
  }
  function nameModel(id){
    var m = /^claude-([a-z]+)-(\d{1,2})(?:-(\d{1,2}))?(?![0-9])/.exec(id || "");
    if (!m) return;
    var label = m[1].charAt(0).toUpperCase() + m[1].slice(1) + " " + m[2] + (m[3] ? "." + m[3] : "");
    if (modelNames[m[1]] === label) return;
    modelNames[m[1]] = label;
    try { localStorage.setItem(NAMES_KEY, JSON.stringify(modelNames)); } catch (e) {}
    showModelNames();
  }
  try { modelNames = JSON.parse(localStorage.getItem(NAMES_KEY) || "{}") || {}; } catch (e) { modelNames = {}; }
  showModelNames();
  // The permission mode is kept per chat. A new chat starts with the user’s safe default.
  var modeEl = $("chat-mode"), MODE_KEY = "mdview-chat-mode-" + cfg.sid;
  function saveMode(){ try { localStorage.setItem(MODE_KEY, modeEl.value); } catch (e) {} }
  const initialMode = cfg.defaultMode || (cfg.codex ? "read-only" : "manual");
  modeEl.value = initialMode;
  try {
    const saved = localStorage.getItem(MODE_KEY);
    if (!cfg.starter && saved && saved !== "full-access") modeEl.value = saved;
    if (!modeEl.value) modeEl.value = cfg.codex ? "read-only" : "manual";
  } catch {}
  modeEl.addEventListener("change", function(){
    saveMode();
    if (cfg.codex || !following) return;  // otherwise it goes with the next message
    post({ sid: cfg.sid, kind: "mode", mode: modeEl.value }).then(function(j){
      if (j.old_runner) status(ui("This chat's process is an older version. The permission mode applies from its next start."));
    }).catch(function(){ status(ui("Could not change the permission mode. Check the connection.")); });
  });
  if (cfg.codex) {
    const btn = $("mode-btn"), panel = $("mode-panel");
    const paths = {
      "workspace-write": "M14.5 5.5l4 4 M4 20l4.5-1 12-12a2.83 2.83 0 0 0-4-4l-12 12z",
      "read-only": "M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z M15 12a3 3 0 1 1-6 0 3 3 0 1 1 6 0z",
      "plan": "M3 6l1.5 1.5L7 4.5 M10 6h11 M3 12l1.5 1.5L7 10.5 M10 12h11 M3 18h3 M10 18h11",
      "full-access": "M8 10V7a5 5 0 0 1 9.8-1.5 M6 10h12a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2v-7a2 2 0 0 1 2-2z M12 14v3",
      "auto-review": "M12 2l8 3v6c0 5-3.5 9-8 11-4.5-2-8-6-8-11V5z M8.5 12l2.5 2.5 5-5"
    };
    const menu = bindPanel(btn, panel, () => choices[modeEl.selectedIndex]);
    const choices = Array.from(modeEl.options, option => {
      const item = document.createElement("button");
      item.type = "button";
      item.tabIndex = -1;
      item.setAttribute("role", "menuitemradio");
      item.setAttribute("data-mode", option.value);
      item.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" ' +
        'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="' + paths[option.value] + '"/></svg>';
      item.append(option.textContent);
      item.title = option.title;
      item.addEventListener("click", () => {
        if (option.value === "full-access" && !confirm(ui("Full access disables approval prompts and sandboxing. Codex can modify files anywhere your Mac account can access. Continue?"))) return;
        modeEl.value = option.value;
        modeEl.dispatchEvent(new Event("change"));
        menu.close();
      });
      panel.append(item);
      return item;
    });
    function showMode() {
      const current = modeEl.selectedIndex;
      choices.forEach((item, i) => item.setAttribute("aria-checked", String(i === current)));
      btn.replaceChildren(choices[current].firstElementChild.cloneNode(true));
      btn.setAttribute("data-mode", modeEl.value);
      btn.title = ui("Permissions for the next message · ") + modeEl.options[current].textContent;
      btn.setAttribute("aria-label", btn.title);
    }
    btn.addEventListener("keydown", e => {
      if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); menu.toggle(true); }
    });
    panel.addEventListener("keydown", e => {
      const index = choices.indexOf(document.activeElement), count = choices.length;
      const next = {ArrowDown:(index + 1) % count, ArrowUp:(index + count - 1) % count, Home:0, End:count - 1};
      if (Object.hasOwn(next, e.key)) { e.preventDefault(); choices[next[e.key]].focus(); }
    });
    modeEl.addEventListener("change", showMode);
    showMode();
  }
  if (cfg.starter) {
    modeEl.disabled = true;
    if ($("mode-btn")) $("mode-btn").disabled = true;
    banner.appendChild(el("div", "banner", ui("Design your workspace here. Choose Review Structure in the title bar when the proposal is ready.")));
  }
  function planCard(node, text){
    node.classList.add("proposal");
    const actions = el("div", "plan-actions");
    const implement = el("button", "", ui("Implement plan"));
    const revise = el("button", "", ui("Revise plan"));
    actions.append(implement, revise);
    proposal = {node, actions};
    function selectMode(mode){
      modeEl.value = mode;
      modeEl.dispatchEvent(new Event("change"));
    }
    revise.onclick = () => { selectMode("plan"); input.focus(); };
    implement.title = ui("Run this plan with Workspace write");
    implement.onclick = async () => {
      if (sending || busy || !proposal || proposal.node !== node) return;
      if (!confirm(ui("Implement this plan in Workspace write mode? Codex can edit files and run commands."))) return;
      sending = sendBtn.disabled = implement.disabled = revise.disabled = true;
      try {
        const j = await post({sid:cfg.sid, kind:"user", implement:true,
          text:"Implement the following approved plan:\n\n" + text,
          model:modelEl.value || "default", effort:tuning.effort, fast:tuning.fast, mode:"workspace-write"});
        if (!j.ok) { status(ui("Could not start the plan. Check the current turn.")); return; }
        actions.remove();
        selectMode("workspace-write");
        follow(j.offset);
      } catch (e) {
        status(ui("Could not confirm execution. Check the chat before retrying."));
      } finally {
        sending = sendBtn.disabled = implement.disabled = revise.disabled = false;
        previewCodexLook();
      }
    };
  }
  var sending = false;
  // Enter queues. Ctrl+Enter requests delivery to the active turn.
  function send(force, how){
    if (cfg.trashed) return;
    var typed = input.value;
    if ((!typed.trim() && !attachments.length) || sending) return;
    // The input empties now, so anything typed while this is on its way is kept.
    var sent = attachments, text = typed;
    function of(kind){ return sent.filter(function(a){ return a.kind === kind; }); }
    var images = of("image").map(function(a){ return { media: a.media, data: a.data }; });
    var files = of("file").map(function(a){ return { name: a.name, data: a.data }; });
    of("paste").forEach(function(a){
      text += (text.trim() ? "\n\n" : "") + '<mdview-paste lines="' + lineCount(a.text) + '">\n' + a.text + "\n</mdview-paste>";
    });
    function restore(){
      input.value = input.value ? typed + "\n" + input.value : typed;
      attachments = sent.concat(attachments);
      showAttachments();
    }
    sending = true; sendBtn.disabled = true;
    if (images.length || files.length) status(ui("Sending attachments…"));
    input.value = "";
    attachments = [];
    showAttachments();
    post({ sid: cfg.sid, kind: "user", text: text, force: !!force, images: images, files: files, model: modelEl.value || "default", effort: tuning.effort, fast: tuning.fast, mode: modeEl.value, now: how === "now" }).then(function(j){
      sending = false; sendBtn.disabled = false;
      if (!j.ok) restore();
      if (j.ok) {
        banner.textContent = "";
        if (j.old_runner) status(ui("This chat's process is an older version. The model, permission mode, and queueing apply from its next start."));
        else if (cfg.codex && j.queued) {
          if (how === "now" && !j.steering) status(ui("Different permission mode. Queued for the next turn."));
          else showActivity();
        }
        else if (busy && !cfg.codex) status(how === "now" ? ui("Sending now. A running command moves to the background.") : ui("Queued. Claude reads it when the running tool finishes, or after this turn."));
        else status(ui("Starting {0}…", provider));
        if (cfg.codex ? (!j.queued || (!following && j.offset >= offset)) : !following) follow(j.offset);
      } else if (j.error === "trashed") {
        showTrashNotice();
      } else if (j.error === "account_changed") {
        status(ui("The connection changed. Copy your draft, check the account in Welcome and reopen this chat."));
      } else if (j.error === "previous_account") {
        status(ui("End the process from the previous connection before sending a new message."));
      } else if (j.error === "in_use") {
        if (window.confirm(ui("This chat changed moments ago. If it is open in a terminal, its history can get tangled. Send anyway?"))) send(true, how);
      } else if (j.error === "restart_needed") {
        status(ui("This chat's process is an older version and cannot take images. It updates after 20 minutes without input."));
      } else if (j.error === "stale_page") {
        status(ui("The viewer was restarted. Reload this page, then send again; your text is still here."));
      } else if (j.error === "no_cwd") {
        status(ui("The folder this chat started in was not found, so it cannot continue."));
      } else if (j.error === "unreachable") {
        status(ui("Could not reach the server. Your text is still here."));
      } else {
        status(ui("Could not send: ") + (j.detail || j.error || ui("unknown error")));
      }
    }).catch(function(){
      sending = false; sendBtn.disabled = false;
      restore();
      status(ui("Could not confirm that it was sent. Check the connection."));
    }).finally(previewCodexLook);
  }
  sendBtn.addEventListener("click", function(){ send(false); });
  function stop(){
    post({ sid: cfg.sid, kind: "interrupt" }).then(function(){ status(ui("Stopping…")); }).catch(function(){});
  }
  stopBtn.addEventListener("click", stop);
  function selectedText(){
    return String(window.getSelection()) || input.value.substring(input.selectionStart, input.selectionEnd);
  }
  // The terminal's keys: Enter queues, Ctrl+Enter sends now, Esc and Ctrl+C stop.
  function sendNow(){
    if (!busy) { send(false); return; }
    if (input.value.trim() || attachments.length) { send(false, "now"); return; }
    // With an empty input, the newest waiting message goes now; the others keep waiting.
    var last = waiting.filter(function(item){ return item.row && (!cfg.codex || !item.row.lastChild.disabled); }).pop();
    if (!last) return;
    if (cfg.codex) { steerCodex(last.id); return; }
    post({ sid: cfg.sid, kind: "sendnow", id: last.id }).then(function(j){
      status(j.old_runner ? ui("This chat's process is an older version. Use End Process, then try again.") : ui("Sending the last waiting message now."));
      if (j.ok && !j.old_runner) markSent(last.id);
    }).catch(function(){});
  }
  function denyNewestCard(){
    var ids = Object.keys(cards);
    if (!ids.length) return false;
    var buttons = cards[ids[ids.length - 1]].querySelectorAll("button");
    for (var i = 0; i < buttons.length; i++) {
      if (!buttons[i].disabled && [ui("Deny"), ui("Deny and stop"), ui("Skip")].includes(buttons[i].textContent)) { buttons[i].click(); return true; }
    }
    return false;
  }
  document.addEventListener("keydown", function(e){
    if (e.ctrlKey && !e.metaKey && !e.altKey && (e.key === "Enter" || e.code === "Enter")) {
      e.preventDefault();
      // A Korean syllable may still be composing. Leaving the input commits it, so it is sent too.
      if (e.isComposing || e.keyCode === 229) { input.blur(); setTimeout(function(){ sendNow(); input.focus(); }, 0); }
      else sendNow();
      return;
    }
    if (e.isComposing || e.metaKey || e.altKey) return;
    // e.code, because on a Korean layout e.key is the Hangul letter of that key.
    if (e.ctrlKey && !e.shiftKey && e.code === "KeyC" && !selectedText()) {
      if (busy) { e.preventDefault(); stop(); }
      else if (document.activeElement === input && input.value) { e.preventDefault(); input.value = ""; }
      return;
    }
    if (e.key === "Escape") {
      if (denyNewestCard()) { e.preventDefault(); return; }
      if (busy) { e.preventDefault(); stop(); }
    }
  });
  input.addEventListener("keydown", function(e){
    // keyCode 229 covers Safari, which reports Enter after a Korean composition has ended.
    if (e.key === "Enter" && !e.shiftKey && !e.ctrlKey && !e.isComposing && e.keyCode !== 229) { e.preventDefault(); send(false); }
  });

  // Phone mode follows the top window; the chat frame itself is narrow on a desktop too.
  function phoneMode(){
    try { document.documentElement.classList.toggle("mdv-phone", window.top.innerWidth <= 760); } catch (e) {}
  }
  phoneMode();
  window.addEventListener("resize", phoneMode);
  // A path link opens in the document frame beside the chat; with Cmd, Ctrl or Shift, in a new window
  // that has the same layout and the same chat.
  document.addEventListener("click", function(e){
    var a = e.target.closest ? e.target.closest("a.path-link") : null;
    if (!a || window.parent === window || e.button !== 0 || e.altKey) return;
    e.preventDefault();
    window.parent.postMessage({ mdview: "open", href: a.getAttribute("href"),
                                newWindow: e.metaKey || e.ctrlKey || e.shiftKey }, location.origin);
  });

  // Phone: only the input shows until it is in use, also while a reply runs. Send, the menus and Stop
  // appear with the cursor in the input or a draft. The delay lets a tap on them land first.
  var composerEl = $("composer"), compactTimer = null;
  function compact(){
    if (!composerEl) return;
    var using = composerEl.contains(document.activeElement) || input.value.trim()
      || (typeof attachments !== "undefined" && attachments && attachments.length);
    keepEnd(function(){
      composerEl.classList.toggle("compact", !using);
    });
  }
  composerEl.addEventListener("focusin", function(){ clearTimeout(compactTimer); compact(); });
  composerEl.addEventListener("focusout", function(){ clearTimeout(compactTimer); compactTimer = setTimeout(compact, 300); });
  input.addEventListener("input", compact);
  compact();

  function showTrashNotice(){
    if (cfg.trashed) return;
    cfg.trashed = true;
    input.disabled = sendBtn.disabled = true;
    composer.classList.add("read-only");
    const note = el("div", "restore-note", ui("To continue this chat, restore it from "));
    const link = el("a", "", ui("Trash"));
    link.href = "/__mdview/chats?trash=1&dir=" + encodeURIComponent(cfg.dir);
    note.append(link, ".");
    composer.appendChild(note);
  }

  // ---------- first load ----------
  fetch(cfg.load + "?sid=" + cfg.sid + "&limit=" + cfg.limit + "&dir=" + encodeURIComponent(cfg.dir), { cache: "no-store" })
  .then(function(r){ return r.json(); })
  .then(function(j){
    if (j.trashed) showTrashNotice();
    if (!j.ok) { titleEl.textContent = ui("Could not load this chat."); status(j.error === "unreachable" ? ui("Could not reach the server.") : ""); return; }
    if (j.folder) window.parent.postMessage({ mdview: "chat-folder", folder: j.folder }, location.origin);
    titleEl.textContent = provider + " · " + (j.title || (j.new ? ui("New chat") : ui("Untitled")));
    if (j.new && cfg.starter && !input.value) {
      titleEl.textContent = provider + ui(" · Research setup");
      if (cfg.pasteInterview) {
        input.placeholder = ui("Paste the interview prompt with ⌘V, then press Send.");
        input.focus();
      } else {
        input.value = cfg.starter;
      }
      compact();
    }
    if (j.omitted) {
      var more = el("button", "", ui("Show {0} earlier messages", j.omitted));
      more.addEventListener("click", function(){
        var q = new URLSearchParams(location.search);
        q.set("limit", String(cfg.limit * 2));
        location.replace("?" + q.toString());
      });
      log.appendChild(more);
    }
    if (j.recent) banner.appendChild(el("div", "banner", ui("This chat changed in the last 2 minutes. If it is open in a terminal, close it before sending.")));
    replaying = true;
    // the meter before any event: the count the last turn ended on
    if (j.meter) setMeter(j.meter);
    if (j.model) { setModelLook(j.model, j.behind); nameModel(j.model); }
    j.items.forEach(apply);
    replaying = false;
    if (cfg.codex && Object.keys(cards).length) {
      if (!j.live) Object.keys(cards).forEach(id => {
        if (!cards[id].asyncQuestion) closePerm({id, behavior:"cancelled"});
      });
      if (Object.keys(cards).length) cardStatus();
      if (isLooking()) Object.keys(cards).forEach(markSeen);
    }
    toEnd();
    if (cfg.trashed) {
      log.querySelectorAll(".perm button, .perm input, .perm textarea, .pendingrow button, .plan-actions button")
        .forEach(control => control.disabled = true);
      return;
    }
    if (j.archived) {
      banner.appendChild(el("div", "banner", ui("Saved conversation. The original CLI session is unavailable. Start a new chat to continue.")));
      input.disabled = sendBtn.disabled = true;
      cfg.trashed = true;
      return;
    }
    if (!cfg.connected) {
      banner.appendChild(el("div", "banner", ui("Trust this workspace and connect {0} in Settings to send messages.", provider)));
      sendBtn.disabled = true;
      input.disabled = true;
    }
    if (j.live) follow(j.offset);
    input.focus();
  })
  .catch(function(){ titleEl.textContent = ui("Could not load this chat."); });
})();
