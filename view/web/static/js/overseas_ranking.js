/* view/web/static/js/overseas_ranking.js — 미국 상위 종목 랭킹 (S&P 500 유니버스) */

let _overseasRankRequestSequence = 0;
let _overseasRankCategory = 'rise';
let _overseasRankLimit = 30;
// 서버가 마지막 응답에 실어 준 미국 정규장 진행 여부. 장외·휴장이면 되물어도 같은 값이다.
let _overseasRankMarketOpen = false;

// 시가총액 화면과 같은 5분 주기. 스냅샷은 시총·히트맵과 공유 캐시라 외부 호출을 크게 늘리지 않는다.
const OVERSEAS_RANKING_REFRESH_MS = 5 * 60 * 1000;
let _overseasRankRefreshTimer = null;

const OVERSEAS_RANK_LABELS = {
    rise: '상승률',
    fall: '하락률',
    volume: '거래량',
    trading_value: '거래대금',
};

function _rankNumber(value) {
    if (value === null || value === undefined || value === '') return null;
    const number = Number(value);
    return Number.isFinite(number) ? number : null;
}

function _rankUsdPrice(value) {
    const number = _rankNumber(value);
    if (number === null) return '-';
    return '$' + number.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function _rankUsdAmount(value) {
    const number = _rankNumber(value);
    if (number === null || number <= 0) return '-';
    if (number >= 1e12) return `$${(number / 1e12).toFixed(2)}T`;
    if (number >= 1e9) return `$${(number / 1e9).toFixed(2)}B`;
    if (number >= 1e6) return `$${(number / 1e6).toFixed(2)}M`;
    return _rankUsdPrice(number);
}

function _rankCount(value) {
    const number = _rankNumber(value);
    return number === null ? '-' : Math.trunc(number).toLocaleString();
}

function _rankRate(value) {
    const rate = _rankNumber(value);
    if (rate === null) return { color: '', text: '-' };
    const normalized = Object.is(rate, -0) ? 0 : rate;
    const color = normalized > 0 ? 'text-red' : (normalized < 0 ? 'text-blue' : '');
    const sign = normalized > 0 ? '+' : '';
    return { color, text: `${sign}${normalized.toFixed(2)}%` };
}

function _formatRankUpdatedAt(value) {
    const number = _rankNumber(value);
    if (number === null || number <= 0) return '최신 업데이트: --';
    const date = new Date(number * 1000);
    if (Number.isNaN(date.getTime())) return '최신 업데이트: --';
    return `최신 업데이트: ${date.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul' })} (KST)`;
}

function _renderOverseasRanking(div, data, category) {
    const items = Array.isArray(data.items) ? data.items : [];
    const updatedAt = document.getElementById('overseas-ranking-updated-at');
    if (updatedAt) updatedAt.textContent = _formatRankUpdatedAt(data.updated_at);
    if (!items.length) {
        div.innerHTML = '<p class="empty">조회 결과가 없습니다.</p>';
        return;
    }

    const rows = items.map(item => {
        const row = item && typeof item === 'object' ? item : {};
        const rate = _rankRate(row.change_rate);
        return `
            <tr>
                <td>${escapeHtml(row.rank)}</td>
                <td data-valuation-code="${escapeHtml(row.symbol)}">${overseasStockLink(row.symbol, `<strong>${escapeHtml(row.symbol)}</strong> <span style="color:#888; font-size:0.85rem;">${escapeHtml(row.name)}</span>`)}</td>
                <td>${escapeHtml(row.sector || '-')}</td>
                <td>${_rankUsdPrice(row.price)}</td>
                <td class="${rate.color}">${rate.text}</td>
                <td>${_rankCount(row.volume)}</td>
                <td>${_rankUsdAmount(row.trading_value_usd)}</td>
            </tr>
        `;
    }).join('');

    div.innerHTML = `
        <div class="card">
            <h3>${escapeHtml(OVERSEAS_RANK_LABELS[category] || category)} 상위 ${items.length}종목</h3>
            <table class="data-table">
                <thead><tr><th>순위</th><th>심볼·종목명</th><th>섹터</th><th>현재가</th><th>등락률</th><th>거래량</th><th>거래대금</th></tr></thead>
                <tbody>${rows}</tbody>
            </table>
        </div>
    `;
    if (typeof ValuationBadge !== 'undefined') ValuationBadge.attachToRows(div, 'overseas');
}

// showLoading:false 는 자동 갱신용이다 — 매 주기마다 '로딩 중'으로 비우면 화면이 깜빡인다.
async function loadOverseasRanking(category = _overseasRankCategory, options = {}) {
    const requestSequence = ++_overseasRankRequestSequence;
    const isLatestRequest = () => requestSequence === _overseasRankRequestSequence;
    _overseasRankCategory = category;

    document.querySelectorAll('#section-overseas-ranking .ranking-tab').forEach(button => {
        button.classList.toggle('active', button.dataset.category === category);
    });
    document.querySelectorAll('#section-overseas-ranking .ranking-limit').forEach(button => {
        button.classList.toggle('active', Number(button.dataset.limit) === Number(_overseasRankLimit));
    });

    const div = document.getElementById('overseas-ranking-result');
    if (!div) return;
    if (options.showLoading !== false) showLoading(div, '미국 랭킹 조회 중...');

    try {
        const query = `limit=${encodeURIComponent(_overseasRankLimit)}`;
        const res = await fetchWithTimeout(
            `/api/overseas/ranking/${encodeURIComponent(category)}?${query}`, {}, 30000,
        );
        const { json, error } = await readJsonResponse(res);
        if (!isLatestRequest()) return;

        if (error) {
            showError(div, `미국 랭킹 조회 실패: ${error}`);
            return;
        }
        if (json.rt_cd !== '0') {
            showError(div, `실패: ${json.msg1 || '미국 랭킹 조회에 실패했습니다.'}`);
            return;
        }
        _overseasRankMarketOpen = json.data?.market_open === true;
        _renderOverseasRanking(div, json.data || {}, category);
    } catch (e) {
        console.error('[overseas-ranking] 랭킹 조회 오류', e);
        if (!isLatestRequest()) return;
        showError(div, e.name === 'AbortError'
            ? '요청 시간이 초과되었습니다. 다시 시도해주세요.'
            : '미국 랭킹을 불러오지 못했습니다. 다시 시도해주세요.');
    }
}

function setOverseasRankingLimit(limit) {
    _overseasRankLimit = Number(limit) || 30;
    void loadOverseasRanking(_overseasRankCategory);
}

async function _overseasRankingRefreshTick() {
    // pjax 로 다른 화면에 가 있으면 스스로 멈춘다 (타이머는 문서를 떠나도 계속 돈다).
    if (!document.getElementById('overseas-ranking-result')) {
        _stopOverseasRankingAutoRefresh();
        return;
    }
    // 미국 정규장이 아니면 값이 그대로이니 조회하지 않는다.
    if (document.hidden || !_overseasRankMarketOpen) return;
    await loadOverseasRanking(_overseasRankCategory, { showLoading: false });
}

function _stopOverseasRankingAutoRefresh() {
    if (_overseasRankRefreshTimer === null) return;
    clearInterval(_overseasRankRefreshTimer);
    _overseasRankRefreshTimer = null;
}

function initOverseasRankingPage() {
    void loadOverseasRanking('rise');
    _stopOverseasRankingAutoRefresh();  // pjax 재진입 시 타이머가 겹쳐 걸리지 않게 한다.
    _overseasRankRefreshTimer = setInterval(_overseasRankingRefreshTick, OVERSEAS_RANKING_REFRESH_MS);
}

document.addEventListener('DOMContentLoaded', () => {
    if (window.location.pathname !== '/overseas-ranking') return;
    initOverseasRankingPage();
});

document.addEventListener('pjax:ready', (e) => {
    if (e.detail?.path !== '/overseas-ranking') return;
    initOverseasRankingPage();
});
