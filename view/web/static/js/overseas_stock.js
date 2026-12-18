/* view/web/static/js/overseas_stock.js — 미국장 종목 현재가 조회 화면 */

function _overseasStockSymbolInput() {
    const input = document.getElementById('overseas-stock-symbol');
    return input ? input.value.trim().toUpperCase() : '';
}

function _overseasStockExchange() {
    const select = document.getElementById('overseas-stock-exchange');
    return select ? select.value : 'NASD';
}

function _overseasStockUsd(value) {
    const n = Number(String(value ?? '').replace(/,/g, ''));
    if (!Number.isFinite(n) || n === 0) return '-';
    return '$' + n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function _overseasStockCount(value) {
    const n = Number(String(value ?? '').replace(/,/g, ''));
    if (!Number.isFinite(n) || n === 0) return '-';
    return n.toLocaleString();
}

function _overseasStockRate(value) {
    const n = Number(value);
    if (!Number.isFinite(n)) return '-';
    return (n > 0 ? '+' : '') + n.toFixed(2) + '%';
}

/** KIS 해외 현재가 raw 의 대비(diff)는 부호 없는 절대값이라 등락률로 방향을 붙인다. */
function _overseasStockDiff(diff, rate) {
    const n = Number(String(diff ?? '').replace(/,/g, ''));
    if (!Number.isFinite(n) || n === 0) return '-';
    const r = Number(rate);
    const sign = r < 0 ? '-' : (r > 0 ? '+' : '');
    return sign + Math.abs(n).toFixed(2);
}

function _overseasStockFeatureList(items) {
    if (!Array.isArray(items) || items.length === 0) return '-';
    return items.map(item => escapeHtml(item)).join(', ');
}

async function _overseasStockEnabled() {
    const res = await fetchWithTimeout('/api/market-mode', {}, 5000);
    if (!res.ok) return false;
    const json = await res.json();
    return Array.isArray(json.enabled_market_modes) && json.enabled_market_modes.includes('overseas_us');
}

function _closeOverseasStockAutocomplete() {
    const list = document.getElementById('overseas-stock-autocomplete-list');
    if (list) {
        list.innerHTML = '';
        list.style.display = 'none';
    }
}

/** 심볼뿐 아니라 종목명 입력도 목록에서 심볼/거래소로 해석한다. */
function _resolveOverseasStockInput(raw, exchange) {
    const query = String(raw || '').trim();
    const stocks = window.ALL_OVERSEAS_STOCKS;
    if (!Array.isArray(stocks) || stocks.length === 0) {
        return { symbol: query.toUpperCase(), exchange };
    }

    const upper = query.toUpperCase();
    const lower = query.toLowerCase();
    const exactSymbol = stocks.find(stock => String(stock?.s || '').toUpperCase() === upper);
    if (exactSymbol) {
        return {
            symbol: String(exactSymbol.s).toUpperCase(),
            exchange: String(exactSymbol.e || exchange).toUpperCase(),
        };
    }

    const exactName = stocks.find(stock => String(stock?.n || '').toLowerCase() === lower);
    const matches = exactName
        ? [exactName]
        : stocks.filter(stock => String(stock?.n || '').toLowerCase().includes(lower));
    if (matches.length === 1) {
        return {
            symbol: String(matches[0].s || '').toUpperCase(),
            exchange: String(matches[0].e || exchange).toUpperCase(),
        };
    }
    // 심볼 형태(영문 1~5자, 클래스 접미 허용) 입력은 목록에 없어도(신규 상장 등) 심볼로 직접 조회한다.
    if (matches.length > 1 && /^[A-Z]{1,5}([.\/][A-Z])?$/.test(upper)) {
        return { symbol: upper, exchange };
    }
    if (matches.length > 1) {
        return { error: `'${query}'에 해당하는 종목이 ${matches.length}개 있습니다. 자동완성에서 선택해주세요.` };
    }
    return { symbol: upper, exchange };
}

function _renderOverseasStockCard(resultDiv, data, symbol, exchange) {
    const raw = (data && typeof data.raw === 'object' && data.raw) ? data.raw : {};
    const rate = Number(data.change_rate);
    const rateClass = rate > 0 ? 'text-red' : (rate < 0 ? 'text-blue' : '');
    const coverage = (data && typeof data.feature_coverage === 'object' && data.feature_coverage)
        ? data.feature_coverage
        : {};

    resultDiv.innerHTML = `
        <div class="card stock-info-box overseas-stock-quote">
            <div class="overseas-stock-quote-summary">
                <div class="stock-title">
                    <h3>${escapeHtml(data.symbol || symbol)}</h3>
                    <span class="stock-market-badge overseas">${escapeHtml(data.exchange || exchange)}</span>
                    <span class="small">${escapeHtml(data.currency || 'USD')}</span>
                </div>
                <div class="overseas-stock-price-block">
                    <p class="small">현재가</p>
                    <p class="price ${rateClass}">${_overseasStockUsd(data.price)}</p>
                    <p class="overseas-stock-change ${rateClass}">전일대비 ${_overseasStockDiff(raw.diff, rate)} (${_overseasStockRate(rate)})</p>
                </div>
            </div>
            <div class="stock-details overseas-stock-detail-grid">
                <div class="detail-group">
                    <h4>시세</h4>
                    <p><strong>전일종가</strong> <span>${_overseasStockUsd(raw.base)}</span></p>
                    <p><strong>거래량</strong> <span>${_overseasStockCount(data.volume || raw.tvol)}</span></p>
                    <p><strong>전일거래량</strong> <span>${_overseasStockCount(raw.pvol)}</span></p>
                    <p><strong>거래대금</strong> <span>${_overseasStockCount(raw.tamt)}</span></p>
                </div>
                <div class="detail-group">
                    <h4>조회 정보</h4>
                    <p><strong>거래소</strong> <span>${escapeHtml(data.exchange || exchange)}</span></p>
                    <p><strong>기준일</strong> <span>${escapeHtml(data.timestamp || '-')}</span></p>
                </div>
                <div class="detail-group overseas-stock-support">
                    <h4>지원 기능</h4>
                    <p><strong>사용 가능</strong> <span>${_overseasStockFeatureList(coverage.supported)}</span></p>
                    <p><strong>미지원 기능</strong> <span>${_overseasStockFeatureList(coverage.unsupported)}</span></p>
                </div>
            </div>
        </div>
    `;
    if (typeof ValuationBadge !== 'undefined') {
        ValuationBadge.attach(resultDiv.querySelector('.stock-title'), String(data.symbol || symbol).toUpperCase(), 'overseas');
    }
}

async function searchOverseasStock(symbolOverride, exchangeOverride) {
    const raw = String(symbolOverride || _overseasStockSymbolInput()).trim();
    const resultDiv = document.getElementById('overseas-stock-result');
    const chartCard = document.getElementById('stock-chart-card');

    if (!raw) {
        alert('심볼을 입력하세요.');
        return;
    }
    _closeOverseasStockAutocomplete();

    const resolved = _resolveOverseasStockInput(raw, exchangeOverride || _overseasStockExchange());
    if (resolved.error) {
        if (resultDiv) showError(resultDiv, resolved.error);
        return;
    }
    const symbol = resolved.symbol;
    const exchange = resolved.exchange;

    const input = document.getElementById('overseas-stock-symbol');
    if (input) input.value = symbol;
    _applyOverseasStockExchange(exchange);
    if (chartCard) chartCard.style.display = 'none';
    if (!resultDiv) return;
    showLoading(resultDiv, '종목 정보 조회 중...');

    try {
        if (!await _overseasStockEnabled()) {
            showError(resultDiv, 'overseas_us가 enabled되어 있지 않습니다. 시스템 설정에서 활성화하세요.');
            return;
        }
        const res = await fetchWithTimeout(
            `/api/overseas/stock/${encodeURIComponent(symbol)}?exchange=${encodeURIComponent(exchange)}`,
            {},
            12000,
        );
        const { json, error } = await readJsonResponse(res);
        if (error || json.rt_cd !== '0') {
            showError(resultDiv, `조회 실패: ${error || json.msg1 || res.status}`);
            return;
        }
        _renderOverseasStockCard(resultDiv, json.data || {}, symbol, exchange);
        if (typeof loadAndRenderOverseasStockChart === 'function') {
            await loadAndRenderOverseasStockChart(symbol, exchange);
        }
    } catch (e) {
        console.error('[overseas-stock] 통신 오류', e);
        showError(resultDiv, e.name === 'AbortError' ? '요청 시간이 초과되었습니다.' : '통신 오류가 발생했습니다.');
    }
}

function _initOverseasStockAutocomplete() {
    if (typeof StockAutocomplete !== 'function') return;

    StockAutocomplete({
        inputId: 'overseas-stock-symbol',
        listId: 'overseas-stock-autocomplete-list',
        valueKey: 's',
        readyEvent: 'all-overseas-stocks-ready',
        getInitial: () => window.ALL_OVERSEAS_STOCKS || null,
        searchImpl: _overseasStockSearch,
        formatItem: stock => `${stock.s} — ${stock.n} (${stock.e})`,
        onSelect: (symbol, _name, stock) => {
            const exchange = document.getElementById('overseas-stock-exchange');
            if (exchange && stock && stock.e) exchange.value = stock.e;
            void searchOverseasStock(symbol, exchange ? exchange.value : undefined);
        },
        onConfirm: () => { void searchOverseasStock(); },
    });
    if (typeof _ensureOverseasStocksLoaded === 'function') _ensureOverseasStocksLoaded();
}

/** 목록에서 넘어온 링크는 거래소가 빠질 수 있다 — 심볼 목록에서 채운다. */
function _resolveOverseasStockExchange(symbol) {
    const stocks = window.ALL_OVERSEAS_STOCKS;
    if (!Array.isArray(stocks)) return '';
    const found = stocks.find(stock => String(stock?.s || '').toUpperCase() === symbol);
    return found ? String(found.e || '').trim().toUpperCase() : '';
}

/** 셀렉트에 있는 거래소만 반영한다. 없는 값이면 기본값을 그대로 둔다. */
function _applyOverseasStockExchange(exchange) {
    const select = document.getElementById('overseas-stock-exchange');
    if (!select || !exchange) return '';
    if (!Array.from(select.options).some(option => option.value === exchange)) return '';
    select.value = exchange;
    return exchange;
}

function _searchOverseasStockFromLink(symbol, exchange) {
    const resolved = _applyOverseasStockExchange(exchange || _resolveOverseasStockExchange(symbol));
    void searchOverseasStock(symbol, resolved || undefined);
}

function initOverseasStockPage() {
    _initOverseasStockAutocomplete();

    const params = new URLSearchParams(window.location.search);
    const symbol = (params.get('symbol') || '').trim().toUpperCase();
    if (!symbol) return;

    const input = document.getElementById('overseas-stock-symbol');
    if (input) input.value = symbol;

    const exchange = (params.get('exchange') || '').trim().toUpperCase();
    if (!exchange && !Array.isArray(window.ALL_OVERSEAS_STOCKS)) {
        // 거래소를 모르는 링크는 심볼 목록이 와야 판단할 수 있다. 목록 로드는 실패해도
        // 같은 이벤트로 끝나므로(빈 목록) 조회가 영영 걸리지 않는 일은 없다.
        document.addEventListener(
            'all-overseas-stocks-ready',
            () => _searchOverseasStockFromLink(symbol, ''),
            { once: true },
        );
        return;
    }
    _searchOverseasStockFromLink(symbol, exchange);
}

document.addEventListener('DOMContentLoaded', () => {
    if (window.location.pathname !== '/overseas-stock') return;
    initOverseasStockPage();
});

document.addEventListener('pjax:ready', (e) => {
    if (e.detail?.path !== '/overseas-stock') return;
    initOverseasStockPage();
});
