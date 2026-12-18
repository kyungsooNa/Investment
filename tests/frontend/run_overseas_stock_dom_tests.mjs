/*
 * jsdom 기반 /overseas-stock (미국장 현재가) 화면 JS 회귀 테스트.
 *
 * 대표 회귀: get_overseas_price 응답은 정규화된 요약(price/change_rate/volume) 위에
 * KIS 원본을 raw 로 얹어 내려준다. 전일종가(base)·전일대비(diff)·거래대금(tamt) 은
 * raw 안에만 있어서 최상위 키만 읽으면 화면이 비고, 심볼 미입력/기능 비활성 시에는
 * 브로커를 때리지 않아야 한다.
 *
 * 실행: node run_overseas_stock_dom_tests.mjs  (exit 0 = 전부 통과)
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const OVERSEAS_STOCK_JS = resolve(
  import.meta.dirname,
  "../../view/web/static/js/overseas_stock.js",
);

const SCAFFOLD = `
<span id="status-env" data-mode="paper"></span>
<input id="overseas-stock-symbol" type="text">
<ul id="overseas-stock-autocomplete-list"></ul>
<select id="overseas-stock-exchange"><option value="NASD">NASDAQ</option><option value="NYSE">NYSE</option></select>
<div id="overseas-stock-result"></div>
<div id="stock-chart-card" style="display:none;">
  <div id="chart-controls-area"></div>
  <canvas id="stockChart"></canvas>
</div>
`;

function makeWindow(search = "") {
  const dom = new JSDOM(`<!DOCTYPE html><html><body>${SCAFFOLD}</body></html>`, {
    url: `http://localhost/overseas-stock${search}`,
    runScripts: "dangerously",
  });
  const { window } = dom;
  applyCommonStubs(window);
  window.fetchWithTimeout = async () => ({ ok: true, json: async () => ({}) });
  window.alert = () => {};
  window.showToast = () => {};
  // 차트는 candle_chart.js 소유라 호출 여부만 본다.
  window.__chartCalls = [];
  window.loadAndRenderOverseasStockChart = async (symbol, exchange) => {
    window.__chartCalls.push([symbol, exchange]);
  };

  const script = window.document.createElement("script");
  script.textContent = readFileSync(OVERSEAS_STOCK_JS, "utf8");
  window.document.body.appendChild(script);
  return window;
}

function quoteResponse(overrides = {}) {
  return {
    rt_cd: "0",
    data: {
      symbol: "AAPL",
      exchange: "NASD",
      currency: "USD",
      price: 192.5,
      change_rate: 1.25,
      volume: 51234567,
      timestamp: "20260220",
      raw: { base: "190.12", diff: "2.38", sign: "2", tvol: "51234567", tamt: "9876543210", pvol: "48000000" },
      feature_coverage: {
        market: "overseas_us",
        supported: ["현재가", "일봉 차트"],
        unsupported: ["국내장 종목 상세/재무 지표", "국내장 수급/프로그램", "국내장 AI 종합 분석", "국내장 AI 뉴스 검토"],
      },
      ...overrides,
    },
  };
}

test("searchOverseasStock 이 현재가 요약과 raw(전일종가/대비/거래대금)를 렌더한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["domestic", "overseas_us"] }) };
    }
    if (url.includes("/api/overseas/stock/")) {
      return { ok: true, json: async () => quoteResponse() };
    }
    return { ok: false, json: async () => ({}) };
  };
  window.document.getElementById("overseas-stock-symbol").value = "aapl";

  await window.searchOverseasStock();

  const html = window.document.getElementById("overseas-stock-result").innerHTML;
  assert(html.includes("AAPL"), "심볼이 대문자로 표시되지 않음");
  assert(html.includes("$192.50"), "현재가 표시 실패");
  assert(html.includes("+1.25%"), "등락률 표시 실패");
  assert(html.includes("$190.12"), "회귀: 전일종가(raw.base) 미표시");
  assert(html.includes("2.38"), "회귀: 전일대비(raw.diff) 미표시");
  assert(html.includes("51,234,567"), "거래량 표시 실패");
  assert(html.includes("9,876,543,210"), "회귀: 거래대금(raw.tamt) 미표시");
  assert(html.includes("지원 기능"), "지원 기능 섹션이 표시되지 않음");
  assert(html.includes("현재가"), "지원 기능 목록이 표시되지 않음");
  assert(html.includes("미지원 기능"), "미지원 기능 섹션이 표시되지 않음");
  assert(html.includes("국내장 종목 상세/재무 지표"), "국내장 대비 미지원 기능이 표시되지 않음");
  assert(html.includes("국내장 AI 종합 분석"), "국내장 AI 미지원 안내가 표시되지 않음");
});

test("조회 성공 시 같은 심볼/거래소로 일봉 차트를 그린다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/stock/")) {
      return { ok: true, json: async () => quoteResponse() };
    }
    return { ok: false, json: async () => ({}) };
  };
  window.document.getElementById("overseas-stock-symbol").value = "AAPL";
  window.document.getElementById("overseas-stock-exchange").value = "NYSE";

  await window.searchOverseasStock();

  assert(window.__chartCalls.length === 1, "일봉 차트 렌더가 호출되지 않음");
  assert(window.__chartCalls[0][0] === "AAPL", "차트에 넘긴 심볼이 다름");
  assert(window.__chartCalls[0][1] === "NYSE", "회귀: 선택한 거래소가 차트에 전달되지 않음");
});

test("미국 현재가와 전일대비를 강조하고 시세·조회 정보·지원 기능을 구분한다", async () => {
  const window = makeWindow();
  const badgeCalls = [];
  window.ValuationBadge = { attach: (...args) => badgeCalls.push(args) };
  window.fetchWithTimeout = async (url) => ({
    ok: true,
    json: async () => url.includes("/api/market-mode")
      ? { enabled_market_modes: ["overseas_us"] }
      : quoteResponse({ symbol: "MRNA", price: 228.79, change_rate: -5.48, raw: { base: "242.05", diff: "13.26", tvol: "3094310", tamt: "722803755", pvol: "37899127" } }),
  });
  await window.searchOverseasStock("MRNA", "NASD");
  const card = window.document.querySelector("#overseas-stock-result .overseas-stock-quote");
  assert(card, "미국 현재가 전용 스타일 카드가 있어야 함");
  const summary = card.querySelector(".overseas-stock-quote-summary");
  assert(summary.querySelector(".stock-title h3").textContent === "MRNA", "종목명이 현재가 요약에 표시되어야 함");
  assert(summary.querySelector(".price.text-blue").textContent === "$228.79", "하락 현재가가 강조되어야 함");
  assert(summary.querySelector(".overseas-stock-change.text-blue").textContent.includes("-13.26 (-5.48%)"), "전일대비 방향을 표시해야 함");
  const details = card.querySelector(".overseas-stock-detail-grid");
  assert(Array.from(details.querySelectorAll("h4"), h => h.textContent).join(",") === "시세,조회 정보,지원 기능", "세 그룹의 정보를 유지해야 함");
  assert(details.textContent.includes("722,803,755") && details.textContent.includes("37,899,127"), "시세 지표를 유지해야 함");
  assert(details.querySelector(".overseas-stock-support").textContent.includes("국내장 AI 종합 분석"), "지원·미지원 기능을 유지해야 함");
  assert(badgeCalls.length === 1 && badgeCalls[0][0] === summary.querySelector(".stock-title") && badgeCalls[0][1] === "MRNA" && badgeCalls[0][2] === "overseas", "밸류에이션 배지 연결이 보존되어야 함");
});

test("종목명을 직접 검색하면 심볼과 거래소를 해석해 현재가를 조회한다", async () => {
  const window = makeWindow();
  window.ALL_OVERSEAS_STOCKS = [
    { s: "AAPL", n: "Apple Inc.", e: "NASD" },
    { s: "BRK", n: "Berkshire Hathaway", e: "NYSE" },
  ];
  const urls = [];
  window.fetchWithTimeout = async (url) => {
    urls.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => quoteResponse() };
  };
  window.document.getElementById("overseas-stock-symbol").value = "Apple Inc.";

  await window.searchOverseasStock();

  assert(window.document.getElementById("overseas-stock-symbol").value === "AAPL",
    "종목명이 심볼로 치환되지 않음");
  assert(window.document.getElementById("overseas-stock-exchange").value === "NASD",
    "종목의 거래소가 선택되지 않음");
  assert(urls.some((url) => url.includes("/api/overseas/stock/AAPL") && url.includes("exchange=NASD")),
    `회귀: 종목명 문자열을 심볼로 잘못 조회함 (${JSON.stringify(urls)})`);
  assert(window.document.getElementById("overseas-stock-result").innerHTML.includes("$192.50"),
    "종목명 검색 후 현재가 정보가 표시되지 않음");
});

test("목록에 없는 신규 상장 심볼은 종목명 부분일치가 여러 개여도 심볼로 직접 조회한다", async () => {
  const window = makeWindow();
  // 'ANT' 는 아직 목록에 없고, 이름에 'ant' 가 들어간 종목만 여러 개 있다.
  window.ALL_OVERSEAS_STOCKS = [
    { s: "PNTM", n: "Pantheon Resources", e: "NASD" },
    { s: "QS", n: "QuantumScape Corp", e: "NYSE" },
  ];
  const urls = [];
  window.fetchWithTimeout = async (url) => {
    urls.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => quoteResponse({ symbol: "ANT" }) };
  };
  window.document.getElementById("overseas-stock-symbol").value = "ant";

  await window.searchOverseasStock();

  assert(urls.some((url) => url.includes("/api/overseas/stock/ANT")),
    `회귀: 목록에 없는 심볼을 '여러 개' 오류로 막고 조회하지 않음 (${JSON.stringify(urls)})`);
});

test("심볼이 비어 있으면 브로커를 호출하지 않는다", async () => {
  const window = makeWindow();
  const calls = [];
  window.fetchWithTimeout = async (url) => {
    calls.push(url);
    return { ok: true, json: async () => ({}) };
  };
  window.document.getElementById("overseas-stock-symbol").value = "   ";

  await window.searchOverseasStock();

  assert(calls.length === 0, `심볼 없이 API 를 호출함: ${calls.join(", ")}`);
});

test("overseas_us 가 비활성이면 안내만 하고 현재가를 조회하지 않는다", async () => {
  const window = makeWindow();
  const calls = [];
  window.fetchWithTimeout = async (url) => {
    calls.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["domestic"] }) };
    }
    return { ok: true, json: async () => quoteResponse() };
  };
  window.document.getElementById("overseas-stock-symbol").value = "AAPL";

  await window.searchOverseasStock();

  assert(!calls.some((url) => url.includes("/api/overseas/stock/")),
    "비활성 상태에서 현재가 API 를 호출함");
  const html = window.document.getElementById("overseas-stock-result").innerHTML;
  assert(html.includes("overseas_us"), "비활성 안내 문구가 없음");
});

test("조회 실패 응답은 에러 문구로 보여주고 차트를 그리지 않는다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => ({ rt_cd: "1", msg1: "조회할 수 없는 종목입니다.", data: null }) };
  };
  window.document.getElementById("overseas-stock-symbol").value = "ZZZZ";

  await window.searchOverseasStock();

  const html = window.document.getElementById("overseas-stock-result").innerHTML;
  assert(html.includes("조회할 수 없는 종목입니다."), "실패 메시지가 표시되지 않음");
  assert(window.__chartCalls.length === 0, "조회 실패인데 차트를 그림");
});

/* ── 목록에서 종목을 클릭해 들어오는 경로(?symbol=...) ── */

const flush = () => new Promise((r) => setTimeout(r, 0));

/** 조회 URL 만 관찰하는 창. market-mode 는 항상 enabled 로 답한다. */
function linkEntryWindow(search, stocks) {
  const window = makeWindow(search);
  window.ALL_OVERSEAS_STOCKS = stocks;
  const urls = [];
  window.fetchWithTimeout = async (url) => {
    urls.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => quoteResponse() };
  };
  return { window, urls };
}

test("?symbol=&exchange= 로 들어오면 그 거래소로 바로 조회한다", async () => {
  const { window, urls } = linkEntryWindow("?symbol=brk&exchange=NYSE", null);

  window.initOverseasStockPage();
  await flush();
  await flush();

  assert(window.document.getElementById("overseas-stock-symbol").value === "BRK",
    "심볼 입력이 대문자로 채워져야 함");
  assert(window.document.getElementById("overseas-stock-exchange").value === "NYSE",
    "거래소 셀렉트가 쿼리 값으로 맞춰져야 함");
  assert(urls.some((url) => url.includes("/api/overseas/stock/BRK") && url.includes("exchange=NYSE")),
    `회귀: 링크의 거래소가 조회에 반영되지 않음 (${JSON.stringify(urls)})`);
});

test("?symbol= 만 있으면 심볼 목록에서 거래소를 채워 조회한다", async () => {
  const { window, urls } = linkEntryWindow("?symbol=BRK", [
    { s: "AAPL", n: "Apple Inc.", e: "NASD" },
    { s: "BRK", n: "Berkshire", e: "NYSE" },
  ]);

  window.initOverseasStockPage();
  await flush();
  await flush();

  assert(urls.some((url) => url.includes("/api/overseas/stock/BRK") && url.includes("exchange=NYSE")),
    `회귀: 거래소 없는 링크가 기본값(NASD)으로 조회됨 (${JSON.stringify(urls)})`);
});

test("심볼 목록이 늦게 도착해도 준비되면 조회한다", async () => {
  const { window, urls } = linkEntryWindow("?symbol=BRK", null);

  window.initOverseasStockPage();
  await flush();
  assert(!urls.some((url) => url.includes("/api/overseas/stock/")),
    "회귀: 거래소를 모르는 채로 먼저 조회함");

  window.ALL_OVERSEAS_STOCKS = [{ s: "BRK", n: "Berkshire", e: "NYSE" }];
  window.document.dispatchEvent(new window.CustomEvent("all-overseas-stocks-ready", {
    detail: window.ALL_OVERSEAS_STOCKS,
  }));
  await flush();
  await flush();

  assert(urls.some((url) => url.includes("/api/overseas/stock/BRK") && url.includes("exchange=NYSE")),
    `회귀: 목록이 도착해도 조회가 걸리지 않음 (${JSON.stringify(urls)})`);
});

test("지원하지 않는 거래소 값은 무시하고 기본 거래소로 조회한다", async () => {
  const { window, urls } = linkEntryWindow("?symbol=AAPL&exchange=TSE", []);

  window.initOverseasStockPage();
  await flush();
  await flush();

  assert(window.document.getElementById("overseas-stock-exchange").value === "NASD",
    "회귀: 셀렉트에 없는 값이 들어가 거래소가 비어버림");
  assert(urls.some((url) => url.includes("exchange=NASD")),
    `회귀: 지원하지 않는 거래소가 그대로 조회에 쓰임 (${JSON.stringify(urls)})`);
});

await run();
