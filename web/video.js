"use strict";
// Draws the demonstration video: call window.seek(seconds) for each frame.
(() => {
  const { events, duration } = window.TIMELINE;
  const g = document.getElementById("v").getContext("2d");
  const SIZE = 1080, PAD = 64, WIDE = SIZE - 2 * PAD;
  const C = { page: "#f6f7f8", card: "#ffffff", line: "#e4e6ea", text: "#15171a", quiet: "#555b65", faint: "#868c96",
    accent: "#2f5bd3", yes: "#2d7a4b", no: "#b4362a", unclear: "#c2571b" };
  const WHO = { DM: "#555b65", Mira: "#6f52b8", Theo: "#2f5bd3", Bram: "#1c6f64" };
  const fade = (t, from, length = 0.4) => Math.max(0, Math.min(1, (t - from) / length));

  function wrap(text, max) {
    const lines = [];
    let line = "";
    for (const word of String(text).split(" ")) {
      const next = line ? `${line} ${word}` : word;
      if (g.measureText(next).width > max && line) {
        lines.push(line);
        line = word;
      } else line = next;
    }
    lines.push(line);
    return lines;
  }

  function write(text, x, y, { px = 36, color = C.text, weight = 500, max = WIDE, align = "left", alpha = 1 } = {}) {
    g.save();
    g.globalAlpha = alpha;
    g.font = `${weight} ${px}px system-ui, "Segoe UI", sans-serif`;
    g.fillStyle = color;
    g.textAlign = align;
    g.textBaseline = "top";
    const lines = wrap(text, max);
    lines.forEach((l, n) => g.fillText(l, x, y + n * px * 1.28));
    g.restore();
    return y + lines.length * px * 1.28;
  }

  const card = (x, y, w, h) => {
    g.fillStyle = C.card;
    g.strokeStyle = C.line;
    g.lineWidth = 2;
    g.beginPath();
    g.roundRect(x, y, w, h, 18);
    g.fill();
    g.stroke();
  };

  // The last few things said, newest at the bottom, inside a box of the given height.
  function talk(t, height) {
    const said = events.filter((e) => e.type === "line" && e.at <= t);
    card(32, 120, SIZE - 64, height);
    write("WHAT IT HEARS", PAD, 140, { px: 22, color: C.faint, weight: 700 });
    const rows = [];
    let used = 0;
    for (let i = said.length - 1; i >= 0; i--) {
      const e = said[i];
      const share = fade(t, e.at, Math.max(0.6, (e.until - e.at) * 0.9));
      const words = e.text.split(" ");
      const text = words.slice(0, Math.max(1, Math.round(words.length * share))).join(" ");
      g.font = `500 34px system-ui, "Segoe UI", sans-serif`;
      const tall = 34 + wrap(e.text, WIDE).length * 43 + 18;
      if (used + tall > height - 70) break;
      used += tall;
      rows.unshift({ e, text, tall, newest: i === said.length - 1 });
    }
    let y = 184;
    for (const r of rows) {
      write(r.e.who, PAD, y, { px: 26, weight: 700, color: WHO[r.e.who] || C.faint });
      write(r.text, PAD, y + 34, { px: 34, color: r.newest ? C.text : C.quiet });
      y += r.tall;
    }
  }

  function ruling(t, e) {
    const a = fade(t, e.at);
    card(32, 120, SIZE - 64, 900);
    write({ yes: "Yes.", no: "No.", unclear: "Can't tell." }[e.verdict], PAD, 150,
      { px: 120, weight: 800, color: C[e.verdict], alpha: a });
    let y = write(e.why, PAD, 310, { px: 40, weight: 600, alpha: a }) + 24;
    if (e.quote) {
      const top = y;
      y = write(`“${e.quote}”`, PAD + 24, y, { px: 30, color: C.quiet, max: WIDE - 24, alpha: fade(t, e.at + 1.5) });
      g.globalAlpha = fade(t, e.at + 1.5);
      g.fillStyle = C.accent;
      g.fillRect(PAD, top, 6, y - top - 6);
      g.globalAlpha = 1;
      y = write(e.quoted ? `Rulebook page ${e.page}, checked word for word`
        : e.said_at ? `Your table's own rule, said at line ${e.said_at.toLocaleString("en-US")} of your game` : "Not found word for word",
        PAD + 24, y + 4, { px: 24, color: C.faint, alpha: fade(t, e.at + 1.5) }) + 24;
    }
    const b = fade(t, e.at + 3);
    y = write("From your game:", PAD, y, { px: 28, weight: 700, alpha: b }) + 8;
    for (const x of e.evidence) {
      if (y > 930) break;
      y = write(`line ${x.n.toLocaleString("en-US")}  ·  ${x.text}`, PAD, y, { px: 26, color: C.quiet, alpha: b }) + 6;
    }
  }

  window.seek = (t) => {
    g.fillStyle = C.page;
    g.fillRect(0, 0, SIZE, SIZE);
    const past = events.filter((e) => e.at <= t);
    const scene = past[past.length - 1];
    write("Table Judge", 32, 46, { px: 34, weight: 800 });
    write("a judge that listens to your D&D game", SIZE - 32, 52, { px: 26, color: C.faint, align: "right" });
    if (scene.type === "story") {
      write(scene.small, SIZE / 2, 330, { px: 46, color: C.quiet, align: "center", max: 880, alpha: fade(t, scene.at) });
      scene.big.split("\n").forEach((part, n) =>
        write(part, SIZE / 2, 500 + n * 100, { px: 78, weight: 800, align: "center", alpha: fade(t, scene.at + 1.3) }));
    } else if (scene.type === "title") {
      write("Say", SIZE / 2, 300, { px: 56, align: "center", color: C.quiet });
      write("“Judge, was that legal?”", SIZE / 2, 390, { px: 74, weight: 800, align: "center", color: C.accent });
      write("Table Judge listens to your game, and answers from the whole rulebook and everything said so far.", SIZE / 2, 560,
        { px: 40, align: "center", max: 860, alpha: fade(t, scene.at + 1.4) });
    } else if (scene.type === "earlier") {
      write("Before tonight's scene, it has already heard", SIZE / 2, 300, { px: 40, align: "center", color: C.quiet });
      write(`${scene.lines.toLocaleString("en-US")} lines`, SIZE / 2, 380, { px: 130, weight: 800, align: "center", color: C.accent });
      write("of earlier sessions,", SIZE / 2, 550, { px: 40, align: "center", color: C.quiet });
      write("plus the 364-page rulebook.", SIZE / 2, 610, { px: 40, align: "center", alpha: fade(t, scene.at + 1.2) });
      write("All of it goes into every question:", SIZE / 2, 710, { px: 40, weight: 700, align: "center", alpha: fade(t, scene.at + 2.4) });
      write(`${Math.round(scene.tokens / 1000)},000 tokens, one request to SubQ Savant.`, SIZE / 2, 775,
        { px: 40, weight: 700, align: "center", color: C.accent, alpha: fade(t, scene.at + 2.4) });
    } else if (scene.type === "ruling") {
      ruling(t, scene);
    } else if (scene.type === "end") {
      write("Table Judge", SIZE / 2, 340, { px: 120, weight: 800, align: "center" });
      write("It was listening.", SIZE / 2, 520, { px: 50, align: "center", color: C.accent });
      write("D&D is built in, or bring your own game's rulebook. Moonshine listens on your computer. SubQ Savant judges. D&D rules: SRD 5.2.1, CC BY 4.0.", SIZE / 2, 640,
        { px: 30, align: "center", color: C.quiet, max: 860 });
      if (scene.credit) write(scene.credit, SIZE / 2, 860, { px: 26, align: "center", color: C.faint, max: 860 });
    } else {
      talk(t, scene.type === "thinking" ? 700 : 900);
      if (scene.type === "thinking") {
        card(32, 840, SIZE - 64, 180);
        write(`Reading the rulebook and the whole game${".".repeat(1 + Math.floor(t * 3) % 3)}`, PAD, 880, { px: 40, weight: 700 });
        write(`This took ${Math.round(scene.took)} seconds; the wait is cut here.`, PAD, 946, { px: 28, color: C.faint });
      }
    }
    write("All voices are AI-generated. Rulings are written by AI and can be wrong.", SIZE / 2, SIZE - 40,
      { px: 20, color: C.faint, align: "center" });
  };
  window.duration = duration;
  window.seek(0);
})();
