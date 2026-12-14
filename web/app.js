"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const COLOURS = ["var(--who-1)", "var(--who-2)", "var(--who-3)", "var(--who-4)"];
  // The opening words the app listens for, so that a question stands out among the lines.
  const CALL = /^\W*(?:hey |okay |ok |so )?judge\b/i;
  const still = window.matchMedia("(prefers-reduced-motion: reduce)");
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  let tonight = "";  // the day of the game being played
  // When a line was said ("2026-09-03 19:00"): the time alone tonight, the date for another day, the year if it was another year.
  function at(when) {
    if (!when) return "earlier";
    const [day, time] = when.split(" ");
    const year = day.slice(0, 4) === tonight.slice(0, 4) ? "" : ` ${day.slice(0, 4)}`;
    return day === tonight ? time : `${Number(day.slice(8))} ${MONTHS[day.slice(5, 7) - 1]}${year}, ${time}`;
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
  let seen = "", game = "", drawn = "";

  const BARS = 40;
  // The voice bars, under the microphone and again in the window where a voice is learnt.
  const bars = Array.from({ length: BARS }, (_, i) => ["wave", "lessonwave"].map((id) => {
    const bar = $(id).appendChild(el("i"));
    bar.style.setProperty("--p", `${Math.round((i / (BARS - 1)) * 100)}%`);
    return bar;
  }));
  let listening = null, target = 0, level = 0, words = "";  // null until the app has said
  let warming = false, lesson = 0, taught = null;  // "lesson": which voice is being learnt in the open window
  let starting = false, micError = "", stats = null, voices = "", reported = "", told = "", roster = [], collected = "";
  // "508K" or "3.5M"
  const amount = (n) => n >= 1e6 ? `${+(n / 1e6).toFixed(1)}M` : n >= 1000 ? `${Math.round(n / 1000)}K` : `${n}`;

  function say() {
    if (listening === null) return;
    const now = micError ? micError : starting ? "Starting the microphone. The first time can take a minute."
      : !listening ? "Microphone off. Press the mic, or type your question."
      : words ? `“${words}”` : target > 0.3 ? "Hearing you…"
      : warming ? "Listening. SubQ is reading the rulebook and log ahead, so the first answer is quicker." : "Listening. Say “Judge, …” to ask.";
    if ($("saying").textContent !== now) $("saying").textContent = now;
    showLesson();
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
    bars.forEach((pair, i) => {
      const middle = 1 - Math.abs(i - (BARS - 1) / 2) / (BARS / 2);
      const ripple = still.matches ? 1 : 0.65 + 0.35 * Math.sin(time / 110 + i * 1.7) * Math.sin(time / 260 + i * 0.6);
      for (const bar of pair) bar.style.transform = `scaleY(${(0.09 + level * (0.3 + 0.61 * middle) * ripple).toFixed(3)})`;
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
    const box = el("div", undefined, "thinking");
    const words = el("div");
    const what = el("p", `About ${amount(stats.tokens)} tokens: the whole rulebook and your game so far.`, "muted");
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
    if (r.seconds) ruled.dataset.seconds = Math.round(r.seconds);  // kept with the ruling, not shown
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
    ({ listening, starting, warming, mic_error: micError, stats } = state);
    $("ears").classList.toggle("off", !listening);
    $("mic").disabled = starting;
    const mic = starting ? "Starting the microphone" : listening ? "Turn off microphone" : "Turn on microphone";
    $("mic").setAttribute("aria-label", mic);  // the button is only an icon: this is its name
    $("mic").title = mic;
    say();
    $("quiet").hidden = state.lines.length > 0;
    roster = state.roster;
    byName = new Map(state.players.map((p) => [p.name.toLowerCase(), p.speaker]));
    drawSetup(state);
    drawLines(state);
    drawPlayers(state);
    drawLesson(state);
    drawRuling(state);
    drawRules(state);
    drawNews(state);
    drawNumbers();
    drawAsked(state);
    drawMemory(state.memory);
    drawBadges(state);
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
      const heard = speaker === undefined ? el("button", undefined, "record") : el("em", "\u2713 voice", "on");
      if (speaker === undefined) {  // a small microphone: the card has no room for words
        heard.type = "button";
        heard.title = `Record ${name}'s voice`;
        heard.setAttribute("aria-label", heard.title);
        heard.append($("mic").querySelector("svg").cloneNode(true));
        heard.onclick = () => learn(name);
      }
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
      const mine = state.players.filter((v) => v.name.toLowerCase() === p.name.toLowerCase());
      mine.forEach((v) => taken.add(v.speaker));  // one person is sometimes heard as two voices
      const voice = mine[0];
      return tag(p.name, p.role || "player", voice && voice.speaker, () => post("/player", { remove: p.name }));
    });
    for (const v of state.players) if (!taken.has(v.speaker)) seats.push(tag(v.name, v.name === "DM" ? "runs the game" : "not on the list", v.speaker));
    $("players").replaceChildren(...seats);
    $("noplayers").hidden = seats.length > 0;
  }

  // Learning a voice: the player says a sentence, and the voice that says it takes their name.
  async function learn(name) {
    $("lessontitle").textContent = `${name}, say something`;
    $("lessonhint").textContent = `One full sentence, with only ${name} speaking. For example: “I am ${name}, and I am ready to roll the dice.”`;
    $("lessonstate").textContent = "Getting ready…";
    $("lessonclose").textContent = "Skip";
    lesson = -1;
    $("voicestep").showModal();
    try {
      const answer = await (await post("/enroll", { name })).json();
      if (answer.error) $("lessonstate").textContent = answer.error;
      else lesson = Number(answer.done);
    } catch {
      $("lessonstate").textContent = "That did not work. Is the app still running?";
    }
  }
  function drawLesson(state) {
    taught = state.enrolling;
    showLesson();
  }
  // Drawn as often as the sound is, so that the words show as they are said.
  function showLesson() {
    const e = taught;
    if (!$("voicestep").open || !e || e.id !== lesson) return;
    const now = e.done ? `\u2713 Got it. That voice is ${e.name} now.` : micError ? micError
      : starting ? "Starting the microphone. The first time can take a minute."
      : words ? `“${words}”` : "Listening…";
    if ($("lessonstate").textContent !== now) $("lessonstate").textContent = now;
    $("lessonclose").textContent = e.done ? "Done" : "Skip";
  }

  // The house rules written here, then any the report found being said at the table.
  function drawRules(state) {
    // The report words a rule its own way ("gives advantage" for "gives you advantage"): nearly the same words is the same rule.
    const words = (text) => new Set(text.toLowerCase().match(/[a-z0-9]+/g).filter((w) => !/^(a|an|the|you|your|at|this|table)$/.test(w)));
    const same = (a, b) => [...a].filter((w) => b.has(w)).length >= 0.7 * new Set([...a, ...b]).size;
    const written = state.rules.map((rule) => words(rule.text));
    const found = (state.report && state.report.house_rules || []).filter((text) => !written.some((w) => same(w, words(text))));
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
    const calls = stats.rulings;
    $("s-lines").textContent = stats.lines.toLocaleString("en");
    $("s-nights").textContent = stats.nights + (stats.tonight_minutes || $("lines").children.length ? 1 : 0);
    const minutes = stats.earlier_minutes + stats.tonight_minutes;
    $("s-hours").textContent = minutes >= 90 ? Math.round(minutes / 60) : (minutes / 60).toFixed(1);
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

  // Under the counts: each question of the night, how it went and what decided it. The newest is first.
  function drawAsked(state) {
    const done = state.rulings.filter((r) => !r.waiting).reverse();
    const now = JSON.stringify(done.map((r) => [r.question, r.verdict, r.basis]));
    if (now === $("asked").dataset.drawn) return;
    $("asked").dataset.drawn = now;
    $("asked").replaceChildren(...done.map((r) => {
      const li = el("li", undefined, r.verdict), words = el("div");
      words.append(el("p", r.question), el("small", r.basis ? `Decided by: ${r.basis}` : ""));
      li.append($(`mark-${r.verdict}`).content.firstElementChild.cloneNode(true), words);
      return li;
    }));
  }

  // How full the next question is, of all that SubQ Savant can read at once.
  const PARTS = [["rules", "Rulebook"], ["summary", "Summary notes"], ["earlier", "Earlier sessions"], ["tonight", "Tonight"]];
  function drawMemory(memory) {
    const used = Object.values(memory.parts).reduce((a, b) => a + b, 0), share = used / memory.window;
    const percent = share < 0.01 ? "under 1%" : `${Math.round(share * 100)}%`;
    $("m-used").textContent = amount(used);
    $("m-of").textContent = `of ${amount(memory.window)} tokens, ${percent} full`;
    const shown = PARTS.filter(([part]) => memory.parts[part]);
    const mark = el("s");
    mark.style.left = `${memory.full * 100}%`;
    $("meter").replaceChildren(...shown.map(([part]) => {
      const piece = el("i", undefined, part);
      piece.style.width = `${(memory.parts[part] / memory.window) * 100}%`;
      return piece;
    }), mark);
    $("meter").setAttribute("aria-label", `${percent} full`);
    $("legend").replaceChildren(...[...shown, ["free", "Free"]].map(([part, name]) => {
      const li = el("li");
      li.append(el("i", undefined, part), name, el("b", amount(part === "free" ? Math.max(memory.window - used, 0) : memory.parts[part])));
      return li;
    }));
    const done = memory.summarized;
    $("m-note").textContent = memory.error ? memory.error : memory.busy ? "Writing notes on the older sessions…"
      : done ? `${done.replaced.toLocaleString("en")} older lines are sent as ${done.notes} notes. The whole log is kept.`
      : `This is what SubQ Savant reads for every question. Past ${Math.round(memory.full * 100)}% full, older sessions are summarized by themselves.`;
    $("summarize").disabled = memory.busy || !memory.can;
    $("whole").hidden = !done || memory.busy;
    $("full").textContent = memory.busy ? "Making room: writing notes on the older sessions…"
      : share > memory.full ? `This is a long game: Savant's memory is ${percent} full. Older sessions will be summarized before the next question.` : "";
  }

  // The badges Savant hands out with the game report: one for each thing somebody stood out in.
  const ICONS = {
    crown: "M3 8l5 4 4-7 4 7 5-4-2 11H5z",
    sword: "M20 4v3.5L10.5 17 7 13.5 16.500 4zM4.500 12l7.500 7.500M8.500 15.500L4 20",
    wand: "M4 20L15 9M17 3v4M15 5h4M20 11v3M18.5 12.5h3M9 3v3M7.500 4.5h3",
    heart: "M12 20S3 14.500 3 8.500A4.5 4.500 0 0 1 12 6a4.500 4.500 0 0 1 9 2.500C21 14.500 12 20 12 20z",
    shield: "M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6z",
    star: "M12 3l2.7 5.6 6.1.8-4.5 4.3 1.1 6.1L12 17l-5.4 2.8 1.1-6.1-4.5-4.3 6.1-.8z",
    speech: "M4 5h16v11H10l-5 4v-4H4z",
    dice: "M5 4h14a1 1 0 0 1 1 1v14a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V5a1 1 0 0 1 1-1zM8.500 8.500h.01M12 12h.01M15.500 15.500h.01",
  };
  function icon(name) {
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    const path = document.createElementNS(svg.namespaceURI, "path");
    path.setAttribute("d", ICONS[name] || ICONS.star);
    svg.setAttribute("viewBox", "0 0 24 24");
    svg.setAttribute("aria-hidden", "true");
    svg.append(path);
    return svg;
  }
  function drawBadges(state) {
    const r = state.report, badges = (r && r.badges) || [], waiting = !!r && r.waiting;
    const now = `${state.book.title}|${waiting}|${JSON.stringify(badges)}|${JSON.stringify([...byName])}`;
    $("award").disabled = waiting;
    $("award").textContent = waiting ? "Savant is picking…" : badges.length ? "Hand them out again" : "Hand out the badges";
    if (now === collected) return;
    collected = now;
    if (!badges.length) {
      $("collection").replaceChildren(el("p", waiting ? "Savant is reading your game and picking the winners. This takes a few minutes."
        : "Savant reads the whole game and picks who earned what: the winner, the boldest, the best healer.", "muted"));
      return;
    }
    $("collection").replaceChildren(...badges.map((b) => {
      const card = el("article", undefined, "medal"), mark = el("span", undefined, "mark-of"), who = el("p", b.who, "who");
      mark.append(icon(b.icon));
      who.style.setProperty("--c", byName.has(b.who.toLowerCase()) ? colour(byName.get(b.who.toLowerCase())) : "var(--accent)");
      card.append(mark, el("h3", b.title), who, el("p", b.why));
      if (b.quote) card.append(el("q", b.quote));
      return card;
    }));
  }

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
        el("p", `About ${amount(state.stats.tokens)} tokens. A long game takes a few minutes.`, "muted"), el("div", undefined, "sweep"));
      thinking.append(gavel(), words);
      return box.replaceChildren(thinking);
    }
    const players = el("div", undefined, "cards");
    for (const p of r.players) {
      const card = el("article", undefined, "player");
      card.style.setProperty("--c", byName.has(p.name.toLowerCase()) ? colour(byName.get(p.name.toLowerCase())) : "var(--band)");
      card.append(el("h3", p.name));
      if (p.highlight) card.append(el("p", p.highlight, "highlight"));
      const left = el("p");
      left.append(el("small", "Has left"), p.left);
      card.append(left);
      players.append(card);
    }
    const foot = el("p", r.sample ? "Mock data, made up to show the layout. SubQ Savant did not write this."
      : `Written by SubQ Savant after reading ${r.tokens ? `${amount(r.tokens)} tokens` : "the whole game"}. It can be wrong: check what matters.`, "foot");
    if (r.seconds) foot.dataset.seconds = Math.round(r.seconds);  // kept with the report, not shown
    box.replaceChildren(el("p", r.summary, "summary"), players, foot);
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
  $("changegame").onclick = () => {
    $("gamedialog").showModal();
    $("games").querySelector('[aria-pressed="true"]')?.focus();  // only the game being played is marked
  };
  $("addplayer").onclick = () => $("playerdialog").showModal();
  for (const button of document.querySelectorAll("dialog .close")) button.onclick = () => button.closest("dialog").close();
  $("player").onsubmit = async (event) => {
    event.preventDefault();
    const name = $("playername").value.trim(), role = $("playerrole").value;
    $("player").reset();
    $("playerdialog").close();
    await change("/player", { name, role }, "");
    if (name) learn(name);  // then their voice
  };
  $("voicestep").onclose = () => post("/enroll", { name: "" });

  // Loading the demo or clearing replaces what is in memory, so ask first when there is something to lose.
  async function replace(path) {
    try {
      const answer = await (await post(path, {})).json();
      sessionStorage.setItem("note", answer.error || answer.done);
      location.href = "/";  // draw the page afresh, from the top
    } catch {
      $("note").textContent = "That did not work. Is the app still running?";
    }
  }
  function ask(path, title, words_, yes) {
    if (!(stats && stats.lines) && !roster.length) return replace(path);
    $("suretitle").textContent = title;
    $("suretext").textContent = `${words_} Use “Save the log” first to keep what was said.`;
    $("sure").textContent = yes;
    $("sure").onclick = () => replace(path);
    $("suredialog").showModal();
  }
  $("loaddemo").onclick = () => ask("/demo", "Load the demo game?", "It replaces what is in memory for Dungeons & Dragons.", "Load it");
  $("clear").onclick = () => ask("/clear", "Clear this game?",
    "What was said, the rulings, the report and the players of this game are removed from memory.", "Clear");
  $("note").textContent = sessionStorage.getItem("note") || "";
  sessionStorage.removeItem("note");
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
  $("award").onclick = () => $("write").onclick();
  $("summarize").onclick = () => change("/summarize", {}, "");
  $("whole").onclick = () => change("/summarize", { undo: true }, "");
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
  const tick = () => refresh().catch(() => {});
  tick();
  setInterval(tick, 700);
  hear();
  requestAnimationFrame(move);
})();
