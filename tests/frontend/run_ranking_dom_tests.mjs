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

function makeWindow() {
  const dom = new JSDOM(
    '<!DOCTYPE html><html><body><div id="ranking-result"></div></body></html>',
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
    const cell = div.querySelector('td[data-valuation-code="005930"]');
    assert(cell && cell.querySelector(".stock-link"), "종목명 칸에 data-valuation-code 가 있어야 함");
    assert(attached.length === 1 && attached[0].el === div && attached[0].market === "domestic",
      "그린 표에 국내 배지를 붙여야 함");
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

await run();
