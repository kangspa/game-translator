"use strict";

const LANGUAGES = { ko: "한국어", en: "영어", ja: "일본어", zh: "중국어(간체)" };
const MODELS = {
  "plamo-3-translate-2b": "PLaMo 3 2B (기본, VRAM 1.8GB)",
  "gemma-4-e4b": "Gemma 4 E4B (VRAM 3.1GB)",
};
const KEPT_LINES = 200;

const $ = (id) => document.getElementById(id);
let api;
let settings;
let shown = ""; // What the page shows now, to draw it again only when it changed.
let step = "";
let lastLine = 0;
let failures = 0; // Updates in a row that did not work.
let unsupportedOpen = false;
const removeErrors = new Map(); // folder -> why the plugin could not be taken out
const WAITING = ["idle", "open_game", "opening_game", "failed"]; // A game may be opened now.
let starting = false; // A game that was opened is being started: another update must not do it again.

function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

const spread = (tag, className, left, right) =>
  el(tag, { className: `spread ${className}` }, left, right);

function draw(content, ...nodes) {
  if (shown === content) return false;
  shown = content;
  const focused = document.activeElement?.dataset?.key;
  $("page").replaceChildren(...nodes);
  // The list is drawn again when a game opens or closes; keep the keyboard where it was.
  if (focused) document.querySelector(`[data-key="${CSS.escape(focused)}"]`)?.focus({ preventScroll: true });
  return true;
}

/* Runs an action once, however often its button is pressed. */
function button(key, text, className, action, game = "") {
  const node = el("button", { type: "button", textContent: text, className });
  if (game) node.ariaLabel = `${game}: ${text}`; // The same button stands in many rows.
  node.dataset.key = key;
  node.onclick = async () => {
    node.disabled = true;
    try {
      await action();
    } finally {
      node.disabled = false;
    }
    await update();
  };
  return node;
}

/* ---- Game list ---- */

function runningRow(game) {
  const name = el("p", { className: "name", textContent: game.name });
  const right = game.problem
    ? el("p", { textContent: game.problem })
    : el(
        "div",
        {},
        button(
          `start ${game.folder}`,
          "번역 시작",
          "primary",
          () => api.start(game.folder),
          game.name,
        ),
      );
  return spread("li", "", name, right);
}

function closedRow(game) {
  const right = el("div", { className: "action" });
  if (!game.problem) {
    right.append(button(`start ${game.folder}`, "번역하며 켜기", "", () => api.start(game.folder), game.name));
  }
  if (game.problem) right.append(el("span", { className: "faded", textContent: game.problem }));
  if (game.installed) {
    const error = removeErrors.get(game.folder);
    if (error) right.append(el("span", { className: "faded", textContent: error }));
    right.append(
      button(`remove ${game.folder}`, "원래대로 되돌리기", "", async () => {
        const problem = await api.remove(game.folder);
        if (problem) removeErrors.set(game.folder, problem);
        else removeErrors.delete(game.folder);
      }, game.name),
    );
  }
  return spread("li", "", el("p", { textContent: game.name }), right);
}

function chapter(title, note) {
  return spread("div", "chapter", el("h2", { textContent: title }), el("p", { textContent: note }));
}

function drawGames(games, download) {
  $("title").textContent = "번역할 게임";
  const running = games.filter((game) => game.running);
  running.sort((a, b) => Boolean(a.problem) - Boolean(b.problem));
  const closed = games.filter((game) => !game.running && (!game.problem || game.installed));
  const unsupported = games.filter((game) => !game.running && game.problem && !game.installed);
  const ready = running.some((game) => !game.problem);
  const startable = ready || closed.some((game) => !game.problem);
  $("now").textContent = startable ? "게임을 고르세요." : "번역할 게임이 없습니다.";

  const nodes = [];
  if (!ready) {
    const why = running.length
      ? "지금 켜져 있는 게임은 번역할 수 없습니다."
      : "켜져 있는 게임이 없습니다.";
    const [what, note] = startable
      ? ["번역할 게임을 골라 주세요.", "아래에서 '번역하며 켜기'를 누르면 앱이 준비한 뒤 게임을 켭니다."]
      : [
          "번역할 수 있는 게임을 찾지 못했습니다.",
          "Steam으로 설치한 Unity 게임, Unreal 게임, Slay the Spire 2가 여기에 나옵니다.",
        ];
    nodes.push(big(why, what, note));
  }
  if (running.length) {
    nodes.push(el("ul", { className: "games running" }, ...running.map(runningRow)));
  }
  if (startable && download) {
    const note = `처음 한 번은 번역 모델(약 ${Math.round(download / 1e9)}GB)을 내려받습니다.`;
    nodes.push(spread("div", "", el("p"), el("p", { className: "faded", textContent: note })));
  }
  if (closed.length) {
    const prepared = closed.some((game) => game.installed && !game.problem);
    const note =
      "'원래대로 되돌리기'가 있는 게임은 이 앱을 켜 두면 Steam에서 켜도 번역됩니다. " +
      "언어나 모델을 바꾼 뒤 처음에는 여기서 켜세요.";
    nodes.push(chapter("꺼져 있는 게임", prepared ? note : ""));
    nodes.push(el("ul", { className: "games" }, ...closed.map(closedRow)));
  }
  if (unsupported.length) {
    const rows = unsupported.map((game) =>
      spread("li", "", el("p", { textContent: game.name }), el("p", { textContent: game.problem })),
    );
    const summary = `아직 번역할 수 없는 게임 ${unsupported.length}개`;
    const details = el("details", { open: unsupportedOpen }, el("summary", { textContent: summary }));
    details.querySelector("summary").dataset.key = "unsupported";
    details.append(el("ul", { className: "games" }, ...rows));
    details.ontoggle = () => (unsupportedOpen = details.open);
    nodes.push(details);
  }
  draw(JSON.stringify([games, download, [...removeErrors]]), ...nodes);
}

/* ---- Preparation ---- */

function big(left, right, note, ...more) {
  const page = el("div", {}, right);
  if (note) page.append(el("small", { textContent: note }));
  page.append(...more);
  return spread("div", "big", el("p", { textContent: left }), page);
}

function drawStep(state) {
  const percent = `${Math.floor(state.progress * 100)}%`;
  const hides =
    settings.window === "hide"
      ? "번역이 시작되면 이 창은 숨습니다. 작업 표시줄 오른쪽 끝의 책 아이콘을 누르면 다시 열립니다."
      : "";
  const page = {
    close_game: () =>
      big(
        state.message || "번역 기능은 게임이 꺼져 있을 때 넣을 수 있습니다.",
        "게임을 꺼 주세요.",
        "먼저 저장하고 끄세요. 끈 뒤에는 바로 켜지 말고 기다려 주세요. 준비가 끝나면 앱이 게임을 켜거나, 켜 달라고 알려 줍니다.",
      ),
    downloading: () =>
      big("처음 한 번만 하면 됩니다.", "번역에 필요한 파일을 받는 중입니다.", percent),
    loading: () =>
      big("거의 다 됐습니다.", "번역을 준비하는 중입니다.", [state.message || "몇 초 걸립니다.", hides].join("\n").trim()),
    open_game: () =>
      big("준비가 끝났습니다.", "이제 게임을 켜 주세요.", [state.message, hides].join("\n\n").trim()),
    opening_game: () =>
      big(
        "준비가 끝났습니다.",
        "게임을 켜는 중입니다.",
        ["켜지지 않으면 Steam에서 직접 켜 주세요.", state.message, hides].filter(Boolean).join("\n\n"),
      ),
    failed: () =>
      big(
        "번역을 시작하지 못했습니다.",
        state.message,
        "",
        el("br"),
        button("retry", "다시 시도", "primary", () => api.start(state.folder)),
      ),
  }[state.step]();
  $("now").textContent = { failed: "멈췄습니다.", downloading: "내려받는 중" }[state.step] ?? "준비 중";
  if (draw(state.step + state.message + hides, page) || state.step !== "downloading") return;
  document.querySelector(".big small").textContent = percent;
}

/* ---- Translated lines ---- */

function languageOf(text) {
  if (/[\u3040-\u30ff]/.test(text)) return "ja";
  if (/[\u4e00-\u9fff]/.test(text)) return "zh";
  return "en";
}

function drawLines(lines) {
  $("now").textContent = `${LANGUAGES[settings.target]}로 번역하는 중`;
  if (!lastLine && !lines.length) {
    const how = "게임에 글이 나오면 원문과 번역이 여기에 쌓입니다.";
    draw("no lines", big("아직 나온 글이 없습니다.", how, ""));
    return;
  }
  draw("lines", el("ol", { className: "lines" }));
  lines = lines.filter((line) => line.number > lastLine); // Two updates can overlap.
  if (!lines.length) return;
  const scroll = $("scroll");
  const atEnd = scroll.scrollHeight - scroll.scrollTop - scroll.clientHeight < 40;
  const list = document.querySelector(".lines");
  for (const line of lines) {
    const row = spread(
      "li",
      lines.length > 3 ? "" : "new",
      el("p", { lang: languageOf(line.source), textContent: line.source }),
      el("p", { lang: settings.target, textContent: line.result }),
    );
    row.dataset.number = line.number;
    list.append(row);
  }
  while (list.children.length > KEPT_LINES) list.firstChild.remove();
  lastLine = lines.at(-1).number;
  if (atEnd) scroll.scrollTop = scroll.scrollHeight;
  else $("newest").hidden = false;
}

/* ---- Updates ---- */

async function update() {
  const state = await api.state(lastLine);
  if (state.step !== step) {
    if (state.step === "translating" && settings.window === "hide") api.hide();
    if (state.step === "failed") api.notify(state.message);
    if (state.step === "close_game") {
      api.notify("번역하려면 게임을 꺼 주세요. 준비가 끝난 뒤에 다시 켜면 됩니다.");
    }
    $("newest").hidden = true;
  }
  step = state.step;
  if (step !== "translating") lastLine = 0; // The list is drawn anew, and may count from 1 again.
  const idle = step === "idle";
  $("choices").hidden = !idle;
  $("leave").hidden = idle;
  $("leave").textContent = step === "failed" ? "게임 목록으로" : "멈추기";
  $("page").style.setProperty("--progress", step === "downloading" ? state.progress : 0);
  if (WAITING.includes(step)) {
    const [games, models] = await Promise.all([api.games(!idle), idle && api.models()]);
    if (step !== state.step) return; // The user was quicker.
    const opened = games.find((game) => game.opened);
    if (opened && !starting) {
      starting = true;
      try {
        await api.start(opened.folder, false);
      } finally {
        starting = false;
      }
      return update();
    }
    if (idle) drawGames(games, models[settings.model]);
  }
  if (idle) return;
  $("title").textContent = state.game;
  if (step === "translating") drawLines(state.lines);
  else drawStep(state);
}

async function keepUpdating() {
  try {
    await update();
    failures = 0;
  } catch (error) {
    failures += 1;
    if (failures > 1) { // Once is often over by the next time.
      lastLine = 0;
      draw(`error ${error}`, big("문제가 생겼습니다.", String(error.message ?? error), ""));
    }
  } finally {
    setTimeout(keepUpdating, WAITING.includes(step) ? 2000 : 500);
  }
}

window.addEventListener("pywebviewready", async () => {
  api = window.pywebview.api;
  settings = await api.settings();
  for (const [id, choices] of [["target", LANGUAGES], ["model", MODELS]]) {
    for (const [value, name] of Object.entries(choices)) {
      $(id).append(el("option", { value, textContent: name }));
    }
    $(id).value = settings[id];
  }
  $("stay").checked = settings.window === "stay";
  // The licence of PLaMo asks for this.
  const showCredit = () => { $("credit").hidden = !settings.model.startsWith("plamo"); };
  showCredit();
  $("target").onchange = $("model").onchange = $("stay").onchange = () => {
    settings = {
      target: $("target").value,
      model: $("model").value,
      window: $("stay").checked ? "stay" : "hide",
    };
    api.save(settings);
    showCredit();
  };
  $("leave").onclick = async () => {
    $("leave").disabled = true;
    await api.stop();
    $("leave").disabled = false;
    await update();
  };
  $("newest").textContent = "최신 줄로 내려가기";
  $("newest").onclick = () => $("scroll").scrollTo({ top: $("scroll").scrollHeight });
  $("scroll").onscroll = () => {
    const { scrollHeight, scrollTop, clientHeight } = $("scroll");
    if (scrollHeight - scrollTop - clientHeight < 40) $("newest").hidden = true;
  };
  keepUpdating();
});
