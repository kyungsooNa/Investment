/* view/web/static/js/scheduler.js — 전략 스케줄러 */

let schedulerPollingId = null;
let allSchedulerHistory = [];
let currentSchedulerFilter = '전체';
let schedulerEventSource = null;
let schedulerStatusInFlight = false;
let overseasIntradayProgress = null;

/** 페이지가 담당하는 시장. 상단 탭(한국장/미국장)별로 페이지가 분리되어 있다. */
function schedulerMarket() {
    return window.SCHEDULER_MARKET || 'domestic';
}

function schedulerUrl(path) {
    const sep = path.includes('?') ? '&' : '?';
    return `${path}${sep}market=${encodeURIComponent(schedulerMarket())}`;
}

function fetchSchedulerJson(url, options = {}, timeoutMs = 8000) {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), timeoutMs);
    return fetch(url, { ...options, signal: controller.signal })
        .then(async (res) => {
            const data = await res.json().catch(() => ({}));
            if (!res.ok) {
                throw new Error(data.detail || `HTTP ${res.status}`);
            }
            return data;
        })
        .finally(() => window.clearTimeout(timer));
}

function syncSchedulerRealtimeState(data) {
    const marketTasks = (data && data.market_tasks) || [];
    const hasRunningScheduler = Boolean(data && data.running);
    const hasRunningMarketTask = marketTasks.some(isMarketTaskArmed);
    if (hasRunningScheduler || hasRunningMarketTask) {
        if (!schedulerPollingId) {
            startSchedulerPolling();
        }
        return;
    }
    stopSchedulerPolling();
}

function refreshSchedulerStatusSoon(delayMs = 500) {
    window.setTimeout(() => {
        loadSchedulerStatus().catch(() => {});
    }, delayMs);
}

async function loadSchedulerStatus() {
    if (schedulerStatusInFlight) return;
    schedulerStatusInFlight = true;
    let statusData = null;
    try {
        // 두 요청을 동시에 시작 (병렬)
        const statusPromise  = fetchSchedulerJson(schedulerUrl('/api/scheduler/status'));
        const historyPromise = fetchSchedulerJson(schedulerUrl('/api/scheduler/history'));

        // status가 도착하는 즉시 렌더링 — history를 기다리지 않음
        statusData = await statusPromise;
        renderSchedulerStatus(statusData);
        syncSchedulerRealtimeState(statusData);

        // history가 도착하면 이력 테이블 렌더링
        try {
            const historyData = await historyPromise;
            allSchedulerHistory = historyData.history || [];
            buildSchedulerHistoryTabs(statusData.strategies || []);
            filterSchedulerHistory(currentSchedulerFilter);
        } catch (historyError) {
            console.warn('[Scheduler] history fetch failed:', historyError);
        }
    } catch (e) {
        const info = document.getElementById('scheduler-info');
        if (info && !statusData) info.innerHTML = '<span>스케줄러 상태 조회 실패</span>';
    } finally {
        schedulerStatusInFlight = false;
    }
}

function renderSchedulerStatus(data) {
    const badge = document.getElementById('scheduler-status-badge');
    const info = document.getElementById('scheduler-info');
    const startBtn = document.getElementById('scheduler-start-btn');
    const stopBtn = document.getElementById('scheduler-stop-btn');

    const schedulers = [data];
    const marketTasks = data.market_tasks || [];
    overseasIntradayProgress = data.market === 'overseas_us'
        ? (marketTasks.find(task => task.name === 'overseas_intraday'
            && isMarketTaskArmed(task))?.progress || null)
        : null;

    const badgeState = schedulerBadgeState(data);
    badge.textContent = badgeState.text;
    badge.className = badgeState.className;

    const activeSchedulers = schedulers.filter(item => item.running).length;
    const armedMarketTasks = marketTasks.filter(isMarketTaskArmed).length;
    const canControl = data.can_control_scheduler !== false;
    if (startBtn) startBtn.style.display = canControl ? '' : 'none';
    if (stopBtn) stopBtn.style.display = canControl ? '' : 'none';

    if (data.status_note) {
        const kind = data.scheduler_kind === 'market_tasks' ? '태스크 기반' : '미구성';
        info.textContent = `${kind} | ${data.status_note} | ${marketTaskSummary(marketTasks, armedMarketTasks)}`;
    } else {
        info.textContent = `전략 스케줄러 ${activeSchedulers}/${schedulers.length} 실행 | ${marketTaskSummary(marketTasks, armedMarketTasks)}`;
    }
    renderSchedulerSections(schedulers);
    renderMarketTasks(marketTasks);
    renderUsEntryGate(data.us_entry_gate);
    renderUsFx(data.us_fx);
}

function renderUsFx(fx) {
    const panel = document.getElementById('scheduler-us-fx');
    if (!panel) return;
    if (fx?.state === 'ready') {
        const source = fx.source === 'present_balance' ? 'KIS 체결기준현재잔고' : 'KIS 매수가능금액';
        panel.textContent = `🟢 USD/KRW ${Number(fx.rate).toFixed(2)}원 · ${source} · ${fx.age_seconds}초 전 조회`;
    } else if (fx?.state === 'unavailable') {
        panel.textContent = `🔴 환율 조회 실패 — 신규 매수 차단 (${fx.last_error || 'USD/KRW 미확인'})`;
    } else {
        panel.textContent = 'USD/KRW 환율 조회 대기 중';
    }
}

function renderUsEntryGate(gate) {
    const panel = document.getElementById('scheduler-us-entry-gate');
    if (!panel) return;
    if (!gate) {
        panel.textContent = '시장 국면을 조회할 수 없습니다.';
        return;
    }
    const lines = [
        `${gate.entry_allowed ? '🟢 신규 진입 허용' : '🔴 신규 진입 차단'} · QQQ 확정 종가 기준일 ${gate.data_date || '확인 불가'}`,
        `국면 조건: QQQ ${gate.ma_period}일 이동평균의 최근 ${gate.rising_days}일 추세. 하루 하락폭 ${Number(gate.hard_decline_pct).toFixed(2)}% 미만이면 차단, 순변화 ${Number(gate.min_net_change_pct).toFixed(2)}% 이상 또는 회복 조건 충족 시 허용. 개별 종목 진입 조건은 별도입니다.`,
        `회복 조건: 종가가 이동평균 위, 최근 2거래일 중 상승, 이동평균 비하락 또는 종가가 이동평균보다 ${Number(gate.recovery_close_buffer_pct).toFixed(1)}% 이상 높음.`,
    ];
    if (!gate.entry_allowed) {
        if (gate.fail_detail) lines.push(`현재 차단 사유: ${gate.fail_detail}`);
        if (gate.next_bull_close != null) {
            lines.push(`다음 확정 종가 전환 추정: QQQ ${Number(gate.next_bull_close).toFixed(2)} 이상 (국면 조건만의 추정치)`);
        } else {
            lines.push(`정확한 전환 종가: ${gate.current_close == null ? '데이터 부족으로 산출 불가' : '다음 거래일 종가만으로 전환 불가'}`);
        }
        if (gate.recovery_earliest_days != null) {
            lines.push(`최초 전환 가능: 최소 ${gate.recovery_earliest_days}거래일 후, 이후 종가 조건 충족 시`);
        }
        if (gate.next_close_floor != null) {
            lines.push(`다음 종가 하한: QQQ ${Number(gate.next_close_floor).toFixed(2)} (새 이동평균 급락 방지용; 매수 재개 기준이 아님)`);
        }
    }
    panel.textContent = lines.join('\n');
}

// 태스크 기반 시장은 StrategyScheduler 가 없어 `running` 이 항상 false 다 — 상단 배지와
// 섹션 헤더가 서로 다른 판정을 쓰면 한쪽만 `정지` 로 남아 멈춘 것처럼 읽힌다.
function schedulerBadgeState(section) {
    const tasks = section.market_tasks || [];
    if (tasks.some(task => task.name === 'overseas_intraday' && isMarketTaskArmed(task)
        && task.progress?.phase === 'preparing')) {
        return { text: '전략 준비 중', className: 'badge paper' };
    }
    if (section.running) {
        return { text: '실행 중', className: 'badge open' };
    }
    if (tasks.some(task => task.running || task.state === 'running')) {
        return { text: '시장 태스크 실행', className: 'badge open' };
    }
    if (section.scheduler_kind === 'market_tasks' && tasks.some(isMarketTaskArmed)) {
        return { text: '태스크 정상 가동', className: 'badge open' };
    }
    return { text: '정지', className: 'badge closed' };
}

// 시장 태스크는 폴링/티켓 사이에 idle 로 돌아온다. 사용자에게는 내부 순간 상태보다
// 루프가 살아 있는지(armed)를 가동 여부로 보여준다.
function isMarketTaskArmed(task) {
    if (task.armed === undefined || task.armed === null) {
        return !!(task.running || task.state === 'running');
    }
    return !!task.armed;
}

function marketTaskSummary(tasks, armed) {
    if (!tasks || tasks.length === 0) return '시장 태스크 없음';
    const preparing = tasks.find(task => task.name === 'overseas_intraday'
        && isMarketTaskArmed(task)
        && task.progress?.phase === 'preparing');
    if (preparing) {
        const progress = preparing.progress;
        return `장중 전략 준비 중 ${progress.prepared_strategies ?? 0}/${progress.total_strategies ?? progress.strategies?.length ?? '?'} · 시장 태스크 ${armed}/${tasks.length} 가동`;
    }
    if (armed === 0) return `시장 태스크 0/${tasks.length} 미기동`;
    if (armed < tasks.length) {
        return `시장 태스크 ${armed}/${tasks.length} 가동 · ${tasks.length - armed}개 미기동`;
    }
    return `시장 태스크 ${armed}/${tasks.length} 정상 가동`;
}

function jsString(value) {
    return String(value ?? '').replace(/\\/g, '\\\\').replace(/'/g, "\\'");
}

function renderSchedulerSections(schedulers) {
    const strategiesDiv = document.getElementById('scheduler-strategies');
    if (!strategiesDiv) return;

    if (!schedulers || schedulers.length === 0) {
        strategiesDiv.innerHTML = '<div class="card"><span>등록된 전략 스케줄러가 없습니다.</span></div>';
        return;
    }

    strategiesDiv.innerHTML = schedulers.map(section => renderSchedulerSection(section)).join('');
}

function renderSchedulerSection(section) {
    const market = section.market || 'domestic';
    const marketLabel = section.market_label || market;
    const sectionBadge = schedulerBadgeState(section);
    const runningBadge = `<span class="${sectionBadge.className}">${sectionBadge.text}</span>`;
    const modeText = section.has_scheduler
        ? (section.dry_run ? 'dry-run: CSV만 기록' : '실제 주문 실행')
        : (section.scheduler_kind === 'market_tasks' ? '태스크 기반' : '스케줄러 미구성');
    const strategies = section.strategies || [];

    let bodyHtml = '';
    if (!section.has_scheduler) {
        const message = section.status_note
            || '이 시장의 StrategyScheduler가 아직 구성되지 않았습니다.';
        bodyHtml = `<div class="card"><span>${escapeHtml(message)}</span></div>`;
    } else if (strategies.length === 0) {
        bodyHtml = '<div class="card"><span>등록된 전략이 없습니다.</span></div>';
    } else {
        bodyHtml = strategies.map(s => renderStrategyCard(s, market)).join('');
    }

    return `
    <section style="margin-bottom:16px;">
        <div style="display:flex;align-items:center;gap:8px;margin:8px 0;">
            <h4 style="margin:0;color:var(--text-primary);">${escapeHtml(marketLabel)}</h4>
            ${runningBadge}
            <span class="badge paper">${escapeHtml(modeText)}</span>
        </div>
        ${bodyHtml}
    </section>`;
}

function renderStrategyCard(s, market) {
        const displayName = s.display_name || s.name;
        const enabledBadge = s.enabled
            ? '<span class="badge open">활성</span>'
            : '<span class="badge closed">비활성</span>';
        const dayTradeBadge = s.force_exit_on_close
            ? '<span class="badge" style="background:#f59e0b;color:#fff;font-size:0.8em;">당일청산</span>'
            : '';
        const adminAllowed = typeof window.hasRequiredRole !== 'function'
            || window.hasRequiredRole('admin');
        const positionBadge = `<span class="badge ${s.current_holds >= s.max_positions ? 'closed' : 'paper'}" style="cursor:${adminAllowed ? 'pointer' : 'default'};" ${adminAllowed ? `onclick="updateMaxPositions('${jsString(s.name)}', ${s.max_positions}, '${jsString(market)}')"` : ''} title="${adminAllowed ? '클릭하여 최대 포지션 수 변경' : 'admin 권한 필요'}">포지션 ${s.current_holds}/${s.max_positions} ✏️</span>`;
        const toggleBtn = s.enabled
            ? `<button class="btn btn-sell" data-required-role="admin" ${adminAllowed ? '' : 'disabled'} style="padding:4px 12px;font-size:0.85em;" onclick="stopStrategy('${jsString(s.name)}', '${jsString(market)}')">정지</button>`
            : `<button class="btn btn-buy" data-required-role="admin" ${adminAllowed ? '' : 'disabled'} style="padding:4px 12px;font-size:0.85em;" onclick="startStrategy('${jsString(s.name)}', '${jsString(market)}')">시작</button>`;
        // 보유 종목 리스트 렌더링
        let holdingsHtml = '';
        if (s.holdings && s.holdings.length > 0) {
            const list = s.holdings.map(h => 
                `<a href="/stock?code=${h.code}" target="_blank" class="stock-link" style="font-size:0.9em; padding:2px 6px; background:var(--bg-secondary); border-radius:4px;">${h.name || h.code}</a>`
            ).join(' ');
            holdingsHtml = `<div style="margin-top:8px; display:flex; flex-wrap:wrap; gap:6px; align-items:center;">
                <span style="font-size:0.85em; color:var(--text-secondary);">보유:</span> ${list}
            </div>`;
        } else {
            holdingsHtml = `<div style="margin-top:8px; font-size:0.85em; color:var(--text-secondary);">보유 종목 없음</div>`;
        }

        return `
        <div class="card" style="margin-bottom:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;">
                <div style="display:flex;align-items:center;gap:8px;">
                    <h3 style="margin:0;color:var(--text-primary);">${displayName}</h3>
                    ${enabledBadge}
                    ${dayTradeBadge}
                </div>
                <div style="display:flex;align-items:center;gap:8px;">
                    ${positionBadge}
                    ${toggleBtn}
                </div>
            </div>
            ${holdingsHtml}
            <div style="margin-top:8px;color:var(--text-secondary);font-size:0.9em;">
                실행 주기: ${s.interval_minutes}분 | 마지막 실행: ${s.last_run || '-'}
            </div>
        </div>`;
}

function renderMarketTasks(tasks) {
    const marketTasksDiv = document.getElementById('scheduler-market-tasks');
    if (!marketTasksDiv) return;

    if (!tasks || tasks.length === 0) {
        marketTasksDiv.innerHTML = '<div class="card"><span>등록된 시장별 백그라운드 전략이 없습니다.</span></div>';
        return;
    }

    marketTasksDiv.innerHTML = tasks.map(task => {
        const running = task.running || task.state === 'running';
        const armed = isMarketTaskArmed(task);
        const progress = task.progress || {};
        const stateBadge = armed && progress.phase === 'preparing'
            ? '<span class="badge paper">전략 준비 중</span>'
            : running
            ? '<span class="badge open">현재 처리 중</span>'
            : (armed
                ? '<span class="badge open">정상 가동</span>'
                : '<span class="badge closed">미기동</span>');
        const modeBadge = task.live_trading
            ? '<span class="badge closed">실주문</span>'
            : '<span class="badge paper">관찰/Paper</span>';
        const watchCount = progress.watch_count ?? progress.watch ?? progress.candidates;
        const phaseLabels = {
            init: '초기화 중',
            preparing: '후보·세션 준비 중',
            polling: '종목 감시 중',
            warmup: '개장 준비 중',
            eod: '마감 처리 중',
            closed: '장외 대기',
            holiday: '휴장 대기',
        };
        const phaseLabel = phaseLabels[progress.phase]
            || (armed ? '예약·주기 실행 중' : '미기동');
        const progressText = progress.phase === 'preparing'
            ? `후보 준비 중 · 전략 ${progress.prepared_strategies ?? 0}/${progress.total_strategies ?? progress.strategies?.length ?? '?'}개 처리`
            : (watchCount != null
                ? `${phaseLabel} · 감시 ${Number(watchCount).toLocaleString()}개`
                : phaseLabel);
        // 태스크는 폴링 사이에 대부분 idle 로 돌아온다 — 상태값만으로는 장 마감·휴장·
        // 감시목록 0개가 전부 똑같이 보이므로, 마지막 패스가 무엇을 했는지 함께 적는다.
        const phaseDetail = progress.phase_detail
            ? ` | ${escapeHtml(progress.phase_detail)}`
            : '';
        const strategyNames = task.name === 'overseas_intraday' && Array.isArray(progress.strategies)
            ? progress.strategies : [];
        const strategyList = strategyNames.length
            ? `<div style="margin-top:8px;color:var(--text-secondary);font-size:0.9em;">
                장중 전략 ${strategyNames.length}개:
                <div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:6px;">
                    ${strategyNames.map(name => `<span class="badge paper">${escapeHtml(name.replace(/_overseas_intraday$/, ''))}</span>`).join('')}
                </div>
            </div>`
            : '';

        return `
        <div class="card" style="margin-bottom:8px;">
            <div style="display:flex;justify-content:space-between;align-items:center;gap:12px;">
                <div style="display:flex;align-items:center;gap:8px;flex-wrap:wrap;">
                    <h3 style="margin:0;color:var(--text-primary);">${escapeHtml(task.display_name || task.name)}</h3>
                    <span class="badge paper">${escapeHtml(task.market_label || task.market || '시장')}</span>
                    ${stateBadge}
                    ${modeBadge}
                </div>
                <span class="badge paper">${escapeHtml(task.mode || 'background')}</span>
            </div>
            <div style="margin-top:8px;color:var(--text-secondary);font-size:0.9em;">
                ${progressText} | 실주문 자동매매: ${task.live_trading ? '허용' : '잠금'}${phaseDetail}
            </div>
            ${strategyList}
        </div>`;
    }).join('');
}

async function startScheduler() {
    try {
        const data = await fetchSchedulerJson(schedulerUrl('/api/scheduler/start'), { method: 'POST' });
        if (data.success) {
            refreshSchedulerStatusSoon();
        }
    } catch (e) {
        alert(`스케줄러 시작 실패: ${e.message}`);
    }
}

async function stopScheduler() {
    try {
        const data = await fetchSchedulerJson(schedulerUrl('/api/scheduler/stop'), { method: 'POST' });
        if (data.success) {
            refreshSchedulerStatusSoon();
        }
    } catch (e) {
        alert(`스케줄러 정지 실패: ${e.message}`);
    }
}

async function startStrategy(name, market = schedulerMarket()) {
    try {
        const data = await fetchSchedulerJson(`/api/scheduler/strategy/${encodeURIComponent(name)}/start?market=${encodeURIComponent(market)}`, { method: 'POST' });
        if (data.success) {
            refreshSchedulerStatusSoon();
        }
    } catch (e) {
        alert(`전략 시작 실패: ${e.message}`);
    }
}

async function stopStrategy(name, market = schedulerMarket()) {
    try {
        const data = await fetchSchedulerJson(`/api/scheduler/strategy/${encodeURIComponent(name)}/stop?market=${encodeURIComponent(market)}`, { method: 'POST' });
        if (data.success) {
            refreshSchedulerStatusSoon();
        }
    } catch (e) {
        alert(`전략 정지 실패: ${e.message}`);
    }
}

async function updateMaxPositions(name, currentMax, market = schedulerMarket()) {
    const newVal = prompt(`'${name}' 전략의 최대 보유 포지션 수를 입력하세요:`, currentMax);
    if (newVal === null) return; // Cancelled
    
    const parsed = parseInt(newVal, 10);
    if (isNaN(parsed) || parsed < 1) {
        alert('1 이상의 올바른 숫자를 입력하세요.');
        return;
    }

    try {
        const data = await fetchSchedulerJson(`/api/scheduler/strategy/${encodeURIComponent(name)}/max-positions?market=${encodeURIComponent(market)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ max_positions: parsed })
        });
        if (data.success) {
            refreshSchedulerStatusSoon();
        }
    } catch (e) {
        alert(`포지션 수 변경 실패: ${e.message}`);
    }
}


function buildSchedulerHistoryTabs(strategies) {
    const tabContainer = document.getElementById('scheduler-history-tabs');
    if (!tabContainer) return;

    const items = [
        { key: '전체', label: '전체' },
        ...strategies.map(s => ({ key: s.name, label: s.display_name || s.name })),
    ];
    tabContainer.innerHTML = items.map(item =>
        `<button class="sub-tab-btn${item.key === currentSchedulerFilter ? ' active' : ''}" onclick="filterSchedulerHistory('${item.key}', this)">${item.label}</button>`
    ).join('');
}

function filterSchedulerHistory(strategyName, btnElement) {
    currentSchedulerFilter = strategyName;

    const tabContainer = document.getElementById('scheduler-history-tabs');
    if (tabContainer) {
        tabContainer.querySelectorAll('.sub-tab-btn').forEach(b => b.classList.remove('active'));
        if (btnElement) {
            btnElement.classList.add('active');
        } else {
            const match = Array.from(tabContainer.querySelectorAll('.sub-tab-btn')).find(
                b => b.getAttribute('onclick') && b.getAttribute('onclick').includes(`'${strategyName}'`)
            );
            if (match) match.classList.add('active');
        }
    }

    const filtered = strategyName === '전체'
        ? allSchedulerHistory
        : allSchedulerHistory.filter(h => h.strategy_name === strategyName);
    if (window.Paginator) window.Paginator.reset('scheduler-history');
    renderSchedulerHistory(filtered);
}

function renderSchedulerHistory(history) {
    const tbody = document.getElementById('scheduler-history-body');
    if (!tbody) return;

    ensureTableInCard(tbody.closest('table'));

    if (!history || history.length === 0) {
        let emptyMessage = '실행 이력이 없습니다.';
        if (overseasIntradayProgress?.phase === 'preparing') {
            emptyMessage = '후보를 준비 중입니다. 준비가 끝나면 종목 감시가 시작되고, 매매 조건을 충족한 신호가 여기에 표시됩니다.';
        } else if (overseasIntradayProgress?.phase === 'polling') {
            const count = Number(overseasIntradayProgress.watch_count || 0);
            emptyMessage = count > 0
                ? `${count}개 종목 감시 중입니다. 아직 매매 조건을 충족한 신호가 없습니다.`
                : '현재 감시할 종목이 없습니다. 후보 데이터와 전략 조건을 확인 중입니다.';
        }
        tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;padding:15px;">${emptyMessage}</td></tr>`;
        const ctrl = document.getElementById('scheduler-history-pagination');
        if (ctrl) ctrl.innerHTML = '';
        return;
    }

    const pageData = window.Paginator
        ? window.Paginator.paginate('scheduler-history', history, 'scheduler-history-pagination',
            () => renderSchedulerHistory(history))
        : history;
    tbody.innerHTML = pageData.map(h => {
        const isSizingSkip = h.action === 'BUY' && Number(h.qty || 0) <= 0 && String(h.reason || '').startsWith('sizing_skip:');
        const actionClass = isSizingSkip ? '' : (h.action === 'BUY' ? 'text-red' : 'text-blue');
        const actionLabel = isSizingSkip ? '스킵' : (h.action === 'BUY' ? '매수' : '매도');
        const statusIcon = h.api_success ? '' : ' <span title="API 주문 실패" style="color:orange;">⚠</span>';

        let returnRateHtml = '<td>-</td>';
        if (h.action === 'SELL' && h.return_rate != null) {
            const ror = parseFloat(h.return_rate);
            const rorClass = ror > 0 ? 'text-red' : (ror < 0 ? 'text-blue' : '');
            const sign = ror > 0 ? '+' : '';
            returnRateHtml = `<td class="${rorClass}"><strong>${sign}${ror.toFixed(2)}%</strong></td>`;
        }

        return `<tr>
            <td style="white-space:nowrap;">${h.timestamp}</td>
            <td>${h.strategy_name}</td>
            <td><a href="/stock?code=${h.code}" target="_blank" class="stock-link">${h.name}(${h.code})</a></td>
            <td class="${actionClass}"><strong>${actionLabel}</strong>${statusIcon}</td>
            <td>${Number(h.price).toLocaleString()}</td>
            <td>${h.qty ?? 1}</td>
            ${returnRateHtml}
            <td style="font-size:0.85em;">${h.reason}</td>
        </tr>`;
    }).join('');
}

function startSchedulerPolling() {
    stopSchedulerPolling();
    schedulerPollingId = setInterval(loadSchedulerStatus, 10000);
    disconnectSchedulerSSE();
}

function stopSchedulerPolling() {
    if (schedulerPollingId) {
        clearInterval(schedulerPollingId);
        schedulerPollingId = null;
    }
    disconnectSchedulerSSE();
}

function connectSchedulerSSE() {
    if (schedulerEventSource) return;
    schedulerEventSource = new EventSource(schedulerUrl('/api/scheduler/stream'));
    schedulerEventSource.onmessage = function(event) {
        try {
            const signal = JSON.parse(event.data);
            allSchedulerHistory.unshift(signal);
            if (allSchedulerHistory.length > 200) {
                allSchedulerHistory = allSchedulerHistory.slice(0, 200);
            }
            filterSchedulerHistory(currentSchedulerFilter);

            fetchSchedulerJson(schedulerUrl('/api/scheduler/status'))
                .then(data => {
                    renderSchedulerStatus(data);
                    syncSchedulerRealtimeState(data);
                })
                .catch(() => {});
        } catch (e) {
            console.error('[Scheduler SSE] parse error:', e);
        }
    };
    schedulerEventSource.onerror = function() {
        console.warn('[Scheduler SSE] connection error, will auto-reconnect');
    };
}

function disconnectSchedulerSSE() {
    if (schedulerEventSource) {
        schedulerEventSource.close();
        schedulerEventSource = null;
    }
}
