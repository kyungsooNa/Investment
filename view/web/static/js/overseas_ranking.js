/* view/web/static/js/overseas_ranking.js — 미국 상위 종목 랭킹 (S&P 500 유니버스) */

const OVERSEAS_RANKING_SUMMARY_LIMIT = 10;
const OVERSEAS_RANKING_DEFAULT_CATEGORY = 'trading_value';
let _overseasRankRequestSequence = 0;
let _overseasRankRequestPending = false;
let _overseasRankCategory = OVERSEAS_RANKING_DEFAULT_CATEGORY;
let _overseasRankLimit = OVERSEAS_RANKING_SUMMARY_LIMIT;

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

function _renderOverseasRanking(div, data, category, compact) {
    const items = Array.isArray(data.items) ? data.items.filter(item => item && typeof item === 'object') : [];
    const updatedAt = document.getElementById('overseas-ranking-updated-at');
    if (updatedAt) updatedAt.textContent = _formatRankUpdatedAt(data.updated_at);
    if (!items.length) {
        div.innerHTML = '<p class="empty">조회 결과가 없습니다.</p>';
        return;
    }

    const showVolume = category === 'volume';
    const maxValue = compact && !showVolume
        ? Math.max(0, ...items.map(row => _rankNumber(row.trading_value_usd) ?? 0))
        : 0;
    const rows = items.map(row => {
        const rate = _rankRate(row.change_rate);
        const amount = _rankUsdAmount(row.trading_value_usd);
        const value = _rankNumber(row.trading_value_usd);
        const bar = maxValue > 0 && value > 0
            ? `<span class="overseas-ranking-bar" style="width: ${value / maxValue * 100}%" aria-hidden="true"></span>`
            : '';
        const symbol = escapeHtml(row.symbol);
        const name = escapeHtml(row.name);
        const stock = overseasStockLink(row.symbol, `
            <strong class="overseas-ranking-symbol">${symbol}</strong>
            <span class="overseas-ranking-name" title="${name}">${name}</span>
        `);
        return `
            <tr>
                ${compact ? '' : `<td>${escapeHtml(row.rank)}</td>`}
                <td class="overseas-ranking-stock">${stock}</td>
                ${compact ? '' : `<td>${escapeHtml(row.sector || '-')}</td>`}
                <td>${_rankUsdPrice(row.price)}</td>
                <td class="${rate.color}">${rate.text}</td>
                ${!compact || showVolume ? `<td>${_rankCount(row.volume)}</td>` : ''}
                ${!compact || !showVolume ? `<td><span class="overseas-ranking-amount">${bar}<span>${amount}</span></span></td>` : ''}
            </tr>
        `;
    }).join('');

    const scrollTop = div.scrollTop;
    div.innerHTML = `
        <table class="overseas-ranking-table ${compact ? 'overseas-ranking-table-compact' : ''}"
            aria-label="${escapeHtml(OVERSEAS_RANK_LABELS[category] || category)} 상위 ${items.length}종목">
            <thead><tr>
                ${compact ? '' : '<th scope="col">순위</th>'}
                <th scope="col" class="overseas-ranking-stock">종목</th>
                ${compact ? '' : '<th scope="col">섹터</th>'}
                <th scope="col">현재가</th>
                <th scope="col">등락률</th>
                ${!compact || showVolume ? '<th scope="col">거래량</th>' : ''}
                ${!compact || !showVolume ? '<th scope="col">거래대금</th>' : ''}
            </tr></thead>
            <tbody>${rows}</tbody>
        </table>
    `;
    div.scrollTop = scrollTop;
}

async function loadOverseasRanking(category = _overseasRankCategory, { autoRefresh = false } = {}) {
    const div = document.getElementById('overseas-ranking-result');
    if (!div) return;

    const requestSequence = ++_overseasRankRequestSequence;
    const isLatestRequest = () => requestSequence === _overseasRankRequestSequence;
    const limit = _overseasRankLimit;
    const compact = limit === OVERSEAS_RANKING_SUMMARY_LIMIT;
    _overseasRankCategory = category;
    _overseasRankRequestPending = true;

    document.querySelectorAll('#section-overseas-ranking [data-category]').forEach(button => {
        const summaryButton = Boolean(button.closest('.overseas-ranking-tabs'));
        button.setAttribute('aria-pressed', summaryButton === compact && button.dataset.category === category);
    });
    document.querySelectorAll('#section-overseas-ranking [data-limit]').forEach(button => {
        button.setAttribute('aria-pressed', Number(button.dataset.limit) === limit);
    });

    if (!autoRefresh) {
        showLoading(div, '미국 랭킹 조회 중...');
        div.scrollTop = 0;
    }
    const reportError = message => {
        if (!autoRefresh) showError(div, message);
    };

    try {
        const query = new URLSearchParams({ limit });
        if (autoRefresh) query.set('regular_session_only', 'true');
        const res = await fetchWithTimeout(
            `/api/overseas/ranking/${encodeURIComponent(category)}?${query}`, {}, 30000,
        );
        const { json, error } = await readJsonResponse(res);
        if (!isLatestRequest()) return;

        if (error) {
            reportError(`미국 랭킹 조회 실패: ${error}`);
            return;
        }
        if (json.rt_cd !== '0') {
            reportError(`실패: ${json.msg1 || '미국 랭킹 조회에 실패했습니다.'}`);
            return;
        }
        if (autoRefresh && json.data?.market_open === false) return;
        _renderOverseasRanking(div, json.data || {}, category, compact);
    } catch (e) {
        console.error('[overseas-ranking] 랭킹 조회 오류', e);
        if (!isLatestRequest()) return;
        reportError(e.name === 'AbortError'
            ? '요청 시간이 초과되었습니다. 다시 시도해주세요.'
            : '미국 랭킹을 불러오지 못했습니다. 다시 시도해주세요.');
    } finally {
        if (isLatestRequest()) _overseasRankRequestPending = false;
    }
}

function setOverseasRankingLimit(limit) {
    _overseasRankLimit = limit;
    void loadOverseasRanking(_overseasRankCategory);
}

function showOverseasRankingTopTen(category) {
    document.getElementById('overseas-ranking-details').open = false;
    _overseasRankLimit = OVERSEAS_RANKING_SUMMARY_LIMIT;
    void loadOverseasRanking(category);
}

function toggleOverseasRankingDetails(details) {
    const compact = _overseasRankLimit === OVERSEAS_RANKING_SUMMARY_LIMIT;
    if (details.open && compact) {
        setOverseasRankingLimit(30);
    } else if (!details.open && !compact) {
        const category = _overseasRankCategory === 'fall' ? OVERSEAS_RANKING_DEFAULT_CATEGORY : _overseasRankCategory;
        showOverseasRankingTopTen(category);
    }
}

async function _overseasRankingRefreshTick() {
    // pjax 로 다른 화면에 가 있으면 스스로 멈춘다 (타이머는 문서를 떠나도 계속 돈다).
    if (!document.getElementById('overseas-ranking-result')) {
        _stopOverseasRankingAutoRefresh();
        return;
    }
    if (document.hidden || _overseasRankRequestPending) return;
    // 서버의 정규장 캘린더를 매번 확인하므로 장외에 열어 둔 화면도 개장 후 갱신된다.
    await loadOverseasRanking(_overseasRankCategory, { autoRefresh: true });
}

function _stopOverseasRankingAutoRefresh() {
    if (_overseasRankRefreshTimer === null) return;
    clearInterval(_overseasRankRefreshTimer);
    _overseasRankRefreshTimer = null;
}

function initOverseasRankingPage() {
    showOverseasRankingTopTen(OVERSEAS_RANKING_DEFAULT_CATEGORY);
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
