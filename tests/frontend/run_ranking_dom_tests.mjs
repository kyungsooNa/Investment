/*
 * jsdom 기반 /ranking AI 분석 오류 표시 회귀 테스트.
 *
 * 실행: node run_ranking_dom_tests.mjs  (exit 0 = 전부 통과)
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const RANKING_JS = resolve(
  import.meta.dirname,
  "../../view/web/static/js/ranking.js",
);
const TEMPLATE = readFileSync(resolve(import.meta.dirname, "../../view/web/templates/ranking.html"), "utf8");
const SCAFFOLD = TEMPLATE.match(/{% block content %}([\s\S]*?){% endblock %}/)[1];

function makeWindow() {
  const dom = new JSDOM(
    `<!DOCTYPE html><html><body>${SCAFFOLD}</body></html>`,
    { url: "http://localhost/ranking", runScripts: "dangerously" },
  );
  const { window } = dom;
  applyCommonStubs(window);
  window.fetchWithTimeout = async () => ({
    ok: false,
    status: 429,
    json: async () => ({
      detail: "AI 일반 분석 일일 한도(80회)에 도달했습니다. 공시 요약용 20회는 보호됩니다.",
    }),
  });

  const script = window.document.createElement("script");
  script.textContent = readFileSync(RANKING_JS, "utf8");
  window.document.body.appendChild(script);
  window.eval(`
    _rankingCurrentCategory = "volume";
    _rankingData = [{
      data_rank: "1",
      stck_shrn_iscd: "005930",
      hts_kor_isnm: "삼성전자",
      stck_prpr: "70000",
      prdy_ctrt: "1.2",
      acml_vol: "1000000"
    }];
  `);
  return window;
}

test("AI 일일 한도 429의 detail을 랭킹 화면에 표시한다", async () => {
  const window = makeWindow();

  await window.runRankingAIAnalysis();

  const text = window.document.getElementById("ranking-result").textContent;
  assert(text.includes("일일 한도(80회)"), "일일 한도 메시지가 표시되지 않음");
  assert(text.includes("공시 요약용 20회"), "공시 예약량 안내가 표시되지 않음");
});

test("국내장 랭킹의 모든 기존 탭과 필터를 유지한다", () => {
  const { document } = makeWindow();
  const card = document.querySelector(".domestic-ranking-card");
  assert(card && card.classList.contains("card"), "기존 조회 카드에 랭킹 스타일을 적용해야 함");
  const categories = Array.from(card.querySelectorAll("[data-cat]"), button => button.dataset.cat);
  assert(categories.join(",") === "rise,fall,volume,trading_value,minervini_stage2,newhigh,theme_leaders,investor_period,ytd,net_buy,net_sell", "기존 탭 배치가 달라짐");
  assert(card.querySelector('[data-market="NXT"]').disabled, "NXT 준비 중 상태를 유지해야 함");
  for (const id of ["ytd-market-row", "investor-type-row", "period-investor-row"]) {
    assert(card.querySelector(`#${id}`), `누락된 필터 ${id}`);
  }
  assert(card.nextElementSibling.id === "ranking-result", "조회 카드와 결과 배치를 유지해야 함");
  assert(document.getElementById("ranking-pagination"), "기존 페이지네이션이 있어야 함");
});

test("거래대금 랭킹은 기존 열과 데이터에 페이지 내 상대 막대를 표시한다", () => {
  const window = makeWindow();
  window.eval(`
    _rankingCurrentCategory = "trading_value";
    _rankingData = [
      { data_rank: "1", stck_shrn_iscd: "005930", hts_kor_isnm: "삼성전자", stck_prpr: "70000", prdy_ctrt: "1.2", acml_tr_pbmn: "100000000" },
      { data_rank: "2", stck_shrn_iscd: "000660", hts_kor_isnm: "SK하이닉스", stck_prpr: "190000", prdy_ctrt: "-2.5", acml_tr_pbmn: "200000000" },
      { data_rank: "3", stck_shrn_iscd: "005380", hts_kor_isnm: "현대차", acml_tr_pbmn: "0" },
      { data_rank: "4", stck_shrn_iscd: "035420", hts_kor_isnm: "NAVER", acml_tr_pbmn: "900000000" }
    ];
  `);
  window.Paginator = { reset: () => {}, paginate: (key, data, target) => {
    assert(key === "ranking" && target === "ranking-pagination", "기존 페이지네이션 계약이 달라짐");
    return data.slice(0, 3);
  }};
  window.renderRankingTable();
  const result = window.document.getElementById("ranking-result");
  const headers = Array.from(result.querySelectorAll("th"), th => th.textContent.trim());
  assert(headers.join(",") === "순위,종목명,당일 차트,현재가,등락률,거래대금", "종목명 옆 차트 열과 기존 열이 있어야 함");
  assert(result.querySelectorAll("tbody tr").length === 3, "페이지네이션 결과를 유지해야 함");
  const widths = Array.from(result.querySelectorAll(".ranking-value-bar"), bar => bar.style.width);
  assert(widths.join(",") === "50%,100%", `최대 거래대금 대비 막대 비율 오류 (${widths})`);
  assert(result.textContent.includes("1억") && result.textContent.includes("2억"), "거래대금 원래 표기를 유지해야 함");
  assert(result.querySelector(".text-blue").textContent === "-2.5%", "하락률 색이 유지되어야 함");
  assert(result.querySelector('a.stock-link[href="/stock?code=005930"]'), "현재가 링크가 유지되어야 함");
  assert(result.querySelector(".table-container .domestic-ranking-table"), "기존 표를 화면 너비에 맞춰 표시해야 함");
  window.sortRanking("tr_pbmn");
  assert(result.querySelector("th.sortable.sort-asc"), "기존 정렬 상태를 유지해야 함");
});

test("신고가 랭킹의 거래대금 원본 필드와 보조 열을 유지한다", () => {
  const window = makeWindow();
  window.eval(`
    _rankingCurrentCategory = "newhigh";
    _rankingData = [
      { data_rank: "1", name: "A", trading_value: 100000000, acml_tr_pbmn: 900000000 },
      { data_rank: "2", name: "B", acml_tr_pbmn: 200000000 }
    ];
  `);
  window.renderRankingTable();
  const result = window.document.getElementById("ranking-result");
  assert(result.querySelectorAll("th").length === 10, "신고가 랭킹 기존 열을 유지해야 함");
  const widths = Array.from(result.querySelectorAll(".ranking-value-bar"), bar => bar.style.width);
  assert(widths.join(",") === "50%,100%", `신고가 거래대금 필드 우선순위 오류 (${widths})`);
});

test("거래량 랭킹에는 기존 거래량 열을 유지한다", () => {
  const window = makeWindow();
  window.renderRankingTable();
  const result = window.document.getElementById("ranking-result");
  assert(result.querySelector("th:last-child").textContent === "거래량", "거래량 열이 유지되어야 함");
  assert(result.querySelector("tbody td:last-child").textContent === "1,000,000", "거래량 데이터가 유지되어야 함");
  assert(!result.querySelector(".ranking-value-bar"), "거래량을 거래대금처럼 표시하면 안 됨");
});

test("기간수급 수집 중에는 진행률 퍼센트를 표시한다", async () => {
  const dom = new JSDOM(
    '<!DOCTYPE html><html><body><div id="ranking-result"></div></body></html>',
    { url: "http://localhost/ranking", runScripts: "dangerously" },
  );
  const { window } = dom;
  applyCommonStubs(window);
  window.fetchWithTimeout = async () => ({
    ok: true,
    status: 200,
    json: async () => ({
      rt_cd: "0",
      msg1: "최근 3거래일 기간수급 수집 중입니다. 완료되면 자동 갱신됩니다.",
      data: [],
    }),
  });
  window.fetch = async () => ({
    ok: true,
    status: 200,
    json: async () => ({
      running: true,
      processed: 800,
      total: 2800,
      collected: 310,
      elapsed: 190.5,
    }),
  });

  const script = window.document.createElement("script");
  script.textContent = readFileSync(RANKING_JS, "utf8");
  window.document.body.appendChild(script);

  await window.loadPeriodInvestorRanking();
  window.eval("clearTimeout(_rankingPollTimer); _rankingCurrentCategory = null;");

  const text = window.document.getElementById("ranking-result").textContent;
  assert(text.includes("800/2800"), `진행 종목수가 표시되지 않음: ${text}`);
  assert(text.includes("28.6%"), `진행률 퍼센트가 표시되지 않음: ${text}`);
  assert(text.includes("집계: 310"), `집계 건수가 표시되지 않음: ${text}`);
});

function stubBadge(window) {
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };
  return attached;
}

for (const [category, extra] of [
  ["volume", {}],
  ["investor_period", { industry: "반도체" }],
  ["ytd", { name: "삼성전자", ytd_return_rate: "10", base_price: "60000", current_price: "70000" }],
]) {
  test(`랭킹 표(${category}) 종목명 칸에 밸류에이션 배지를 붙인다`, async () => {
    const window = makeWindow();
    const attached = stubBadge(window);
    window.__extra = extra;
    window.eval(`_rankingCurrentCategory = "${category}"; Object.assign(_rankingData[0], window.__extra); renderRankingTable();`);

    const div = window.document.getElementById("ranking-result");
    const cell = div.querySelector('.table-container .domestic-ranking-table td[data-valuation-code="005930"]');
    assert(cell && cell.querySelector(".stock-link"), "종목명 칸에 data-valuation-code 가 있어야 함");
    assert(attached.length === 1 && attached[0].el === div && attached[0].market === "domestic",
      "그린 표에 국내 배지를 붙여야 함");
  });

  test(`랭킹 표(${category}) 종목명 바로 옆에 당일 차트 칸을 둔다`, () => {
    const window = makeWindow();
    const calls = [];
    window.Sparkline = { attachToRows: (el, market) => calls.push({ el, market }) };
    window.__extra = extra;
    window.eval(`_rankingCurrentCategory = "${category}"; Object.assign(_rankingData[0], window.__extra); renderRankingTable();`);

    const div = window.document.getElementById("ranking-result");
    const name = div.querySelector('td[data-valuation-code="005930"]');
    assert(name.nextElementSibling.dataset.sparklineCode === "005930", "종목명 바로 오른쪽이 차트 칸이어야 함");
    const headers = Array.from(div.querySelectorAll("th"));
    assert(headers[name.nextElementSibling.cellIndex].textContent === "당일 차트", "머리글과 칸 위치가 같아야 함");
    assert(headers.length === name.parentElement.children.length, "머리글과 칸 수가 같아야 함");
    assert(calls.length === 1 && calls[0].el === div && calls[0].market === "domestic", "국내 차트를 붙여야 함");
  });
}

test("테마 주도주 종목에 밸류에이션 배지를 붙인다", async () => {
  const window = makeWindow();
  const attached = stubBadge(window);
  window.renderThemeLeaders([{ normalized_name: "반도체", leaders: [{ code: "005930", name: "삼성전자", current_price: "70000", change_rate: "1.2" }] }], "");

  const div = window.document.getElementById("ranking-result");
  const holder = div.querySelector('[data-valuation-code="005930"]');
  assert(holder && holder.querySelector(".stock-link"), "주도주 종목명에 data-valuation-code 가 있어야 함");
  assert(attached.length === 1 && attached[0].el === div && attached[0].market === "domestic",
    "주도주 목록에 국내 배지를 붙여야 함");
});

/* ── 5분 자동 갱신 (국내 정규장에만) ── */

const SAMSUNG = { data_rank: "1", stck_shrn_iscd: "005930", hts_kor_isnm: "삼성전자", stck_prpr: "70000", prdy_ctrt: "1.2", acml_vol: "1000000" };
const HYNIX = { ...SAMSUNG, stck_shrn_iscd: "000660", hts_kor_isnm: "SK하이닉스", stck_prpr: "190000" };

/** 자동 갱신 타이머를 가로채고, 첫 표까지 그린 창을 돌려준다. */
function makeTimedWindow(category = "volume") {
  const window = makeWindow();
  const state = { open: true, ranking: { rt_cd: "0", data: [HYNIX] }, urls: [], intervals: [], cleared: [], charts: 0 };
  Object.defineProperty(window.document, "hidden", { value: false, configurable: true });
  window.setInterval = (fn, ms) => { state.intervals.push({ fn, ms }); return state.intervals.length; };
  window.clearInterval = (id) => { state.cleared.push(id); };
  window.Sparkline = { attachToRows: () => { state.charts += 1; } };
  window.fetchWithTimeout = async (url) => {
    state.urls.push(url);
    const body = url === "/api/status" ? { market_open: state.open } : await state.ranking;
    return { ok: true, status: 200, json: async () => body };
  };
  window.eval(`_rankingCurrentCategory = "${category}"; renderRankingTable();`);
  window.startRankingAutoRefresh();
  state.charts = 0;
  state.tick = () => state.intervals.at(-1).fn();
  state.result = window.document.getElementById("ranking-result");
  return { window, state };
}

test("랭킹 화면은 5분 타이머를 하나만 걸고 화면을 열 때 시작한다", () => {
  const { window, state } = makeTimedWindow();
  assert(state.intervals.length === 1 && state.intervals[0].ms === 300000, "5분 타이머가 있어야 함");
  window.startRankingAutoRefresh();
  assert(state.cleared.includes(1), "다시 들어오면 이전 타이머를 지워야 함");
  assert(TEMPLATE.includes("startRankingAutoRefresh();"), "화면을 열 때 타이머를 시작해야 함");
});

for (const category of ["rise", "fall", "volume", "trading_value"]) {
  test(`장중이면 ${category} 표와 차트를 로딩 표시 없이 함께 갱신한다`, async () => {
    const { window, state } = makeTimedWindow(category);
    let skeleton = false;
    window._showRankingSkeleton = () => { skeleton = true; };
    await state.tick();
    assert(state.urls.join(",") === `/api/status,/api/ranking/${category}`, `조회 주소 오류 (${state.urls})`);
    assert(state.result.textContent.includes("SK하이닉스"), "새 표가 보여야 함");
    assert(state.charts === 1, "차트도 다시 받아야 함");
    assert(!skeleton, "자동 갱신으로 화면이 깜빡이면 안 됨");
  });
}

test("자동 갱신은 정렬·페이지·가로 스크롤·AI 분석 결과를 유지한다", async () => {
  const { window, state } = makeTimedWindow();
  window.eval(`_rankingSortState = { key: "price", dir: "desc" };
    _rankingAIAnalysisState = { loading: false, result: { analysis: "분석내용" }, error: null }; renderRankingTable();`);
  let reset = false;
  window.Paginator = { reset: () => { reset = true; }, paginate: (key, data) => data };
  state.result.querySelector(".table-container").scrollLeft = 120;
  await state.tick();
  assert(!reset, "보던 페이지를 유지해야 함");
  assert(state.result.querySelector("th.sort-desc").textContent === "현재가", "정렬을 유지해야 함");
  assert(state.result.textContent.includes("분석내용"), "AI 분석 결과를 유지해야 함");
  assert(state.result.querySelector(".table-container").scrollLeft === 120, "가로 스크롤을 유지해야 함");
});

for (const category of ["investor_period", "investor_buy", "newhigh", "minervini_stage2", "ytd"]) {
  test(`마감 후 집계하는 ${category} 탭은 장중에 차트만 갱신한다`, async () => {
    const { state } = makeTimedWindow(category);
    await state.tick();
    assert(state.urls.join(",") === "/api/status", "표를 다시 조회할 필요가 없음");
    assert(state.charts === 1, "차트는 갱신해야 함");
  });
}

test("장외에는 갱신하지 않고 개장하면 갱신한다", async () => {
  const { state } = makeTimedWindow();
  state.open = false;
  await state.tick();
  assert(state.urls.join(",") === "/api/status" && state.charts === 0, "장외에는 표와 차트를 조회하면 안 됨");
  state.open = true;
  await state.tick();
  assert(state.result.textContent.includes("SK하이닉스"), "개장 후 갱신되어야 함");
});

test("숨은 탭과 자체 갱신하는 테마 탭은 건너뛴다", async () => {
  const { window, state } = makeTimedWindow();
  window.eval('_rankingCurrentCategory = "theme_leaders"');
  await state.tick();
  window.eval('_rankingCurrentCategory = "volume"');
  Object.defineProperty(window.document, "hidden", { value: true, configurable: true });
  await state.tick();
  assert(state.urls.length === 0, "조회하면 안 됨");
});

test("다른 화면으로 이동하면 자동 갱신 타이머를 멈춘다", async () => {
  const { state } = makeTimedWindow();
  state.result.remove();
  await state.tick();
  assert(state.urls.length === 0 && state.cleared.includes(1), "타이머를 멈춰야 함");
});

test("자동 갱신이 실패하거나 비어 있으면 기존 표를 유지한다", async () => {
  const { state } = makeTimedWindow();
  for (const ranking of [{ rt_cd: "1", msg1: "실패" }, { rt_cd: "0", data: [] }]) {
    state.ranking = ranking;
    await state.tick();
    assert(state.result.textContent.includes("삼성전자"), "기존 표를 유지해야 함");
  }
  state.ranking = Promise.reject(new Error("network"));
  await state.tick();
  assert(state.result.textContent.includes("삼성전자"), "통신 오류에도 기존 표를 유지해야 함");
});

test("자동 갱신 중 탭을 바꾸면 늦게 온 응답을 버린다", async () => {
  const { window, state } = makeTimedWindow();
  let release;
  state.ranking = new Promise((done) => { release = done; });
  const pending = state.tick();
  await new Promise((done) => setTimeout(done, 0));
  window.eval('_rankingCurrentCategory = "rise"');
  release({ rt_cd: "0", data: [HYNIX] });
  await pending;
  assert(!state.result.textContent.includes("SK하이닉스"), "이전 탭의 응답을 그리면 안 됨");
});

await run();
