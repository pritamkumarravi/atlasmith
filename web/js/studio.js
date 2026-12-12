// Atlasmith studio. No framework, no build step. Everything comes from data/manifest.json.
(() => {
  "use strict";
  const $ = (id) => document.getElementById(id);
  const SHIRTS = [
    { id: "dark", name: "Dark", color: "#23282E" },
    { id: "light", name: "Light", color: "#ECEAE4" },
    { id: "pine", name: "Pine", color: "#1F3B2D" },
    { id: "glacier", name: "Glacier", color: "#7FA7B8" },
  ];
  const state = { m: null, trek: null, style: null, shirt: "dark", compare: false, fontsReady: false };
  const imgCache = new Map();

  const loadImg = (src) => {
    if (!imgCache.has(src)) {
      imgCache.set(src, new Promise((ok, fail) => {
        const im = new Image();
        im.decoding = "async";
        im.onload = () => ok(im);
        im.onerror = () => fail(new Error("could not load " + src));
        im.src = src;
      }));
    }
    return imgCache.get(src);
  };
  const render = () => state.m.renders.find((r) => r.trek === state.trek && r.style === state.style);
  const styleOf = (id) => state.m.styles.find((s) => s.id === id);

  // IM Fell English is only for text drawn into the map, so it loads when the studio comes near.
  let fontPromise = null;
  const loadFonts = () => {
    if (!fontPromise) {
      const faces = [
        new FontFace("IM Fell SC", "url(fonts/IMFeENsc28P.ttf)"),
        new FontFace("IM Fell", "url(fonts/IMFeENit28P.ttf)", { style: "italic" }),
      ];
      fontPromise = Promise.all(faces.map((f) => f.load())).then((l) => {
        l.forEach((f) => document.fonts.add(f));
        state.fontsReady = true;
      });
    }
    return fontPromise;
  };

  // ---------- text on the cartouche ----------
  const fields = () => ({ title: $("f-title").value.trim(), subtitle: $("f-sub").value.replace(/\s+/g, " ").trim(), date: $("f-date").value.trim() });
  const defaults = (r) => ({ title: r.cartouche.title.default, subtitle: r.cartouche.subtitle.default, date: r.cartouche.date.default });
  function drawText(ctx, r, k, v = fields()) {
    const c = r.cartouche;
    ctx.fillStyle = c.ink;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    const line = (spec, text, family) => {
      if (!text) return;
      let size = spec.size * k;
      const set = () => { ctx.font = `${family.includes("SC") ? "" : "italic "}${size}px "${family}", Georgia, serif`; };
      set();
      while (ctx.measureText(text).width > spec.max_w * k && size > 8) { size -= 1; set(); }
      ctx.fillText(text, spec.x * k, spec.y * k);
    };
    line(c.title, v.title, "IM Fell SC");
    line(c.subtitle, v.subtitle, "IM Fell");
    line(c.date, v.date, "IM Fell");
  }

  let drawToken = 0;
  async function drawPreview() {
    const r = render(); if (!r) return;
    const token = ++drawToken;
    const cv = $("poster-canvas");
    const cssW = cv.getBoundingClientRect().width || 600;
    const w = Math.min(r.blank.w, Math.round(cssW * Math.min(2, window.devicePixelRatio || 1)));
    const h = Math.round(w * r.blank.h / r.blank.w);
    const [im] = await Promise.all([loadImg(r.blank.src), loadFonts()]);
    if (token !== drawToken) return;
    if (cv.width !== w) { cv.width = w; cv.height = h; }
    const ctx = cv.getContext("2d");
    ctx.drawImage(im, 0, 0, w, h);
    drawText(ctx, r, w / r.page.w);
    const v = fields();
    cv.setAttribute("aria-label", `Preview of the ${styleOf(r.style).name} atlas page titled "${v.title || "untitled"}"` +
      (v.subtitle ? `, subtitle "${v.subtitle}"` : "") + (v.date ? `, dated ${v.date}` : ""));
  }

  async function drawTee(r) {
    const cv = $("tee-canvas");
    const [im] = await Promise.all([loadImg(r.tee_blank.src), loadFonts()]);
    const w = r.tee_blank.w, h = r.tee_blank.h;
    if (cv.width !== w) { cv.width = w; cv.height = h; }
    const ctx = cv.getContext("2d");
    ctx.clearRect(0, 0, w, h);
    ctx.drawImage(im, 0, 0, w, h);
    drawText(ctx, r, w / r.page.w, defaults(r));   // the tee file carries the map's original title, so the mockup does too
  }

  // ---------- pickers (radiogroups with roving focus) ----------
  function radioGroup(el, items, current, onPick, build) {
    el.innerHTML = "";
    items.forEach((it) => {
      const b = build(it);
      b.setAttribute("role", "radio");
      b.dataset.id = it.id;
      b.type = "button";
      el.appendChild(b);
    });
    const sync = (id) => el.querySelectorAll("[role=radio]").forEach((b) => {
      const on = b.dataset.id === id;
      b.setAttribute("aria-checked", on); b.tabIndex = on ? 0 : -1;
    });
    sync(current);
    let cur = current;
    const pick = (id) => { sync(id); if (id !== cur) { cur = id; onPick(id); } };
    el.addEventListener("click", (e) => { const b = e.target.closest("[role=radio]"); if (b) pick(b.dataset.id); });
    el.addEventListener("keydown", (e) => {
      const keys = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 };
      if (!(e.key in keys)) return;
      e.preventDefault();
      const bs = [...el.querySelectorAll("[role=radio]")];
      const i = (bs.indexOf(document.activeElement) + keys[e.key] + bs.length) % bs.length;
      bs[i].focus(); pick(bs[i].dataset.id);
    });
  }
  const card = (thumb, title, sub, tag = "button") => {
    const b = document.createElement(tag);
    b.className = tag === "button" ? "card" : "card card-static";
    b.innerHTML = `<img src="${thumb}" alt="" loading="lazy" width="64" height="64"><span><b></b><small></small></span>`;
    b.querySelector("b").textContent = title;
    b.querySelector("small").textContent = sub;
    return b;
  };

  function setRender() {
    const r = render(); if (!r) return;
    const s = styleOf(r.style);
    resetFields(false);       // a field you typed in keeps your text when you switch trek or style
    $("ba-after").src = r.preview.src; $("ba-after").width = r.preview.w; $("ba-after").height = r.preview.h;
    $("ba-after").alt = `After: the page with ${s.model} art.`;
    $("ba-before").src = r.before.src; $("ba-before").width = r.before.w; $("ba-before").height = r.before.h;
    $("ba-before").alt = "Before: the same page with simple code-drawn stand-in art.";
    $("ba-tag-right").textContent = `With ${s.model} art`;
    const fr = r.full_res;
    $("dl-links").innerHTML = "";
    const li = document.createElement("li");
    // No dead buttons: when a trek has no published print files, its download links are hidden and a note says so.
    $("dl-tee").hidden = !fr;
    if (fr) {
      $("dl-tee").href = fr.tee;
      $("tee-note").textContent = "Prints on any shirt colour. 4500 × 5400, about 35 MB. Uses the map's original title.";
      // tertiary: the full-resolution poster only (the tee has its own button under the mockup)
      li.innerHTML = `<a></a> <span></span>`;
      li.querySelector("a").href = fr.poster; li.querySelector("a").textContent = "Full-resolution poster";
      li.querySelector("span").textContent = "· 4800 × 6000 PNG, about 32 MB, with the map's original title";
    } else {
      li.textContent = "Full-resolution poster: not available yet for this trek. It comes with the v1.1 release.";
      $("tee-note").textContent = "Tee art download: not available yet for this trek. It comes with the v1.1 release.";
    }
    $("dl-links").appendChild(li);
    const t = state.m.treks.find((x) => x.id === state.trek);
    $("trek-note").textContent = t.distance_note || "";
    drawPreview(); drawTee(r);
  }
  // edited: fields the visitor has typed in. Switching trek refills only the others; "Reset" refills all.
  const edited = new Set();
  function resetFields(all = true) {
    const c = render().cartouche;
    if (all) edited.clear();
    [["f-title", c.title], ["f-sub", c.subtitle], ["f-date", c.date]].forEach(([id, spec]) => {
      if (!edited.has(id)) $(id).value = spec.default;
    });
  }

  // ---------- download ----------
  async function downloadPoster() {
    const r = render(), btn = $("dl-poster"), st = $("dl-status");
    btn.disabled = true; st.textContent = "Drawing your poster…";
    try {
      const [im] = await Promise.all([loadImg(r.print_blank.src), loadFonts()]);
      const cv = document.createElement("canvas");
      cv.width = r.print_blank.w; cv.height = r.print_blank.h;
      const ctx = cv.getContext("2d");
      ctx.drawImage(im, 0, 0);
      drawText(ctx, r, cv.width / r.page.w);
      const blob = await new Promise((ok) => cv.toBlob(ok, "image/png"));
      const a = document.createElement("a");
      const slug = (fields().title || "atlas").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
      a.href = URL.createObjectURL(blob); a.download = `atlasmith-${slug}.png`;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      st.textContent = `Saved: ${cv.width} × ${cv.height} px PNG (${(blob.size / 1048576).toFixed(1)} MB).`;
    } catch (e) {
      st.textContent = "Sorry, the poster could not be drawn: " + e.message;
    } finally { btn.disabled = false; }
  }

  // ---------- before / after slider (v1 behaviour kept) ----------
  function slider() {
    const frame = $("ba"), range = $("ba-range");
    const set = (v) => {
      v = Math.max(0, Math.min(100, v));
      frame.style.setProperty("--pos", v + "%");
      range.value = Math.round(v);
      range.setAttribute("aria-valuetext", Math.round(v) + "% code-only shown");
    };
    const fromX = (x) => { const r = frame.getBoundingClientRect(); set(((x - r.left) / r.width) * 100); };
    let dragging = false;
    frame.addEventListener("pointerdown", (e) => {
      if (e.pointerType === "mouse") e.preventDefault();   // keep keyboard focus on the range after a mouse drag
      dragging = true; frame.setPointerCapture(e.pointerId); fromX(e.clientX); range.focus({ preventScroll: true });
    });
    frame.addEventListener("pointermove", (e) => { if (dragging) fromX(e.clientX); });
    const stop = () => { dragging = false; };
    frame.addEventListener("pointerup", stop); frame.addEventListener("pointercancel", stop);
    range.addEventListener("input", () => set(+range.value));
    set(50);
  }

  // ---------- init ----------
  async function init() {
    const m = state.m = await (await fetch("data/manifest.json")).json();
    state.trek = m.renders[0].trek; state.style = m.renders[0].style;

    // A picker with one option is shown as a plain card, so it does not promise a choice it cannot give.
    const picker = (el, items, current, onPick, build, noteEl, note) => {
      if (items.length > 1) { radioGroup(el, items, current, onPick, (it) => build(it, "button")); noteEl.textContent = ""; return; }
      el.removeAttribute("role"); el.removeAttribute("aria-label");
      el.innerHTML = ""; el.appendChild(build(items[0], "div"));
      noteEl.textContent = note;
    };
    picker($("trek-list"), m.treks, state.trek, (id) => { state.trek = id; setRender(); }, (t, tag) => {
      const r = m.renders.find((x) => x.trek === t.id);
      return card(t.thumb ? t.thumb.src : r ? r.preview.src : "img/logo-mark.svg", t.name,
        [t.region, t.distance_km ? `Mapped trail: ${t.distance_km} km` : null].filter(Boolean).join(" · "), tag);
    }, $("trek-note"), "");
    picker($("style-list"), m.styles, state.style, (id) => { state.style = id; setRender(); },
      (s, tag) => card(s.swatch_img.src, s.name, `Painted by ${s.model}`, tag), $("style-note"), "Only this style is painted so far. More are coming.");
    radioGroup($("shirt-list"), SHIRTS, state.shirt, (id) => {
      state.shirt = id; $("tee").style.setProperty("--shirt", SHIRTS.find((s) => s.id === id).color);
    }, (s) => {
      const b = document.createElement("button");
      b.className = "swatch"; b.style.background = s.color; b.setAttribute("aria-label", `${s.name} shirt`); b.title = `${s.name} shirt`;
      return b;
    });

    const tb = $("credits").tBodies[0];
    m.styles.forEach((s) => {
      const tr = tb.insertRow();
      [s.name, s.model, s.engine, s.licence].forEach((v) => { tr.insertCell().textContent = v; });
    });

    setRender();
    ["f-title", "f-sub", "f-date"].forEach((id) => $(id).addEventListener("input", () => { edited.add(id); drawPreview(); }));
    // the subtitle wraps on screen but is one line on the map, so Enter does not add a line break
    $("f-sub").addEventListener("keydown", (e) => { if (e.key === "Enter") e.preventDefault(); });
    $("f-reset").addEventListener("click", () => { resetFields(); drawPreview(); });
    $("dl-poster").addEventListener("click", downloadPoster);
    $("mode-compare").addEventListener("click", () => {
      state.compare = !state.compare;
      $("mode-compare").setAttribute("aria-pressed", state.compare);
      $("mode-compare").textContent = state.compare ? "Back to my atlas" : "See what the model painted";
      $("preview").hidden = state.compare; $("compare").hidden = !state.compare;
    });
    slider();
    let t; window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(drawPreview, 150); });
  }
  init().catch((e) => { $("dl-status").textContent = "The studio could not load: " + e.message; });
})();
