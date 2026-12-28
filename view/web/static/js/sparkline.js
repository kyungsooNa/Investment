/* view/web/static/js/sparkline.js — 랭킹 표의 당일 미니 차트 (전일 종가 기준 상승·하락 색 구분) */
const Sparkline = (function () {
    const SVG_NS = 'http://www.w3.org/2000/svg';
    const WIDTH = 90;
    const HEIGHT = 28;
    const PADDING = 2;

    const _ENDPOINTS = {
        domestic: '/api/sparklines?codes=',
        overseas: '/api/overseas/sparklines?symbols=',
    };
    // 자동 갱신으로 표를 다시 그릴 때 새 응답이 올 때까지 보여줄 직전 차트.
    const _last = { domestic: {}, overseas: {} };

    const _round = value => Math.round(value * 100) / 100;

    /** {prev_close, points: [[세션 진행률 0~1, 가격]]} → svg. 그릴 수 없으면 null. */
    function create(chart) {
        const points = chart?.points || [];
        if (points.length < 2 || !(chart.prev_close > 0)) return null;
        const base = chart.prev_close;
        const prices = points.map(p => p[1]).concat(base);
        const min = Math.min(...prices);
        const range = Math.max(...prices) - min || 1;
        const toX = position => _round(position * WIDTH);
        const toY = price => _round(HEIGHT - PADDING - (price - min) / range * (HEIGHT - PADDING * 2));
        const baseY = toY(base);

        const paths = { up: { line: '', area: '' }, down: { line: '', area: '' } };
        const addSegment = ([x1, p1], [x2, p2]) => {
            const path = Math.min(p1, p2) < base ? paths.down : paths.up;
            const line = `${toX(x1)} ${toY(p1)} L${toX(x2)} ${toY(p2)}`;
            path.line += `M${line} `;
            path.area += `M${toX(x1)} ${baseY} L${line} L${toX(x2)} ${baseY} Z `;
        };
        for (let i = 1; i < points.length; i++) {
            const from = points[i - 1];
            const to = points[i];
            if ((from[1] - base) * (to[1] - base) < 0) {
                const ratio = (base - from[1]) / (to[1] - from[1]);
                const cross = [from[0] + (to[0] - from[0]) * ratio, base];
                addSegment(from, cross);
                addSegment(cross, to);
            } else {
                addSegment(from, to);
            }
        }

        const svg = document.createElementNS(SVG_NS, 'svg');
        svg.setAttribute('class', 'sparkline');
        svg.setAttribute('viewBox', `0 0 ${WIDTH} ${HEIGHT}`);
        svg.setAttribute('width', WIDTH);
        svg.setAttribute('height', HEIGHT);
        svg.setAttribute('role', 'img');
        const rate = (points[points.length - 1][1] / base - 1) * 100;
        svg.setAttribute('aria-label', `당일 차트, 전일 대비 ${rate > 0 ? '+' : ''}${rate.toFixed(2)}%`);
        const append = (tag, className, attributes) => {
            const el = document.createElementNS(SVG_NS, tag);
            el.setAttribute('class', className);
            Object.entries(attributes).forEach(([key, value]) => el.setAttribute(key, value));
            svg.appendChild(el);
        };
        append('line', 'sparkline-base', { x1: 0, x2: WIDTH, y1: baseY, y2: baseY });
        ['up', 'down'].forEach(direction => {
            const { line, area } = paths[direction];
            if (!line) return;
            append('path', `sparkline-area sparkline-${direction}`, { d: area.trim() });
            append('path', `sparkline-line sparkline-${direction}`, { d: line.trim() });
        });
        return svg;
    }

    function _render(container, charts) {
        container.querySelectorAll('[data-sparkline-code]').forEach(cell => {
            const svg = create(charts[cell.dataset.sparklineCode]);
            cell.replaceChildren(...(svg ? [svg] : []));
        });
    }

    /** container 안 [data-sparkline-code] 칸마다 차트를 그린다 — 표 전체를 한 번에 조회한다. */
    async function attachToRows(container, market) {
        const codes = [...new Set([...container.querySelectorAll('[data-sparkline-code]')]
            .map(cell => cell.dataset.sparklineCode).filter(Boolean))];
        if (!codes.length) return;
        _render(container, _last[market]);
        try {
            const res = await fetch(_ENDPOINTS[market] + encodeURIComponent(codes.join(',')));
            const body = await res.json();
            if (body?.rt_cd !== '0') return;
            codes.forEach(code => { _last[market][code] = body.data[code]; });
        } catch (e) {
            return; // 차트는 부가 정보 — 실패해도 화면을 막지 않는다
        }
        // 조회 중 표가 다시 그려졌을 수 있어 그 시점의 칸을 다시 찾는다.
        _render(container, _last[market]);
    }

    return { create, attachToRows };
})();
