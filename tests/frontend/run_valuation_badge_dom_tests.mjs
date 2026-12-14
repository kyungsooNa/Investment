import { readFileSync } from 'node:fs';
import { JSDOM } from 'jsdom';
import { assert, run, test } from './harness.mjs';

const script = readFileSync(new URL('../../view/web/static/js/valuation_badge.js', import.meta.url), 'utf8');

test('버전 배지에서 동일한 판정 근거를 마우스와 버튼으로 확인한다', () => {
    const { window } = new JSDOM('<body><ul><li id="result"></li></ul></body>', { runScripts: 'outside-only' });
    const badge = window.eval(script + '\nValuationBadge.create({ label: "cheap", text: "업종 대비 낮음", rule_version: 1, industry: "반도체와반도체장비", metric_basis: "PER", per: 10, industry_per_median: 20, pbr: 3, industry_pbr_median: 2, peer_count: 8, trade_date: "20261214" })');
    const result = window.document.getElementById('result');
    result.append(badge);
    const button = badge.querySelector('button');
    assert(button?.textContent === '업종 대비 낮음 · v1', '배지가 API의 판정 버전을 표시해야 함');
    assert(button.title.includes('50% 낮음') && button.title.includes('비교 종목 8개') &&
        button.title.includes('2026-12-14') && button.title.includes('이익이 급증'), '마우스 오버 근거가 빠짐');
    const details = window.document.getElementById(button.getAttribute('popovertarget'));
    assert(details?.hasAttribute('popover') && details.textContent === button.title, '버튼에도 같은 근거가 연결되어야 함');
    let selected = false;
    result.addEventListener('click', () => { selected = true; });
    button.click();
    assert(!selected, '근거 버튼 클릭으로 자동완성 종목을 선택하면 안 됨');
    window.close();
});

test('오래 열린 화면에서도 다음 조회에 최신 판정 근거를 가져온다', async () => {
    const { window } = new JSDOM('<body></body>', { runScripts: 'outside-only' });
    let now = 0;
    let requests = 0;
    window.Date.now = () => now;
    window.fetch = async () => {
        const trade_date = ++requests === 1 ? '20261214' : '20261215';
        return { json: async () => ({ rt_cd: '0', data: { '005930': { trade_date } } }) };
    };
    const badge = window.eval(script + '\nValuationBadge');
    assert((await badge.fetchLabels(['005930']))['005930'].trade_date === '20261214', '첫 조회가 저장되어야 함');
    now = 60_000;
    await badge.fetchLabels(['005930']);
    assert(requests === 1, '짧은 간격으로 재검색하면 기존 라벨을 재사용해야 함');
    now = 600_000;
    assert((await badge.fetchLabels(['005930']))['005930'].trade_date === '20261215', '오래된 기준일을 계속 표시하면 안 됨');
    window.close();
});

await run();
