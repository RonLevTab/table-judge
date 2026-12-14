"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const COLOURS = ["var(--accent)", "var(--history)", "var(--directory)", "var(--fall)"];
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

  function say() {
    if (listening === null) return;
    const now = !listening ? "Microphone off. Type your question below."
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
  function fill(li, x) {
    const who = li.querySelector(".who");
    li.style.setProperty("--c", x.speaker === null ? "var(--text-3)" : COLOURS[x.speaker % COLOURS.length]);
    li.classList.toggle("asked", CALL.test(x.text));
    li.querySelector(".face").textContent = initial(x.who);
    li.querySelector(".said").textContent = x.text;
    who.textContent = x.who;
    who.onclick = () => {
      const name = window.prompt("Who is this?", x.who);
      if (name && x.speaker !== null) post("/name", { speaker: x.speaker, name });
    };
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
    const what = el("p", `The whole rulebook and ${r.after.toLocaleString("en-US")} lines of your game · `, "muted");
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
    box.classList.toggle("fresh", landed);
    box.replaceChildren(...(!r ? idle() : r.waiting ? waiting(r) : verdict(r)));
    cite(r, landed);
  }

  async function refresh() {
    const state = await (await fetch("/state", { cache: "no-store" })).json();
    const now = JSON.stringify(state);
    if (now === seen) return;
    seen = now;
    $("book").textContent = state.book.builtin ? "Dungeons & Dragons, the free rules. Built in." : state.book.title;
    $("game").textContent = state.book.builtin ? "Dungeons & Dragons" : state.book.title;
    $("builtin").hidden = state.book.builtin;
    $("past").textContent = state.history ? `${state.history.toLocaleString("en-US")} lines from earlier sessions.` : "No earlier sessions yet.";
    $("earlier").hidden = !state.history;
    $("earlier").textContent = `${state.history.toLocaleString("en-US")} lines from earlier sessions, then:`;
    const last = state.lines[state.lines.length - 1];
    tonight = last && last.when ? last.when.split(" ")[0] : new Date().toLocaleDateString("sv-SE");  // "sv-SE" writes 2026-12-14
    listening = state.listening;
    $("ears").classList.toggle("off", !listening);
    say();
    $("quiet").hidden = state.lines.length > 0;
    drawLines(state);
    drawRuling(state);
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
    if ($("url").value) change("/rules", { url: $("url").value }, "Reading that page…");
    $("url").value = "";
  };
  $("builtin").onclick = () => change("/rules", { builtin: true }, "");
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
