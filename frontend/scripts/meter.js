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
