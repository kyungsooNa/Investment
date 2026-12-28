/*
 * jsdom 기반 랭킹 표 당일 미니 차트(sparkline.js) 회귀 테스트.
 *
 * 실행: node run_sparkline_dom_tests.mjs  (exit 0 = 전부 통과)
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { test, assert, run } from "./harness.mjs";

const SPARKLINE_JS = resolve(import.meta.dirname, "../../view/web/static/js/sparkline.js");

function makeWindow(codes = ["005930", "000660"]) {
  const cells = codes.map((c) => `<tr><td data-sparkline-code="${c}"></td></tr>`).join("");
  const { window } = new JSDOM(`<!DOCTYPE html><body><div id="r"><table>${cells}</table></div></body>`, {
    url: "http://localhost/ranking", runScripts: "dangerously",
  });
  const script = window.document.createElement("script");
  script.textContent = readFileSync(SPARKLINE_JS, "utf8") + "\nwindow.Sparkline = Sparkline;";
  window.document.body.appendChild(script);
  return window;
}
const ok = (data) => async () => ({ ok: true, json: async () => ({ rt_cd: "0", data }) });
const cell = (window, code) => window.document.querySelector(`[data-sparkline-code="${code}"]`);

test("표 전체를 한 번에 조회하고 응답이 있는 칸만 그린다", async () => {
  const window = makeWindow();
  const urls = [];
  window.fetch = async (url) => { urls.push(url); return ok({ "005930": { prev_close: 100, points: [[0, 101], [1, 102]] } })(); };
  await window.Sparkline.attachToRows(window.document.getElementById("r"), "domestic");
  assert(urls.length === 1 && urls[0] === "/api/sparklines?codes=005930%2C000660", `요청 오류 (${urls})`);
  assert(cell(window, "005930").querySelector("svg"), "차트를 그려야 함");
  assert(!cell(window, "000660").querySelector("svg"), "데이터 없는 칸은 비워야 함");
});

test("미국장은 심볼 API 를 쓴다", async () => {
  const window = makeWindow(["AAPL"]);
  let requested;
  window.fetch = async (url) => { requested = url; return ok({})(); };
  await window.Sparkline.attachToRows(window.document.getElementById("r"), "overseas");
  assert(requested === "/api/overseas/sparklines?symbols=AAPL", `요청 오류 (${requested})`);
});

test("전일 종가를 넘나드는 지점에서 상승·하락 색이 갈린다", () => {
  const window = makeWindow();
  const svg = window.Sparkline.create({ prev_close: 100, points: [[0, 90], [1, 110]] });
  const up = svg.querySelector("path.sparkline-line.sparkline-up").getAttribute("d");
  const down = svg.querySelector("path.sparkline-line.sparkline-down").getAttribute("d");
  assert(down.startsWith("M0 ") && down.includes("L45 "), `하락 구간은 기준선에서 끝나야 함 (${down})`);
  assert(up.startsWith("M45 ") && up.includes("L90 "), `상승 구간은 기준선에서 시작해야 함 (${up})`);
  assert(svg.getAttribute("aria-label").includes("+10.00%"), "차트 설명에 전일 대비 등락률이 있어야 함");
});

test("장 초반에는 진행된 만큼만 왼쪽부터 그린다", () => {
  const window = makeWindow();
  const svg = window.Sparkline.create({ prev_close: 100, points: [[0, 101], [0.1, 102]] });
  const d = svg.querySelector("path.sparkline-line.sparkline-up").getAttribute("d");
  assert(d.includes("L9 "), `세션 전체 폭 기준이어야 함 (${d})`);
  assert(!svg.querySelector("path.sparkline-down"), "하락 구간이 없으면 그리지 않아야 함");
});

test("종일 보합이어도 유효한 좌표로 그린다", () => {
  const window = makeWindow();
  const svg = window.Sparkline.create({ prev_close: 100, points: [[0, 100], [1, 100]] });
  assert(svg && !svg.outerHTML.includes("NaN"), "0 나눗셈이 없어야 함");
});

test("점이 부족하거나 조회가 실패하면 칸을 비워 두고 예외를 내지 않는다", async () => {
  const window = makeWindow();
  assert(window.Sparkline.create({ prev_close: 100, points: [[0, 100]] }) === null, "점 1개는 그리지 않아야 함");
  assert(window.Sparkline.create(null) === null, "빈 응답은 그리지 않아야 함");
  window.fetch = async () => { throw new Error("down"); };
  await window.Sparkline.attachToRows(window.document.getElementById("r"), "domestic");
  assert(!window.document.querySelector("svg"), "실패하면 비워 둬야 함");
});

test("다시 그린 표는 이전 차트를 바로 보여주고 새 응답으로 교체한다", async () => {
  const window = makeWindow(["005930"]);
  const root = window.document.getElementById("r");
  window.fetch = ok({ "005930": { prev_close: 100, points: [[0, 101], [1, 102]] } });
  await window.Sparkline.attachToRows(root, "domestic");
  cell(window, "005930").innerHTML = "";
  let release;
  window.fetch = () => new Promise((done) => { release = done; });
  const pending = window.Sparkline.attachToRows(root, "domestic");
  assert(root.querySelectorAll("svg").length === 1, "갱신 중 차트 칸이 깜빡이면 안 됨");
  release(await ok({ "005930": { prev_close: 100, points: [[0, 99], [1, 98]] } })());
  await pending;
  assert(root.querySelectorAll("svg").length === 1 && root.querySelector(".sparkline-down"), "새 차트로 교체해야 함");
});

await run();
