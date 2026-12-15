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

const autocompleteScript = readFileSync(new URL('../../view/web/static/js/autocomplete.js', import.meta.url), 'utf8');
const overseasStockScript = readFileSync(new URL('../../view/web/static/js/overseas_stock.js', import.meta.url), 'utf8');

test('미국장 심볼은 해외 라벨 API로 따로 조회하고 국내 캐시와 섞지 않는다', async () => {
    const { window } = new JSDOM('<body></body>', { runScripts: 'outside-only' });
    const urls = [];
    window.fetch = async (url) => {
        urls.push(url);
        return { json: async () => ({ rt_cd: '0', data: { AAPL: { label: 'expensive', industry: 'Information Technology' } } }) };
    };
    const badge = window.eval(script + '\nValuationBadge');
    const labels = await badge.fetchLabels(['AAPL'], 'overseas');
    assert(urls[0] === '/api/overseas/valuation-labels?symbols=AAPL', `해외 API 경로가 아님: ${urls[0]}`);
    assert(labels.AAPL?.industry === 'Information Technology', '해외 라벨을 돌려줘야 함');
    await badge.fetchLabels(['AAPL']);
    assert(urls[1]?.startsWith('/api/valuation-labels?codes='), '국내 조회가 해외 캐시를 재사용하면 안 됨');
    window.close();
});

test('해외 자동완성 결과에 섹터 대비 배지를 붙인다', async () => {
    const { window } = new JSDOM('<body><input id="q"><ul id="list"></ul></body>', { runScripts: 'outside-only' });
    window.fetch = async (url) => ({
        json: async () => ({ rt_cd: '0', data: url.includes('/api/overseas/') ? { AAPL: { label: 'expensive', text: '업종 대비 높음', rule_version: 1 } } : {} }),
    });
    window.eval(script + '\n' + autocompleteScript + `
        StockAutocomplete({ inputId: 'q', listId: 'list', valueKey: 's', onSelect: () => {},
            getInitial: () => [{ s: 'AAPL', n: 'Apple Inc', e: 'NASD' }], searchImpl: _overseasStockSearch,
            formatItem: (s) => s.s + ' — ' + s.n });`);
    // 자동완성 초기화는 DOMContentLoaded 이후라 한 틱 기다린다.
    await new Promise((r) => setTimeout(r, 0));
    const input = window.document.getElementById('q');
    input.value = 'AAP';
    input.dispatchEvent(new window.Event('input'));
    await new Promise((r) => setTimeout(r, 0));
    const button = window.document.querySelector('#list li .valuation-badge');
    assert(button?.textContent === '업종 대비 높음 · v1', '해외 자동완성 항목에 배지가 붙어야 함');
    window.close();
});

test('해외 종목 상세 제목 옆에 배지를 붙인다', async () => {
    const { window } = new JSDOM('<body><div id="r"></div></body>', { runScripts: 'outside-only' });
    window.escapeHtml = (v) => String(v ?? '');
    let requested = null;
    window.fetch = async (url) => {
        requested = url;
        return { json: async () => ({ rt_cd: '0', data: { LLY: { label: 'fair', text: '업종 대비 중간', rule_version: 1 } } }) };
    };
    window.eval(script + '\n' + overseasStockScript + `
        _renderOverseasStockCard(document.getElementById('r'), { symbol: 'LLY', exchange: 'NYSE', price: 1, change_rate: 0 }, 'LLY', 'NYSE');`);
    await new Promise((r) => setTimeout(r, 0));
    await new Promise((r) => setTimeout(r, 0));
    assert(requested === '/api/overseas/valuation-labels?symbols=LLY', `상세 화면이 해외 라벨을 요청하지 않음: ${requested}`);
    const button = window.document.querySelector('#r .stock-title .valuation-badge');
    assert(button?.textContent === '업종 대비 중간 · v1', '상세 제목 옆에 배지가 붙어야 함');
    window.close();
});

test('관심종목 표처럼 코드가 표시된 칸마다 배지를 한 번에 붙인다', async () => {
    const { window } = new JSDOM(`<body><table><tbody id="t">
        <tr><td data-valuation-code="005930"><a>삼성전자</a></td></tr>
        <tr><td data-valuation-code="000660"><a>SK하이닉스</a></td></tr>
    </tbody></table></body>`, { runScripts: 'outside-only' });
    const urls = [];
    window.fetch = async (url) => {
        urls.push(url);
        return { json: async () => ({ rt_cd: '0', data: { '005930': { label: 'cheap', text: '업종 대비 낮음', rule_version: 1 } } }) };
    };
    const badge = window.eval(script + '\nValuationBadge');
    const tbody = window.document.getElementById('t');
    await badge.attachToRows(tbody, 'domestic');
    await badge.attachToRows(tbody, 'domestic');
    assert(urls.length === 1 && urls[0] === '/api/valuation-labels?codes=' + encodeURIComponent('005930,000660'),
        `표의 종목을 한 번의 요청으로 모아 조회해야 함: ${urls.join(' | ')}`);
    const cells = tbody.querySelectorAll('td');
    assert(cells[0].querySelectorAll('.valuation-badge').length === 1, '라벨이 있는 칸에 배지가 하나만 붙어야 함');
    assert(cells[0].querySelector('a .valuation-badge') === null, '배지 클릭이 종목 링크 이동이 되면 안 됨');
    assert(cells[1].querySelector('.valuation-badge') === null, '라벨이 없는 종목은 배지를 붙이지 않아야 함');
    window.close();
});

await run();
