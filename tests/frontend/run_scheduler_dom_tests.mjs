/*
 * jsdom 기반 scheduler.js 회귀 테스트.
 *
 * 미국장 페이지는 일반 StrategyScheduler가 아니라 백그라운드 태스크 상태를 보여준다.
 * 화면이 국내 자동전략 스케줄러처럼 보이면 운영자가 시작/정지 버튼을 눌러도 503만 보게 된다.
 */
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { applyCommonStubs, test, assert, run } from "./harness.mjs";

const SCHEDULER_JS = process.env.SCHEDULER_JS_PATH
  ? resolve(process.env.SCHEDULER_JS_PATH)
  : resolve(import.meta.dirname, "../../view/web/static/js/scheduler.js");

const SCAFFOLD = `
<span id="scheduler-status-badge" class="badge closed">정지</span>
<span id="scheduler-info"></span>
<button id="scheduler-start-btn">전체 시작</button>
<button id="scheduler-stop-btn">전체 정지</button>
<div id="scheduler-strategies"></div>
<div id="scheduler-market-tasks"></div>
<div id="scheduler-us-fx"></div>
<div id="scheduler-history-tabs"></div>
<table><tbody id="scheduler-history-body"></tbody></table>
<div id="scheduler-history-pagination"></div>
`;

function makeWindow() {
  const dom = new JSDOM(`<!DOCTYPE html><html><body>${SCAFFOLD}</body></html>`, {
    url: "http://localhost/overseas-scheduler",
    runScripts: "dangerously",
  });
  const { window } = dom;
  applyCommonStubs(window);
  window.ensureTableInCard = () => {};
  window.Paginator = null;
  window.SCHEDULER_MARKET = "overseas_us";
  window.fetch = async () => ({ ok: true, json: async () => ({}) });
  window.alert = () => {};

  const script = window.document.createElement("script");
  script.textContent = readFileSync(SCHEDULER_JS, "utf8");
  window.document.body.appendChild(script);
  return window;
}

test("미국장 환율 조회 상태와 매수 차단 사유를 표시한다", async () => {
  const window = makeWindow();
  const panel = window.document.getElementById("scheduler-us-fx");
  window.renderUsFx({ state: "ready", rate: 1340.9, source: "buying_power", age_seconds: 6 });
  assert(panel.textContent.includes("1340.90원") && panel.textContent.includes("KIS 매수가능금액"), panel.textContent);
  window.renderUsFx({ state: "unavailable", last_error: "USD 환율 누락" });
  assert(panel.textContent.includes("신규 매수 차단") && panel.textContent.includes("USD 환율 누락"), panel.textContent);
});

test("미국장 태스크 기반 스케줄러는 시작/정지 버튼을 숨기고 잠금 상태를 설명한다", async () => {
  const window = makeWindow();

  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다. 실주문 자동매매는 잠금 상태입니다.",
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday",
      display_name: "미국장 장중 전략",
      market: "overseas_us",
      market_label: "미국장",
      mode: "paper",
      live_trading: false,
      state: "running",
      running: true,
      progress: { watch_count: 3 },
    }],
  });

  const text = window.document.body.textContent;
  assert(text.includes("태스크 기반"), `태스크 기반 표면임을 보여줘야 함 (실제 "${text}")`);
  assert(text.includes("실주문 자동매매는 잠금"), `자동주문 잠금 안내가 있어야 함 (실제 "${text}")`);
  assert(window.document.getElementById("scheduler-start-btn").style.display === "none",
    "StrategyScheduler가 없으면 전체 시작 버튼을 숨겨야 함");
  assert(window.document.getElementById("scheduler-stop-btn").style.display === "none",
    "StrategyScheduler가 없으면 전체 정지 버튼을 숨겨야 함");
});

test("한국장 일반 스케줄러는 기존 제어 버튼을 유지한다", async () => {
  const window = makeWindow();
  window.SCHEDULER_MARKET = "domestic";

  window.renderSchedulerStatus({
    market: "domestic",
    market_label: "한국장",
    running: true,
    has_scheduler: true,
    scheduler_kind: "strategy_scheduler",
    can_control_scheduler: true,
    strategies: [{ name: "LarryWilliamsVBO", display_name: "VBO", current_holds: 0, max_positions: 3, holdings: [] }],
    market_tasks: [],
  });

  assert(window.document.getElementById("scheduler-start-btn").style.display === "",
    "한국장 StrategyScheduler는 시작 버튼을 유지해야 함");
  assert(window.document.getElementById("scheduler-stop-btn").style.display === "",
    "한국장 StrategyScheduler는 정지 버튼을 유지해야 함");
});

test("미국장 후보 준비 중에는 진행 수와 신호가 없는 이유를 보여준다", async () => {
  const window = makeWindow();
  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다. 실주문 자동매매는 잠금 상태입니다.",
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday",
      display_name: "미국장 장중 전략",
      market: "overseas_us",
      state: "running",
      running: true,
      armed: true,
      live_trading: false,
      progress: {
        phase: "preparing", prepared_strategies: 3, total_strategies: 7,
        preparing_strategy: "RSI2Pullback_overseas_intraday",
      },
    }],
  });
  window.renderSchedulerHistory([]);

  const card = window.document.getElementById("scheduler-market-tasks").textContent;
  const history = window.document.getElementById("scheduler-history-body").textContent;
  assert(card.includes("전략 준비 중"), `준비 단계를 카드에 표시해야 함 (실제 "${card}")`);
  assert(card.includes("3/7"), `준비 진행 수를 표시해야 함 (실제 "${card}")`);
  assert(history.includes("후보를 준비 중"), `빈 이력의 이유를 설명해야 함 (실제 "${history}")`);
});

test("미국장 감시 중 신호가 없으면 매매 조건 미충족을 설명한다", async () => {
  const window = makeWindow();
  window.renderSchedulerStatus({
    market: "overseas_us",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday", state: "idle", running: false, armed: true,
      live_trading: false, progress: { phase: "polling", watch_count: 23 },
    }],
  });
  window.renderSchedulerHistory([]);

  const history = window.document.getElementById("scheduler-history-body").textContent;
  assert(history.includes("23개 종목"), `감시 종목 수를 설명해야 함 (실제 "${history}")`);
  assert(history.includes("매매 조건"), `신호 없음과 정지를 구분해야 함 (실제 "${history}")`);
});

test("장중 태스크가 idle 이어도 마지막 폴링 패스의 사유를 보여준다", async () => {
  const window = makeWindow();

  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다.",
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday",
      display_name: "미국장 장중 전략",
      market: "overseas_us",
      market_label: "미국장",
      mode: "paper",
      live_trading: false,
      state: "idle",
      running: false,
      progress: {
        watch_count: 0,
        phase: "polling",
        phase_detail: "감시 종목이 0개입니다 — 후보 조회 실패이거나 당일 셋업 조건을 만족한 종목이 없습니다.",
      },
    }],
  });

  const text = window.document.body.textContent;
  assert(text.includes("감시 0개"), `감시 종목 수를 보여줘야 함 (실제 "${text}")`);
  assert(text.includes("감시 종목이 0개입니다"),
    `idle 사유(phase_detail)를 보여줘야 함 (실제 "${text}")`);
});

test("가동 중인 태스크는 idle 이어도 '정지'/'0개 실행'으로 보이지 않는다", async () => {
  const window = makeWindow();

  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다.",
    strategies: [],
    market_tasks: [
      {
        name: "overseas_intraday",
        display_name: "미국장 장중 전략",
        market: "overseas_us",
        market_label: "미국장",
        mode: "paper",
        live_trading: false,
        state: "idle",
        running: false,
        armed: true,
        progress: { watch_count: 0, phase: "closed", phase_detail: "주말 — 미국장 휴장입니다." },
      },
      {
        name: "overseas_dryrun",
        display_name: "미국장 마감 후 Dry-run",
        market: "overseas_us",
        market_label: "미국장",
        mode: "dry-run",
        live_trading: false,
        state: "idle",
        running: false,
        armed: true,
        progress: { phase_detail: "16:30 ET 하루 1회 실행 — 아직 실행 이력이 없습니다." },
      },
    ],
  });

  const text = window.document.body.textContent;
  const badge = window.document.getElementById("scheduler-status-badge");
  assert(badge.textContent === "태스크 정상 가동",
    `가동 중인 태스크가 있으면 '정지'가 아니어야 함 (실제 "${badge.textContent}")`);
  assert(text.includes("2/2 정상 가동"), `가동 수를 세어 보여줘야 함 (실제 "${text}")`);
  assert(text.includes("정상 가동"), `카드 배지가 미기동과 구분돼야 함 (실제 "${text}")`);
  assert(text.includes("주말 — 미국장 휴장입니다."), `주말 사유를 보여줘야 함 (실제 "${text}")`);
  assert(text.includes("16:30 ET 하루 1회 실행"), `dry-run 트리거 시각을 보여줘야 함 (실제 "${text}")`);
});

test("섹션 헤더 배지도 가동 중인 태스크를 '정지'로 표시하지 않는다", async () => {
  const window = makeWindow();

  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다.",
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday",
      display_name: "미국장 장중 전략",
      market: "overseas_us",
      market_label: "미국장",
      mode: "paper",
      live_trading: false,
      state: "idle",
      running: false,
      armed: true,
      progress: { watch_count: 10, phase: "polling", phase_detail: "감시 10개 종목을 폴링 중입니다." },
    }],
  });

  const sectionBadge = window.document
    .getElementById("scheduler-strategies").querySelector(".badge");
  assert(sectionBadge.textContent === "태스크 정상 가동",
    `섹션 헤더도 상단 배지와 같은 판정이어야 함 (실제 "${sectionBadge.textContent}")`);
});

test("가동 태스크가 없는 태스크 기반 시장 섹션은 '정지'를 유지한다", async () => {
  const window = makeWindow();

  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다.",
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday",
      display_name: "미국장 장중 전략",
      market: "overseas_us",
      market_label: "미국장",
      mode: "paper",
      live_trading: false,
      state: "idle",
      running: false,
      armed: false,
      progress: { phase_detail: "아직 실행되지 않았습니다." },
    }],
  });

  const sectionBadge = window.document
    .getElementById("scheduler-strategies").querySelector(".badge");
  assert(sectionBadge.textContent === "정지",
    `가동 태스크가 없으면 섹션도 정지여야 함 (실제 "${sectionBadge.textContent}")`);
});

test("기동되지 않은 태스크는 '미기동'으로 구분한다", async () => {
  const window = makeWindow();

  window.renderSchedulerStatus({
    market: "overseas_us",
    market_label: "미국장",
    running: false,
    has_scheduler: false,
    scheduler_kind: "market_tasks",
    can_control_scheduler: false,
    status_note: "미국장은 백그라운드 전략 태스크 상태만 표시합니다.",
    strategies: [],
    market_tasks: [{
      name: "overseas_intraday",
      display_name: "미국장 장중 전략",
      market: "overseas_us",
      market_label: "미국장",
      mode: "paper",
      live_trading: false,
      state: "idle",
      running: false,
      armed: false,
      progress: { phase_detail: "아직 실행되지 않았습니다." },
    }],
  });

  const text = window.document.body.textContent;
  const badge = window.document.getElementById("scheduler-status-badge");
  assert(text.includes("미기동"), `미기동 배지를 보여줘야 함 (실제 "${text}")`);
  assert(text.includes("0/1 미기동"), `미기동 수를 보여줘야 함 (실제 "${text}")`);
  assert(badge.textContent === "정지", `가동 태스크가 없으면 정지여야 함 (실제 "${badge.textContent}")`);
});

await run();
