/* view/web/static/js/valuation_badge.js — 국내 종목 업종 대비 밸류에이션 배지 */
const ValuationBadge = (function () {
    const _cache = new Map(); // code -> 라벨 정보 | null(라벨 없음)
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

    /** {code: 라벨 정보}. 이미 받은 종목은 다시 요청하지 않는다. 실패 시 배지 없이 조용히 넘어간다. */
    async function fetchLabels(codes) {
        const missing = codes.filter(function (c) { return c && !_cache.has(c); });
        if (missing.length) {
            try {
                const res = await fetch('/api/valuation-labels?codes=' + encodeURIComponent(missing.join(',')));
                const body = await res.json();
                const data = (body && body.rt_cd === '0' && body.data) || null;
                if (data) missing.forEach(function (c) { _cache.set(c, data[c] || null); });
            } catch (e) { /* 배지는 부가 정보 — 실패해도 화면을 막지 않는다 */ }
        }
        const out = {};
        codes.forEach(function (c) { if (_cache.get(c)) out[c] = _cache.get(c); });
        return out;
    }

    /** el 끝에 code 의 배지를 붙인다(기존 배지는 교체). */
    async function attach(el, code) {
        if (!el || !code) return;
        const labels = await fetchLabels([code]);
        const badge = create(labels[code]);
        if (!badge || !el.isConnected) return;
        el.querySelectorAll('.valuation-badge-wrap').forEach(function (b) { b.remove(); });
        el.appendChild(badge);
    }

    return { create: create, fetchLabels: fetchLabels, attach: attach };
})();
