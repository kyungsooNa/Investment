/* view/web/static/js/valuation_badge.js — 국내 종목 업종 대비 밸류에이션 배지 */
const ValuationBadge = (function () {
    const _cache = new Map();
    const CACHE_TTL_MS = 5 * 60 * 1000;
    let nextDetailsId = 0;

    function _metricLine(name, value, median) {
        if (!Number.isFinite(value) || !Number.isFinite(median) || median <= 0) return null;
        const diff = Math.round((value / median - 1) * 100);
        const comparison = diff === 0 ? '중앙값과 비슷함' : `중앙값 대비 ${Math.abs(diff)}% ${diff < 0 ? '낮음' : '높음'}`;
        return `${name} ${value.toFixed(2)}배 · 업종 중앙값 ${median.toFixed(2)}배 · ${comparison}`;
    }

    function _tooltip(info) {
        const lines = [`${info.industry || '업종 미상'} · v${info.rule_version}`];
        if (info.reason) lines.push(info.reason);
        if (info.metric_basis === 'PER') {
            const per = _metricLine('PER', info.per, info.industry_per_median);
            if (per) lines.push(per);
        }
        const pbr = _metricLine('PBR', info.pbr, info.industry_pbr_median);
        if (pbr) lines.push(info.metric_basis === 'PBR' ? pbr : `참고 · ${pbr}`);
        if (info.peer_count) lines.push(`비교 종목 ${info.peer_count}개`);
        if (Number.isFinite(info.score)) {
            lines.push(`판정 기준 · 업종 내 ${info.metric_basis} 순위 (낮은 순 ${Math.round(info.score * 100)}%)`);
        }
        const date = (info.trade_date || '').replace(/^(\d{4})(\d{2})(\d{2})$/, '$1-$2-$3');
        if (date) lines.push(`${date} 종가 · 최근 실적 기준`);
        if (info.metric_basis === 'PER' && (info.industry || '').includes('반도체')) {
            lines.push('업황 참고 · 이익이 급증하면 PER이 낮아 보일 수 있습니다.');
        }
        return lines.join('\n');
    }

    /** 라벨 정보 → 배지 span. 판단불가(unknown)·정보 없음은 null. */
    function create(info) {
        if (!info || !info.label || info.label === 'unknown') return null;
        const span = document.createElement('span');
        span.className = 'valuation-badge-wrap';
        const button = document.createElement('button');
        const details = document.createElement('span');
        details.id = 'valuation-badge-details-' + (++nextDetailsId);
        details.className = 'valuation-badge-details';
        details.setAttribute('popover', 'auto');
        details.textContent = _tooltip(info);
        button.type = 'button';
        button.className = 'valuation-badge valuation-' + info.label;
        button.textContent = `${info.text} · v${info.rule_version}`;
        button.title = details.textContent;
        button.setAttribute('popovertarget', details.id);
        button.addEventListener('click', function (event) { event.stopPropagation(); });
        details.addEventListener('click', function (event) { event.stopPropagation(); });
        span.append(button, details);
        return span;
    }

    // 국내는 종목코드, 미국장은 심볼(S&P 500 섹터 대비)로 API 가 다르다.
    const _ENDPOINTS = {
        domestic: '/api/valuation-labels?codes=',
        overseas: '/api/overseas/valuation-labels?symbols=',
    };

    /** {code: 라벨 정보}. 짧은 간격의 재검색은 캐시를 사용한다. market: 'domestic'(기본) | 'overseas' */
    async function fetchLabels(codes, market) {
        const kind = market === 'overseas' ? 'overseas' : 'domestic';
        const key = function (c) { return kind + ':' + c; };
        const now = Date.now();
        const missing = [...new Set(codes)].filter(function (c) {
            return c && (_cache.get(key(c))?.expiresAt ?? 0) <= now;
        });
        if (missing.length) {
            try {
                const res = await fetch(_ENDPOINTS[kind] + encodeURIComponent(missing.join(',')));
                const body = await res.json();
                const data = (body && body.rt_cd === '0' && body.data) || null;
                if (data) missing.forEach(function (c) {
                    _cache.set(key(c), { info: data[c] || null, expiresAt: Date.now() + CACHE_TTL_MS });
                });
            } catch (e) { /* 배지는 부가 정보 — 실패해도 화면을 막지 않는다 */ }
        }
        const out = {};
        codes.forEach(function (c) {
            const entry = _cache.get(key(c));
            if (entry?.info && entry.expiresAt > Date.now()) out[c] = entry.info;
        });
        return out;
    }

    /** el 끝에 code 의 배지를 붙인다(기존 배지는 교체). */
    async function attach(el, code, market) {
        if (!el || !code) return;
        const labels = await fetchLabels([code], market);
        const badge = create(labels[code]);
        if (!badge || !el.isConnected) return;
        el.querySelectorAll('.valuation-badge-wrap').forEach(function (b) { b.remove(); });
        el.appendChild(badge);
    }

    /** container 안 [data-valuation-code] 칸마다 배지를 붙인다 — 표 전체를 한 번에 조회한다. */
    async function attachToRows(container, market) {
        if (!container) return;
        const codes = [...container.querySelectorAll('[data-valuation-code]')]
            .map(function (el) { return el.dataset.valuationCode; });
        if (!codes.length) return;
        const labels = await fetchLabels(codes, market);
        // 조회 중 표가 다시 그려졌을 수 있어 그 시점의 칸을 다시 찾는다.
        container.querySelectorAll('[data-valuation-code]').forEach(function (el) {
            el.querySelectorAll('.valuation-badge-wrap').forEach(function (b) { b.remove(); });
            const badge = create(labels[el.dataset.valuationCode]);
            if (badge) el.appendChild(badge);
        });
    }

    return { create: create, fetchLabels: fetchLabels, attach: attach, attachToRows: attachToRows };
})();
