"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const COLOURS = ["var(--who-1)", "var(--who-2)", "var(--who-3)", "var(--who-4)"];
  // The opening words the app listens for, so that a question stands out among the lines.
  const CALL = /^\W*(?:hey |okay |ok |so )?judge\b/i;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let tonight = "";  // the day of the game being played
  // When a line was said ("2026-09-03 19:00"): the time alone tonight, the date as well for another day.
  function at(when) {
    if (!when) return "earlier";
    const [day, time] = when.split(" ");
    return day === tonight ? time : `${Number(day.slice(8))} ${MONTHS[day.slice(5, 7) - 1]}, ${time}`;
  }
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const gavel = () => $("gavel").content.firstElementChild.cloneNode(true);
  const post = (path, body) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  const rows = new Map();  // line number -> its item in the list
  let seen = "", game = "", drawn = "", since = 0;

  const BARS = 40;
  const bars = Array.from({ length: BARS }, (_, i) => {
    const bar = $("wave").appendChild(el("i"));
    bar.style.setProperty("--p", `${Math.round((i / (BARS - 1)) * 100)}%`);
    return bar;
  });
  let listening = null, target = 0, level = 0, words = "";  // null until the app has said
  let starting = false, micError = "", stats = null, voices = "", reported = "", told = "", roster = [];
  // "34 minutes" or "30 hours", and "508K"
  const lasting = (minutes) => minutes >= 90 ? `${Math.round(minutes / 60)} hours` : `${minutes} minutes`;
  const amount = (n) => n >= 1000 ? `${Math.round(n / 1000)}K` : `${n}`;

  function say() {
    if (listening === null) return;
    const now = micError ? micError : starting ? "Starting the microphone. The first time can take a minute."
      : !listening ? "Microphone off. Turn it on, or type your question."
      : words ? `“${words}”` : target > 0.3 ? "Hearing you…" : "Listening. Say “Judge, …” to ask.";
    if ($("saying").textContent !== now) $("saying").textContent = now;
  }

  // Ask many times a second how loud it is and what is being said.
  async function hear() {
    if (listening && !document.hidden) {
      try {
        ({ level: target, words } = await (await fetch("/ears", { cache: "no-store" })).json());
      } catch {
        target = 0;
        words = "";
      }
    } else {
      target = 0;
      words = "";
    }
    say();
    setTimeout(hear, listening ? 90 : 500);
  }

  function move(time) {
    level += (target - level) * (target > level ? 0.45 : 0.14);  // quick to rise, slow to fall
    $("ears").style.setProperty("--level", level.toFixed(3));
    bars.forEach((bar, i) => {
      const middle = 1 - Math.abs(i - (BARS - 1) / 2) / (BARS / 2);
      const ripple = still.matches ? 1 : 0.65 + 0.35 * Math.sin(time / 110 + i * 1.7) * Math.sin(time / 260 + i * 0.6);
      bar.style.transform = `scaleY(${(0.09 + level * (0.3 + 0.61 * middle) * ripple).toFixed(3)})`;
    });
    requestAnimationFrame(move);
  }

  function initial(who) {
    const unnamed = /^Speaker (\d+)$/.exec(who);
    if (unnamed) return unnamed[1];
    if (who === "Someone") return "?";
    return who === "DM" ? who : who.charAt(0).toUpperCase();
  }

  function row() {
    const li = el("li");
    const face = el("span", undefined, "face");
    face.setAttribute("aria-hidden", "true");
    const words = el("div");
    const who = el("button", undefined, "who");
    who.type = "button";
    who.title = "Rename this speaker";
    words.append(who, el("span", undefined, "said"));
    li.append(face, words);
    return li;
  }

  // Lines are updated where they are: who spoke can be corrected, and only a new line should move.
  const colour = (speaker) => speaker === null ? "var(--text-3)" : COLOURS[speaker % COLOURS.length];
  // The colour a name has: that of the voice heard under it.
  let byName = new Map();
  let naming = null;  // the voice being named
  function rename(speaker, was) {
    if (speaker === null) return;
    naming = speaker;
    $("voicetext").value = "";
    $("choices").replaceChildren(...[...roster.map((p) => p.name), "DM"].map((name) => {
      const li = el("li"), pick = el("button", name, "btn");
      pick.type = "button";
      pick.onclick = () => heardAs(name);
      li.append(pick);
      return li;
    }));
    $("voicetitle").textContent = `Who is ${was}?`;
    $("voicedialog").showModal();
  }
  function heardAs(name) {
    if (name.trim()) post("/name", { speaker: naming, name: name.trim() });
    $("voicedialog").close();
  }

  function fill(li, x) {
    const who = li.querySelector(".who");
    li.style.setProperty("--c", colour(x.speaker));
    li.classList.toggle("asked", CALL.test(x.text));
    li.querySelector(".face").textContent = initial(x.who);
    li.querySelector(".said").textContent = x.text;
    who.textContent = x.who;
    who.onclick = () => rename(x.speaker, x.who);
  }

  // Run a class's animation again from the start, then take the class off.
  function play(node, cls, ms) {
    node.classList.remove(cls);
    void node.offsetWidth;
    node.classList.add(cls);
    setTimeout(() => node.classList.remove(cls), ms);
  }

  function drawLines(state) {
    const list = $("lines");
    // Line numbers start again when the game or its earlier sessions change. What is redrawn then does not move.
    const now = `${state.book.title}|${state.history}`;
    const redrawn = now !== game || state.lines.length < rows.size;
    if (redrawn) {
      game = now;
      rows.clear();
      list.replaceChildren();
    }
    let added = false;
    for (const x of state.lines) {
      let li = rows.get(x.n);
      const isNew = !li;
      if (isNew) {
        li = row();
        rows.set(x.n, li);
        list.append(li);
        added = true;
      }
      fill(li, x);
      if (isNew && !redrawn) play(li, "new", 1800);
    }
    if (added) list.scrollTo({ top: list.scrollHeight, behavior: redrawn || still.matches ? "auto" : "smooth" });
  }

  // Bring a line of the game into view and make it blink.
  function show(n) {
    const li = rows.get(n);
    li.scrollIntoView({ block: "nearest", behavior: still.matches ? "auto" : "smooth" });
    li.style.setProperty("--i", 0);
    play(li, "flash", 1200);
  }

  function idle() {
    const box = el("div", undefined, "idle");
    box.append(gavel(), el("p", "No question yet. Say “Judge, …” or type one below.", "muted"));
    return [box];
  }

  function waiting(r) {
    since = Date.now();
    const box = el("div", undefined, "thinking");
    const words = el("div");
    const what = el("p", `About ${amount(stats.tokens)} tokens: the whole rulebook and your whole game · `, "muted");
    const secs = el("span", "0 s", "secs");
    secs.setAttribute("aria-hidden", "true");  // a screen reader should not count along
    what.append(secs);
    words.append(el("p", "The judge is reading…", "reading"), what, el("div", undefined, "sweep"));
    box.append(gavel(), words);
    return [el("p", r.question, "muted question"), box];
  }

  function verdict(r) {
    const word = { yes: "Yes", no: "No", unclear: "Can't tell" }[r.verdict];
    const ruled = el("div", undefined, `ruled ${r.verdict}`);
    ruled.append($(`mark-${r.verdict}`).content.firstElementChild.cloneNode(true), el("span", word));
    const parts = [el("p", r.question, "muted question"), ruled, el("p", r.why, "why")];
    if (r.quote) {
      const quote = el("blockquote");
      // The highlighter goes only on words that were found where they are said to come from.
      quote.append(el(r.quoted || r.said_at ? "mark" : "span", r.quote));
      quote.append(el("cite", r.quoted ? (r.page ? `Rulebook page ${r.page}. Found there word for word.` : "Found word for word in the rulebook.")
        : r.said_at ? `Not from the rulebook: said at your table, ${r.said_when ? at(r.said_when) : "in an earlier session"}.`
        : "Not found word for word in the rulebook or in your game."));
      parts.push(quote);
    }
    if (r.evidence && r.evidence.length) {
      const list = el("ul", undefined, "evidence");
      r.evidence.forEach((e, i) => {
        const li = el("li");
        li.style.setProperty("--i", i);
        const inView = rows.has(e.n);
        const words = el(inView ? "button" : "div");
        words.append(el("b", at(e.when)), el("span", e.text));
        if (inView) {
          words.type = "button";
          words.title = "Show this line";
          words.onclick = () => show(e.n);
        }
        li.append(words);
        list.append(li);
      });
      parts.push(el("p", "From your game:", "muted from"), list);
    }
    if (r.seconds) parts.push(el("p", `Answered in ${Math.round(r.seconds)} seconds.`, "muted took"));
    return parts;
  }

  // Mark the lines of today's game that the ruling rests on.
  function cite(r, landed) {
    for (const li of rows.values()) li.classList.remove("cited");
    (r && !r.waiting && r.evidence || []).forEach((e, i) => {
      const li = rows.get(e.n);
      if (!li) return;
      li.classList.add("cited");
      if (!landed) return;
      li.style.setProperty("--i", i);
      setTimeout(() => play(li, "flash", 1100 + i * 180), 700);
    });
  }

  function drawRuling(state) {
    const box = $("ruling"), card = box.closest(".card");
    const r = state.rulings[state.rulings.length - 1];
    const now = `${state.book.title}|${state.rulings.length}|${r ? (r.waiting ? "waiting" : "done") : "none"}`;
    if (now === drawn) {
      if (r) box.querySelector(".question").textContent = r.question;  // the asker's name can still be corrected
      return;
    }
    const landed = drawn.endsWith("waiting") && !!r && !r.waiting;  // only a ruling that has just arrived moves
    drawn = now;
    card.classList.toggle("busy", !!r && r.waiting);
    // A question was just put to the judge: bring the table into sight, wherever on the page one was.
    const { top, bottom } = card.getBoundingClientRect();
    if (r && r.waiting && (top > window.innerHeight * 0.45 || bottom <= 0)) {
      $("table").scrollIntoView({ behavior: still.matches ? "auto" : "smooth" });
    }
    box.classList.toggle("fresh", landed);
    box.replaceChildren(...(!r ? idle() : r.waiting ? waiting(r) : verdict(r)));
    cite(r, landed);
  }

  async function refresh() {
    const state = await (await fetch("/state", { cache: "no-store" })).json();
    const now = JSON.stringify(state);
    if (now === seen) return;
    seen = now;
    const last = state.lines[state.lines.length - 1];
    tonight = last && last.when ? last.when.split(" ")[0] : new Date().toLocaleDateString("sv-SE");  // "sv-SE" writes 2026-12-14
    ({ listening, starting, mic_error: micError, stats } = state);
    $("ears").classList.toggle("off", !listening);
    $("mic").disabled = starting;
    $("mic").textContent = starting ? "Starting…" : listening ? "Turn off microphone" : "Turn on microphone";
    say();
    $("quiet").hidden = state.lines.length > 0;
    roster = state.roster;
    byName = new Map(state.players.map((p) => [p.name.toLowerCase(), p.speaker]));
    drawSetup(state);
    drawLines(state);
    drawPlayers(state);
    drawRuling(state);
    drawRules(state);
    drawNews(state);
    drawNumbers();
    drawReport(state);
  }

  function drawSetup(state) {
    $("game").textContent = state.book.title;
    $("games").replaceChildren(...state.games.map((title) => {
      const li = el("li"), pick = el("button", title, "btn");
      pick.type = "button";
      pick.setAttribute("aria-pressed", String(title === state.book.title));
      pick.onclick = () => {
        $("gamedialog").close();
        change("/rules", { title }, "");
      };
      li.append(pick);
      return li;
    }));
    const { nights, earlier_minutes: minutes } = state.stats;
    $("past").textContent = !state.history ? "No earlier sessions yet."
      : minutes ? `${lasting(minutes)} of earlier play, over ${nights} game night${nights === 1 ? "" : "s"}.`
        : "Earlier sessions added.";
    $("earlier").hidden = !state.history;
    $("earlier").textContent = minutes ? `${lasting(minutes)} of earlier play, then tonight:` : "Earlier sessions, then tonight:";
  }

  // The players on the list, each with the voice heard under that name, then any voice not on the list.
  function drawPlayers(state) {
    const now = JSON.stringify([state.roster, state.players.map((p) => [p.speaker, p.name])]);
    if (now === voices) return;
    voices = now;
    const tag = (name, under, speaker, remove) => {
      const li = el("li", undefined, "seat");
      li.style.setProperty("--c", speaker === undefined ? "var(--text-3)" : colour(speaker));
      const face = el("span", initial(name), "face");
      face.setAttribute("aria-hidden", "true");
      const words = el(speaker === undefined ? "div" : "button", undefined, "seatname");
      words.append(el("b", name), el("small", under));
      if (speaker !== undefined) {
        words.type = "button";
        words.title = "Correct who this voice is";
        words.onclick = () => rename(speaker, name);
      }
      const heard = el("em", speaker === undefined ? "no voice yet" : "\u2713 voice", speaker === undefined ? "" : "on");
      const off = el(remove ? "button" : "span", remove ? "\u00d7" : "", "off-list");
      if (remove) {
        off.type = "button";
        off.setAttribute("aria-label", `Take ${name} off the list`);
        off.onclick = remove;
      }
      li.append(face, words, heard, off);
      return li;
    };
    const taken = new Set();
    const seats = state.roster.map((p) => {
      const voice = state.players.find((v) => v.name.toLowerCase() === p.name.toLowerCase());
      if (voice) taken.add(voice.speaker);
      return tag(p.name, p.role || "player", voice && voice.speaker, () => post("/player", { remove: p.name }));
    });
    for (const v of state.players) if (!taken.has(v.speaker)) seats.push(tag(v.name, v.name === "DM" ? "runs the game" : "not on the list", v.speaker));
    $("players").replaceChildren(...seats);
    $("noplayers").hidden = seats.length > 0;
  }

  // The house rules written here, then any the report found being said at the table.
  function drawRules(state) {
    const bare = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, " ").trim();
    const written = new Set(state.rules.map((rule) => bare(rule.text)));
    const found = (state.report && state.report.house_rules || []).filter((text) => !written.has(bare(text)));
    const all = [...state.rules.map((rule) => [rule.text, at(rule.when)]), ...found.map((text) => [text, "said at the table"])];
    $("rules").replaceChildren(...all.map(([text, from], i) => {
      const li = el("li");
      li.append(el("i", String(i + 1).padStart(2, "0")), el("span", text), el("small", from));
      return li;
    }));
    $("norules").hidden = all.length > 0;
  }

  // The ticker: the last moves and rulings, written twice so that the loop has no seam.
  function drawNews(state) {
    const now = JSON.stringify(state.news);
    if (now === told) return;
    told = now;
    let items = state.news.length ? state.news : [{ who: "Table Judge", text: "The latest moves will run here.", when: null, verdict: "" }];
    while (items.length < 4) items = [...items, ...items];
    const item = (x) => {
      const span = el("span", undefined, "item");
      if (x.verdict) span.append(el("em", { yes: "Yes", no: "No", unclear: "Can't tell" }[x.verdict], x.verdict));
      span.append(el("b", x.who), x.text);
      if (x.when) span.append(el("small", at(x.when)));
      return span;
    };
    const track = $("news");
    track.replaceChildren(...[...items, ...items].map(item));
    track.style.animationDuration = `${Math.round(items.reduce((n, x) => n + x.text.length + x.who.length + 12, 0) / 7)}s`;
  }

  function drawNumbers() {
    const calls = stats.rulings, total = (calls.yes || 0) + (calls.no || 0) + (calls.unclear || 0);
    $("s-nights").textContent = stats.nights + (stats.tonight_minutes || $("lines").children.length ? 1 : 0);
    const minutes = stats.earlier_minutes + stats.tonight_minutes;
    $("s-hours").textContent = minutes >= 90 ? Math.round(minutes / 60) : (minutes / 60).toFixed(1);
    $("s-tokens").textContent = amount(stats.tokens);
    $("s-rulings").textContent = total;
    const most = Math.max(...stats.talk.map((t) => t.share), 0);
    const talk = $("talk");
    stats.talk.forEach((t, i) => {
      let li = talk.children[i];
      if (!li) li = talk.appendChild(el("li")), li.append(el("b"), document.createElement("div"), el("span")), li.children[1].append(el("i"));
      li.children[0].textContent = t.who;
      li.children[1].firstChild.style.setProperty("--w", `${(t.share / most) * 100}%`);
      li.children[2].textContent = `${Math.round(t.share * 100)}%`;
      li.title = `${t.who}: ${Math.round(t.share * 100)}% of all the words said`;
    });
    while (talk.children.length > stats.talk.length) talk.lastChild.remove();
    $("notalk").hidden = stats.talk.length > 0;
    $("calls").replaceChildren(...[["yes", "Yes"], ["no", "No"], ["unclear", "Can't tell"]].map(([verdict, word]) => {
      const li = el("li", undefined, verdict);
      li.append($(`mark-${verdict}`).content.firstElementChild.cloneNode(true), el("span", word), el("b", String(calls[verdict] || 0)));
      return li;
    }));
  }

  const listed = (items, numbered) => {
    const list = el("ol");
    items.forEach((text, i) => {
      const li = el("li");
      li.append(el("i", numbered ? String(i + 1).padStart(2, "0") : "\u25aa"), el("span", text));
      list.append(li);
    });
    return list;
  };
  const part = (title, items, numbered) => {
    const box = el("div");
    box.append(el("h3", title), items.length ? listed(items, numbered) : el("p", "Nothing to note.", "muted"));
    return box;
  };

  function drawReport(state) {
    const r = state.report;
    const now = `${state.book.title}|${r ? JSON.stringify(r) : ""}`;
    if (now === reported) return;
    reported = now;
    const box = $("written"), done = !!r && !r.waiting && !r.error;
    $("write").disabled = !!r && r.waiting;
    $("write").textContent = done ? "Write it again" : "Write the report";
    $("download").hidden = !done;
    if (!r) return box.replaceChildren();
    if (r.error) return box.replaceChildren(el("p", r.error, "wrong"));
    if (r.waiting) {
      const thinking = el("div", undefined, "thinking"), words = el("div");
      words.append(el("p", "Savant is reading your game…", "reading"),
        el("p", `About ${amount(state.stats.tokens)} tokens. This takes a minute or so.`, "muted"), el("div", undefined, "sweep"));
      thinking.append(gavel(), words);
      return box.replaceChildren(thinking);
    }
    const stars = el("div", undefined, "stars");
    for (const s of r.stars || []) {
      const card = el("article", undefined, "star");
      card.append(el("small", s.award), el("h3", s.who), el("p", s.why));
      if (s.quote) card.append(el("q", s.quote));
      stars.append(card);
    }
    const players = el("div", undefined, "cards");
    for (const p of r.players) {
      const card = el("article", undefined, "player");
      card.style.setProperty("--c", byName.has(p.name.toLowerCase()) ? colour(byName.get(p.name.toLowerCase())) : "var(--band)");
      card.append(el("h3", p.name));
      if (p.highlight) card.append(el("p", p.highlight, "highlight"));
      for (const [label, text] of [["Tonight", p.did], ["Has left", p.left]]) {
        const line = el("p");
        line.append(el("small", label), text);
        card.append(line);
      }
      players.append(card);
    }
    const parts = el("div", undefined, "parts");
    parts.append(part("Tonight", r.tonight, true), part("House rules", r.house_rules, false));
    const foot = el("p", r.sample ? "Mock data, made up to show the layout. SubQ Savant did not write this."
      : `Written by SubQ Savant after reading ${r.tokens ? `${amount(r.tokens)} tokens` : "the whole game"}`
      + `${r.seconds ? `, in ${Math.round(r.seconds)} seconds` : ""}. It can be wrong: check what matters.`, "foot");
    box.replaceChildren(el("p", r.summary, "summary"), stars, players, parts, foot);
  }

  // Load rules or a session, and say in words how it went.
  async function change(path, body, busy) {
    $("note").textContent = busy;
    try {
      const answer = await (await post(path, body)).json();
      $("note").textContent = answer.error || answer.done;
    } catch {
      $("note").textContent = "That did not work. Is the app still running?";
    }
  }
  const read = (file, how) => new Promise((done) => {
    const reader = new FileReader();
    reader.onload = () => done(reader.result);
    reader[how](file);
  });
  $("rulesfile").onchange = async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const data = (await read(file, "readAsDataURL")).split(",")[1] || "";
    event.target.value = "";
    $("gamedialog").close();
    change("/rules", { name: file.name, data }, `Reading ${file.name}…`);
  };
  $("sessionfile").onchange = async (event) => {
    const file = event.target.files[0];
    if (!file) return;
    const text = await read(file, "readAsText");
    event.target.value = "";
    change("/session", { text }, `Adding ${file.name}…`);
  };
  $("link").onsubmit = (event) => {
    event.preventDefault();
    if ($("url").value) {
      $("gamedialog").close();
      change("/rules", { url: $("url").value }, "Reading that page…");
    }
    $("url").value = "";
  };
  $("changegame").onclick = () => $("gamedialog").showModal();
  $("addplayer").onclick = () => $("playerdialog").showModal();
  for (const button of document.querySelectorAll("dialog .close")) button.onclick = () => button.closest("dialog").close();
  $("player").onsubmit = (event) => {
    event.preventDefault();
    change("/player", { name: $("playername").value, role: $("playerrole").value }, "");
    $("player").reset();
    $("playerdialog").close();
  };
  $("voicename").onsubmit = (event) => {
    event.preventDefault();
    heardAs($("voicetext").value);
  };
  $("rule").onsubmit = (event) => {
    event.preventDefault();
    if ($("ruletext").value.trim()) change("/rule", { text: $("ruletext").value }, "");
    $("ruletext").value = "";
  };
  $("mic").onclick = () => post("/mic", { on: !listening });
  $("write").onclick = () => change("/report", {}, "");
  $("theme").onclick = () => {
    const root = document.documentElement;
    const dark = root.dataset.theme ? root.dataset.theme === "dark" : window.matchMedia("(prefers-color-scheme: dark)").matches;
    root.dataset.theme = dark ? "light" : "dark";
    try { localStorage.setItem("theme", root.dataset.theme); } catch {}
  };
  $("ask").onsubmit = (event) => {
    event.preventDefault();
    post("/ask", { question: $("question").value });
    $("question").value = "";
  };
  setInterval(() => {
    const secs = document.querySelector("#ruling .secs");
    if (secs) secs.textContent = `${Math.round((Date.now() - since) / 1000)} s`;
  }, 500);
  const tick = () => refresh().catch(() => {});
  tick();
  setInterval(tick, 700);
  hear();
  requestAnimationFrame(move);
})();
