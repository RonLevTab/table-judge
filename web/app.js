"use strict";
(() => {
  const $ = (id) => document.getElementById(id);
  const COLOURS = ["var(--accent)", "var(--history)", "var(--directory)", "var(--fall)"];
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const post = (path, body) => fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  let seen = "";

  function line(x) {
    const li = el("li");
    const who = el("button", x.who, "who");
    who.style.color = COLOURS[(x.speaker ?? 3) % COLOURS.length];
    who.title = "Rename this speaker";
    who.onclick = () => {
      const name = window.prompt("Who is this?", x.who);
      if (name && x.speaker !== null) post("/name", { speaker: x.speaker, name });
    };
    li.append(who, el("span", x.text));
    return li;
  }

  function ruling(r) {
    const box = el("div");
    box.append(el("p", r.question, "muted"));
    if (r.waiting) {
      box.append(el("p", "Reading the rulebook and the whole game…"));
      return box;
    }
    box.append(el("span", { yes: "Yes", no: "No", unclear: "Can't tell" }[r.verdict], `verdict ${r.verdict}`));
    box.append(el("p", r.why));
    if (r.quote) {
      const quote = el("blockquote", r.quote);
      quote.append(el("cite", r.quoted ? (r.page ? `Rulebook page ${r.page}. Found there word for word.` : "Found word for word in the rulebook.")
        : r.said_at ? `Not from the rulebook: said at your table, line ${r.said_at.toLocaleString("en-US")}.`
        : "Not found word for word in the rulebook or in your game."));
      box.append(quote);
    }
    if (r.evidence && r.evidence.length) {
      box.append(el("p", "From your game:", "muted"));
      const list = el("ul", undefined, "evidence");
      for (const e of r.evidence) {
        const li = el("li");
        li.append(el("b", `line ${e.n.toLocaleString("en-US")}`), el("span", e.text));
        list.append(li);
      }
      box.append(list);
    }
    if (r.seconds) box.append(el("p", `Answered in ${Math.round(r.seconds)} seconds.`, "muted"));
    return box;
  }

  async function refresh() {
    const state = await (await fetch("/state", { cache: "no-store" })).json();
    const now = JSON.stringify(state);
    if (now === seen) return;
    seen = now;
    $("book").textContent = state.book.builtin ? "Dungeons & Dragons, the free rules. Built in." : state.book.title;
    $("builtin").hidden = state.book.builtin;
    $("past").textContent = state.history ? `${state.history.toLocaleString("en-US")} lines from earlier sessions.` : "No earlier sessions yet.";
    $("earlier").hidden = !state.history;
    $("earlier").textContent = `${state.history.toLocaleString("en-US")} lines from earlier sessions, then:`;
    $("lines").replaceChildren(...state.lines.map(line));
    $("lines").scrollTop = $("lines").scrollHeight;
    $("quiet").hidden = state.lines.length > 0;
    $("ruling").replaceChildren(state.rulings.length ? ruling(state.rulings[state.rulings.length - 1])
      : el("p", "No question yet.", "muted"));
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
  const tick = () => refresh().catch(() => {});
  tick();
  setInterval(tick, 700);
})();
