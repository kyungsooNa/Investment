/* view/web/static/js/balance.js — 계좌 잔고 조회 */

let balanceSortState = { key: null, dir: 'asc' };
let balanceStocksCache = [];
let balanceSummaryCache = {};
let balanceAccInfoCache = {};
let currentBalanceExchange = 'KRX';

function toggleBalanceExchange(exchange, btn) {
    if (currentBalanceExchange === exchange) return;
    currentBalanceExchange = exchange;
    // 버튼 active 상태 갱신
    const btns = document.querySelectorAll('.balance-exchange-btn');
    btns.forEach(b => b.classList.remove('active'));
    if (btn) btn.classList.add('active');
    loadBalance(exchange);
}

function renderBalanceTable() {
    const div = document.getElementById('balance-result');
    const summary = balanceSummaryCache;
    const accInfo = balanceAccInfoCache;
    const stocks = [...balanceStocksCache];
    const badgeClass = (accInfo.type === '실전투자') ? 'real' : 'paper';

    if (balanceSortState.key && stocks.length > 1) {
        const key = balanceSortState.key;
        const dir = balanceSortState.dir === 'asc' ? 1 : -1;
        stocks.sort((a, b) => {
            let va, vb;
            if (key === 'prdt_name') {
                va = a.prdt_name || '';
                vb = b.prdt_name || '';
                return dir * va.localeCompare(vb, 'ko');
            } else if (key === 'hldg_qty') {
                va = parseInt(a.hldg_qty || 0);
                vb = parseInt(b.hldg_qty || 0);
            } else if (key === 'pchs_avg_pric') {
                va = parseInt(a.pchs_avg_pric || 0);
                vb = parseInt(b.pchs_avg_pric || 0);
            } else if (key === 'prpr') {
                va = parseInt(a.prpr || 0);
                vb = parseInt(b.prpr || 0);
            } else if (key === 'evlu_pfls_rt') {
                va = parseFloat(a.evlu_pfls_rt || 0);
                vb = parseFloat(b.evlu_pfls_rt || 0);
            }
            return dir * (va - vb);
        });
    }

    const sortClass = (key) => {
        if (balanceSortState.key !== key) return 'sortable';
        return `sortable sort-${balanceSortState.dir}`;
    };

    const exchLabel = accInfo.exchange === 'NXT' ? 'NXT' : 'KRX';
    const exchBadgeClass = accInfo.exchange === 'NXT' ? 'nxt' : 'krx';

    let html = `
        <div class="card">
        <div class="balance-summary" style="display: flex; justify-content: space-between; align-items: center;">
            <div>
                <p>
                    <strong>계좌번호:</strong> ${accInfo.number}
                    <span class="badge ${badgeClass}" style="margin-left:5px; font-size:0.8em;">${accInfo.type}</span>
                    <span class="badge ${exchBadgeClass}" style="margin-left:5px; font-size:0.8em;">${exchLabel}</span>
                </p>
                <p><strong>총 평가금액:</strong> ${parseInt(summary.tot_evlu_amt || 0).toLocaleString()}원</p>
                <p><strong>예수금:</strong> ${parseInt(summary.dnca_tot_amt || 0).toLocaleString()}원</p>
                <p><strong>평가손익:</strong> ${parseInt(summary.evlu_pfls_smtl_amt || 0).toLocaleString()}원</p>
            </div>
            <div>
                <button id="sell-all-btn" class="btn btn-sell" onclick="sellAllStocks()">전체 일괄매도</button>
            </div>
        </div>
        <table class="data-table">
            <thead>
                <tr>
                    <th class="${sortClass('prdt_name')}" onclick="sortBalance('prdt_name')">종목</th>
                    <th class="${sortClass('hldg_qty')}" onclick="sortBalance('hldg_qty')">보유수량</th>
                    <th class="${sortClass('pchs_avg_pric')}" onclick="sortBalance('pchs_avg_pric')">매입가</th>
                    <th class="${sortClass('prpr')}" onclick="sortBalance('prpr')">현재가</th>
                    <th class="${sortClass('evlu_pfls_rt')}" onclick="sortBalance('evlu_pfls_rt')">수익률</th>
                </tr>
            </thead>
            <tbody>
    `;

    if (stocks.length === 0) {
        html += `<tr><td colspan="5" style="text-align:center;">보유 종목이 없습니다.</td></tr>`;
    } else {
        stocks.forEach(s => {
            const profit = parseFloat(s.evlu_pfls_rt || 0);
            const colorClass = profit > 0 ? 'text-red' : (profit < 0 ? 'text-blue' : '');
            html += `
                <tr>
                    <td data-valuation-code="${s.pdno}"><a href="/stock?code=${s.pdno}" target="_blank" class="stock-link">${s.prdt_name}</a><br><small>(${s.pdno})</small></td>
                    <td>${s.hldg_qty}</td>
                    <td>${parseInt(s.pchs_avg_pric).toLocaleString()}</td>
                    <td>${parseInt(s.prpr).toLocaleString()}</td>
                    <td class="${colorClass}">${profit.toFixed(2)}%</td>
                </tr>
            `;
        });
    }
    html += `</tbody></table></div>`;
    div.innerHTML = html;
    if (typeof ValuationBadge !== 'undefined') ValuationBadge.attachToRows(div, 'domestic');
}

function sortBalance(key) {
    if (balanceSortState.key === key) {
        balanceSortState.dir = balanceSortState.dir === 'asc' ? 'desc' : 'asc';
    } else {
        balanceSortState.key = key;
        balanceSortState.dir = 'asc';
    }
    renderBalanceTable();
}

function _showBalanceSkeleton() {
    const div = document.getElementById('balance-result');
    if (!div) return;
    const rows = Array(5).fill(0).map(() => `
        <tr class="skeleton-row">
            <td><span class="skeleton-bar"></span></td>
            <td><span class="skeleton-bar"></span></td>
            <td><span class="skeleton-bar"></span></td>
            <td><span class="skeleton-bar"></span></td>
            <td><span class="skeleton-bar"></span></td>
        </tr>`).join('');
    div.innerHTML = `
        <div class="card">
            <div class="balance-summary" style="margin-bottom:12px;">
                <p style="margin-bottom:6px;"><span class="skeleton-bar" style="width:180px;"></span></p>
                <p style="margin-bottom:6px;"><span class="skeleton-bar" style="width:140px;"></span></p>
                <p style="margin-bottom:6px;"><span class="skeleton-bar" style="width:120px;"></span></p>
                <p><span class="skeleton-bar" style="width:130px;"></span></p>
            </div>
            <table class="data-table">
                <thead><tr>
                    <th>종목</th><th>보유수량</th><th>매입가</th><th>현재가</th><th>수익률</th>
                </tr></thead>
                <tbody>${rows}</tbody>
            </table>
        </div>`;
}

async function loadBalance(exchange) {
    const exch = exchange || currentBalanceExchange || 'KRX';
    currentBalanceExchange = exch;

    // 서버 하이드레이션 데이터 확인 (초기 fetch 워터폴 제거)
    if (!exchange) {
        const dataScript = document.getElementById('page-initial-data');
        if (dataScript) {
            try {
                const json = JSON.parse(dataScript.textContent);
                dataScript.remove(); // 1회 소비 후 삭제 (상태 오염 방지)
                if (json && json.rt_cd === "0") {
                    balanceSummaryCache = (json.data?.output2?.length > 0) ? json.data.output2[0] : {};
                    balanceStocksCache = json.data?.output1 || [];
                    balanceAccInfoCache = json.account_info || { number: '-', type: '-' };
                    balanceSortState = { key: null, dir: 'asc' };
                    renderBalanceTable();
                    return;
                }
            } catch (_) { /* 파싱 실패 시 일반 fetch로 폴백 */ }
        }
    }

    _showBalanceSkeleton();
    try {
        const res = await fetchWithTimeout(`/api/balance?exchange=${exch}`);
        const json = await res.json();

        if (json.rt_cd !== "0") {
            div.innerHTML = `<p class="error">실패: ${json.msg1}</p>`;
            return;
        }

        balanceSummaryCache = (json.data.output2 && json.data.output2.length > 0) ? json.data.output2[0] : {};
        balanceStocksCache = json.data.output1 || [];
        balanceAccInfoCache = json.account_info || { number: '-', type: '-' };
        balanceSortState = { key: null, dir: 'asc' };

        renderBalanceTable();

    } catch (e) {
        if (e.name === 'AbortError') {
            div.innerHTML = `<p class="error">요청 시간이 초과되었습니다. 다시 시도해주세요.</p>`;
        } else {
            div.innerHTML = `<p class="error">오류: ${e}</p>`;
        }
    }
}

async function sellAllStocks() {
    if (!confirm("정말 모든 보유 주식을 시장가로 일괄 매도하시겠습니까?")) {
        return;
    }

    const btn = document.getElementById('sell-all-btn');
    if (btn) {
        btn.disabled = true;
        btn.innerText = "매도 진행 중...";
    }

    try {
        const res = await fetch('/api/balance/sell_all', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' }
        });

        const json = await res.json();
        if (res.ok) {
            alert(json.message || "일괄 매도가 완료되었습니다.");
            loadBalance(); // 매도 후 잔고 테이블 새로고침
        } else {
            alert("오류 발생: " + (json.detail || "알 수 없는 오류"));
        }
    } catch (e) {
        alert("요청 중 오류가 발생했습니다: " + e);
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerText = "전체 일괄매도";
        }
    }
}
