/*
 * jsdom 기반 국내 계좌 잔고(/balance) 회귀 테스트.
 *
 * 실행: node run_balance_dom_tests.mjs
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const BALANCE_JS = resolve(import.meta.dirname, "../../view/web/static/js/balance.js");

function makeWindow() {
  const dom = new JSDOM('<!DOCTYPE html><html><body><div id="balance-result"></div></body></html>', {
    url: "http://localhost/balance-test",
    runScripts: "outside-only",
  });
  const { window } = dom;
  applyCommonStubs(window);
  window.eval(readFileSync(BALANCE_JS, "utf8"));
  return window;
}

test("보유 종목명 칸에 업종 대비 밸류에이션 배지를 요청한다", async () => {
  const window = makeWindow();
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };
  window.fetchWithTimeout = async () => ({
    json: async () => ({
      rt_cd: "0",
      data: {
        output1: [{ pdno: "005930", prdt_name: "삼성전자", hldg_qty: "3", pchs_avg_pric: "70000", prpr: "71000", evlu_pfls_rt: "1.4" }],
        output2: [{}],
      },
      account_info: { number: "1234", type: "모의투자" },
    }),
  });

  await window.loadBalance("KRX");

  const result = window.document.getElementById("balance-result");
  const cell = result.querySelector('td[data-valuation-code="005930"]');
  assert(cell && cell.textContent.includes("삼성전자"), "종목 칸에 종목코드 표시가 있어야 함");
  assert(attached.length === 1 && attached[0].el === result && attached[0].market === "domestic",
    "그린 잔고 표에 국내 배지를 붙여야 함");
});

await run();
