/*
 * jsdom 기반 /virtual 보유 종목 표 회귀 테스트.
 *
 * 실행: node run_virtual_dom_tests.mjs  (exit 0 = 전부 통과)
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const VIRTUAL_JS = resolve(import.meta.dirname, "../../view/web/static/js/virtual.js");

function makeWindow() {
  const dom = new JSDOM(
    '<!DOCTYPE html><html><body><div id="section-virtual"><table class="data-table"><tbody id="virtual-hold-body"></tbody></table><table class="data-table"><tbody id="virtual-sold-body"></tbody></table></div></body></html>',
    { url: "http://localhost/virtual", runScripts: "dangerously" },
  );
  const { window } = dom;
  applyCommonStubs(window);
  const script = window.document.createElement("script");
  script.textContent = readFileSync(VIRTUAL_JS, "utf8");
  window.document.body.appendChild(script);
  return window;
}

test("모의매매 보유 종목명 칸에 밸류에이션 배지를 붙인다", async () => {
  const window = makeWindow();
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };
  window.eval(`
    currentVirtualHoldData = [{
      code: "005930", stock_name: "삼성전자", strategy: "VBO",
      buy_price: 60000, current_price: 70000, qty: 1, return_rate: 16.6, buy_date: "2026-12-01 09:00:00",
    }];
    renderVirtualHoldTable();
  `);

  const body = window.document.getElementById("virtual-hold-body");
  const cell = body.querySelector('td[data-valuation-code="005930"]');
  assert(cell && cell.querySelector(".stock-link"), "종목명 칸에 data-valuation-code 가 있어야 함");
  assert(attached.length === 1 && attached[0].el === body && attached[0].market === "domestic",
    "보유 표에 국내 배지를 붙여야 함");
});

test("모의매매 매도 내역 종목명 칸에 밸류에이션 배지를 붙인다", async () => {
  const window = makeWindow();
  const attached = [];
  window.ValuationBadge = { attachToRows: (el, market) => { attached.push({ el, market }); } };
  window.eval(`
    currentVirtualSoldData = [{
      code: "005930", stock_name: "삼성전자", strategy: "VBO",
      buy_price: 60000, sell_price: 70000, qty: 1, return_rate: 16.6,
      buy_date: "2026-12-01 09:00:00", sell_date: "2026-12-05 15:00:00",
    }];
    renderVirtualSoldTable();
  `);

  const body = window.document.getElementById("virtual-sold-body");
  const cell = body.querySelector('td[data-valuation-code="005930"]');
  assert(cell && cell.querySelector(".stock-link"), "종목명 칸에 data-valuation-code 가 있어야 함");
  assert(attached.length === 1 && attached[0].el === body && attached[0].market === "domestic",
    "매도 내역 표에 국내 배지를 붙여야 함");
});

await run();
