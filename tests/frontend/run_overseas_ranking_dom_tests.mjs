/*
 * jsdom 기반 /overseas-ranking 화면 JS 회귀 테스트.
 *
 * 정렬은 서버가 하므로 클라이언트 회귀 포인트는 (1) 카테고리/상위N 이 실제 요청 경로에
 * 반영되는지 (2) 상위N 을 바꿔도 보고 있던 카테고리가 유지되는지 (3) 늦게 끝난 이전 요청이
 * 최신 결과를 덮어쓰지 않는지다.
 *
 * 실행: node run_overseas_ranking_dom_tests.mjs  (exit 0 = 전부 통과)
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const PAGE_JS = process.env.OVERSEAS_RANKING_JS_PATH
  ? resolve(process.env.OVERSEAS_RANKING_JS_PATH)
  : resolve(import.meta.dirname, "../../view/web/static/js/overseas_ranking.js");

const TEMPLATE = readFileSync(resolve(import.meta.dirname, "../../view/web/templates/overseas_ranking.html"), "utf8");
const SCAFFOLD = TEMPLATE.match(/{% block content %}([\s\S]*?){% endblock %}/)[1];

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}
const flush = () => new Promise((r) => setTimeout(r, 0));

/** DOMContentLoaded 초기 로드를 소진한 뒤 각 테스트가 자기 요청만 보게 한다. */
async function makeWindow() {
  const dom = new JSDOM(`<!DOCTYPE html><html><body>${SCAFFOLD}</body></html>`, {
    url: "http://localhost/overseas-ranking",
    runScripts: "dangerously",
  });
  const { window } = dom;
  applyCommonStubs(window);
  window.fetchWithTimeout = async () => ({ ok: true, json: async () => ({}) });

  const script = window.document.createElement("script");
  script.textContent = readFileSync(PAGE_JS, "utf8");
  window.document.body.appendChild(script);

  await flush();
  await flush();
  window.document.getElementById("overseas-ranking-result").innerHTML = "";
  return window;
}

function okPayload(items, updatedAt = 1_800_000_000) {
  return { ok: true, json: async () => ({ rt_cd: "0", msg1: "OK", data: { fx_rate: 1400, items, updated_at: updatedAt } }) };
}

const APPLE = {
  rank: 1, symbol: "AAPL", name: "Apple Inc.", sector: "Information Technology",
  price: 200.0, change_rate: 3.456, volume: 12_345_678, trading_value_usd: 2_469_135_600,
};

test("실제 템플릿에 최신 업데이트 표시 영역이 있다", () => {
  assert(TEMPLATE.includes('id="overseas-ranking-updated-at"'), "최신 업데이트 표시 영역이 필요함");
});

test("첫 화면은 기존 전체 너비에서 상승률 상위 30개와 모든 조회 옵션을 표시한다", async () => {
  const items = Array.from({ length: 30 }, (_, i) => ({ ...APPLE, rank: i + 1, symbol: `TEST${i + 1}` }));
  const { window, urls } = await makeTimedWindow(true, items);
  const doc = window.document;
  assert(urls[0] === "/api/overseas/ranking/rise?limit=30", `초기 요청 오류 (${urls[0]})`);
  assert(doc.querySelector("h2").textContent.trim() === "미국 상위 종목 랭킹", "기존 제목을 유지해야 함");
  assert(!doc.querySelector("details"), "랭킹 옵션은 항상 표시되어야 함");
  assert(Array.from(doc.querySelectorAll("[data-category]"), button => button.dataset.category).join(",") === "rise,fall,volume,trading_value", "기존 네 랭킹 탭을 유지해야 함");
  assert(Array.from(doc.querySelectorAll("[data-limit]"), button => button.dataset.limit).join(",") === "30,50,100", "기존 조회 건수 옵션을 유지해야 함");
  assert(doc.querySelector('[aria-pressed="true"][data-category="rise"]'), "상승률 선택이 표시되어야 함");
  assert(doc.querySelector('[aria-pressed="true"][data-limit="30"]'), "상위 30 선택이 표시되어야 함");
  assert(doc.querySelectorAll("#overseas-ranking-result tbody tr").length === 30, "30개 종목 행이 표시되어야 함");
});

test("기존의 전체 너비 카드와 페이지 스크롤을 유지한다", async () => {
  const { window } = await makeTimedWindow(true);
  const doc = window.document;
  const style = doc.createElement("style");
  style.textContent = readFileSync(resolve(import.meta.dirname, "../../view/web/static/css/ranking.css"), "utf8");
  doc.head.appendChild(style);
  const card = doc.querySelector(".overseas-ranking-card");
  const result = doc.getElementById("overseas-ranking-result");
  assert(card.classList.contains("card") && card.nextElementSibling === result, "기존 조회 설정 카드와 결과 카드의 배치를 유지해야 함");
  assert(["", "none"].includes(window.getComputedStyle(card).maxWidth), "랭킹 화면의 최대 너비를 제한하면 안 됨");
  assert(["", "none"].includes(window.getComputedStyle(result).maxHeight), "30개 종목 목록의 내부 스크롤 높이를 제한하면 안 됨");
});

test("차트 열을 포함한 표에 최대 거래대금 대비 막대를 표시한다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => okPayload([
    { ...APPLE, trading_value_usd: 1e9 },
    { ...APPLE, symbol: "NVDA", trading_value_usd: 2e9, change_rate: -1.23 },
    { ...APPLE, symbol: "MSFT", trading_value_usd: null },
  ]);
  await window.loadOverseasRanking("trading_value");
  const result = window.document.getElementById("overseas-ranking-result");
  const headers = Array.from(result.querySelectorAll("th"), th => th.textContent.trim());
  assert(headers.join(",") === "순위,심볼·종목명,당일 차트,섹터,현재가,등락률,거래량,거래대금", `기존 표의 열이 달라짐 (${headers})`);
  const bars = Array.from(result.querySelectorAll(".overseas-ranking-bar"), bar => bar.style.width);
  assert(bars.join(",") === "50%,100%", `거래대금의 상대 비율이 달라짐 (${bars})`);
  assert(result.textContent.includes("$1.00B") && result.textContent.includes("$2.00B"), "막대와 함께 수치가 보여야 함");
  assert(result.querySelector(".text-blue")?.textContent.trim() === "-1.23%", "하락률을 파란색으로 표시해야 함");
});

test("종목명 바로 옆 칸에 미국장 당일 차트를 붙인다", async () => {
  const window = await makeWindow();
  const calls = [];
  window.Sparkline = { attachToRows: (el, market) => calls.push({ el, market }) };
  window.fetchWithTimeout = async () => okPayload([APPLE]);
  await window.loadOverseasRanking("rise");
  const result = window.document.getElementById("overseas-ranking-result");
  const name = result.querySelector('td[data-valuation-code="AAPL"]');
  assert(name.nextElementSibling.dataset.sparklineCode === "AAPL", "종목명 바로 오른쪽이 차트 칸이어야 함");
  assert(calls.length === 1 && calls[0].el === result && calls[0].market === "overseas", "미국장 차트를 붙여야 함");
});

test("거래량 탭은 상위 30개를 조회하고 거래량과 거래대금을 함께 표시한다", async () => {
  const window = await makeWindow();
  const urls = [];
  window.fetchWithTimeout = async (url) => { urls.push(url); return okPayload([APPLE]); };
  window.document.querySelector('[data-category="volume"]').click();
  await flush();
  const result = window.document.getElementById("overseas-ranking-result");
  assert(urls[0] === "/api/overseas/ranking/volume?limit=30", "거래량 탭이 상위 30개를 조회해야 함");
  assert(result.querySelector("th:nth-last-child(2)").textContent.trim() === "거래량", "거래량 열이 있어야 함");
  assert(result.querySelector("td:nth-last-child(2)").textContent.includes("12,345,678"), "누적 거래량이 보여야 함");
  assert(result.querySelector("td:last-child").textContent.includes("$2.47B"), "거래대금 열도 유지해야 함");
});

test("하락률과 상위 50개를 조합하고 탭을 바꿔도 조회 건수를 유지한다", async () => {
  const { window, urls } = await makeTimedWindow(true);
  const doc = window.document;
  doc.querySelector('[data-category="fall"]').click();
  doc.querySelector('[data-limit="50"]').click();
  await flush();
  assert(urls.at(-1) === "/api/overseas/ranking/fall?limit=50", "하락률을 유지한 채 건수를 바꿔야 함");
  doc.querySelector('[data-category="trading_value"]').click();
  await flush();
  assert(urls.at(-1) === "/api/overseas/ranking/trading_value?limit=50", "카테고리를 바꿔도 50개 조회를 계속해야 함");
});

test("모든 랭킹에서 서버 스냅샷 시각을 한국 시간으로 표시한다", async () => {
  const window = await makeWindow();
  const updatedAt = Date.UTC(2026, 11, 14, 15, 5, 30) / 1000;
  window.fetchWithTimeout = async () => okPayload([APPLE], updatedAt);
  const expected = `최신 업데이트: ${new Date(updatedAt * 1000).toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })} (KST)`;
  for (const category of ["rise", "fall", "volume", "trading_value"]) {
    await window.loadOverseasRanking(category);
    assert(window.document.getElementById("overseas-ranking-updated-at").textContent === expected,
      `${category}: 서버 갱신 시각이 한국 시간으로 표시되어야 함`);
  }
});

test("갱신 시각이 없거나 잘못된 경우 빈 목록에서도 -- 로 표시한다", async () => {
  const window = await makeWindow();
  for (const updatedAt of [null, undefined, "", 0, -1, "invalid", 1e20]) {
    window.fetchWithTimeout = async () => okPayload([APPLE]);
    await window.loadOverseasRanking("rise");
    window.fetchWithTimeout = async () => okPayload([], updatedAt === undefined ? null : updatedAt);
    await window.loadOverseasRanking("rise");
    assert(window.document.getElementById("overseas-ranking-updated-at").textContent === "최신 업데이트: --",
      `잘못된 시각 ${updatedAt} 은 -- 로 표시되어야 함`);
  }
});

test("자동 갱신 성공 시에만 최신 업데이트 시각을 바꾼다", async () => {
  const { window, intervals } = await makeTimedWindow(true);
  const tick = intervals.find((item) => item.ms === 300000).fn;
  const label = window.document.getElementById("overseas-ranking-updated-at");
  window.fetchWithTimeout = async () => marketPayload([APPLE], true, 1_800_000_000);
  await tick();
  const before = label.textContent;
  window.fetchWithTimeout = async () => ({ ok: false, status: 503 });
  await tick();
  assert(label.textContent === before, "실패한 요청으로 갱신 시각이 바뀌면 안 됨");
  assert(window.document.getElementById("overseas-ranking-result").textContent.includes("AAPL"), "자동 갱신 실패 시 기존 표를 유지해야 함");
  window.fetchWithTimeout = async () => marketPayload([APPLE], true, 1_800_000_300);
  await tick();
  assert(label.textContent !== before, "새 스냅샷의 갱신 시각이 표시되어야 함");
});

test("랭킹 행을 순위·심볼·섹터·등락률·거래량·거래대금으로 렌더한다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => okPayload([APPLE]);

  await window.loadOverseasRanking("rise");
  const text = window.document.getElementById("overseas-ranking-result").textContent;
  assert(text.includes("AAPL"), "심볼이 표시되어야 함");
  assert(text.includes("Information Technology"), "섹터가 표시되어야 함");
  assert(text.includes("$200.00"), "현재가가 USD 로 표시되어야 함");
  assert(text.includes("+3.46%"), "등락률이 소수 2자리로 표시되어야 함");
  assert(text.includes("12,345,678"), "회귀: 거래량이 주식 수 표기로 나오지 않음");
  assert(text.includes("$2.47B"), "회귀: 거래대금 축약 표기 실패");
});

test("심볼·종목명을 미국장 현재가 화면 링크로 렌더한다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => okPayload([APPLE]);

  await window.loadOverseasRanking("rise");

  const link = window.document.querySelector("#overseas-ranking-result a.stock-link");
  assert(link, "회귀: 종목 셀이 현재가 화면으로 가는 링크가 아님");
  assert(
    link.getAttribute("href") === "/overseas-stock?symbol=AAPL",
    `회귀: 링크가 /overseas-stock 심볼 조회로 가지 않음 (${link.getAttribute("href")})`,
  );
  assert(link.textContent.includes("AAPL"), "링크에 심볼이 포함되어야 함");
  assert(link.textContent.includes("Apple Inc."), "회귀: 종목명이 링크 밖에 남아 클릭되지 않음");
});

test("카테고리 탭이 요청 경로와 active 클래스에 반영된다", async () => {
  const window = await makeWindow();
  const urls = [];
  window.fetchWithTimeout = async (url) => { urls.push(url); return okPayload([APPLE]); };

  await window.loadOverseasRanking("trading_value");

  assert(
    urls.some((url) => url.includes("/api/overseas/ranking/trading_value")),
    `회귀: 카테고리가 경로에 반영되지 않음 (${JSON.stringify(urls)})`,
  );
  const active = window.document.querySelector('[data-category][aria-pressed="true"]');
  assert(active && active.dataset.category === "trading_value", "선택한 카테고리 탭만 active 여야 함");
});

test("상위 N 을 바꿔도 보고 있던 카테고리가 유지된다", async () => {
  const window = await makeWindow();
  const urls = [];
  window.fetchWithTimeout = async (url) => { urls.push(url); return okPayload([APPLE]); };

  await window.loadOverseasRanking("volume");
  window.setOverseasRankingLimit(100);
  await flush();

  const last = urls[urls.length - 1];
  assert(
    last.includes("/api/overseas/ranking/volume") && last.includes("limit=100"),
    `회귀: 상위 N 변경이 카테고리를 rise 로 되돌림 (${last})`,
  );
  const activeLimit = window.document.querySelector('[data-limit][aria-pressed="true"]');
  assert(activeLimit && activeLimit.dataset.limit === "100", "선택한 상위 N 만 active 여야 함");
});

test("빈 목록이면 안내 문구를 보여준다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => okPayload([]);

  await window.loadOverseasRanking("rise");

  const text = window.document.getElementById("overseas-ranking-result").textContent;
  assert(text.includes("조회 결과가 없습니다."), "빈 목록 안내가 표시되어야 함");
});

test("서버가 rt_cd=1 로 응답하면 실패 사유를 보여준다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => ({
    ok: true,
    json: async () => ({ rt_cd: "1", msg1: "미국 랭킹을 조회하지 못했습니다.", data: null }),
  });

  await window.loadOverseasRanking("rise");

  const text = window.document.getElementById("overseas-ranking-result").textContent;
  assert(text.includes("미국 랭킹을 조회하지 못했습니다."), "서버 실패 사유가 노출되어야 함");
});

test("늦게 끝난 이전 카테고리 요청이 최신 결과를 덮어쓰지 않는다", async () => {
  const window = await makeWindow();
  const pending = [];
  window.fetchWithTimeout = async () => {
    const request = deferred();
    pending.push(request);
    return request.promise;
  };

  const first = window.loadOverseasRanking("rise");
  const second = window.loadOverseasRanking("volume");
  await flush();
  assert(pending.length === 2, "두 요청이 모두 진행되어야 함");

  pending[1].resolve(okPayload([{ ...APPLE, symbol: "NVDA", name: "NVIDIA" }], 1_800_000_300));
  await second;
  const latestUpdatedAt = window.document.getElementById("overseas-ranking-updated-at").textContent;
  pending[0].resolve(okPayload([APPLE]));
  await first;

  const text = window.document.getElementById("overseas-ranking-result").textContent;
  assert(text.includes("NVDA"), "최신 요청 결과가 표시되어야 함");
  assert(!text.includes("AAPL"), "회귀: 늦게 끝난 이전 요청이 최신 결과를 덮어씀");
  assert(window.document.getElementById("overseas-ranking-updated-at").textContent === latestUpdatedAt,
    "늦게 끝난 이전 요청이 갱신 시각을 덮어쓰면 안 됨");
});

test("외부 문자열은 HTML 로 해석되지 않는다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => okPayload([{
    ...APPLE,
    name: '<img src=x onerror="window.__pwned=1">',
    sector: "<script>window.__pwned2=1</script>",
  }]);

  await window.loadOverseasRanking("rise");
  await flush();

  assert(window.__pwned === undefined, "회귀: 종목명이 HTML 로 해석됨");
  assert(window.__pwned2 === undefined, "회귀: 섹터가 스크립트로 해석됨");
});

/* ── 5분 자동 갱신 (미국 정규장에만) ── */

function marketPayload(items, marketOpen, updatedAt = 1_800_000_000) {
  return {
    ok: true,
    json: async () => ({ rt_cd: "0", msg1: "OK", data: { fx_rate: 1400, items, market_open: marketOpen, updated_at: updatedAt } }),
  };
}

/** setInterval 을 가로채 초기 로드까지 마친 창을 돌려준다. */
async function makeTimedWindow(initialMarketOpen, initialItems = [APPLE]) {
  const intervals = [];
  const urls = [];
  const dom = new JSDOM(`<!DOCTYPE html><html><body>${SCAFFOLD}</body></html>`, {
    url: "http://localhost/overseas-ranking",
    runScripts: "dangerously",
  });
  const { window } = dom;
  applyCommonStubs(window);
  // jsdom 의 visibilityState 기본값은 'prerender'(= hidden true) 라 보이는 탭으로 맞춘다.
  Object.defineProperty(window.document, "hidden", { value: false, configurable: true });
  window.fetchWithTimeout = async (url) => { urls.push(url); return marketPayload(initialItems, initialMarketOpen); };
  window.setInterval = (fn, ms) => { intervals.push({ fn, ms }); return intervals.length; };
  window.clearInterval = () => {};

  const script = window.document.createElement("script");
  script.textContent = readFileSync(PAGE_JS, "utf8");
  window.document.body.appendChild(script);
  await flush();
  await flush();
  return { window, intervals, urls };
}

test("페이지 초기화 시 5분 자동 갱신 타이머를 등록한다", async () => {
  const { intervals } = await makeTimedWindow(true);
  assert(intervals.some((item) => item.ms === 300000), "회귀: 5분 자동 갱신 타이머가 없음");
});

test("미국 정규장이면 보고 있던 카테고리를 로딩 표시 없이 다시 받아온다", async () => {
  const { window, intervals, urls } = await makeTimedWindow(true);
  await window.loadOverseasRanking("volume");
  window.document.querySelector('[data-limit="50"]').click();
  await flush();
  const before = urls.length;
  let loadingShown = false;
  window.showLoading = () => { loadingShown = true; };

  await intervals.find((item) => item.ms === 300000).fn();

  assert(urls.length === before + 1, `장중 tick 이 재조회하지 않음 (${urls.length - before}회)`);
  assert(urls.at(-1) === "/api/overseas/ranking/volume?limit=50&regular_session_only=true", "회귀: 자동 갱신이 카테고리 또는 조회 건수를 바꿈");
  assert(!loadingShown, "회귀: 자동 갱신마다 로딩 표시로 화면이 깜빡임");
  assert(window.document.getElementById("overseas-ranking-result").textContent.includes("AAPL"), "갱신 결과가 표시되어야 함");
});

test("장외에는 마지막 결과를 유지하고 개장 후 같은 화면에서 갱신한다", async () => {
  const { window, intervals, urls } = await makeTimedWindow(false);
  const result = window.document.getElementById("overseas-ranking-result");
  const tick = intervals.find((item) => item.ms === 300000).fn;
  let marketOpen = false;
  window.fetchWithTimeout = async (url) => {
    urls.push(url);
    return marketPayload(marketOpen ? [{ ...APPLE, symbol: "NVDA" }] : [], marketOpen);
  };

  await tick();
  assert(urls.at(-1) === "/api/overseas/ranking/rise?limit=30&regular_session_only=true", "자동 갱신은 서버의 정규장 조건을 사용해야 함");
  assert(result.textContent.includes("AAPL"), "장외에는 마지막 결과를 유지해야 함");

  marketOpen = true;
  await tick();
  assert(result.textContent.includes("NVDA"), "장외에 열어 둔 화면도 개장 후 갱신되어야 함");
});

test("탭 전환 요청이 진행 중이면 자동 갱신이 덮어쓰지 않는다", async () => {
  const { window, intervals } = await makeTimedWindow(true);
  const pending = deferred();
  const urls = [];
  window.fetchWithTimeout = async (url) => { urls.push(url); return pending.promise; };
  const request = window.loadOverseasRanking("volume");

  await intervals.find((item) => item.ms === 300000).fn();
  pending.resolve(marketPayload([APPLE], true));
  await request;

  assert(urls.length === 1, "자동 갱신은 진행 중인 조회가 끝날 때까지 대기해야 함");
  assert(window.document.getElementById("overseas-ranking-result").textContent.includes("AAPL"), "탭을 바꾼 결과가 표시되어야 함");
});

test("숨은 탭이면 장중이어도 자동 갱신이 조회하지 않는다", async () => {
  const { window, intervals, urls } = await makeTimedWindow(true);
  Object.defineProperty(window.document, "hidden", { value: true, configurable: true });
  const before = urls.length;

  await intervals.find((item) => item.ms === 300000).fn();

  assert(urls.length === before, "회귀: 안 보는 탭에서 랭킹을 다시 조회함");
});

test("다른 화면으로 이동하면 자동 갱신이 조회하지 않는다", async () => {
  const { window, intervals, urls } = await makeTimedWindow(true);
  window.document.getElementById("section-overseas-ranking").remove();
  const before = urls.length;

  await intervals.find((item) => item.ms === 300000).fn();

  assert(urls.length === before, "회귀: 화면을 떠났는데 자동 갱신이 계속 조회함");
});

test("종목 칸에 섹터 대비 밸류에이션 배지를 붙인다", async () => {
  const window = await makeWindow();
  window.fetchWithTimeout = async () => okPayload([APPLE]);
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };

  await window.loadOverseasRanking("volume");

  const result = window.document.getElementById("overseas-ranking-result");
  const cell = result.querySelector('td.overseas-ranking-stock[data-valuation-code="AAPL"]');
  assert(cell && cell.querySelector(".stock-link"), "종목 칸에 data-valuation-code 가 있어야 함");
  assert(cell.querySelector(".overseas-ranking-symbol").textContent === "AAPL", "심볼 스타일을 유지해야 함");
  assert(cell.querySelector(".overseas-ranking-name").title === "Apple Inc.", "종목명 스타일과 제목을 유지해야 함");
  assert(attached.length === 1 && attached[0].el === result && attached[0].market === "overseas",
    "그린 표에 해외 배지를 붙여야 함");

  result.querySelector(".table-container").scrollLeft = 120;
  window.fetchWithTimeout = async () => marketPayload([{ ...APPLE, symbol: "NVDA", name: "NVIDIA" }], true);
  await window.loadOverseasRanking("volume", { autoRefresh: true });
  assert(result.querySelector('td.overseas-ranking-stock[data-valuation-code="NVDA"]'), "자동 갱신 후 새 종목에 배지를 붙여야 함");
  assert(attached.length === 2 && attached[1].el === result && attached[1].market === "overseas",
    "자동 갱신된 표에도 해외 배지를 붙여야 함");
  assert(result.querySelector(".table-container").scrollLeft === 120, "자동 갱신 시 기존 가로 스크롤을 유지해야 함");
  assert(result.querySelector(".overseas-ranking-bar")?.style.width === "100%", "거래대금 막대를 유지해야 함");
});

await run();
