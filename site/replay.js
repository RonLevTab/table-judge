"use strict";
// Everything on screen follows the recording's clock, so pausing and dragging just work.
(() => {
  const { duration, earlier, tokens, credit, tonight, events } = window.REPLAY;
  const $ = (id) => document.getElementById(id);
  const audio = $("audio"), seek = $("seek"), play = $("play");
  const COLOURS = { DM: "var(--fall)", Mira: "var(--history)", Theo: "var(--accent)", Bram: "var(--directory)" };
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  const lines = events.filter((e) => e.type === "line");
  const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  // When a line was said: the time alone for tonight's game, the date as well for another day.
  function at(when) {
    const [day, time] = when.split(" ");
    return day === tonight ? time : `${Number(day.slice(8))} ${MONTHS[day.slice(5, 7) - 1]}, ${time}`;
  }
  let shown = "";

  function ruling(r) {
    const box = el("article");
    box.append(el("p", r.question, "muted"), el("span", { yes: "Yes", no: "No", unclear: "Can't tell" }[r.verdict], `verdict ${r.verdict}`), el("p", r.why));
    if (r.quote) {
      const quote = el("blockquote", r.quote);
      quote.append(el("cite", r.quoted ? `Rulebook page ${r.page}, checked word for word.`
        : r.said_at ? `Not from the rulebook: said at this table, ${at(r.said_when)}.`
        : "Not found word for word."));
      box.append(quote);
    }
    box.append(el("p", "From the game:", "muted"));
    const list = el("ul", undefined, "evidence");
    for (const e of r.evidence) {
      const li = el("li");
      li.append(el("b", at(e.when)), el("span", e.text));
      list.append(li);
    }
    box.append(list);
    return box;
  }

  function render(t) {
    const past = events.filter((e) => e.at <= t);
    const said = lines.filter((e) => e.at <= t);
    const last = said[said.length - 1];
    const share = last ? Math.min(1, (t - last.at) / Math.max(0.6, (last.until - last.at) * 0.9)) : 0;
    const words = last ? last.text.split(" ") : [];
    const count = Math.max(1, Math.round(words.length * share));
    const rulings = past.filter((e) => e.type === "ruling");
    const thought = past.filter((e) => e.type === "thinking");
    const thinking = thought.length > rulings.length ? thought[thought.length - 1] : null;
    const state = `${said.length}/${count}/${rulings.length}/${thinking ? 1 : 0}`;
    seek.value = String((t / duration) * 100);
    $("clock").textContent = `${Math.floor(t / 60)}:${String(Math.floor(t % 60)).padStart(2, "0")}`;
    if (state === shown) return;
    shown = state;
    $("lines").replaceChildren(...said.map((e, i) => {
      const li = el("li");
      const who = el("b", e.who, "who");
      who.style.color = COLOURS[e.who] || "var(--text-2)";
      li.append(who, el("span", i === said.length - 1 ? words.slice(0, count).join(" ") : e.text));
      return li;
    }));
    $("lines").scrollTop = $("lines").scrollHeight;
    $("quiet").hidden = said.length > 0;
    $("waiting").hidden = rulings.length > 0 && !thinking;
    $("waiting").textContent = thinking
      ? `Reading the rulebook and the whole game… This took ${Math.round(thinking.took)} seconds when it ran; the wait is cut here.`
      : "No question yet.";
    $("rulings").replaceChildren(...rulings.slice().reverse().map(ruling));
  }

  function follow() {
    if (audio.paused) return;  // a frame already queued must not undo "Show everything"
    render(audio.currentTime);
    requestAnimationFrame(follow);
  }

  const label = () => { play.textContent = audio.paused ? "▶ Play the game night" : "❚❚ Pause"; };
  play.onclick = () => {
    if (!audio.paused) return audio.pause();
    if (audio.ended || audio.currentTime >= duration - 0.2) audio.currentTime = 0;
    audio.play();
  };
  audio.onplay = () => { label(); follow(); };
  audio.onpause = label;
  audio.onended = () => { label(); render(duration); };
  audio.onseeked = () => render(audio.currentTime);
  seek.oninput = () => {
    const t = (Number(seek.value) / 100) * duration;
    audio.currentTime = t;
    render(t);
  };
  $("skip").onclick = () => { audio.pause(); render(duration); };
  $("earlier").textContent = earlier.toLocaleString("en-US");
  $("tokens").textContent = `about ${Math.round(tokens / 1000).toLocaleString("en-US")},000`;
  $("credit").textContent = credit;
  render(0);
})();
