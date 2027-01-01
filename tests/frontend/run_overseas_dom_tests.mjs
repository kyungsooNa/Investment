/*
 * jsdom 기반 /overseas 화면 JS 회귀 테스트.
 *
 * 대표 회귀: get_overseas_dailyprice 는 KIS 원본 body(dict: output1/output2)를
 * 그대로 반환하므로 json.data 는 배열이 아니다. loadOverseasChart 가 이를
 * 배열로 가정하면 일봉 테이블이 항상 빈다. 또한 output2 행 키는 KIS 해외
 * 스키마(xymd/clos/tvol)라 국내 키 매핑으로는 종가/거래량이 표시되지 않는다.
 *
 * 실행: node run_overseas_dom_tests.mjs  (exit 0 = 전부 통과)
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const OVERSEAS_JS = process.env.OVERSEAS_JS_PATH
  ? resolve(process.env.OVERSEAS_JS_PATH)
  : resolve(import.meta.dirname, "../../view/web/static/js/overseas.js");

const SCAFFOLD = `
<span id="status-env" data-mode="paper"></span>
<p id="overseas-status"></p>
<button id="overseas-tab-overview" data-overseas-tab="overview" class="sub-tab-btn active"></button>
<button id="overseas-tab-marketcap" data-overseas-tab="marketcap" class="sub-tab-btn"></button>
<button id="overseas-tab-favorite" data-overseas-tab="favorite" class="sub-tab-btn"></button>
<button id="overseas-tab-orders" data-overseas-tab="orders" class="sub-tab-btn"></button>
<section id="overseas-panel-overview"></section>
<section id="overseas-panel-marketcap" hidden><div id="overseas-marketcap-result"></div></section>
<section id="overseas-panel-favorite" hidden>
  <input id="overseas-fav-symbol" type="text">
  <ul id="overseas-fav-autocomplete-list"></ul>
  <span id="overseas-favorite-updated">최근 업데이트: --</span>
  <table><tbody id="overseas-favorite-body"></tbody></table>
</section>
<section id="overseas-panel-orders" hidden></section>
<input id="overseas-symbol" type="text">
<select id="overseas-exchange"><option value="NASD">NASDAQ</option></select>
<div id="overseas-quote-result"></div>
<div id="overseas-chart-result"></div>
<div id="overseas-balance-result"></div>
<input id="overseas-order-symbol" type="text">
<select id="overseas-order-exchange"><option value="NASD">NASDAQ</option></select>
<input id="overseas-order-qty" type="number">
<input id="overseas-order-price" type="number">
<div id="overseas-order-result"></div>
<div id="overseas-orders-result"></div>
<div id="overseas-trades-result"></div>
<div id="overseas-reconcile-result"></div>
`;

function makeWindow() {
  const dom = new JSDOM(`<!DOCTYPE html><html><body>${SCAFFOLD}</body></html>`, {
    url: "http://localhost/overseas",
    runScripts: "dangerously",
  });
  const { window } = dom;
  applyCommonStubs(window);
  window.fetchWithTimeout = async () => ({ ok: true, json: async () => ({}) });
  window.alert = () => {};
  window.showToast = () => {};

  const script = window.document.createElement("script");
  script.textContent = readFileSync(OVERSEAS_JS, "utf8");
  window.document.body.appendChild(script);
  return window;
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}
const flush = () => new Promise((r) => setTimeout(r, 0));

test("loadOverseasChart 가 KIS body(dict의 output2)에서 일봉 행을 렌더한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["domestic", "overseas_us"] }) };
    }
    if (url.includes("/api/overseas/chart/")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        // KIS 해외 일봉 원본 형태: 전체 body dict(output1 + output2 배열)
        data: {
          output1: { rsym: "DNASAAPL" },
          output2: [
            { xymd: "20260101", clos: "190.50", tvol: "1000" },
            { xymd: "20260102", clos: "192.00", tvol: "2000" },
          ],
        },
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };
  window.document.getElementById("overseas-symbol").value = "AAPL";

  await window.loadOverseasChart();

  const html = window.document.getElementById("overseas-chart-result").innerHTML;
  assert(html.includes("20260102"), "회귀: 일봉 일자 행이 렌더되지 않음(output2 미추출)");
  assert(html.includes("$192.00"), "회귀: 종가(clos) 매핑 실패");
  assert(html.includes("2,000"), "회귀: 거래량(tvol) 매핑 실패");
  assert(!html.includes("데이터 없음"), "회귀: 데이터 있는데 빈 테이블 표시");
});

test("loadOverseasChart 가 이미 배열인 data 도 처리한다(하위호환)", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/chart/")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        data: [{ xymd: "20260103", clos: "195.00", tvol: "3000" }],
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };
  window.document.getElementById("overseas-symbol").value = "AAPL";

  await window.loadOverseasChart();

  const html = window.document.getElementById("overseas-chart-result").innerHTML;
  assert(html.includes("20260103"), "배열 형태 data 미처리");
  assert(html.includes("$195.00"), "배열 형태 종가 미표시");
});

test("loadOverseasOrders 가 미체결 주문을 행으로 렌더하고 취소 버튼을 단다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/orders")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        // KIS 미체결(inquire_ccnl, ccld_nccs_dvsn=02) 원본: data.output 배열
        data: { output: [
          { odno: "39870", pdno: "AAPL", prdt_name: "애플", sll_buy_dvsn_cd_name: "매수",
            ft_ord_qty: "1", nccs_qty: "1", ft_ord_unpr3: "197.00000000", ovrs_excg_cd: "NASD" },
        ] },
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.loadOverseasOrders();

  const html = window.document.getElementById("overseas-orders-result").innerHTML;
  assert(html.includes("39870"), "회귀: 주문번호 미표시");
  assert(html.includes("AAPL"), "회귀: 심볼 미표시");
  assert(html.includes("$197.00"), "회귀: 지정가(ft_ord_unpr3) 매핑 실패");
  const cancelButton = window.document.querySelector("[data-overseas-cancel]");
  assert(cancelButton, "회귀: 취소 버튼 미표시");
  assert(cancelButton.getAttribute("onclick") === null, "회귀: 외부 주문값을 인라인 onclick에 삽입함");
  assert(!html.includes("미체결 없음"), "회귀: 데이터 있는데 빈 표시");
});

test("setOverseasTab 이 시가총액 패널을 열고 주요 미국 대형주를 로드한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/market-cap")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        data: {
          fx_rate: 1400,
          items: [{ symbol: "NVDA", name: "NVIDIA", currency: "USD", market_cap_usd: 3_000_000_000_000, market_cap_krw: 4_200_000_000_000_000 }],
        },
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.setOverseasTab("marketcap");

  assert(window.document.getElementById("overseas-panel-overview").hidden === true,
    "개요 패널은 숨겨져야 함");
  assert(window.document.getElementById("overseas-panel-marketcap").hidden === false,
    "시가총액 패널은 표시되어야 함");
  const text = window.document.getElementById("overseas-marketcap-result").textContent;
  assert(text.includes("NVDA"), "주요 미국 대형주 심볼이 표시되어야 함");
  assert(text.includes("$3.00T"), "USD 시가총액이 축약 표기로 표시되어야 함");
  assert(text.includes("4,200조"), "원화 환산이 공용 formatTradingValue(조/억) 표기로 표시되어야 함");
});

test("미체결 주문의 외부 문자열은 HTML이나 인라인 스크립트로 해석되지 않는다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/orders")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        data: { output: [{
          odno: '1\"><img id="injected-order" src=x>',
          pdno: '<img id="injected-symbol" src=x>',
          ovrs_excg_cd: "NASD",
          sll_buy_dvsn_cd_name: "매수",
          ft_ord_qty: "1",
          nccs_qty: "1",
          ft_ord_unpr3: "197.00",
        }] },
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.loadOverseasOrders();

  const result = window.document.getElementById("overseas-orders-result");
  assert(!result.querySelector("#injected-order, #injected-symbol"), "외부 주문값이 HTML로 해석됨");
  assert(result.querySelector("[data-overseas-cancel]"), "취소 버튼이 data 속성으로 연결되어야 함");
});

test("cancelOverseasOrder 가 취소 API에 올바른 body로 POST하고 목록을 갱신한다", async () => {
  const window = makeWindow();
  window.confirm = () => true;
  let postBody = null;
  let ordersReloaded = 0;
  window.fetchWithTimeout = async (url, opts) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/order/cancel")) {
      postBody = JSON.parse(opts.body);
      return { ok: true, json: async () => ({ rt_cd: "0", data: {} }) };
    }
    if (url.includes("/api/overseas/orders")) {
      ordersReloaded += 1;
      return { ok: true, json: async () => ({ rt_cd: "0", data: { output: [] } }) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.cancelOverseasOrder("39870", "AAPL", "NASD", 1);

  assert(postBody, "회귀: 취소 API가 호출되지 않음");
  assert(postBody.original_order_no === "39870", "회귀: 주문번호 전달 오류");
  assert(postBody.symbol === "AAPL", "회귀: 심볼 전달 오류");
  assert(postBody.exchange === "NASD", "회귀: 거래소 전달 오류");
  assert(postBody.qty === 1, "회귀: 수량 전달 오류");
  assert(ordersReloaded >= 1, "회귀: 취소 후 미체결 목록 갱신 안 함");
});

test("cancelOverseasOrder 가 paper 모드에서 confirm 취소 시 API를 호출하지 않는다", async () => {
  const window = makeWindow();
  window.confirm = () => false;
  let called = false;
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/overseas/order/cancel")) called = true;
    return { ok: true, json: async () => ({ rt_cd: "0", data: {} }) };
  };

  await window.cancelOverseasOrder("39870", "AAPL", "NASD", 1);

  assert(!called, "회귀: confirm 거부에도 취소 API가 호출됨");
});

test("환율 정보가 없으면 'USD/KRW 0' 대신 안내 문구를 표시한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/market-cap")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        // 야후 FX 조회 실패 시 백엔드 fetch_usdkrw() 는 None → JSON null
        data: { fx_rate: null, items: [{ symbol: "AAPL", name: "Apple", market_cap_usd: 3_000_000_000_000, market_cap_krw: null }] },
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.loadOverseasMarketCap();

  const text = window.document.getElementById("overseas-marketcap-result").textContent;
  assert(text.includes("환율 정보 없음"), "회귀: 환율 null 시 안내 문구가 표시되어야 함");
  assert(!text.includes("USD/KRW"), "회귀: 환율 null 이 'USD/KRW 0' 으로 표시됨");
});

test("loadOverseasBalance 가 주문 패널의 거래소 선택값(overseas-order-exchange)을 사용한다", async () => {
  const window = makeWindow();
  // 개요 탭이 아닌 보유·주문 탭에서 잔고를 조회하므로, 같은 패널의 주문 거래소 셀렉트를 기준으로 삼아야 한다.
  const orderSel = window.document.getElementById("overseas-order-exchange");
  orderSel.insertAdjacentHTML("beforeend", '<option value="NYSE">NYSE</option>');
  orderSel.value = "NYSE";
  // 숨겨진 개요 탭의 overseas-exchange 는 기본값(NASD) 유지 — 이 값이 쓰이면 회귀.
  let balanceUrl = "";
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/balance")) {
      balanceUrl = url;
      return { ok: true, json: async () => ({ rt_cd: "0", data: { output1: [] } }) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.loadOverseasBalance();

  assert(balanceUrl.includes("exchange=NYSE"), "회귀: 잔고 조회가 숨겨진 개요 탭 거래소를 사용함");
});

test("늦게 끝난 이전 시가총액 요청이 최신 결과를 덮어쓰지 않는다", async () => {
  const window = makeWindow();
  const pending = [];
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/market-cap")) {
      const request = deferred();
      pending.push(request);
      return request.promise;
    }
    return { ok: false, json: async () => ({}) };
  };

  const first = window.loadOverseasMarketCap();
  const second = window.loadOverseasMarketCap();
  await flush();
  assert(pending.length === 2, "두 요청이 모두 market-cap 조회까지 진행되어야 함");

  // 최신(second) 요청을 먼저 완료
  pending[1].resolve({ ok: true, json: async () => ({
    rt_cd: "0", data: { fx_rate: 1400, items: [{ symbol: "NVDA", name: "NVIDIA", market_cap_usd: 3e12, market_cap_krw: 4.2e15 }] },
  }) });
  await second;
  // 이전(first) 요청을 나중에 완료 — 최신 결과를 덮어쓰면 안 됨
  pending[0].resolve({ ok: true, json: async () => ({
    rt_cd: "0", data: { fx_rate: 1400, items: [{ symbol: "AAPL", name: "Apple", market_cap_usd: 2e12, market_cap_krw: 2.8e15 }] },
  }) });
  await first;

  const text = window.document.getElementById("overseas-marketcap-result").textContent;
  assert(text.includes("NVDA"), "최신 시가총액 결과(NVDA)가 표시되어야 함");
  assert(!text.includes("AAPL"), "회귀: 늦게 끝난 이전 요청(AAPL)이 최신 결과를 덮어씀");
});

test("setOverseasTab 전환 시 가용성을 재확인해 버튼 상태를 갱신한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: false, json: async () => ({}) };
  };
  // jsdom DOMContentLoaded init 이 먼저 발동할 수 있으므로 소진한 뒤 상태를 리셋 —
  // 이후 상태 변화는 오직 setOverseasTab 의 가용성 재확인에서만 발생해야 한다.
  await flush();
  const btn = window.document.createElement("button");
  btn.setAttribute("data-overseas-required", "");
  btn.disabled = true;
  window.document.body.appendChild(btn);
  window.document.getElementById("overseas-status").textContent = "";

  await window.setOverseasTab("orders");
  await flush();

  assert(btn.disabled === false, "회귀: 탭 전환 시 가용성 재확인으로 버튼이 활성화되지 않음");
  const status = window.document.getElementById("overseas-status").textContent;
  assert(status === "미국주식 기능이 활성화되어 있습니다.", "회귀: 상태 문구가 갱신되지 않음");
});

test("즐겨찾기 탭 전환 시 미국장 즐겨찾기 목록을 렌더한다", async () => {
  const window = makeWindow();
  const requested = [];
  window.fetchWithTimeout = async (url) => {
    requested.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/favorite")) {
      return { ok: true, json: async () => ([
        { code: "AAPL", name: "Apple Inc.", exchange: "NASD", price: 190.5, rate: 1.23 },
      ]) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.setOverseasTab("favorite");
  await flush();

  assert(
    requested.some((url) => url.includes("/api/favorite?market=overseas_us")),
    "회귀: 즐겨찾기 조회가 market=overseas_us 로 호출되지 않음",
  );
  const body = window.document.getElementById("overseas-favorite-body").textContent;
  assert(body.includes("AAPL"), "심볼이 표시되어야 함");
  assert(body.includes("Apple Inc."), "종목명이 표시되어야 함");
  assert(body.includes("$190.50"), "현재가가 USD 로 표시되어야 함");
  assert(body.includes("+1.23%"), "등락률이 표시되어야 함");
});

test("즐겨찾기 목록이 비면 안내 문구를 보여준다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => ([]) };
  };

  await window.loadOverseasFavorites();
  await flush();

  const body = window.document.getElementById("overseas-favorite-body").textContent;
  assert(body.includes("등록된 미국장 즐겨찾기가 없습니다."), "빈 목록 안내가 표시되어야 함");
});

test("심볼 추가는 대문자로 정규화해 POST 하고 목록을 새로고침한다", async () => {
  const window = makeWindow();
  const calls = [];
  window.fetchWithTimeout = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET" });
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (options.method === "POST") {
      return { ok: true, json: async () => ({ success: true, added: true, market: "overseas_us" }) };
    }
    return { ok: true, json: async () => ([
      { code: "TSLA", name: "Tesla", exchange: "NASD", price: 250, rate: -0.5 },
    ]) };
  };

  window.document.getElementById("overseas-fav-symbol").value = " tsla ";
  await window.addOverseasFavorite();
  await flush();

  assert(
    calls.some((c) => c.method === "POST" && c.url === "/api/favorite/TSLA?market=overseas_us"),
    `회귀: 심볼 정규화/마켓 파라미터가 잘못됨 (${JSON.stringify(calls)})`,
  );
  assert(
    window.document.getElementById("overseas-favorite-body").textContent.includes("TSLA"),
    "추가 후 목록이 새로고침되어야 함",
  );
  assert(window.document.getElementById("overseas-fav-symbol").value === "", "입력값이 비워져야 함");
});

test("삭제 버튼은 해당 심볼만 DELETE 하고 행을 제거한다", async () => {
  const window = makeWindow();
  const calls = [];
  window.fetchWithTimeout = async (url, options = {}) => {
    calls.push({ url, method: options.method || "GET" });
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (options.method === "DELETE") {
      return { ok: true, json: async () => ({ success: true, removed: true }) };
    }
    return { ok: true, json: async () => ([
      { code: "AAPL", name: "Apple Inc.", exchange: "NASD", price: 190.5, rate: 1.23 },
      { code: "MSFT", name: "Microsoft", exchange: "NASD", price: 410, rate: 0.4 },
    ]) };
  };

  await window.loadOverseasFavorites();
  await flush();

  const removeButtons = window.document.querySelectorAll("[data-overseas-fav-remove]");
  assert(removeButtons.length === 2, "행마다 삭제 버튼이 있어야 함");
  removeButtons[0].click();
  await flush();

  assert(
    calls.some((c) => c.method === "DELETE" && c.url === "/api/favorite/AAPL?market=overseas_us"),
    `회귀: 삭제 요청 URL 이 잘못됨 (${JSON.stringify(calls)})`,
  );
  const body = window.document.getElementById("overseas-favorite-body").textContent;
  assert(!body.includes("AAPL"), "삭제한 행이 사라져야 함");
  assert(body.includes("MSFT"), "다른 행은 남아야 함");
});

// 즐겨찾기는 열어둔 채로 시세를 지켜보는 화면이라 스스로 다시 조회한다. 다만 국내와 달리
// 실시간 스트림이 없어 심볼 수만큼 해외 시세 API 를 부르므로, 보고 있을 때만 돌아야 한다.

function favoriteAutoRefreshWindow(pages) {
  const window = makeWindow();
  const calls = [];
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    calls.push(url);
    const page = pages[Math.min(calls.length - 1, pages.length - 1)];
    if (page instanceof Error) throw page;
    return { ok: true, status: 200, json: async () => page };
  };
  return { window, calls };
}

// initOverseasPage 는 실전 배너 타이머(3초)도 건다 — 주기로 즐겨찾기 타이머만 골라낸다.
function captureIntervals(window) {
  const entries = [];
  const cleared = [];
  window.setInterval = (fn, ms) => {
    entries.push({ fn, ms });
    return entries.length;
  };
  window.clearInterval = (id) => { cleared.push(id); };
  return {
    entries,
    cleared,
    favorite: () => [...entries].reverse().find(entry => entry.ms === 60000),
  };
}

function setPageVisible(window, visible) {
  Object.defineProperty(window.document, "hidden", { value: !visible, configurable: true });
}

const APPLE = [{ code: "AAPL", name: "Apple Inc.", exchange: "NASD", price: 190.5, rate: 1.23 }];
const MSFT = [{ code: "MSFT", name: "Microsoft", exchange: "NASD", price: 410, rate: 0.4 }];

test("즐겨찾기 목록을 그리면 최근 업데이트 시각을 표기한다", async () => {
  const { window } = favoriteAutoRefreshWindow([APPLE]);

  await window.loadOverseasFavorites();
  await flush();

  const label = window.document.getElementById("overseas-favorite-updated").textContent;
  assert(/최근 업데이트: .*\d/.test(label), `갱신 시각이 표기돼야 함 (실제 "${label}")`);
  assert(/\b60\b/.test(label), `자동 갱신 주기(초)도 함께 알려야 함 (실제 "${label}")`);
});

test("즐겨찾기 탭을 보고 있으면 주기마다 조용히 다시 조회한다", async () => {
  const { window, calls } = favoriteAutoRefreshWindow([APPLE, MSFT]);
  const timers = captureIntervals(window);
  setPageVisible(window, true);

  window.initOverseasPage();
  await window.setOverseasTab("favorite");
  await flush();

  const timer = timers.favorite();
  assert(timer, "즐겨찾기 자동 갱신 주기는 60초여야 함");

  const before = calls.length;
  await timer.fn();

  assert(calls.length === before + 1, `주기마다 목록을 다시 받아야 함 (실제 ${calls.length - before}회)`);
  const body = window.document.getElementById("overseas-favorite-body");
  assert(body.textContent.includes("MSFT"), "새로 받은 목록으로 갈아끼워야 함");
  assert(!body.innerHTML.includes("로딩 중"), "자동 갱신이 로딩 문구로 화면을 깜빡이면 안 됨");
});

test("다른 탭을 보고 있으면 즐겨찾기를 되묻지 않는다", async () => {
  const { window, calls } = favoriteAutoRefreshWindow([APPLE]);
  const timers = captureIntervals(window);
  setPageVisible(window, true);

  window.initOverseasPage();
  await window.setOverseasTab("favorite");
  await window.setOverseasTab("overview");
  await flush();

  const before = calls.length;
  await timers.favorite().fn();

  assert(calls.length === before, "안 보는 탭 때문에 심볼 수만큼 해외 시세를 부르면 안 됨");
});

test("창이 백그라운드면 즐겨찾기 자동 갱신을 건너뛴다", async () => {
  const { window, calls } = favoriteAutoRefreshWindow([APPLE]);
  const timers = captureIntervals(window);
  setPageVisible(window, false);

  window.initOverseasPage();
  await window.setOverseasTab("favorite");
  await flush();

  const before = calls.length;
  await timers.favorite().fn();

  assert(calls.length === before, "안 보는 창 때문에 계속 조회하면 안 됨");
});

test("즐겨찾기 자동 갱신 실패는 보고 있던 목록을 지우지 않는다", async () => {
  const { window } = favoriteAutoRefreshWindow([APPLE, new Error("network")]);
  const timers = captureIntervals(window);
  setPageVisible(window, true);

  window.initOverseasPage();
  await window.setOverseasTab("favorite");
  await flush();
  const stamp = window.document.getElementById("overseas-favorite-updated").textContent;

  await timers.favorite().fn();

  const body = window.document.getElementById("overseas-favorite-body").textContent;
  assert(body.includes("AAPL"), "한 번 실패했다고 보고 있던 시세를 지우면 안 됨");
  assert(window.document.getElementById("overseas-favorite-updated").textContent === stamp,
    "갱신 시각이 멈춰 있는 것으로 실패를 알린다");
});

// USD 거래 원장 — 원화 원장(/api/virtual/*)과 분리돼 있어 성과 요약을 볼 화면이 여기뿐이다.

function tradesResponse(summary, trades, entry_performance = null) {
  return {
    ok: true,
    json: async () => ({ rt_cd: "0", data: { summary, trades, entry_performance } }),
  };
}

const SAMPLE_SUMMARY = {
  total_trades: 2, sold_trades: 1, win_rate: 100.0, avg_return: 9.48, canceled_trades: 0,
};

function tradeRow(overrides) {
  return {
    id: 1, symbol: "AAPL", exchange: "NASD", currency: "USD",
    buy_date: "2026-08-13 10:00:00", buy_price: 190.0, qty: 3,
    sell_date: null, sell_price: null, return_rate: 0.0,
    status: "HOLD", reason: "", source: "manual", order_no: "0001234",
    ...overrides,
  };
}

test("loadOverseasTrades 가 성과 요약과 거래 행을 렌더한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [
      tradeRow({}),
      tradeRow({ id: 2, symbol: "MSFT", status: "SOLD", sell_price: 210.0, return_rate: 9.48 }),
    ]);
  };

  await window.loadOverseasTrades();

  const text = window.document.getElementById("overseas-trades-result").textContent;
  assert(text.includes("9.48"), "평균 수익률이 보여야 함");
  assert(text.includes("100"), "승률이 보여야 함");
  assert(text.includes("AAPL") && text.includes("MSFT"), "거래 행이 보여야 함");
});

test("취소(CANCELED) lot 은 보유와 구분되게 표시한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(
      { ...SAMPLE_SUMMARY, total_trades: 1, canceled_trades: 1 },
      [tradeRow({ status: "CANCELED", reason: "fill_reconcile: 미체결" })],
    );
  };

  await window.loadOverseasTrades();

  const text = window.document.getElementById("overseas-trades-result").textContent;
  assert(text.includes("취소"), `취소 상태가 드러나야 함 (실제 "${text.slice(0, 200)}")`);
});

test("거래 기록이 비면 안내 문구를 보여준다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(
      { total_trades: 0, sold_trades: 0, win_rate: 0.0, avg_return: 0.0, canceled_trades: 0 }, [],
    );
  };

  await window.loadOverseasTrades();

  const text = window.document.getElementById("overseas-trades-result").textContent;
  assert(text.includes("없"), `빈 상태 안내가 있어야 함 (실제 "${text.slice(0, 200)}")`);
});

// USD 원장이 비는 흔한 이유는 "아직 아무것도 안 샀다" 가 아니라 "이 원장에 쓰는 경로가
// 웹 수동주문 하나뿐" 이라는 것이다. 자동 전략은 would-be 저널로만 남고, 국내 모의투자는
// 원화 원장이다. 0% 수치만 띄우면 집계가 고장난 것처럼 읽힌다.
test("거래 행에 출처(수동/전략)를 표시한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [
      tradeRow({}),
      tradeRow({ id: 2, symbol: "MSFT", source: "OverseasIntradayVBO" }),
    ]);
  };

  await window.loadOverseasTrades();

  const text = window.document.getElementById("overseas-trades-result").textContent;
  assert(text.includes("수동"), `수동 주문 행의 출처가 보여야 함 (실제 "${text.slice(0, 300)}")`);
  assert(
    text.includes("OverseasIntradayVBO"),
    `전략 주문 행의 전략명이 보여야 함 (실제 "${text.slice(0, 300)}")`,
  );
});

test("출처 문자열은 HTML 로 해석되지 않는다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [
      tradeRow({ source: "<img src=x onerror=alert(1)>" }),
    ]);
  };

  await window.loadOverseasTrades();

  const result = window.document.getElementById("overseas-trades-result");
  assert(result.querySelector("img") === null, "출처가 HTML 로 렌더되면 안 됨");
});

test("빈 원장에는 무엇이 집계되는지까지 안내한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(
      { total_trades: 0, sold_trades: 0, win_rate: 0.0, avg_return: 0.0, canceled_trades: 0 }, [],
    );
  };

  await window.loadOverseasTrades();

  const text = window.document.getElementById("overseas-trades-result").textContent;
  assert(text.includes("수동"), `수동 주문이 집계된다는 안내가 있어야 함 (실제 "${text.slice(0, 300)}")`);
  assert(
    text.includes("intraday_"),
    `전략을 켜야 기록이 쌓인다는 설정 키 안내가 있어야 함 (실제 "${text.slice(0, 300)}")`,
  );
  assert(!text.includes("승률"), `기록이 없으면 0% 성과 수치는 노이즈다 (실제 "${text.slice(0, 300)}")`);
});

test("overseas_us 비활성이면 활성화 방법까지 안내한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["domestic"] }) };
    }
    throw new Error("비활성 상태에서 원장을 호출하면 안 된다");
  };

  await window.loadOverseasTrades();

  const text = window.document.getElementById("overseas-trades-result").textContent;
  assert(
    text.includes("enabled_market_modes"),
    `무엇을 켜야 하는지 설정 키까지 알려줘야 함 (실제 "${text}")`,
  );
});

test("원장의 외부 문자열은 HTML 로 해석되지 않는다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [
      tradeRow({ symbol: "<img src=x onerror=alert(1)>" }),
    ]);
  };

  await window.loadOverseasTrades();

  const result = window.document.getElementById("overseas-trades-result");
  assert(result.querySelector("img") === null, "주입된 태그가 엘리먼트로 살아나면 안 됨");
  assert(result.textContent.includes("<img"), "문자열 자체는 그대로 보여야 함");
});

test("보유·주문 탭을 열면 USD 원장을 함께 불러온다", async () => {
  const window = makeWindow();
  const calls = [];
  window.fetchWithTimeout = async (url) => {
    calls.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [tradeRow({})]);
  };

  await window.setOverseasTab("orders");
  await flush();

  assert(calls.some((url) => url.startsWith("/api/overseas/trades")),
    `탭을 열면 원장을 조회해야 함 (실제 ${JSON.stringify(calls)})`);
});

// 체결 대사 실행 UI — 원장은 주문 접수 시점 기록이라 미체결이 섞인다. 대사 구간·거래소를
// 손으로 넣게 하면 구간 밖 lot 이 조용히 판정불가로 빠지므로 원장 HOLD lot 에서 끌어낸다.

function reconcileResponse(counts, diffs, applied = false) {
  return {
    ok: true,
    json: async () => ({
      rt_cd: "0",
      data: { applied, checked: diffs.length, counts, diffs },
    }),
  };
}

const NO_DIFF_COUNTS = { ok: 1, partial: 0, unfilled: 0, unknown: 0 };

function reconcileWindow(holds, onReconcile) {
  const window = makeWindow();
  const calls = [];
  window.confirm = () => true;
  window.fetchWithTimeout = async (url, options = {}) => {
    calls.push(url);
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.startsWith("/api/overseas/trades/reconcile")) {
      return onReconcile ? onReconcile(url, options) : reconcileResponse(NO_DIFF_COUNTS, []);
    }
    return tradesResponse(SAMPLE_SUMMARY, holds);
  };
  return { window, calls };
}

test("대사는 원장 HOLD lot 의 매수일부터 오늘까지를 구간으로 잡는다", async () => {
  const { window, calls } = reconcileWindow([
    tradeRow({ id: 1, buy_date: "2026-08-11 22:30:00" }),
    tradeRow({ id: 2, buy_date: "2026-08-13 23:10:00" }),
    // 청산분은 대사 대상이 아니므로 구간을 앞으로 끌면 안 된다.
    tradeRow({ id: 3, buy_date: "2026-01-02 10:00:00", status: "SOLD" }),
  ]);

  await window.reconcileOverseasTrades();

  const call = calls.find((url) => url.startsWith("/api/overseas/trades/reconcile"));
  assert(call.includes("start_date=20260811"), `가장 오래된 HOLD 매수일이어야 함 (실제 ${call})`);
  assert(/end_date=\d{8}/.test(call), `종료일이 YYYYMMDD 여야 함 (실제 ${call})`);
});

test("대사 기본 호출은 apply=false 다", async () => {
  const { window, calls } = reconcileWindow([tradeRow({})]);

  await window.reconcileOverseasTrades();

  const call = calls.find((url) => url.startsWith("/api/overseas/trades/reconcile"));
  assert(call.includes("apply=false"), `기본은 판정만이어야 함 (실제 ${call})`);
});

test("HOLD lot 의 거래소마다 각각 대사한다", async () => {
  const { window, calls } = reconcileWindow([
    tradeRow({ id: 1, exchange: "NASD" }),
    tradeRow({ id: 2, exchange: "NYSE", symbol: "BRK" }),
  ]);

  await window.reconcileOverseasTrades();

  const reconciles = calls.filter((url) => url.startsWith("/api/overseas/trades/reconcile"));
  assert(reconciles.some((url) => url.includes("exchange=NASD")), "NASD 를 대사해야 함");
  assert(reconciles.some((url) => url.includes("exchange=NYSE")),
    `거래소를 하나만 고르면 나머지가 판정되지 않는다 (실제 ${JSON.stringify(reconciles)})`);
});

test("HOLD lot 이 없으면 대사 API 를 호출하지 않는다", async () => {
  const { window, calls } = reconcileWindow([tradeRow({ status: "SOLD" })]);

  await window.reconcileOverseasTrades();

  assert(!calls.some((url) => url.startsWith("/api/overseas/trades/reconcile")),
    "대사할 보유가 없으면 브로커를 부를 이유가 없음");
  assert(window.document.getElementById("overseas-reconcile-result").textContent.includes("없"),
    "이유가 화면에 남아야 함");
});

test("대사 판정 결과를 행으로 렌더한다", async () => {
  const { window } = reconcileWindow([tradeRow({})], () => reconcileResponse(
    { ok: 0, partial: 0, unfilled: 1, unknown: 0 },
    [{ trade_id: 1, symbol: "AAPL", order_no: "0001234", ledger_qty: 3, filled_qty: 0,
       verdict: "unfilled", corrected: false }],
  ));

  await window.reconcileOverseasTrades();

  const text = window.document.getElementById("overseas-reconcile-result").textContent;
  assert(text.includes("AAPL"), "판정 대상이 보여야 함");
  assert(text.includes("미체결"), `판정이 한글로 보여야 함 (실제 "${text.slice(0, 200)}")`);
});

test("보정 대상이 없으면 '보정 적용' 버튼을 내주지 않는다", async () => {
  const { window } = reconcileWindow([tradeRow({})], () => reconcileResponse(
    { ok: 1, partial: 0, unfilled: 0, unknown: 0 },
    [{ trade_id: 1, symbol: "AAPL", order_no: "0001234", ledger_qty: 3, filled_qty: 3,
       verdict: "ok", corrected: false }],
  ));

  await window.reconcileOverseasTrades();

  assert(window.document.querySelector("[data-overseas-reconcile-apply]") === null,
    "고칠 게 없는데 원장 변경 버튼을 노출하면 안 됨");
});

test("수량이 일치해도 매수가 차이가 있으면 보정 적용을 제공한다", async () => {
  const { window } = reconcileWindow([tradeRow({})], () => reconcileResponse(
    { ok: 1, partial: 0, unfilled: 0, unknown: 0 },
    [{ trade_id: 1, symbol: "AAPL", order_no: "0001234", ledger_qty: 3, filled_qty: 3,
       ledger_price: 190, filled_price: 189.25, price_diff: true, verdict: "ok", corrected: false }],
  ));

  await window.reconcileOverseasTrades();

  const result = window.document.getElementById("overseas-reconcile-result");
  assert(result.querySelector("[data-overseas-reconcile-apply]") !== null, "매수가 보정도 적용 가능해야 함");
  assert(result.textContent.includes("189.25") && result.textContent.includes("190.00"),
    "원장가와 체결가 차이가 표시되어야 함");
});

test("수량 일치 판정이어도 확인된 매도 체결은 보정 적용을 제공한다", async () => {
  const { window } = reconcileWindow([tradeRow({})], () => reconcileResponse(
    { ok: 0, partial: 0, unfilled: 0, unknown: 0 },
    [{ trade_id: 1, symbol: "AAPL", action: "SELL", order_no: "S1",
       ledger_qty: 0, filled_qty: 3, ledger_price: null, filled_price: 109.5,
       sell_fill_diff: true, verdict: "ok", corrected: false }],
  ));
  await window.reconcileOverseasTrades();
  const result = window.document.getElementById("overseas-reconcile-result");
  assert(result.querySelector("[data-overseas-reconcile-apply]") !== null, "매도 체결을 적용할 수 있어야 함");
  assert(result.textContent.includes("매도 AAPL") && result.textContent.includes("109.50"),
    "매도 대상과 실제 체결가를 표시해야 함");
});

test("판정불가만 있으면 '보정 적용' 버튼을 내주지 않는다", async () => {
  const { window } = reconcileWindow([tradeRow({ order_no: "" })], () => reconcileResponse(
    { ok: 0, partial: 0, unfilled: 0, unknown: 1 },
    [{ trade_id: 1, symbol: "AAPL", order_no: "", ledger_qty: 3, filled_qty: null,
       verdict: "unknown", corrected: false }],
  ));

  await window.reconcileOverseasTrades();

  assert(window.document.querySelector("[data-overseas-reconcile-apply]") === null,
    "unknown 은 무조작 대상이라 적용할 보정이 없음");
});

test("보정 적용은 confirm 을 거부하면 호출하지 않는다", async () => {
  const { window, calls } = reconcileWindow([tradeRow({})], () => reconcileResponse(
    { ok: 0, partial: 0, unfilled: 1, unknown: 0 },
    [{ trade_id: 1, symbol: "AAPL", order_no: "0001234", ledger_qty: 3, filled_qty: 0,
       verdict: "unfilled", corrected: false }],
  ));

  await window.reconcileOverseasTrades();
  window.confirm = () => false;
  calls.length = 0;
  await window.reconcileOverseasTrades(true);

  assert(!calls.some((url) => url.includes("apply=true")),
    "회귀: confirm 거부에도 원장이 변경됨");
});

test("보정을 적용하면 apply=true 로 부르고 원장을 다시 읽는다", async () => {
  const { window, calls } = reconcileWindow([tradeRow({})], (url) => reconcileResponse(
    { ok: 0, partial: 0, unfilled: 1, unknown: 0 },
    [{ trade_id: 1, symbol: "AAPL", order_no: "0001234", ledger_qty: 3, filled_qty: 0,
       verdict: "unfilled", corrected: url.includes("apply=true") }],
    url.includes("apply=true"),
  ));

  await window.reconcileOverseasTrades();
  calls.length = 0;
  await window.reconcileOverseasTrades(true);

  assert(calls.some((url) => url.includes("apply=true")), "보정 요청이 나가야 함");
  assert(calls.filter((url) => url === "/api/overseas/trades").length >= 1,
    "보정 후 원장 표가 낡은 채로 남으면 안 됨");
});

/* ── 종목 클릭 → 미국장 현재가 화면(/overseas-stock) 이동 ── */

function stockLinks(containerId, window) {
  return Array.from(
    window.document.getElementById(containerId).querySelectorAll("a.stock-link"),
  ).map((a) => ({ href: a.getAttribute("href"), text: a.textContent.trim() }));
}

test("주요 대형주 표의 심볼·종목명이 현재가 화면 링크다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => ({
      rt_cd: "0",
      data: { fx_rate: 1400, items: [{ symbol: "NVDA", name: "NVIDIA", market_cap_usd: 3e12, market_cap_krw: 4.2e15 }] },
    }) };
  };

  await window.loadOverseasMarketCap();

  const links = stockLinks("overseas-marketcap-result", window);
  assert(links.length === 2, `회귀: 심볼/종목명 셀이 링크가 아님 (${links.length}개)`);
  assert(links.every((l) => l.href === "/overseas-stock?symbol=NVDA"),
    `회귀: 현재가 화면 링크가 아님 (${JSON.stringify(links)})`);
});

test("잔고 표의 심볼·종목명은 조회한 거래소를 붙여 현재가 화면으로 간다", async () => {
  const window = makeWindow();
  const orderSel = window.document.getElementById("overseas-order-exchange");
  orderSel.insertAdjacentHTML("beforeend", '<option value="NYSE">NYSE</option>');
  orderSel.value = "NYSE";
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => ({
      rt_cd: "0",
      data: { output1: [{ ovrs_pdno: "BRK", ovrs_item_name: "Berkshire", ovrs_cblc_qty: "2", now_pric2: "500.00" }] },
    }) };
  };

  await window.loadOverseasBalance();

  const links = stockLinks("overseas-balance-result", window);
  assert(links.length === 2, `회귀: 잔고 심볼/종목명 셀이 링크가 아님 (${links.length}개)`);
  assert(links.every((l) => l.href === "/overseas-stock?symbol=BRK&exchange=NYSE"),
    `회귀: 잔고 링크에 거래소가 빠짐 (${JSON.stringify(links)})`);
});

test("즐겨찾기 행의 심볼·종목명은 해당 거래소로 현재가 화면에 간다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/favorite")) {
      return { ok: true, json: async () => ([
        { code: "BRK", name: "Berkshire", exchange: "NYSE", price: 500.0, rate: -0.5 },
      ]) };
    }
    return { ok: false, json: async () => ({}) };
  };

  await window.loadOverseasFavorites();

  const links = stockLinks("overseas-favorite-body", window);
  assert(links.length === 2, `회귀: 즐겨찾기 심볼/종목명 셀이 링크가 아님 (${links.length}개)`);
  assert(links.every((l) => l.href === "/overseas-stock?symbol=BRK&exchange=NYSE"),
    `회귀: 즐겨찾기 링크가 거래소를 잃음 (${JSON.stringify(links)})`);
  // 삭제 버튼은 계속 동작해야 한다 (링크가 행 액션을 가리면 안 됨).
  assert(window.document.querySelector("#overseas-favorite-body [data-overseas-fav-remove]"),
    "삭제 버튼이 남아 있어야 함");
});

test("USD 거래 기록의 심볼은 기록된 거래소로 현재가 화면에 간다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [tradeRow({ symbol: "BRK", exchange: "NYSE" })]);
  };

  await window.loadOverseasTrades();

  const links = stockLinks("overseas-trades-result", window);
  assert(links.length === 1, `회귀: 거래 기록 심볼이 링크가 아님 (${links.length}개)`);
  assert(links[0].href === "/overseas-stock?symbol=BRK&exchange=NYSE",
    `회귀: 거래 기록 링크가 잘못됨 (${links[0].href})`);
});

test("종목명이 HTML 을 담고 있어도 링크 안에서 문자열로만 남는다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return { ok: true, json: async () => ({
      rt_cd: "0",
      data: { fx_rate: 1400, items: [{
        symbol: '"><img src=x onerror="window.__pwned=1">',
        name: "<script>window.__pwned2=1</script>",
        market_cap_usd: 1e9, market_cap_krw: 1.4e12,
      }] },
    }) };
  };

  await window.loadOverseasMarketCap();
  await flush();

  assert(window.__pwned === undefined, "회귀: 심볼이 링크 속성을 탈출해 HTML 로 해석됨");
  assert(window.__pwned2 === undefined, "회귀: 종목명이 스크립트로 해석됨");
});

test("미국장 즐겨찾기 종목명 칸에 섹터 대비 밸류에이션 배지를 요청한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/favorite")) {
      return { ok: true, json: async () => ([
        { code: "AAPL", name: "Apple Inc.", exchange: "NASD", price: 190.5, rate: 1.23 },
      ]) };
    }
    return { ok: true, json: async () => ({}) };
  };
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };

  await window.loadOverseasFavorites();

  const tbody = window.document.getElementById("overseas-favorite-body");
  const cell = tbody.querySelector('td[data-valuation-code="AAPL"]');
  assert(cell && cell.textContent.includes("Apple Inc."), "종목명 칸에 심볼 표시가 있어야 함");
  assert(attached.length === 1 && attached[0].el === tbody && attached[0].market === "overseas",
    "그린 표에 해외 배지를 붙여야 함");
});

test("미국주식 잔고 종목명 칸에 섹터 대비 밸류에이션 배지를 요청한다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/balance")) {
      return { ok: true, json: async () => ({ rt_cd: "0", data: { output1: [
        { ovrs_pdno: "MSFT", ovrs_item_name: "Microsoft", ovrs_cblc_qty: "2", now_pric2: "410.1" },
      ] } }) };
    }
    return { ok: false, json: async () => ({}) };
  };
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };

  await window.loadOverseasBalance();

  const result = window.document.getElementById("overseas-balance-result");
  const cell = result.querySelector('td[data-valuation-code="MSFT"]');
  assert(cell && cell.textContent.includes("Microsoft"), "종목명 칸에 심볼 표시가 있어야 함");
  assert(attached.length === 1 && attached[0].el === result && attached[0].market === "overseas",
    "그린 잔고 표에 해외 배지를 붙여야 함");
});

test("미국장 시가총액 탭 종목명 칸에 섹터 대비 밸류에이션 배지를 붙인다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    if (url.includes("/api/overseas/market-cap")) {
      return { ok: true, json: async () => ({
        rt_cd: "0",
        data: { fx_rate: 1400, items: [{ symbol: "AAPL", name: "Apple", market_cap_usd: 3_000_000_000_000, market_cap_krw: 1 }] },
      }) };
    }
    return { ok: false, json: async () => ({}) };
  };
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };

  await window.loadOverseasMarketCap();

  const result = window.document.getElementById("overseas-marketcap-result");
  const cell = result.querySelector('td[data-valuation-code="AAPL"]');
  assert(cell && cell.textContent.includes("Apple"), "종목명 칸에 data-valuation-code 가 있어야 함");
  assert(attached.length === 1 && attached[0].el === result && attached[0].market === "overseas",
    "그린 표에 해외 배지를 붙여야 함");
});

test("미국장 모의 거래 내역 심볼 칸에 섹터 대비 밸류에이션 배지를 붙인다", async () => {
  const window = makeWindow();
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) {
      return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    }
    return tradesResponse(SAMPLE_SUMMARY, [tradeRow({})]);
  };
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };

  await window.loadOverseasTrades();

  const result = window.document.getElementById("overseas-trades-result");
  const cell = result.querySelector('td[data-valuation-code="AAPL"]');
  assert(cell && cell.querySelector(".stock-link"), "심볼 칸에 data-valuation-code 가 있어야 함");
  assert(attached.length === 1 && attached[0].el === result && attached[0].market === "overseas",
    "거래 내역 표에 해외 배지를 붙여야 함");
});

/* ── 전략별 탭, 보유/매도 구분 ── */

const VBO = "LarryWilliamsVBO_overseas_intraday";
const RSI = "RSI2Pullback_overseas_intraday";
const LEDGER = [
  tradeRow({ id: 1, symbol: "AAPL", source: VBO, status: "SOLD", sell_date: "2026-08-14 10:00:00", sell_price: 210, return_rate: 10 }),
  tradeRow({ id: 2, symbol: "MSFT", source: VBO, status: "SOLD", sell_date: "2026-08-15 10:00:00", sell_price: 180, return_rate: -4 }),
  tradeRow({ id: 3, symbol: "NVDA", source: RSI }),
  tradeRow({ id: 4, symbol: "TSLA", source: VBO, status: "CANCELED" }),
  tradeRow({ id: 5, symbol: "AMZN", source: "manual" }),
];
const LEDGER_SUMMARY = { total_trades: 4, sold_trades: 2, win_rate: 50, avg_return: 3, canceled_trades: 1 };

async function makeLedgerWindow(trades = LEDGER, summary = LEDGER_SUMMARY) {
  const window = makeWindow();
  const state = { trades, summary };
  window.fetchWithTimeout = async (url) => url.includes("/api/market-mode")
    ? { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) }
    : tradesResponse(state.summary, state.trades);
  await window.loadOverseasTrades();
  const result = window.document.getElementById("overseas-trades-result");
  const section = (name) => result.querySelector(`[data-trade-section="${name}"]`);
  const symbols = (name) => Array.from(section(name)?.querySelectorAll("[data-valuation-code]") ?? [], (el) => el.dataset.valuationCode).join(",");
  const tabs = () => Array.from(result.querySelectorAll("[data-trade-strategy]"));
  const pick = (label) => tabs().find((el) => el.textContent === label).click();
  return { window, state, result, section, symbols, tabs, pick };
}

test("미국장 거래를 보유 중·매도 완료·대사 취소로 나누고 최근 거래부터 보여준다", async () => {
  const { symbols, section } = await makeLedgerWindow();
  assert(symbols("HOLD") === "AMZN,NVDA", `보유 구분 오류 (${symbols("HOLD")})`);
  assert(symbols("SOLD") === "MSFT,AAPL", `매도 구분 오류 (${symbols("SOLD")})`);
  assert(symbols("CANCELED") === "TSLA", `취소 구분 오류 (${symbols("CANCELED")})`);
  assert(!section("HOLD").textContent.includes("매도일"), "보유 표에는 매도 열이 필요 없음");
  assert(section("SOLD").textContent.includes("10.00%"), "매도 표에 수익률이 있어야 함");
  for (const name of ["HOLD", "SOLD", "CANCELED"]) {
    const el = section(name);
    assert(el.querySelectorAll("th").length === el.querySelector("tbody tr").children.length, `${name} 머리글과 칸 수가 같아야 함`);
  }
});

test("미국장 거래 기록에 전략별 탭을 두고 고른 전략의 거래와 성과만 보여준다", async () => {
  const { result, symbols, section, tabs, pick } = await makeLedgerWindow();
  assert(tabs().map((el) => el.textContent).join(",") === "전체,LarryWilliamsVBO,RSI2Pullback,수동", `탭 오류 (${tabs().map((el) => el.textContent)})`);
  assert(tabs()[0].classList.contains("active"), "처음에는 전체가 선택되어야 함");
  assert(result.textContent.includes("총 4건"), "전체 성과는 서버 요약과 같아야 함");

  pick("LarryWilliamsVBO");
  assert(tabs().filter((el) => el.classList.contains("active")).map((el) => el.textContent).join() === "LarryWilliamsVBO", "고른 탭만 활성이어야 함");
  assert(symbols("SOLD") === "MSFT,AAPL" && symbols("CANCELED") === "TSLA", "고른 전략의 거래만 보여야 함");
  assert(section("HOLD").textContent.includes("없습니다"), "보유가 없으면 안내해야 함");
  const text = result.textContent.replace(/\s+/g, " ");
  assert(text.includes("총 2건 · 청산 2건 · 승률 50% · 평균 수익률 3%"), `전략 성과 오류 (${text.slice(0, 200)})`);

  pick("RSI2Pullback");
  assert(symbols("HOLD") === "NVDA" && !section("CANCELED"), "취소가 없으면 취소 표를 숨겨야 함");
  assert(result.textContent.includes("승률 0%"), "청산이 없으면 0%로 표시해야 함");
});

test("새로고침해도 고른 전략을 유지하고 기록이 사라지면 전체로 돌아간다", async () => {
  const { window, state, tabs, pick } = await makeLedgerWindow();
  const active = () => tabs().find((el) => el.classList.contains("active")).textContent;
  pick("수동");
  await window.loadOverseasTrades();
  assert(active() === "수동", "고른 전략을 유지해야 함");
  state.trades = LEDGER.slice(0, 4);
  await window.loadOverseasTrades();
  assert(active() === "전체", "없는 전략을 고른 채로 두면 안 됨");
});

test("따옴표가 있는 전략 이름도 탭으로 고를 수 있다", async () => {
  const { symbols, pick } = await makeLedgerWindow([tradeRow({ source: "O'NeilPP_overseas_intraday" }), LEDGER[2]]);
  pick("O'NeilPP");
  assert(symbols("HOLD") === "AAPL", "O'NeilPP 거래만 보여야 함");
});

test("미국장 거래가 많으면 표마다 따로 페이지를 나눈다", async () => {
  const window = makeWindow();
  const script = window.document.createElement("script");
  script.textContent = readFileSync(resolve(import.meta.dirname, "../../view/web/static/js/pagination.js"), "utf8");
  window.document.body.appendChild(script);
  const sold = Array.from({ length: 25 }, (_, i) => tradeRow({ id: i + 1, symbol: `S${i}`, source: VBO, status: "SOLD", sell_date: `2026-08-${String(i + 1).padStart(2, "0")} 10:00:00` }));
  window.fetchWithTimeout = async (url) => url.includes("/api/market-mode")
    ? { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) }
    : tradesResponse(LEDGER_SUMMARY, [...sold, LEDGER[2]]);
  await window.loadOverseasTrades();
  const result = window.document.getElementById("overseas-trades-result");
  const rows = (name) => result.querySelectorAll(`[data-trade-section="${name}"] tbody tr`).length;
  assert(rows("SOLD") === 20 && rows("HOLD") === 1, `첫 페이지 오류 (${rows("SOLD")}, ${rows("HOLD")})`);
  result.querySelector('[data-trade-section="SOLD"] .pagination-btn[data-page="2"]').click();
  assert(rows("SOLD") === 5 && rows("HOLD") === 1, "둘째 페이지로 넘어가야 함");
  result.querySelectorAll("[data-trade-strategy]")[1].click();
  assert(rows("SOLD") === 20, "전략을 바꾸면 첫 페이지부터 보여야 함");
});

/* ── 누적 평균 수익률 차트 ── */

async function makeYieldWindow({ trades = LEDGER, chartLibrary = true, panel = true, benchmark = [], entryPerformance = null } = {}) {
  const window = makeWindow();
  const charts = [];
  if (panel) {
    window.document.body.insertAdjacentHTML("afterbegin",
      '<div id="overseas-yield-panel" style="display:none"><div id="overseas-yield-chart"></div><p id="overseas-yield-note"></p></div>');
  }
  window.HTMLCanvasElement.prototype.getContext = () => ({});
  if (chartLibrary) {
    window.Chart = class {
      constructor(_ctx, config) { Object.assign(this, config); this.destroyed = false; charts.push(this); }
      destroy() { this.destroyed = true; }
    };
  }
  const state = { trades, benchmark, benchmarkUrls: [], entryPerformance };
  window.fetchWithTimeout = async (url) => {
    if (url.includes("/api/market-mode")) return { ok: true, json: async () => ({ enabled_market_modes: ["overseas_us"] }) };
    if (url.includes("/api/overseas/benchmark")) {
      state.benchmarkUrls.push(url);
      return { ok: true, json: async () => ({ rt_cd: state.benchmark.length ? "0" : "1", msg1: "", data: state.benchmark }) };
    }
    return tradesResponse(LEDGER_SUMMARY, state.trades, state.entryPerformance);
  };
  await window.loadOverseasTrades();
  await new Promise((done) => setTimeout(done, 0));
  const pick = (label) => Array.from(window.document.querySelectorAll("[data-trade-strategy]"))
    .find((el) => el.textContent === label).click();
  return { window, charts, state, pick, panel: window.document.getElementById("overseas-yield-panel") };
}
const utcDay = (y, m, d) => Date.UTC(y, m - 1, d) / 86400000;
const points = (dataset) => JSON.stringify(dataset.data.map(({ x, y }) => [x, y]));

test("수익률 차트는 매도 거래의 누적 평균을 미국 거래일별로 그리고 요약과 같은 값으로 끝난다", async () => {
  const sold = (id, sell_date, return_rate, source = VBO) => tradeRow({ id, source, status: "SOLD", sell_date, return_rate });
  const { charts, panel } = await makeYieldWindow({ trades: [
    sold(3, "2026-08-18 23:00:00", -1, RSI),
    // 한국시간 자정을 넘긴 청산과 새벽 청산은 같은 미국 거래일이다 (토요일 새벽 = 금요일 장).
    sold(1, "2026-08-14 23:40:00", 10),
    sold(2, "2026-08-15 04:50:00", -4),
    LEDGER[2], LEDGER[3],
  ] });
  assert(panel.style.display !== "none", "차트 영역이 보여야 함");
  assert(charts.length === 1, `차트는 하나여야 함 (${charts.length})`);
  const [all, vbo, rsi] = charts[0].data.datasets;
  assert(charts[0].data.datasets.length === 3, "전체와 청산이 있는 전략만 그려야 함");
  assert([all, vbo, rsi].map((d) => d.label).join() === "전체,LarryWilliamsVBO,RSI2Pullback", "계열 이름 오류");
  assert(points(all) === JSON.stringify([[utcDay(2026, 8, 14), 3], [utcDay(2026, 8, 18), 1.67]]), `전체 누적 오류 (${points(all)})`);
  assert(points(vbo) === JSON.stringify([[utcDay(2026, 8, 14), 3]]), `전략 누적 오류 (${points(vbo)})`);
});

test("전략을 고르면 그 전략만 같은 색으로 다시 그리고 이전 차트를 정리한다", async () => {
  const { charts, pick, window } = await makeYieldWindow();
  const color = charts[0].data.datasets.find((d) => d.label === "LarryWilliamsVBO").borderColor;
  pick("LarryWilliamsVBO");
  assert(charts[0].destroyed && charts.length === 2, "이전 차트를 정리하고 새로 그려야 함");
  const { datasets } = charts[1].data;
  assert(datasets.length === 1 && datasets[0].borderColor === color, "고른 전략만 같은 색으로 그려야 함");
  assert(window.currentCharts.length === 1 && window.currentCharts[0] === charts[1], "화면 이동 때 정리되도록 현재 차트만 등록해야 함");
  pick("RSI2Pullback");
  assert(charts.length === 2 && charts[1].destroyed, "청산이 없으면 차트를 그리지 않아야 함");
  assert(window.document.getElementById("overseas-yield-chart").textContent.includes("매도 완료된 거래가 없"), "이유를 안내해야 함");
});

test("차트를 못 그려도 거래 표는 보이고 기록이 없으면 차트 영역을 숨긴다", async () => {
  const noLibrary = await makeYieldWindow({ chartLibrary: false });
  assert(noLibrary.panel.textContent.includes("불러오지 못했습니다"), "차트 실패를 안내해야 함");
  assert(noLibrary.window.document.querySelectorAll("[data-trade-section]").length === 3, "표는 그대로 보여야 함");
  const { charts, state, panel, window } = await makeYieldWindow();
  state.trades = [];
  await window.loadOverseasTrades();
  assert(panel.style.display === "none" && charts[0].destroyed, "기록이 없으면 옛 차트가 남으면 안 됨");
  const noPanel = await makeYieldWindow({ panel: false });
  assert(noPanel.charts.length === 0, "차트 영역이 없는 화면에서는 그리지 않아야 함");
});

const SP500 = [["2026-08-13", 90], ["2026-08-14", 100], ["2026-08-17", 104], ["2026-08-18", 98], ["2026-08-19", 200]];
const YIELD_LEDGER = [
  tradeRow({ id: 1, source: VBO, status: "SOLD", sell_date: "2026-08-14 23:40:00", return_rate: 10 }),
  tradeRow({ id: 2, source: VBO, status: "SOLD", sell_date: "2026-08-19 04:50:00", return_rate: -4 }),
  tradeRow({ id: 3, source: RSI, status: "SOLD", sell_date: "2026-08-17 23:40:00", return_rate: 1 }),
  tradeRow({ id: 4, source: RSI, status: "SOLD", sell_date: "2026-08-19 04:50:00", return_rate: 1 }),
  tradeRow({ id: 5, source: "manual", status: "SOLD", sell_date: "2026-08-17 23:40:00", return_rate: 1 }),
];

test("S&P 500 비교선은 보이는 기간의 첫날을 0%로 맞춰 점선으로 그린다", async () => {
  const { charts, pick, state, window } = await makeYieldWindow({ trades: YIELD_LEDGER, benchmark: SP500 });
  assert(state.benchmarkUrls.join() === "/api/overseas/benchmark?start=2026-08-14", `요청 오류 (${state.benchmarkUrls})`);
  const index = () => charts.at(-1).data.datasets.find((d) => d.label === "S&P 500");
  assert(points(index()) === JSON.stringify([[utcDay(2026, 8, 14), 0], [utcDay(2026, 8, 17), 4], [utcDay(2026, 8, 18), -2]]), `지수 오류 (${points(index())})`);
  assert(index().borderDash?.length, "전략 선과 구분되게 점선이어야 함");
  assert(charts.slice(0, -1).every((c) => c.destroyed), "이전 차트를 정리해야 함");
  const label = charts.at(-1).options.plugins.tooltip.callbacks.label({ dataset: index(), raw: index().data[1] });
  assert(label === "S&P 500 4.00%", `지수 툴팁에 거래 수가 없어야 함 (${label})`);

  pick("RSI2Pullback");
  assert(points(index()) === JSON.stringify([[utcDay(2026, 8, 17), 0], [utcDay(2026, 8, 18), -5.77]]), "전략을 고르면 그 전략의 첫날이 기준이어야 함");
  assert(charts.at(-1).options.plugins.legend.display, "비교선이 있으면 범례를 보여야 함");
  pick("수동");
  assert(!index(), "하루뿐이면 비교선을 그리지 않아야 함");
  assert(window.document.getElementById("overseas-yield-note").textContent === "", "정상일 때 안내가 없어야 함");
});

test("S&P 500 조회가 실패해도 수익률 차트는 그대로 두고 이유를 알린다", async () => {
  const { charts, window } = await makeYieldWindow({ trades: YIELD_LEDGER });
  assert(charts.length === 1 && !charts[0].destroyed, "수익률 차트는 남아야 함");
  assert(window.document.getElementById("overseas-yield-note").textContent.includes("S&P 500"), "비교선이 없는 이유를 알려야 함");
});


/* ── 전략 버전·설정별 성과 분리 ── */
const COHORT_LEDGER = [
  tradeRow({ id: 1, source: RSI, symbol: "OLD", strategy_version: "1", config_hash: "rsi-old",
    status: "SOLD", sell_date: "2026-08-14 23:00:00", return_rate: -4 }),
  tradeRow({ id: 2, source: RSI, symbol: "NEW", strategy_version: "2", config_hash: "rsi-new" }),
  tradeRow({ id: 3, source: VBO, symbol: "WIN", strategy_version: "1", config_hash: "vbo-a",
    status: "SOLD", sell_date: "2026-08-17 23:00:00", return_rate: 3 }),
  tradeRow({ id: 4, source: VBO, symbol: "LOSS", strategy_version: "1", config_hash: "vbo-b",
    status: "SOLD", sell_date: "2026-08-18 23:00:00", return_rate: -7 }),
  tradeRow({ id: 5, source: RSI, symbol: "LEGACY", strategy_version: "", config_hash: "",
    status: "SOLD", sell_date: "2026-08-13 23:00:00", return_rate: 9 }),
];

function pickCohort(window, source, version, hash) {
  const select = window.document.getElementById("overseas-trade-cohort");
  assert(select, "버전·설정 선택이 있어야 함");
  select.value = JSON.stringify([source, version, hash]);
  assert(select.selectedIndex > 0, "선택 가능한 조합이어야 함");
  select.dispatchEvent(new window.Event("change", { bubbles: true }));
}

test("RSI2 v2를 고르면 v1 손실을 섞지 않고 청산 표본 없음으로 표시한다", async () => {
  const { window, result, symbols, pick } = await makeLedgerWindow(COHORT_LEDGER);
  pick("RSI2Pullback");
  assert(result.textContent.includes("합산"), "여러 버전의 합산임을 알려야 함");
  pickCohort(window, RSI, "2", "rsi-new");
  assert(symbols("HOLD") === "NEW" && symbols("SOLD") === "", "v2 거래만 보여야 함");
  const text = result.textContent.replace(/\s+/g, " ");
  assert(text.includes("총 1건 · 청산 0건"), "v2 보유 수량 기준이어야 함");
  assert(text.includes("승률 —") && !text.includes("승률 0%"), "미청산을 승률 0%로 해석하면 안 됨");
  assert(text.includes("청산 기록이 없습니다"), "평가할 표본이 없음을 표시해야 함");
});

test("같은 전략 버전이라도 설정 해시별 성과를 따로 계산한다", async () => {
  const { window, result, symbols, pick } = await makeLedgerWindow(COHORT_LEDGER);
  pick("LarryWilliamsVBO");
  pickCohort(window, VBO, "1", "vbo-a");
  assert(symbols("SOLD") === "WIN", "다른 설정의 손실을 섞으면 안 됨");
  assert(result.textContent.includes("승률 100%") && result.textContent.includes("평균 수익률 3%"),
    "선택한 설정의 성과여야 함");
  pickCohort(window, VBO, "1", "vbo-b");
  assert(symbols("SOLD") === "LOSS", "설정 변경이 거래 표에 적용되어야 함");
  assert(result.textContent.includes("승률 0%") && result.textContent.includes("평균 수익률 -7%"),
    "다른 설정의 수익을 섞으면 안 됨");
});

test("버전·설정이 없는 과거 기록은 알려진 버전과 별도로 고를 수 있다", async () => {
  const { window, result, symbols, pick } = await makeLedgerWindow(COHORT_LEDGER);
  pick("RSI2Pullback");
  pickCohort(window, RSI, "", "");
  assert(symbols("SOLD") === "LEGACY", "과거 기록을 현행 버전으로 추정하면 안 됨");
  assert(result.textContent.includes("미기록"), "버전/설정이 없는 사실을 표시해야 함");
  assert(result.textContent.includes("부분청산"), "청산 행 기준 통계의 한계를 표시해야 함");
});

test("새로고침은 선택한 버전·설정을 유지하고 사라진 조합은 전체로 복귀한다", async () => {
  const { window, state, pick } = await makeLedgerWindow(COHORT_LEDGER);
  const selection = () => window.document.getElementById("overseas-trade-cohort").value;
  pick("LarryWilliamsVBO");
  pickCohort(window, VBO, "1", "vbo-a");
  await window.loadOverseasTrades();
  assert(selection() === JSON.stringify([VBO, "1", "vbo-a"]), "새로고침 후 선택을 유지해야 함");
  state.trades = COHORT_LEDGER.filter((t) => t.config_hash !== "vbo-a");
  await window.loadOverseasTrades();
  assert(selection() === "ALL", "사라진 설정에 고정되어 빈 성과를 보여주면 안 됨");
  pickCohort(window, VBO, "1", "vbo-b");
  pick("RSI2Pullback");
  assert(selection() === "ALL", "전략을 바꾸면 이전 전략의 설정을 초기화해야 함");
});

test("버전·설정 필터는 차트에도 적용하고 전략 색을 유지한다", async () => {
  const { window, charts, pick } = await makeYieldWindow({ trades: COHORT_LEDGER });
  const color = charts.at(-1).data.datasets.find((d) => d.label === "LarryWilliamsVBO").borderColor;
  pick("LarryWilliamsVBO");
  pickCohort(window, VBO, "1", "vbo-a");
  let datasets = charts.at(-1).data.datasets;
  assert(datasets.length === 1 && datasets[0].data.at(-1).y === 3, "차트가 선택한 설정의 요약과 같아야 함");
  assert(datasets[0].borderColor === color, "설정을 바꿔도 전략 색을 유지해야 함");
  pick("RSI2Pullback");
  pickCohort(window, RSI, "2", "rsi-new");
  assert(window.document.getElementById("overseas-yield-chart").textContent.includes("매도 완료된 거래가 없"),
    "청산이 없는 버전에는 이전 차트를 남기면 안 됨");
});

test("전체 전략에서 버전·설정을 고를 때 같은 버전명인 다른 전략을 섞지 않는다", async () => {
  const { window, charts } = await makeYieldWindow({ trades: COHORT_LEDGER });
  pickCohort(window, VBO, "1", "vbo-a");
  const datasets = charts.at(-1).data.datasets;
  assert(datasets.length === 1 && datasets[0].label === "LarryWilliamsVBO", "선택한 전략의 계열만 그려야 함");
  assert(datasets[0].data.at(-1).y === 3, "합산한 동일 계열을 중복으로 그리면 안 됨");
});

test("선택 옵션의 버전과 설정 텍스트는 HTML로 실행되지 않는다", async () => {
  const bad = '<img src=x onerror=alert(1)>';
  const { window, symbols, result } = await makeLedgerWindow([
    tradeRow({ source: RSI, strategy_version: bad, config_hash: 'a"b<c' }),
  ]);
  assert(!result.querySelector("img"), "버전·설정 정보는 HTML로 삽입하면 안 됨");
  pickCohort(window, RSI, bad, 'a"b<c');
  assert(symbols("HOLD") === "AAPL", "특수문자 조합도 정확히 고를 수 있어야 함");
});


/* ── 진입 단위 성과: 서버가 확인한 완료 진입만 차트와 승률에 사용 ── */
const ENTRY_PARTS = [
  tradeRow({ id: 1, entry_id: 1, source: RSI, symbol: "AAPL", strategy_version: "2", config_hash: "entry-a",
    status: "SOLD", qty: 9, buy_price: 100, sell_price: 80, return_rate: -20.45, sell_date: "2026-08-17 23:00:00" }),
  tradeRow({ id: 2, entry_id: 1, source: RSI, symbol: "AAPL", strategy_version: "2", config_hash: "entry-a",
    status: "SOLD", qty: 1, buy_price: 100, sell_price: 120, return_rate: 19.45, sell_date: "2026-08-14 23:00:00" }),
];
const CLOSED_ENTRY = {
  entry_id: 1, source: RSI, symbol: "AAPL", exchange: "NASD", strategy_version: "2", config_hash: "entry-a",
  status: "SOLD", qty: 10, return_rate: -16.46, net_profit: -164.6, sell_date: "2026-08-17 23:00:00",
};

test("분할 청산 행이 두 개여도 완료 진입 하나로 승률과 차트를 계산한다", async () => {
  const { window, charts } = await makeYieldWindow({
    trades: ENTRY_PARTS, entryPerformance: { closed_entries: [CLOSED_ENTRY] },
  });
  const summary = window.document.querySelector("[data-entry-summary]").textContent.replace(/\s+/g, " ");
  assert(summary.includes("총 1건 · 완료 1건") && summary.includes("승률 0%"),
    "한 진입의 이익 분할과 손실 분할을 별도 거래로 세면 안 됨");
  assert(summary.includes("평균 수익률 -16.46%"), "수량·비용을 반영한 진입 수익률이어야 함");
  const all = charts.at(-1).data.datasets.find(d => d.label === "전체");
  assert(points(all) === JSON.stringify([[utcDay(2026, 8, 17), -16.46]]), "최종 청산일에 진입을 한 번만 집계해야 함");
  assert(window.document.querySelector("[data-row-summary]"), "기존 행 통계는 참고용으로 유지해야 함");
});

test("부분 매도 후 보유 잔량이 남으면 완료 승률과 차트에서 제외한다", async () => {
  const trades = [ { ...ENTRY_PARTS[0], status: "HOLD", sell_date: null }, ENTRY_PARTS[1] ];
  const { window } = await makeYieldWindow({ trades, entryPerformance: { closed_entries: [] } });
  const text = window.document.querySelector("[data-entry-summary]").textContent;
  assert(text.includes("완료 0건") && text.includes("승률 —"), "잔량 보유를 완료 거래로 세면 안 됨");
  assert(text.includes("보유 중 1건"), "진입 하나가 보유 중임을 보여야 함");
  assert(window.document.getElementById("overseas-yield-chart").textContent.includes("완료 진입이 없"),
    "확정되지 않은 진입의 이익으로 차트를 그리면 안 됨");
});

test("과거 진입 미연결 행은 참고 통계만 남기고 진입 표본에 섞지 않는다", async () => {
  const { window } = await makeYieldWindow({
    trades: ENTRY_PARTS.map(t => ({ ...t, entry_id: 0 })),
    entryPerformance: { closed_entries: [] },
  });
  const text = window.document.querySelector("[data-entry-summary]").textContent;
  assert(text.includes("완료 0건") && text.includes("미연결 2행 제외"), "과거 분할 관계를 추정하면 안 됨");
  assert(window.document.querySelector('[data-trade-section="SOLD"] tbody').textContent.includes("AAPL"),
    "집계 제외가 과거 거래 삭제가 되어서는 안 됨");
});

test("진입 기준 성과에도 기존 버전·설정 필터를 동일하게 적용한다", async () => {
  const otherPart = { ...ENTRY_PARTS[0], id: 3, entry_id: 3, config_hash: "entry-b" };
  const otherEntry = { ...CLOSED_ENTRY, entry_id: 3, config_hash: "entry-b", return_rate: 3, net_profit: 3 };
  const { window, charts } = await makeYieldWindow({
    trades: [...ENTRY_PARTS, otherPart],
    entryPerformance: { closed_entries: [CLOSED_ENTRY, otherEntry] },
  });
  pickCohort(window, RSI, "2", "entry-a");
  const text = window.document.querySelector("[data-entry-summary]").textContent;
  assert(text.includes("완료 1건") && text.includes("-16.46%"), "다른 설정의 완료 진입을 합산하면 안 됨");
  const datasets = charts.at(-1).data.datasets;
  assert(datasets.length === 1 && datasets[0].data.at(-1).y === -16.46,
    "차트도 선택한 진입 단위 수익률만 그려야 함");
});

test("승률이 높아도 완료 진입의 USD 순손익과 수익계수는 손실을 드러낸다", async () => {
  const entries = [
    { ...CLOSED_ENTRY, entry_id: 1, net_profit: 9.475, return_rate: 9.475 },
    { ...CLOSED_ENTRY, entry_id: 2, net_profit: 9.475, return_rate: 9.475 },
    { ...CLOSED_ENTRY, entry_id: 3, net_profit: -50.375, return_rate: -50.375 },
  ];
  const trades = entries.map(entry => ({ ...ENTRY_PARTS[0], id: entry.entry_id, entry_id: entry.entry_id }));
  const { window } = await makeYieldWindow({ trades, entryPerformance: { closed_entries: entries } });
  const summary = window.document.querySelector("[data-entry-summary]");
  assert(summary.textContent.includes("승률 66.67%"), "승률만 보면 이익으로 오인할 표본이어야 함");
  const profit = summary.querySelector("[data-entry-profit]");
  assert(profit, "진입 기준 USD 손익이 보여야 함");
  assert(profit.textContent.includes("순손익 $-31.43"), "수량·비용을 반영한 총손익이어야 함");
  assert(profit.textContent.includes("진입당 평균손익 $-10.48"), "완료 진입 수로 나누어야 함");
  assert(profit.textContent.includes("수익계수(PF) 0.38"), "순이익 합계를 순손실 절댓값 합계로 나누어야 함");
  assert(summary.textContent.includes("환전·SEC/TAF 비용 미반영"), "commission-only 비용 범위를 밝혀야 함");
});

test("USD 손익과 수익계수는 전략과 버전·설정 필터에 맞춰 다시 집계한다", async () => {
  const entries = [
    { ...CLOSED_ENTRY, net_profit: 10, config_hash: "entry-a" },
    { ...CLOSED_ENTRY, entry_id: 2, net_profit: -20, config_hash: "entry-b" },
    { ...CLOSED_ENTRY, entry_id: 3, source: VBO, net_profit: 100 },
  ];
  const trades = entries.map(entry => ({ ...ENTRY_PARTS[0], ...entry, id: entry.entry_id }));
  const { window, pick } = await makeYieldWindow({ trades, entryPerformance: { closed_entries: entries } });
  const profitText = () => window.document.querySelector("[data-entry-profit]")?.textContent || "";
  assert(profitText().includes("순손익 $90.00") && profitText().includes("수익계수(PF) 5.50"), "전체 완료 진입만 합산해야 함");
  pick("RSI2Pullback");
  assert(profitText().includes("순손익 $-10.00") && profitText().includes("진입당 평균손익 $-5.00")
    && profitText().includes("수익계수(PF) 0.50"), "다른 전략의 이익을 섞으면 안 됨");
  pickCohort(window, RSI, "2", "entry-a");
  assert(profitText().includes("순손익 $10.00") && profitText().includes("— (손실 없음)"), "손실이 없는 설정을 무한대 PF로 표시하면 안 됨");
  pickCohort(window, RSI, "2", "entry-b");
  assert(profitText().includes("순손익 $-20.00") && profitText().includes("수익계수(PF) 0.00"), "손실만 있으면 PF는 실제 0이어야 함");
});

test("완료 진입이 없으면 USD 성과를 0달러 이익으로 표시하지 않는다", async () => {
  const { window } = await makeYieldWindow({
    trades: [{ ...ENTRY_PARTS[0], status: "HOLD" }, ENTRY_PARTS[1]],
    entryPerformance: { closed_entries: [] },
  });
  const text = window.document.querySelector("[data-entry-profit]")?.textContent || "";
  assert(text.includes("순손익 —") && text.includes("진입당 평균손익 —") && text.includes("수익계수(PF) —"),
    "보유 잔량과 미연결 행은 완료 손익 표본에서 제외해야 함");
  assert(!text.includes("$0.00") && !text.includes("Infinity") && !text.includes("NaN"), "빈 표본을 성과로 오해하게 해서는 안 됨");
});

test("본전 진입은 평균손익 0달러이며 손실 없는 PF는 계산하지 않는다", async () => {
  const { window } = await makeYieldWindow({
    trades: ENTRY_PARTS,
    entryPerformance: { closed_entries: [{ ...CLOSED_ENTRY, net_profit: 0, return_rate: 0 }] },
  });
  const text = window.document.querySelector("[data-entry-profit]")?.textContent || "";
  assert(text.includes("순손익 $0.00") && text.includes("진입당 평균손익 $0.00")
    && text.includes("수익계수(PF) — (손실 없음)"), "본전 표본과 빈 표본은 구분해야 함");
});

await run();
