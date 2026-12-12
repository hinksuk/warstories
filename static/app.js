/* A likely war: front end. No build step; plain DOM and Leaflet. */
(function () {
  "use strict";

  const $ = (sel, root) => (root || document).querySelector(sel);
  const el = (tag, attrs, ...kids) => {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === null || v === undefined || v === false) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v);
    }
    for (const kid of kids.flat(Infinity)) {
      if (kid === null || kid === undefined || kid === false) continue;
      node.append(kid instanceof Node ? kid : document.createTextNode(String(kid)));
    }
    return node;
  };

  let config = null;
  let map = null;
  let markers = [];
  let line = null;
  let story = null;
  let observer = null;
  let activeIdx = -1;

  // ------------------------------------------------------------- state & URL
  function readParams() {
    const p = new URLSearchParams(location.search);
    if (!p.get("age") || !p.get("sex")) return null;
    return {
      place: p.get("place") || "",
      age: p.get("age"),
      sex: p.get("sex"),
      path: p.get("path") || "",
      choices: p.get("choices") ? p.get("choices").split(",").filter(Boolean) : [],
    };
  }

  function toQuery(s) {
    const q = new URLSearchParams({ place: s.place, age: s.age, sex: s.sex });
    if (s.path) q.set("path", s.path);
    if (s.choices.length) q.set("choices", s.choices.join(","));
    return q.toString();
  }

  function go(state, opts) {
    history.pushState(null, "", "/?" + toQuery(state));
    route(opts);
  }

  // ------------------------------------------------------------------ odds
  function oddsText(p) {
    if (!p) return "no figure";
    if (p >= 0.995) return "almost certain";
    if (p >= 0.01) return Math.round(p * 100) + "%";
    const n = 1 / p;
    const rounded = n >= 1000 ? Math.round(n / 100) * 100 : Math.round(n);
    return "about 1 in " + rounded.toLocaleString("en-GB");
  }

  function fatePick(outcomes) {
    const pool = outcomes.filter((o) => o.odds > 0);
    const total = pool.reduce((a, o) => a + o.odds, 0);
    let r = Math.random() * total;
    for (const o of pool) {
      r -= o.odds;
      if (r <= 0) return o;
    }
    return pool[pool.length - 1];
  }

  // ------------------------------------------------------------------- map
  function initMap() {
    if (map) return;
    map = L.map("map", { zoomControl: true, scrollWheelZoom: false });
    const base = L.tileLayer(config.tiles, { maxZoom: 18, attribution: config.tiles_attribution });
    base.addTo(map);
    if (config.historic_tiles) {
      const historic = L.tileLayer(config.historic_tiles, {
        maxZoom: 17, opacity: 0.85, attribution: config.historic_attribution,
      });
      historic.addTo(map);
      L.control.layers({ "Modern map": base }, { "1940s map": historic }).addTo(map);
    }
    map.setView([54.5, -3.5], 5);
  }

  function drawMap() {
    initMap();
    markers.forEach((m) => m.remove());
    markers = [];
    if (line) line.remove();
    story.chapters.forEach((ch, i) => {
      const m = L.circleMarker([ch.lat, ch.lon], {
        radius: 6, weight: 2, color: "#5b4a32", fillColor: "#e9dfc7", fillOpacity: 1,
      }).bindTooltip(ch.date_label + ": " + ch.place_name);
      m.on("click", () => {
        const sec = document.getElementById("ch-" + i);
        if (sec) sec.scrollIntoView({ behavior: "smooth", block: "start" });
      });
      m.addTo(map);
      markers.push(m);
    });
    line = L.polyline([], { color: "#9b2c1f", weight: 3, opacity: 0.85, dashArray: "6 6" }).addTo(map);
    activeIdx = -1;
    setActive(0, true);
  }

  function setActive(i, instant) {
    if (!story || i === activeIdx || !story.chapters[i]) return;
    activeIdx = i;
    const pts = story.chapters.slice(0, i + 1).map((c) => [c.lat, c.lon]);
    line.setLatLngs(pts);
    markers.forEach((m, j) => {
      m.setStyle(j === i
        ? { radius: 9, fillColor: "#9b2c1f", color: "#5e1a12" }
        : j < i ? { radius: 6, fillColor: "#c9b38a", color: "#5b4a32" }
          : { radius: 5, fillColor: "#ffffff", color: "#9a8f7d" });
    });
    const ch = story.chapters[i];
    const prev = story.chapters[i - 1];
    let zoom = 9;
    if (prev) {
      const d = map.distance([prev.lat, prev.lon], [ch.lat, ch.lon]);
      zoom = d > 400000 ? 6 : d > 100000 ? 7 : d > 20000 ? 9 : 11;
    }
    if (instant) map.setView([ch.lat, ch.lon], zoom);
    else map.flyTo([ch.lat, ch.lon], zoom, { duration: 1.2 });
    document.querySelectorAll(".chapter").forEach((s) => s.classList.toggle("active", Number(s.dataset.idx) === i));
  }

  function watchScroll() {
    if (observer) observer.disconnect();
    observer = new IntersectionObserver((entries) => {
      const visible = entries.filter((e) => e.isIntersecting);
      if (!visible.length) return;
      visible.sort((a, b) => a.boundingClientRect.top - b.boundingClientRect.top);
      setActive(Number(visible[0].target.dataset.idx));
    }, { rootMargin: "-35% 0px -55% 0px" });
    document.querySelectorAll(".chapter").forEach((s) => observer.observe(s));
  }

  // ----------------------------------------------------------------- render
  function sexWord(s) {
    const age = Number(s.age);
    if (s.sex === "m") return age < 18 ? "boy" : "man";
    return age < 18 ? "girl" : "woman";
  }

  function renderPathbar(state) {
    const prof = story.profile;
    $("#pathbar-profile").replaceChildren(
      el("strong", { text: `${prof.place}, ${prof.age}, ${sexWord(prof)}` }),
      el("span", { text: " · " + story.path.title }),
    );
    const forks = $("#pathbar-forks");
    forks.replaceChildren();
    story.taken.forEach((t, i) => {
      forks.append(el("li", {},
        el("button", {
          type: "button", class: "chip chip-" + t.outcome,
          title: "Go back to " + t.title + " and choose again",
          onclick: () => go({ ...state, path: story.path.id, choices: state.choices.slice(0, i) }, { scrollTo: t.chapter }),
        }, `${t.title}: ${t.label}`)));
    });
    if (story.pending_fork) {
      forks.append(el("li", {}, el("span", { class: "chip chip-pending", text: "Next: " + story.chapters[story.chapters.length - 1].title })));
    }
  }

  function figure(img) {
    const f = el("figure", { class: "photo" },
      el("img", { src: img.src, alt: img.caption, loading: "lazy" }),
      el("figcaption", {}, img.caption, el("span", { class: "credit", text: img.credit })));
    $("img", f).addEventListener("error", () => f.remove());
    return f;
  }

  function sourcesList(sources) {
    if (!sources.length) return null;
    return el("p", { class: "chapter-sources" }, "Sources: ",
      sources.map((s, i) => [i ? "; " : "", el("a", { href: s.url, target: "_blank", rel: "noopener", text: s.title })]));
  }

  function forkCard(fork, state) {
    const choose = (id) => go({ ...state, path: story.path.id, choices: [...state.choices, id] }, { scrollTo: fork.chapter, after: true });
    const buttons = fork.outcomes.map((o) =>
      el("button", { type: "button", class: "outcome outcome-" + o.id, onclick: () => choose(o.id) },
        el("span", { class: "outcome-label", text: o.label }),
        el("span", { class: "outcome-odds", text: oddsText(o.odds) })));
    const result = el("p", { class: "fate-result", "aria-live": "polite" });
    const fate = el("button", {
      type: "button", class: "fate",
      onclick: (ev) => {
        ev.currentTarget.disabled = true;
        const pick = fatePick(fork.outcomes);
        result.textContent = "Fate decides: " + pick.label + ".";
        setTimeout(() => choose(pick.id), 1300);
      },
    }, "Let fate decide");
    return el("div", { class: "fork-card" },
      el("h3", { text: "What happens to you?" }),
      fork.deaths ? el("p", { class: "fork-deaths", text: "Losses: " + fork.deaths }) : null,
      el("div", { class: "outcomes" }, buttons),
      fate, result,
      el("details", { class: "odds-basis" },
        el("summary", { text: "Where the odds come from" }),
        el("p", { text: fork.odds_basis }),
        sourcesList(fork.odds_sources)));
  }

  function renderStory(state) {
    const box = $("#story-text");
    box.replaceChildren();
    const why = el("section", { class: "why" },
      el("p", { class: "kicker", text: "A likely war for someone like you" }),
      el("h1", { text: story.path.title }),
      story.place_note ? el("p", { class: "place-note", text: story.place_note }) : null,
      story.profile.coverage ? el("p", { class: "coverage-note", text: story.profile.coverage.level === "area"
        ? "Your town has local detail: " + story.profile.coverage.name + "."
        : "This story uses " + story.profile.coverage.name + "-wide history; local detail for your town is still to come." }) : null,
      el("p", { text: story.path.why }),
      story.path.late_join ? el("p", { text: `You were too young at first, so the story follows your town until ${story.path.late_join}, when you could join.` }) : null);
    if (story.alternatives.length > 1) {
      why.append(el("div", { class: "alternatives" },
        el("span", { text: "Other paths someone like you might have taken: " }),
        story.alternatives.filter((a) => a.id !== story.path.id).map((a) =>
          el("button", { type: "button", class: "alt", title: a.short,
            onclick: () => go({ ...state, path: a.id, choices: [] }) }, a.title))));
    }
    box.append(why);

    story.chapters.forEach((ch, i) => {
      const sec = el("section", { class: "chapter" + (ch.id.startsWith("out_") ? " outcome-chapter" : ""), id: "ch-" + i, "data-idx": i, "data-chapter": ch.id },
        el("p", { class: "chapter-when" }, el("span", { text: ch.date_label }), " · ", el("span", { text: ch.place_name })),
        el("h2", { text: ch.title }),
        el("p", { class: "chapter-text", text: ch.text }),
        ch.written_by ? el("p", { class: "ai-note", title: ch.facts_text, text: "Written by AI from the sourced facts (hover to see them)." }) : null,
        ch.images.map(figure),
        ch.outcome ? el("p", { class: "outcome-taken", text: "You chose: " + ch.outcome }) : null,
        sourcesList(ch.sources));
      box.append(sec);
    });

    if (story.pending_fork) {
      box.lastElementChild.append(forkCard(story.pending_fork, state));
    } else {
      box.append(el("section", { class: "ending" },
        el("h2", { text: story.ended === "killed" ? "In memory" : "The end of this story" }),
        el("p", { text: "This is one likely path. Use the bar at the top to go back to any moment of danger and try another outcome, or try another path above." }),
        el("h3", { text: "Memories from people who were there" }),
        el("p", { text: "Between 2003 and 2006 the BBC collected 47,000 wartime memories written by the people who lived them. They belong to their writers, so we link to them rather than copy them:" }),
        el("ul", {}, (story.memories || []).map((m) =>
          el("li", {}, el("a", { href: m.url, target: "_blank", rel: "noopener", text: m.title })))),
        el("h3", { text: "Looking for a real person?" }),
        el("p", { text: "This story is not anyone's record. To find real people, search these yourself:" }),
        el("ul", {},
          el("li", {}, el("a", { href: "https://www.cwgc.org/find-records/find-war-dead/", target: "_blank", rel: "noopener", text: "Commonwealth War Graves Commission, Find War Dead" }), " (servicemen and women, and civilians killed by enemy action)"),
          el("li", {}, el("a", { href: "https://www.iwm.org.uk/memorials", target: "_blank", rel: "noopener", text: "IWM War Memorials Register" }), " (memorials in and around " + story.profile.place + ")"),
          el("li", {}, el("a", { href: "https://discovery.nationalarchives.gov.uk/results/r?_q=" + encodeURIComponent(story.path.records_hint || "war diary"), target: "_blank", rel: "noopener", text: "The National Archives, Discovery" }), story.path.records_hint ? " (search: " + story.path.records_hint + ")" : " (unit war diaries)")),
        el("h3", { text: "How this story was made" }),
        el("ul", {}, story.assumptions.map((a) => el("li", { text: a }))),
        el("h3", { text: "All sources" }),
        el("ol", { class: "all-sources" }, story.sources.map((s) =>
          el("li", {}, el("a", { href: s.url, target: "_blank", rel: "noopener", text: s.title }), " (" + s.licence + ")")))));
    }
  }

  // ------------------------------------------------------------------ route
  async function route(opts) {
    opts = opts || {};
    const state = readParams();
    if (!state) {
      $("#story").hidden = true;
      $("#start").hidden = false;
      return;
    }
    $("#start").hidden = true;
    $("#story").hidden = false;
    $("#story-text").replaceChildren(el("p", { class: "loading", text: "Finding your war…" }));
    const res = await fetch("/api/story?" + toQuery(state));
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      $("#story-text").replaceChildren(el("p", { class: "form-error", text: (err.detail && err.detail.toString()) || "Something went wrong." }));
      return;
    }
    story = await res.json();
    // Keep the URL in step with what the server chose.
    const fixed = { ...state, path: story.path.id, choices: story.taken.map((t) => t.outcome) };
    if (toQuery(fixed) !== toQuery(state)) history.replaceState(null, "", "/?" + toQuery(fixed));
    renderPathbar(fixed);
    renderStory(fixed);
    drawMap();
    watchScroll();
    setTimeout(() => map.invalidateSize(), 50);
    if (opts.scrollTo) {
      const sec = document.querySelector(`[data-chapter="${opts.scrollTo}"]`);
      const target = opts.after && sec && sec.nextElementSibling ? sec.nextElementSibling : sec;
      if (target) target.scrollIntoView({ behavior: "smooth", block: "start" });
    } else {
      window.scrollTo(0, 0);
    }
  }

  async function init() {
    config = await (await fetch("/api/config")).json();
    const places = await (await fetch("/api/places")).json();
    $("#place-list").replaceChildren(...places.map((p) => el("option", { value: p.name })));
    $("#profile-form").addEventListener("submit", (ev) => {
      ev.preventDefault();
      const f = new FormData(ev.currentTarget);
      const age = Number(f.get("age"));
      if (!Number.isInteger(age) || age < 0 || age > 100) {
        $("#form-error").textContent = "Enter an age between 0 and 100.";
        return;
      }
      go({ place: String(f.get("place")).trim(), age: String(age), sex: f.get("sex"), path: "", choices: [] });
    });
    window.addEventListener("popstate", () => route());
    route();
  }

  init();
})();
