/* view/web/static/js/common.js — 공통 유틸리티, 상태 갱신, 환경 전환 */

const nativeFetch = window.fetch.bind(window);
const csrfProtectedMethods = new Set(['POST', 'PUT', 'PATCH', 'DELETE']);
const roleRank = Object.freeze({ viewer: 10, operator: 20, admin: 30 });

window.hasRequiredRole = function hasRequiredRole(requiredRole) {
    const actualRole = document.body?.dataset.userRole || '';
    if (!actualRole) return true;
    return (roleRank[actualRole] || 0) >= (roleRank[requiredRole] || Infinity);
};

function applyRoleControls(root = document) {
    root.querySelectorAll('[data-required-role]').forEach((element) => {
        const allowed = window.hasRequiredRole(element.dataset.requiredRole);
        if ('disabled' in element) element.disabled = !allowed;
        element.setAttribute('aria-disabled', String(!allowed));
        if (!allowed) {
            element.title = '현재 계정에는 이 작업을 실행할 권한이 없습니다.';
        }
    });
}

function readCookie(name) {
    const prefix = `${encodeURIComponent(name)}=`;
    const item = document.cookie.split('; ').find(part => part.startsWith(prefix));
    return item ? decodeURIComponent(item.slice(prefix.length)) : null;
}

let _sessionExpiredHandled = false;

function handleUnauthorizedApiResponse(response) {
    // 세션 만료 시 각 페이지가 'HTTP 401'만 노출하는 대신 재로그인을 안내한다.
    if (response.status !== 401 || _sessionExpiredHandled) return;
    if (!document.body?.dataset.userRole) return;  // 로그인 화면에서는 안내하지 않음
    _sessionExpiredHandled = true;
    showToast('세션이 만료되었습니다. 다시 로그인해 주세요.', 'error');
    setTimeout(() => window.location.reload(), 1500);
}

window.fetch = function csrfFetch(input, options = {}) {
    const isRequest = typeof Request !== 'undefined' && input instanceof Request;
    const requestMethod = isRequest ? input.method : 'GET';
    const method = String(options.method || requestMethod).toUpperCase();
    const requestUrl = isRequest ? input.url : String(input);
    const parsedUrl = new URL(requestUrl, window.location.href);
    const isSameOrigin = parsedUrl.origin === window.location.origin;
    const isApiRequest = isSameOrigin && parsedUrl.pathname.startsWith('/api/');

    if (isSameOrigin && csrfProtectedMethods.has(method)) {
        const csrfToken = readCookie('csrf_token');
        if (csrfToken) {
            const sourceHeaders = options.headers || (isRequest ? input.headers : undefined);
            const headers = new Headers(sourceHeaders);
            if (!headers.has('X-CSRF-Token')) {
                headers.set('X-CSRF-Token', csrfToken);
            }
            options = { ...options, headers };
        }
    }
    if (!isApiRequest) return nativeFetch(input, options);
    return nativeFetch(input, options).then((response) => {
        handleUnauthorizedApiResponse(response);
        return response;
    });
};

// ==========================================
// 유틸리티 함수
// ==========================================
function formatTradingValue(val, isMillion = false) {
    let num = parseInt(val || '0');
    if (isMillion) num *= 1000000;
    const abs = Math.abs(num);
    const sign = num < 0 ? '-' : '';
    if (abs >= 1e12) {
        const jo = Math.floor(abs / 1e12);
        const eok = Math.round((abs % 1e12) / 1e8);
        return sign + jo.toLocaleString() + '조' + (eok > 0 ? ' ' + eok.toLocaleString() + '억' : '');
    }
    if (abs >= 1e8) return sign + (abs / 1e8).toFixed(0).replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '억';
    if (abs >= 1e4) return sign + (abs / 1e4).toFixed(0).replace(/\B(?=(\d{3})+(?!\d))/g, ',') + '만';
    return num.toLocaleString();
}

function formatMarketCap(val) {
    const num = parseInt(val || '0');
    if (num >= 10000) {
        const jo = Math.floor(num / 10000);
        const eok = num % 10000;
        return jo.toLocaleString() + '조' + (eok > 0 ? ' ' + eok.toLocaleString() + '억' : '');
    }
    return num.toLocaleString() + '억';
}

function ensureTableInCard(table) {
    if (table && !table.parentElement.classList.contains('card')) {
        const card = document.createElement('div');
        card.className = 'card';
        table.parentNode.insertBefore(card, table);
        card.appendChild(table);
    }
}

function showToast(message, type = 'success') {
    const container = document.getElementById('toast-container');
    if (!container) return;

    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    toast.innerHTML = `<span>${type === 'success' ? '✅' : '❌'}</span> <span>${message}</span>`;

    container.appendChild(toast);

    setTimeout(() => {
        toast.classList.add('fade-out');
        setTimeout(() => toast.remove(), 300);
    }, 3000);
}

function escapeHtml(value) {
    // null/undefined/숫자 등도 안전하게 문자열화하고, 작은따옴표까지 이스케이프한다.
    return String(value ?? '').replace(/[&<>"']/g, char => ({
        '&': '&amp;',
        '<': '&lt;',
        '>': '&gt;',
        '"': '&quot;',
        "'": '&#39;',
    })[char]);
}

/**
 * 미국장 종목 라벨을 현재가 화면(/overseas-stock) 링크로 감싼다.
 * 국내 목록의 `/stock?code=` 링크와 같은 규약(stock-link, 새 탭)이다.
 * `innerHtml` 은 호출부에서 이미 이스케이프한 조각이고, 거래소를 모르면 생략한다
 * (현재가 화면이 심볼 목록에서 채운다).
 */
function overseasStockLink(symbol, innerHtml, exchange) {
    const ticker = String(symbol ?? '').trim().toUpperCase();
    if (!ticker) return innerHtml;
    const market = String(exchange ?? '').trim().toUpperCase();
    const query = `symbol=${encodeURIComponent(ticker)}`
        + (market ? `&exchange=${encodeURIComponent(market)}` : '');
    return `<a href="/overseas-stock?${query}" target="_blank" class="stock-link">${innerHtml}</a>`;
}

function showError(targetEl, message) {
    if (targetEl) targetEl.innerHTML = `<p class="error">${escapeHtml(message)}</p>`;
}

// ==========================================
// 로딩 표시 유틸리티
// ==========================================
function showLoading(targetEl, message = '로딩 중...') {
    if (!targetEl) return;
    targetEl.innerHTML = `<div class="loading-indicator"><span class="spinner"></span><span class="loading-text">${escapeHtml(message)}</span></div>`;
}

function fetchWithTimeout(url, options = {}, timeoutMs = 15000) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), timeoutMs);
    const signal = options.signal
        ? AbortSignal.any([options.signal, controller.signal])
        : controller.signal;
    return fetch(url, { ...options, signal })
        .finally(() => clearTimeout(timer));
}

// fetch 응답을 안전하게 JSON 으로 읽는다: HTTP 오류/파싱 실패/비객체를 { json, error } 로 정규화.
async function readJsonResponse(res) {
    if (!res.ok) return { json: null, error: `HTTP ${res.status}` };
    try {
        const json = await res.json();
        return json && typeof json === 'object'
            ? { json, error: null }
            : { json: null, error: '응답 형식이 올바르지 않습니다.' };
    } catch (_) {
        return { json: null, error: '응답을 처리하지 못했습니다.' };
    }
}

function isAbortError(error) {
    return error && error.name === 'AbortError';
}

async function withLoading(btn, targetEl, message, asyncFn) {
    if (btn) btn.disabled = true;
    showLoading(targetEl, message);
    try {
        await asyncFn();
    } catch (e) {
        if (isAbortError(e)) {
            if (targetEl) targetEl.innerHTML = '<p class="error">요청 시간이 초과되었습니다. 다시 시도해주세요.</p>';
        } else {
            if (targetEl) targetEl.innerHTML = `<p class="error">오류: ${escapeHtml(String(e.message || e))}</p>`;
        }
    } finally {
        if (btn) btn.disabled = false;
    }
}

window.__pjaxNavigating = false;

// ==========================================
// Pjax 비동기 라우팅
// ==========================================

// 이미 로드된 외부 스크립트 src URL 추적 (중복 로드 방지)
const _loadedScripts = new Set(
    Array.from(document.querySelectorAll('script[src]')).map(s => s.src)
);
// common.js 는 <head> 에서 돌아 본문 끝 페이지 스크립트를 위에서 못 본다. 파싱이 끝나면 마저 등록한다.
document.addEventListener('DOMContentLoaded', () => {
    document.querySelectorAll('script[src]').forEach(s => _loadedScripts.add(s.src));
});

// Chart.js 인스턴스 전역 레지스트리 — 페이지 전환 전 .destroy() 호출
window.currentCharts = window.currentCharts || [];

function loadScript(src) {
    return new Promise((resolve, reject) => {
        const script = document.createElement('script');
        script.src = src;
        script.onload = resolve;
        script.onerror = reject;
        document.head.appendChild(script);
    });
}

// 새로 가져온 문서의 <head> 외부 스크립트(차트 CDN 등)를 로드 (PJAX 진입 시 head_scripts 누락 방지)
async function loadHeadScripts(doc) {
    const scripts = Array.from(doc.querySelectorAll('head script[src]'));
    for (const headScript of scripts) {
        const normalizedSrc = new URL(headScript.src, location.href).href;
        if (_loadedScripts.has(normalizedSrc)) continue;
        _loadedScripts.add(normalizedSrc);
        try { await loadScript(headScript.src); } catch (e) { console.error('Head script load failed:', headScript.src, e); }
    }
}

// 배포로 ?v= 가 바뀐 스크립트를 옛 버전 위에 덧로드하면 전역 const 재선언 SyntaxError 로 죽고
// 옛 함수가 계속 그린다. 이미 로드한 경로의 다른 버전이 필요하면 PJAX 대신 새로 연다.
function hasChangedScriptVersion(doc) {
    const loadedByPath = new Map();
    _loadedScripts.forEach(src => {
        const url = new URL(src, location.href);
        loadedByPath.set(url.origin + url.pathname, url.href);
    });
    return Array.from(doc.querySelectorAll('script[src]')).some(script => {
        const url = new URL(script.getAttribute('src'), location.href);
        const loaded = loadedByPath.get(url.origin + url.pathname);
        return loaded !== undefined && loaded !== url.href;
    });
}

async function executePageScripts(container) {
    const scripts = Array.from(container.querySelectorAll('script'));
    for (const oldScript of scripts) {
        if (oldScript.src) {
            const normalizedSrc = new URL(oldScript.src, location.href).href;
            if (!_loadedScripts.has(normalizedSrc)) {
                _loadedScripts.add(normalizedSrc);
                try { await loadScript(oldScript.src); } catch (e) { console.error('Script load failed:', oldScript.src, e); }
            }
            // 이미 로드된 src 스크립트는 skip (중복 실행 방지)
        } else if (oldScript.textContent.trim()) {
            try { new Function(oldScript.textContent)(); } catch (e) { console.error('Inline script error:', e); }
        }
    }
}

function updateNavActive(pathname) {
    document.querySelectorAll('nav.nav a').forEach(a => {
        const href = a.getAttribute('href');
        a.classList.toggle('active', href === pathname || (pathname === '/' && href === '/'));
    });
}

async function navigatePjax(href) {
    const overlay = document.getElementById('page-loading-overlay');
    if (overlay) overlay.classList.add('active');
    const targetPath = new URL(href, location.href).pathname;
    window.__pjaxNavigating = true;

    document.dispatchEvent(new CustomEvent('pjax:before-change', {
        detail: { path: targetPath, from: location.pathname }
    }));

    // 페이지 이탈 전 SSE 정리 (장중 zombie 연결 방지)
    if (typeof unsubscribeRealtimePrice === 'function') { try { unsubscribeRealtimePrice(); } catch (_) {} }

    // 페이지 이탈 전 Chart.js 인스턴스 정리
    if (window.currentCharts && window.currentCharts.length > 0) {
        window.currentCharts.forEach(chart => { try { chart.destroy(); } catch (_) {} });
        window.currentCharts = [];
    }

    const preloads = new Map();
    try {
        const response = await fetchWithTimeout(href, {}, 15000);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const html = await response.text();

        const parser = new DOMParser();
        const doc = parser.parseFromString(html, 'text/html');
        const newMain = doc.querySelector('#page-main');
        const newMarketNav = doc.querySelector('nav.market-nav');
        const newFeatureNav = doc.querySelector('nav.nav');
        if (!newMain || !newMarketNav || !newFeatureNav) {
            throw new Error('page layout not found');
        }
        if (hasChangedScriptVersion(doc)) {
            window.location.href = href;
            return;
        }

        // 다운로드를 함께 시작하되 의존성이 있는 스크립트의 실행 순서는 유지한다.
        for (const script of doc.querySelectorAll('head script[src], #page-main script[src]')) {
            const src = new URL(script.getAttribute('src'), location.href).href;
            if (_loadedScripts.has(src) || preloads.has(src)) continue;
            const link = document.createElement('link');
            link.rel = 'preload';
            link.setAttribute('as', 'script');
            link.href = src;
            preloads.set(src, link);
            document.head.appendChild(link);
        }

        const pageMain = document.querySelector('#page-main');
        pageMain.innerHTML = newMain.innerHTML;
        document.querySelector('nav.market-nav').replaceWith(newMarketNav.cloneNode(true));
        document.querySelector('nav.nav').replaceWith(newFeatureNav.cloneNode(true));
        document.body.setAttribute(
            'data-view-market',
            doc.body.getAttribute('data-view-market') || 'common',
        );

        await loadHeadScripts(doc);
        await executePageScripts(pageMain);
        applyRoleControls(pageMain);

        window.history.pushState({path: href}, '', href);
        updateNavActive(targetPath);
        window.__pjaxNavigating = false;

        // 페이지별 외부 JS의 초기화 함수 트리거 (DOMContentLoaded 대체)
        document.dispatchEvent(new CustomEvent('pjax:ready', { detail: { path: targetPath } }));
        updateStatus();
        if (typeof loadKillSwitchStatus === 'function') {
            loadKillSwitchStatus();
        }

    } catch (error) {
        console.error('Pjax 전환 실패, 일반 이동:', error);
        window.location.href = href;
    } finally {
        preloads.forEach(link => link.remove());
        window.__pjaxNavigating = false;
        if (overlay) overlay.classList.remove('active');
    }
}

// 네비게이션 클릭 가로채기
document.addEventListener('click', (e) => {
    const link = e.target.closest('nav.nav a, nav.market-nav a');
    if (!link) return;
    const href = link.getAttribute('href');
    if (!href || href === '#') return;
    if (new URL(href, location.href).pathname === location.pathname) return;

    e.preventDefault();
    navigatePjax(href);
});

// 뒤로가기/앞으로가기도 Pjax로 처리
window.addEventListener('popstate', () => {
    navigatePjax(location.pathname);
});

// bfcache 복원 시 오버레이 해제 (폴백)
window.addEventListener('pageshow', () => {
    const overlay = document.getElementById('page-loading-overlay');
    if (overlay) overlay.classList.remove('active');
});

// ==========================================
// 상태 갱신 & 환경 전환
// ==========================================
document.addEventListener('DOMContentLoaded', () => {
    document.body.classList.add('light-mode');
    applyRoleControls();

    // 주식 종목 링크 호버 스타일 추가
    if (!document.getElementById('stock-link-style')) {
        const style = document.createElement('style');
        style.id = 'stock-link-style';
        style.innerHTML = `
            .stock-link {
                color: var(--accent);
                text-decoration: none;
                transition: all 0.2s ease;
            }
            .stock-link:hover {
                font-weight: bold;
                text-decoration: underline;
                filter: brightness(1.2);
            }
        `;
        document.head.appendChild(style);
    }

    updateStatus();
    setInterval(updateStatus, 5000);
});

let _statusInFlight = false;

async function updateStatus() {
    if (window.__pjaxNavigating) return;
    if (_statusInFlight) return;
    _statusInFlight = true;
    try {
        const res = await fetch('/api/status');
        const data = await res.json();

        document.getElementById('status-time').innerText = data.current_time || '--:--:--';

        const marketBadge = document.getElementById('status-market');
        if (data.market_open) {
            marketBadge.innerText = "장중";
            marketBadge.className = "badge open";
        } else {
            marketBadge.innerText = "장마감";
            marketBadge.className = "badge closed";
        }

        const envBadge = document.getElementById('status-env');
        envBadge.innerText = data.env_type || "Unknown";
        if (data.env_type === "모의투자") {
            envBadge.className = "badge paper clickable";
            envBadge.dataset.mode = "paper";
        } else if (data.env_type === "실전투자") {
            envBadge.className = "badge real clickable";
            envBadge.dataset.mode = "real";
        } else {
            envBadge.className = "badge closed clickable";
            envBadge.dataset.mode = "unknown";
        }
        if (typeof data.is_paper_trading === 'boolean') {
            envBadge.className = data.is_paper_trading
                ? "badge paper clickable"
                : "badge real clickable";
            envBadge.dataset.mode = data.is_paper_trading ? "paper" : "real";
        }

    } catch (e) {
        if (isAbortError(e)) return;
        console.error("Status update failed:", e);
    } finally {
        _statusInFlight = false;
    }
}

async function toggleEnvironment() {
    if (!confirm("거래 환경을 전환하시겠습니까? (서버 재설정)")) return;

    const envBadge = document.getElementById('status-env');
    const currentText = envBadge.innerText;
    const isCurrentlyPaper = (currentText === "모의투자");
    const targetIsPaper = envBadge.dataset.mode
        ? envBadge.dataset.mode === "real"
        : !isCurrentlyPaper;
    let realModeConfirmation = null;

    if (!targetIsPaper) {
        const step1 = confirm(
            "실전투자 모드로 전환합니다.\n\n실제 계좌와 실전 주문 API가 사용됩니다. 계속하시겠습니까?"
        );
        if (!step1) return;
        realModeConfirmation = prompt('최종 확인을 위해 "REAL"을 입력하세요:');
        if (realModeConfirmation !== "REAL") {
            alert("확인 문자열이 일치하지 않아 실전 모드 전환이 취소되었습니다.");
            return;
        }
    }

    try {
        const res = await fetch('/api/environment', {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({
                is_paper: targetIsPaper,
                real_mode_confirmation: realModeConfirmation
            })
        });
        const data = await res.json();

        if (data.success) {
            alert(`환경이 [${data.env_type}]로 전환되었습니다.`);
            updateStatus();
        } else {
            alert("환경 전환 실패: " + (data.detail || "알 수 없는 오류"));
        }
    } catch(e) {
        alert("요청 중 오류 발생: " + e);
    }
}
