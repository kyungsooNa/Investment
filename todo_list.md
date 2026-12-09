# Investment Trading App - 남은 To-Do

최종 업데이트: 2026-11-16 (**#1077~#1094 대조** — 아래 문단). 앞선 대조: 2026-11-07 (**#1012~#1076 대조**). 앞선 갱신: 2026-11-02 (1-8 첫 유효 PIT 캡처·소급 복원 5/30), 2026-10-15 (1-8 유효 캡처 파일럿 실행). 앞선 대조: 2026-09-30 (**#980~#1000 21건 대조**). 핵심 판정: ① #985 이후 캡처 품질은 09-28/29 재통과했고 전체 유효 코퍼스는 12거래일이 됐다 — 실캡처 분봉·호가 fixture를 회귀 테스트에 편입해 1-5의 "통과 fixture 대기"를 해제했다. ② #899~#901 뒤 #1000(불명확 강제청산 매도 대사)이 추가되어 0-2가 정한 승격 조건을 충족했다 — `docs/force_exit_contracts.md`와 구조 가드를 신설했다. ③ #981 알림 구조 가드 뒤에도 #984(보강 데이터 재발송)·#998(서로 다른 URL의 동일 기간 중복)이 발생했다. 새 sender 누락은 막았지만 **기존 sender 내부의 동일 사건 판정 계약**은 고정하지 못한 사각지대라 M-5 후속으로 남긴다. 나머지는 기존 축에 귀속했다: 즐겨찾기 표시(#983), 캡처 슬롯(#990), 앱/태스크 장애복구(#992/#997), 주문복구·로그(#989/#993/#996/#1000), 국내 VBO 후보 정제(#994/#995), 미국 전략 가시성(#999), UI/대시보드/조회성능(#987/#988/#991). 앞선 갱신: 2026-09-17 (#940~#979 대조 및 M-5/1-5 후속 등재), 2026-08-30 (M-9 계약 가드·해외 잠금 사유 정정), 2026-08-26 (M-9 계약 문서 신설).

**2026-10-03 추가 대조 (#1001~#1011)**: 계약 고정 테스트(#1001 강제청산·replay, #1002 무역 릴리스 의미)와 알림 정리(#1003 미국장 알림 형식 통일, #1008 제주 미도착 대기 알림 생략)는 기존 M-5/0-2/1-5 축의 완료분이다. 1-8 은 검증 준비 대시보드(#1004)와 캠페인 러너(#1009)로 **도구가 갖춰졌고 남은 것은 로컬 캡처 코퍼스로의 실제 파일럿 실행**이다. 해외 전략 설정 버전 기록(#1005)은 O-4/Phase 5 표본의 버전 구분 근거다. 운영 백업·복구 점검(#1006/#1010)은 M-12 장애복구 축, 기업행위 원장·워크플로(#1007/#1011)와 RSI2 종가 베팅 실행 보강(#1011)은 백테스트·라이브 parity 축에 귀속하며 새 실행 항목은 열지 않는다. 같은 날 0-3 첫 항목(자동 경로 누출 확인)을 완료했다.

**2026-10-15 1-8 파일럿 결과**: 품질 게이트를 통과한 19거래일로 활성 7전략을 재실행해 전부 완료했지만 BUY/SELL/REJECTED가 모두 0건이었다. PIT base 후보는 19일 중 18일에 존재했고 후보-일 관측치는 112건(일평균 5.89)이므로, 과거의 "현재 premium universe가 비어서 후보 없음" 진단은 이번 결과를 설명하지 못한다. 현재 좁혀진 원인은 **후보 이후 매수 신호가 생성되지 않았으나 어느 필터에서 탈락했는지 period journal이 기록하지 않는 관측 공백**이다. 상세 근거는 `reports/validation_campaign_20261015.md`에 남겼다. walk-forward/Monte Carlo는 유효일 30개 중 19개라 계속 대기한다.

**2026-11-07 추가 대조 (#1012~#1076, 65건)**: 크리티컬 패스는 불변 — 1-8 walk-forward 는 새 PIT 프로그램매매 계약 기준 5/30 이라 **데이터 축적만 남았고 코드로 앞당길 수 없다**. 귀속은 다음과 같다.
- **이미 본문에 날짜로 반영된 것 (PR 번호만 보강)**: 1-8 검증 계측 #1028/#1029/#1045~#1050/#1064/#1068/#1071/#1072 · 1-6 journal #1051/#1054/#1055/#1063 · M-13 표본 정합 #1014 · 0-3 시간외 주문 전략 경로 거절 #1012 · M-12 degrade 기동 운영자 알림 #1013.
- **새 실행 항목을 연 것**: ① 국내/미국 Minervini Stage2 전략(#1031/#1032, 후속 #1033/#1035/#1059)은 둘 다 `enabled=False` 인데 `ACTIVE_BACKTEST_STRATEGIES` 밖이라 1-8 캠페인이 검증하지 않는다 → 1-8 항목. ② 인버스 ETF 전략 로직이 4차례 바뀌었다(#1025 진입·#1053 수익보호·#1058 장중 반전가드+1분 주기·#1073 실호가 진입). gate 정책이 아니라 전략 로직 변경이고 `enabled=False` 유지라 Phase 4 "선구현 금지" 위반은 아니지만, **R-2 Phase 2 백테스트 수치(#595)는 현행 로직 기준이 아니다** → R-2 항목. 미국 인버스 ETF dry-run(#1075)도 같은 축이다. ③ VBO 에 20일 연환산 변동성 70% 상한 필터가 추가됐다(#1019, 조회 실패 시 fail-open) — 활성 전략의 진입 조건 변경이라 1-6 의 VBO 표본(10-26 PF 0.709)은 필터 전후가 섞여 있다 → 1-6 항목.
- **기록만 (새 항목 없음)**: 국내 전략 dry-run 설정(#1060, 기본 `strategy_scheduler_dry_run: false`)·개장 대사가 dry-run 포지션을 지우지 않게 보존(#1074) → 1-6. 웹 `update-and-restart`(#1020)는 실계좌 프로세스를 원격으로 갱신·재시작하는 표면이라 운영 안전 기준에 기록했다(관리자 위험 API 목록 등록, `pull --ff-only`, 추적 변경 있으면 거절). 실시간 틱 품질 판정이 오래됐거나 영업일이 다른 직전가를 기준으로 급변을 판정하던 오탐 수정(#1076)은 **품질 실패 ERROR 알림 제거를 동반**해 이후 품질 실패는 로그로만 남는다 — 2-4 무틱 진단과는 별개 축. 해외 후보 다양화·조회(#1016/#1017/#1034)는 O-5 축이며 장중 후보 구성이 바뀌어 O-4 표본의 버전 경계(#1005 설정 버전 기록)로 구분한다.
- **관찰 (M-5)**: 09-30 의미 계약 보강 이후 알림 계열 변경이 다시 9건이다(#1018/#1021 거래량 급증 종목설명 · #1025 사이드카 · #1026 YouTube 신뢰성 · #1030 지수 복구 등락률 · #1037 기동 catch-up 티켓 유실 · #1061 catch-up 임계 첫 관측 표기 · #1069 VI 상태 · #1070 운영자 알림 resolve 시 source 보존). 커밋 기준으로 **동일 사건 중복·dedup 재발은 없고** 다수가 내용·형식 보강이라 승격하지 않는다. 신뢰성 수정(#1037/#1070)이 다시 나면 재판정한다.
- **기능·UI (실행 축 없음)**: 공시 AI 투자영향 점수 #1015/#1027/#1041 · 투자자 수급 리포트/차트 #1036/#1040 · 주도 테마 카드 #1023/#1024 · 중간 거래 비교 #1038 · 홈/지수/차트 UI #1022/#1039/#1042~#1044/#1052/#1056/#1057/#1062/#1065~#1067.

**2026-11-16 추가 대조 (#1077~#1094, 18건)**: 크리티컬 패스는 불변이다. 새 PIT 계약 기준 로컬 유효일은 **14/30**(최신 20261116, 품질 파일 오류 0)이고, 30일 미만이면 주간 캠페인이 `waiting_for_data`로 대기하므로 남은 것은 데이터 축적이다.
- **1-8 검증 운영**: Minervini Stage2 replay 검증(#1077), 스킵/완료 상태 분리(#1080), 결과 대시보드·설정 버전 추적(#1081/#1082), 주간 캠페인 자동화(#1085), 준비도 API 복원·현행 계약 일치(#1090/#1091)는 검증을 자동화·가시화했지만 30일 게이트를 바꾸지 않는다. Minervini 배포 후 소스가 들어온 유효일은 **6/30**(후보 비어 있지 않은 날 5일)이라 전체 14일 코호트와 별도로 읽는다.
- **1-6 표본 구분**: dry-run 표본을 실전 수익성 게이트에서 제외(#1078)하고 주문 알림에도 dry-run 출처를 표시(#1089)해 기존 source 분리 계약을 보강했다.
- **R-2 현행화**: 현행 진입·청산 replay(#1079), 외국인+기관 순매도·반도체 약세 필터(#1083), 장중 진입 체크 가시화(#1093), 백테스트 필터 parity(#1094)를 R-2에 반영했다. 최종 현행 결과는 29거래·승률 44.8%·복리 +38.25%·MDD -5.83%이며 별도 후속 항목은 열지 않는다.
- **기록만 (새 항목 없음)**: 총/일별 거래 수 표기 명확화(#1084), 공시 알림 중간·분기 비교(#1086/#1087), VI 알림 상세화(#1088)는 기능·내용 보강이다. 기동 시 정상 킬스위치 상태와 오래된 active 알림의 대사(#1092)는 M-12에 귀속한다. M-5의 동일 사건 중복·dedup 실패는 재발하지 않아 새 실행 항목을 열지 않는다.

대조 범위의 문서·가드 전용 머지 #980(todo 대조), #982(coverage/bootstrap/시장 교차 제어 가드), #986(해외 dry-run 근거 갱신)는 각 완료 기록과 O-4 최신 리포트에 이미 반영되어 새 실행 축을 만들지 않았다.

이 문서는 **현재 남은 실행 항목**만 추린 목록이다. 완료된 구현 상세·완료 체크·과거 세션 요약은 git/PR과 리포트 파일로 추적하고 본 문서에서 제거한다.

정리 원칙:

- 실전 계좌 보호와 주문 안정성을 최우선으로 둔다.
- 이미 적용된 항목은 새 기능으로 다시 넣지 않고, 검증/고도화 과제로만 남긴다.
- 후보군 관리는 기존 `OneilUniverseService` / `SubscriptionPolicy` 공통 파이프라인 확장 과제로 본다.
- 주문/브로커/스케줄러 변경은 테스트 hang 가이드와 paper/real 분기 검증을 함께 적용한다.
- `VolumeBreakoutStrategy`, `VolumeBreakoutLiveStrategy`, `TraditionalVolumeBreakoutStrategy`, `GapUpPullbackStrategy`, `ProgramBuyFollowStrategy`, `MomentumStrategy`는 비활성/레거시이므로 신규 연결·개선 우선순위에서 제외한다.
- 항목 번호(0-1, 1-5, 2-4 등)는 기존 PR·리포트·메모 참조 보존을 위해 유지하고, **문서 배치만 우선 처리 순서**를 따른다.

---

## 우선 처리 순서 (2026-08-30 문서 점검 반영)

리뷰 핵심 판단: 운영 인프라·리스크 규율(킬스위치 영속화·RiskGate·tiered force-exit·profitability gate·캐너리 사이징)은 갖춰졌다. 남은 크리티컬 패스는 **엣지(수익성) 입증**이다. 엣지의 원천으로 삼는 수급 필터(체결강도·프로그램매매)가 장중 히스토리 부재로 백테스트 검증 불가능한 상태이므로, 검증 데이터 축적을 지금 시작하는 것이 최우선이다.

**2026-08-30 갱신 — 리스크의 성격이 바뀌었다(우선순위는 불변).** 나흘간 머지 14건 중 8건이 해외 계열이고, 그 내용이 실전 전환 안전장치(포지션 영속화·kill switch 배선·USD 리스크게이트·청산 재시도·개장/체결 대사 자동화·리스크 기반 사이징)다. 즉 **해외 실주문을 막던 것이 "인프라 부재"에서 "엣지 미입증" 하나로 좁혀졌다.** 크리티컬 패스는 그대로 엣지 입증이지만, 이제 잠금이 플래그 한 줄뿐이고 **코드에 적힌 잠금 사유는 이미 사실과 다르다**(Phase 5 항목 참조) — 문서가 아니라 코드를 읽고 판단하는 사람이 잠금을 풀 수 있는 상태다. 같은 기간 국내에서는 #936 이 2026-07-08 에 "캡처 전용, 주문 경로 불변" 으로 한정했던 랭킹 보충을 **VBO 트레이딩 후보 경로로 넘겼다**(Pool B 항목 참조).

**2026-09-17 갱신 — 크리티컬 패스는 불변, 그러나 그 위에서 한 칸 되밀렸다.** 18일간 머지 40건 중 해외(미국장) 계열이 여전히 최대(#940/#952~#956/#959/#967~#971/#975 등 14건)이고 무역·알림 계열이 그 다음(#947~#951/#957/#966/#974/#977/#979 10건)이다. 엣지 입증의 전제인 **캡처 코퍼스**에서는 진전이 아니라 후퇴가 있었다 — #964 가 08-18 커버리지 보장을 되돌렸다(위 5-① · 1-5 항목). 코퍼스가 다시 invalid 로 떨어지면 1-8(백테스트 재실행)의 해제 조건 (a)가 같이 막히므로, 이번 점검의 최우선 확인 항목으로 둔다. 한편 08-30 에 '우선' 으로 올렸던 **Pool B 랭킹 보충의 시총 하한 우회는 #979 로 fail-closed 복원 완료**다(실계좌 주문 경로 항목이라 여기 기록한다).

1. **[즉시 착수 — 엣지 검증 크리티컬 패스]**
   - 0-2 강제청산 절반 유출 수정 **실장 검증 완료** (PR #700, 2026-07-22 tier1/tier2 flat 종료 실증 + 2026-07-23 익일 대사로 고아 미증가 확인). 오염 5건 플래그는 코드 완료(#831) — 남은 것은 프로덕션 DB 적용 실행·기존 고아 10종목 처리 방침뿐. 엣지 검증 선행 조건은 해소.
   - 1-5 장중 microstructure 캡처 **상시 가동** (blocked 해제 단계 자체가 착수 항목) — 태스크 배선 완료(#618), 코퍼스 축적 중, 1일차 품질 결함 보정 + 체결강도 장중 시계열 배선 완료(2026-07-04), QC 1주차 양호 판정 + 거래대금 랭킹 보충으로 코퍼스 폭 확대(2026-07-08)
   - 1-6 shadow/paper/소액 canary journal 축적 (운영 상시 — 무틱 블로커와 독립)
   - **(신규 2026-08-30) Pool B 랭킹 보충의 트레이딩 경로 편입(#936) 검증** — 07-08 결정("캡처 전용, 주문 경로 불변")을 넘긴 변경이고 실계좌 주문 경로라 위 축적보다 먼저 판단한다. 상세는 Pool B 항목.
   - **실캡처 replay fixture 편입 완료 (2026-09-30)** — 09-29 유효 캡처의 실제 분봉·호가·품질 sidecar를 최소 fixture로 고정했다. 다음 단계는 12개 유효 거래일을 이용한 1-8 파일럿 재실행과 0거래 원인 재진단이다. walk-forward/Monte Carlo 판정은 표본이 더 쌓일 때까지 보류한다.
2. **[외부 블로커 — 병행 진행]**
   - 2-4 WebSocket 무틱 — KIS 에스컬레이션 **접수 대기** (패키지 준비 완료 #630, 남은 액션은 실제 접수뿐; 무틱 보통주만 — ETF/우선주는 무틱 수용으로 종결)
3. **[확대·전환 전 필수 게이트]**
   - 0-1 실전 체결필드 fixture · 2-2 KIS 유량 한도 실측 (실전 전환 직전, 외부 의존)
4. **[데이터·정책 대기]**
   - 1-8 백테스트 재실행 (**2026-11-16 현재: 새 PIT 프로그램매매 계약 기준 유효 캡처 14/30 — 16일 축적만 남음**. 진단 계측·replay 배선은 10-25 완료. Minervini Stage2 는 11-07 검증 경로 편입 완료, 배포 후 유효 캡처 6/30)
   - 1-7 DSR hard threshold (canary 데이터 후) · R-2 Phase 4 (베어 paper 데이터 후) · 해외 Phase 5 (**안전장치는 #934/#935 로 완료 — 남은 것은 엣지 입증과 canary 배선뿐**, O-6 참조)
   - O-4 해외 dry-run 확장 전략(PP/BGU/CB/RSI2/OSB) would-be 성과 축적 → 전략별 엣지 판정. **2026-09-21 재집계 완료**: 08-24~09-21 통합 리포트에서 RSI2만 일봉 재구성 기준 canary 후보였으나 장중 교차표본이 1건뿐이라 전환은 보류한다. 상세는 O-4 항목.
5. **[착수 가능 — 외부 의존 없음]**
   - **알림 동일 사건 판정 계약 고정(M-5 후속) — 2026-09-30 완료** — #981 구조 가드는 새 `send_*` 누락을 잡지만, #984/#998처럼 기존 무역 알림 sender 안에서 URL이 다른 동일 기간 릴리스와 보강 데이터 재발송을 구분하는 의미 계약은 잡지 못했다. `(phase, period_label)` 동일성·"새 필드가 생긴 경우에만 1회 재발송"을 문서와 테스트로 고정했다.
   - **① 캡처 후보 PRICE 동반구독 회수(#964)의 코퍼스 영향 확인·결정 — 2026-09-21 완료** — 09-09~09-18 8거래일 전부 품질 게이트 실패와 ES/호가 커버리지 하락을 확인하고 캡처 후보 전체의 LOW PRICE 동반구독을 복원했다. 상세는 1-5 항목.
   - **② 알림 계약표 갱신 + 계약 가드 신설 (M-5 → M-9 패턴 적용) — 2026-09-17 완료** — `docs/notification_alert_contracts.md` 의 계약표 7행이 08-18 이후 추가된 알림 5종을 담지 않는다. 그 사각지대에서 #950(중복 첨부 문구)·#957(release dedup 키 정규화)이 실제로 재발했다 — **M-5 가 문서화로 잦아들게 한 바로 그 실패 모드**다. M-9 는 문서에 더해 구조 가드(`test_quote_subscription_contract_guard.py`)까지 걸었는데 알림 쪽엔 가드가 없다(실측: `grep notification_alert_contracts tests/` 0건). 상세는 M-5 항목.
   - **M-9 시세 갱신/캐시 키/구독 슬롯 계약 고정** — M-5 관찰 조건 충족(4일간 9건)으로 승격. 위 1~4번이 전부 외부 데이터·실계좌·사용자 결정에 막혀 있는 동안 **자체적으로 진행 가능한 유일한 실질 항목**이다. 알림 계약(`docs/notification_alert_contracts.md`) 이 같은 방식으로 재발을 잦아들게 한 선례가 있다.
     - **2026-08-30 완료**: 문서(#926) + 계약 가드 테스트(`test_quote_subscription_contract_guard.py`). 상세는 M-9 항목.
   - **해외 실주문 잠금 사유 주석 정정 — 2026-08-30 완료**. 낡은 두 사유를 걷어내고 실제 사유(엣지 미입증)와 근거 리포트를 `overseas_bootstrap.py` docstring 에 명시했다. 동작 변경 없음. 상세는 Phase 5 항목.
6. **[조건부·저위험 상시]**
   - Pool B 완화 (**캡처 우회 적용 2026-07-08 — 트레이딩 완화는 시장 회복 후 재판단**) · 2-6 핫패스 (보류) · 3-4 lifecycle 분해 (정책 합의 시 — S-1 시장 분리 구조를 전제로) · X-4 주기적 뉴스 수집(조건부·큰 작업) · T-0/R-6 (선택/관찰)
   - **관찰만 (조치 열지 않음)**: 0-2 강제청산 계열 재발 3건(08-26 이후 추가 0건 — 잦아드는 중) · D-1 관세/무역 계열(**2026-09-17 재판정: 승격 보류 유지** — 7건이 더 났으나 다수가 신규 엔드포인트·신규 파싱 동반이라 08-30 이 정한 기준("새 엔드포인트를 추가하지 않은 상태에서 기존 경로의 장애·스펙 수정 재발")에 걸리지 않는다. 단 **알림 하위 축 2건(#950/#957)은 M-5 로 귀속**해 위 5-②에서 다룬다. 근거는 D-1 항목)
   - **판단 대기 (저비용)**: ~~M-2 커버리지 회귀 방지 가드~~ · ~~M-2 가드 사각지대(bootstrap)~~ · ~~S-1 시장별 시작/정지 교차 경로 테스트~~ (**2026-09-17 3건 모두 완료** — CI `--cov-fail-under=94` · `MODULE_BUDGETS` · `test_it_scheduler_market_cross_control.py`) · ~~D-2 다이제스트 AI 한도 소비 확인~~ (**2026-09-21 완료** — `youtube` usage type 25일·365회, 인터랙티브 풀 최대 33/80)
7. **[실계좌 장중에서만 확인 가능 — 코드 완료]**
   - M-8 현재가 거래소 분리(KRX/NXT) 4건 실계좌 확인 (#871/#872, 2026-08-21 등재 이후 진전 없음)
8. **[착수 결정 대기 — 새 작업축]**
   - K-1 키움 REST 연동: Phase 4~7 **mock 범위 완료**(#889~#892, 2026-08-23) — 남은 것은 실 키 발급 후 스모크(1차 완료 판정)와 Phase 8~9 착수 범위 결정. 크리티컬 패스(엣지 입증) 아래이나, 2-4 무틱의 유일한 자체 우회로 후보이기도 하다.
   - D-1 관세/무역 데이터를 매매 신호로 연결할지 · D-2 다이제스트 채널/주기 정책 문서화 여부

---

## X. 외부 API 키 준비 [즉시]

### X-1. OpenDART API 인증키 발급 및 공시 모니터 활성화 [완료 — 실운영 확인 2026-07-23]

- [x] API 키 발급·`config.yaml` 저장(`enabled: true`) · 재시작 후 `data/dart_disclosures.db` 생성·태스크 실행 · 실제 수신 검증 — `data/dart_disclosures.db`가 07-20~07-22 3거래일 762건(삼성전자·SK하이닉스 등)을 스코어링·AI요약과 함께 실시간 축적 중임을 DB 조회로 확인. X-2~X-4가 이 경로 위에서 이미 구현·검증됨.

- [x] **네트워크 오류 소음 분리 (2026-08-29, #937)** — `DartApiError.status == "NETWORK"` 는 warning 로그 + 이번 폴링만 건너뛰고(운영 알림 없음), 그 외 API 오류는 기존대로 error + 운영 알림을 낸다. 두 경우 모두 `progress.last_error` 에는 남으므로 상태 조회에서는 보인다 — 일시적 네트워크 장애가 상시 태스크의 운영 알림을 채우던 것만 걷어낸 것이다. 남은 실행 항목 없음.

### X-2. AI 분석 (1차 공시 요약 / 2차 종목 분석 — 완료)

- [x] 제공자·모델 확정: **Gemini 2.5 Flash** (무료 티어). provider 차이는 OpenAI 호환 엔드포인트로 흡수 — `ai_analysis` config(`base_url`/`api_key`/`model`)만 바꾸면 Groq·Ollama 전환 가능(코드 불변).
- [x] 키 발급·보관: `config/config.yaml`의 `ai_analysis.api_key`(git 비추적). 키 형식은 `AIza`(구형)/`AQ.`(신형) 모두 유효.
- [x] 정책 확정: AI 실패·타임아웃·빈 응답 시 `None` 반환 → 기존 `DartDisclosureRuleService` 규칙 판정으로 자동 폴백(알림은 계속). `enabled=false`면 현행과 완전 동일.
- [x] **1차 구현·검증 완료**: 관심종목 중요 공시(규칙 ≥`immediate_alert_score`)에 제목/메타 기반 AI 요약을 텔레그램 알림에 덧붙임. `services/ai_client.py`(OpenAI 호환)·`services/ai_disclosure_analyzer.py` 신규, `dart_disclosure_monitor_task`/`telegram_notifier`/`service_container` 연동. 진단: `scripts/check_ai_key.py`·`scripts/check_disclosure_ai.py`.
  - 실데이터 검증(20260715 공시)에서 버그 4건 발견·수정: base_url 폴백 누락 / 비ASCII 키 처리 / 콘솔 출력 잘림(UTF-8) / **max_tokens 256→2048**(Gemini 2.5 thinking 토큰이 출력 예산 소비 — 짧으면 요약 잘림).
  - ⚠️ 실전 발동 전제: `dart_disclosure.enabled`(X-1) + 텔레그램 리포터 + 관심종목 1개+ + `ai_analysis.enabled`.
- [x] **2차 (종목 자체 AI 분석)**: 검증된 `ctx.ai_client`를 재사용해 현재가·재무비율·Minervini Stage·RS Rating·최근 5일 수급·로컬 OpenDART 공시를 병렬 수집하고 AI 종합 분석을 생성한다. 일부 소스 실패 시 남은 데이터로 계속 분석하며 사용 소스를 응답에 노출한다. 종목 상세 UI에서 명시적 버튼을 눌렀을 때만 호출하고, 45초 타임아웃·중복 클릭 방지·안전한 텍스트 렌더링·투자 권유 아님 안내를 적용했다. (`POST /api/stock/{code}/ai-analysis`)
- [x] **AI API 호출 경로 공통화**: 랭킹 분석의 별도 Gemini/OpenAI SDK·환경변수 경로를 제거하고 공시·종목 분석과 동일한 `ctx.ai_client` 및 `ai_analysis` 설정을 사용한다. API 요청에서 임의 provider/model 재지정을 금지하고, AI 비활성 상태는 외부 SDK 지연 생성 대신 503으로 일관되게 응답한다.
- [x] **AI API 운영 하드닝 완료**: 일일 호출량 차단(2026-07-19), 429/일시적 5xx 재시도(#694), 순간 폭주·입력 팽창 방어(2026-08-07)를 완료했다. `AiClient` 단일 초크포인트에서 서버 단위 동시 호출 상한(`max_concurrent_requests`, 기본 2), 연속 요청 최소 간격(`min_request_interval_sec`, 기본 1.0초), 입력 컨텍스트 예산(`max_input_chars`, 기본 24,000자), provider host·model·usage_type·elapsed_ms·프롬프트/완료/총 토큰·finish_reason 로그를 처리한다. 라이브러리 기본값은 전부 비활성이고 정책은 조립 지점(`ai_analysis` config)이 정한다.

### X-3. AI 공시 요약 코드리뷰 후속 [완료 — 2026-07-19]

- [x] **Telegram 메시지 길이 제한 적용** — AI 요약을 최대 1,000자로 제한하고 초과 시 말줄임표를 붙인다. 장문 응답 회귀 테스트로 단건 메시지가 4,000자 이내인지 검증한다.
- [x] **Telegram 재시도 시 AI 중복 호출 제거** — `DartDisclosureMonitorTask`가 `receipt_no`별 AI 요약과 `None` 폴백을 프로세스 수명 내 캐시하고, Telegram 전송 성공 시 제거한다. 전송 실패 후 재시도에서 AI 호출이 1회로 유지되는 두 경로를 테스트한다.
- [x] **빈 API 키 Ollama 진단 지원** — `check_ai_key.py`는 Ollama에 한해 빈 키를 허용하고, `check_disclosure_ai.py`는 `enabled` 기준으로 analyzer를 생성한다. 두 진단 스크립트의 Ollama 빈 키 경로 테스트를 추가했다.

주요 파일: `services/telegram_notifier.py`, `task/background/always_on/dart_disclosure_monitor_task.py`, `scripts/check_ai_key.py`, `scripts/check_disclosure_ai.py`, `tests/unit_test/services/test_dart_disclosure_telegram.py`, `tests/unit_test/task/background/always_on/test_dart_disclosure_monitor_task.py`

### X-4. 종목 뉴스 AI 검토 [1차 완료 — PR #689, 2026-07-20]

공시(DART)는 규제 이벤트만 잡아내 언론 이벤트(수주·계약·소송·증설·리포트)가 사각지대였다. 네이버 금융 종목뉴스를 수집해 기존 `ctx.ai_client` 경로로 검토한다. **주기 없는 100% 온디맨드**(버튼 클릭 시에만) — 백그라운드 폴링·텔레그램·영속 저장 없음.

- [x] **1차 구현**: `services/stock_news_collector_service.py`(aiohttp+BeautifulSoup, euc-kr) · `services/ai_news_analyzer.py`(`usage_type="news"`) · `POST /api/stock/{code}/ai-news` · 종목 상세 UI 패널. 기사 본문은 받지 않고 제목·언론사·시각만 AI 입력으로 쓴다. 뉴스 0건이면 AI 미호출(한도 절약). 진단: `scripts/check_news_ai.py`(`--no-ai`로 한도 0건 수집 확인).
  - ⚠️ **네이버 스크래핑 계약 함정 2건** (실측 2026-07-20, 둘 다 예외 없이 "뉴스 없음"으로 조용히 degrade): ① **Referer 헤더 필수** — 없으면 기사 0건(User-Agent는 무관). 기존 `ThemeClassificationCollectorService`는 UA만 설정하므로 그 패턴 복사 시 빈 수집기가 된다. `clusterId=` 파라미터(빈 값)도 필수. ② **`tr.relation_lst` 행 자신도 제외** — 연관기사 블록이 중첩 `<table>`이라 그 행 자신이 중첩 anchor 때문에 `td.title a.tit`에 걸린다. 라이브 데이터에선 제목 dedup이 이 버그를 가려 고정 fixture 테스트로만 잡힌다.
- [x] **AI 사용량 가시화**: `AiUsageLimiter.get_snapshot()`에 `by_type` 추가 + 미노출 상태였던 스냅샷을 `GET /api/ai/usage`로 노출. `news`는 기존 인터랙티브 풀(daily 100 − disclosure_reserve 20 = 80건)에 편입되며 공시 예약분은 영향 없음.
- [x] **뉴스 수집 페이지네이션 (2026-07-20)**: 첫 페이지(클러스터 제외 후 ~10건)만 긁던 수집기가 `limit`(라우트 상한 15→30) 도달까지 최대 5페이지를 이어 붙인다. 페이지 간 제목 dedup, 마지막 페이지를 넘겨 같은 기사가 반복되면 중단, 도중 페이지 실패 시 수집분 유지. 뉴스가 몰리는 날(삼성전자 등) 검토 범위가 1~2시간치에서 넓어진다.
- [x] **AI 종합 분석에 뉴스 반영 (2026-07-20)**: `POST /api/stock/{code}/ai-analysis` 컨텍스트에 최근 뉴스 10건(제목·언론사·시각만, 링크 제외)을 추가하고 `sources.news`로 노출(UI 라벨 '최근 뉴스'). collector 부재·수집 실패 시 기존 소스만으로 계속 진행.
- [x] **AI 응답 잘림(max_tokens) 감지·해소 (2026-07-21)**: gemini-2.5-flash 의 thinking 토큰이 `max_tokens` 2048을 소진해 종합 분석·뉴스 검토 본문이 문장 중간에 잘리는 것이 실측됨(한줄 요약만 나오고 끊김). `AiClient._parse`가 `finish_reason=="length"`를 감지해 응답 끝에 ⚠️ 잘림 안내를 덧붙이고(전 usage_type 공통), example·로컬 config 의 `max_tokens`를 4096으로 상향.
- [x] **신호 판정 근거 강화 (2026-07-21)**: 프롬프트에 판정 규칙 명시(긍정/위험·호재/악재를 비교해 한쪽이 명백히 우세할 때만 상/하, 애매하면 중; 뉴스는 노이즈 제외 후 판정) + 둘째 줄 `신호 근거: <한 문장>` 강제. `extract_signal`이 (신호, 근거, 본문) 3-튜플로 확장되고 API `signal_reason`·UI 배지 옆 근거 한 줄(hover 툴팁 포함)로 노출. 근거 미출력 시 배지만 표시(기존 graceful degrade 유지).
- [x] **AI 신호등(상/중/하) 배지 (2026-07-21)**: 종합 분석·뉴스 검토 프롬프트가 첫 줄에 `신호: 상|중|하`(데이터/제목 톤 분류, 매매 지시 아님)를 출력하도록 지시하고, `services/ai_signal.py`의 `extract_signal`이 이 줄을 파싱·제거해 API `data.signal`로 내려준다. UI는 패널 제목 옆 🟢상/🟡중/🔴하 배지로 렌더, 형식 미준수 시 배지 숨김(본문만 표시). 본문의 '긍정 신호:'/'위험 신호:' 섹션 제목 오탐 방지를 위해 줄 시작·앞쪽 3줄만 인식.

**잔여 개선포인트**

- [x] **프론트엔드 결과 보존 완료 (2026-08-07)**: 종목별 직전 검토 결과를 메모리에 두고(`_aiNewsCache`), 검토 이력이 있는 종목 상세를 다시 열면 본문·기사목록·신호 배지를 복원한다(상태줄에 `이전 검토 결과` 표기, 버튼은 `다시 검토`). 재요청은 버튼 클릭으로만 발생하며 캐시를 무시하고 새로 호출한다 — 서버·한도 로직 무변경. 새로고침 시 사라지는 세션 캐시로 충분(뉴스 목록이 몇 시간 단위로 정체되므로).
- [x] ~~**수집 결과 해시 비교로 AI 스킵**~~ / ~~**news 전용 하위 한도(`news_daily_limit`)**~~ — **둘 다 드롭 (2026-08-07, `by_type` 실측 근거)**: `data/ai_usage.db` 07-19~08-07 실측에서 `news` 는 전 기간 통틀어 **5건(3일)** 에 불과했다(`stock` 최대 12/일, `disclosure` 5~15/일 — 07-20·21 만 96/100 으로 한도 근접). 두 항목 모두 "뉴스 소비가 많다고 확인되면 착수" 를 조건으로 걸어둔 것이고 그 전제가 실측으로 부정됐다. 프론트 캐시(위 항목)까지 들어간 뒤라 재클릭 낭비도 이미 막혀 있다. 뉴스 소비가 유의미해지면 재검토한다(선구현 금지).
- [ ] **(조건부·큰 작업) 주기적 백그라운드 수집** — 관심종목 뉴스 폴링. 한도 소비가 관심종목 수 × 주기로 폭증하므로 **중요도 필터가 선행 조건**이며, 사실상 공시 파이프라인(dedup DB·재시도·다이제스트) 규모의 작업이다. 위 3개 항목 이후에 재검토.
- [x] **기존 진단 스크립트 리미터 부착 완료 (2026-08-07)** — `check_ai_key.py`·`check_disclosure_ai.py`가 `AiClient` 에 `usage_limiter` 를 붙이지 않아 소비가 `/api/ai/usage` 집계에서 빠지던 것을 해소(`check_news_ai.py` 패턴 준용). `check_ai_key.py` 는 클라이언트 생성을 `_build_client()` 로 분리했고, 한도 소진(`AiUsageLimitExceeded`)은 키·모델·네트워크 실패와 안내를 분리해 오진을 막는다.

주요 파일: `services/stock_news_collector_service.py`, `services/ai_news_analyzer.py`, `services/ai_usage_limiter.py`, `view/web/routes/stock.py`, `view/web/routes/ai.py`, `view/web/static/js/stock.js`, `scripts/check_news_ai.py`, `tests/frontend/run_stock_dom_tests.mjs`

---

## P1. 전략 수익성 검증 [최우선 승격 — 2026-07-02 리뷰]

### 1-5. 백테스트 검증 확장 [승격: 캡처 가동은 즉시 착수 가능]

- [~] **(최우선) 장중 microstructure 캡처 파이프라인 상시 가동** — `scripts.capture_backtest_microstructure`를 장중 운영 루틴으로 돌려 후보 종목 bid/ask·잔량·체결강도·프로그램매매 리플레이 코퍼스 축적을 시작한다. VBO/OSB의 수급 게이트(체결강도 ≥120%, 프로그램 순매수 ≥ 거래대금 10%)가 현재 백테스트로 검증 불가능한 상태 — 백테스트가 검증하는 전략과 라이브가 거래하는 전략이 다르다. 이 캡처가 엣지 판별의 크리티컬 패스. (2026-07-02 리뷰)
  - 가동 확인 + 1일차(20260703, 후보 10종목) 산출물 검증에서 품질 결함 3건 발견·보정 (2026-07-04): ① 프로그램 overlay 전량 null — 태스크가 DB 파일 존재만으로 `program_db` 소스 확정하는데 `pt_subscriptions`가 고정 4종목뿐이라 후보 행 없음 → DB 미스 종목만 daily_rest per-code 폴백 + `metadata.program_fallback_codes` 기록. ② 무거래/정지 종목에 직전 거래일 분봉 유입(033160에 2025-12-30 행 57건) → `trade_date` 불일치 행 필터. ③ 분봉 0건 종목 무플래그 → `metadata.quality`(empty_minute_codes·stale_minute_rows_dropped) + 태스크 last_result/로그 노출.
  - 프로그램 장중 시계열 캡처 경로 배선 완료 (2026-07-04): `ProgramCaptureSubscriptionTask`(intraday)가 장중에 캡처 후보(보유+워치리스트)를 LOW 우선순위 `PROGRAM_TRADING` 구독(cap 10종목, PT=2슬롯)으로 동기화해 `pt_history`에 장중 순매수 시계열을 축적 → 장마감 캡처가 program_db 소스로 소비(미커버 종목만 daily_rest 폴백). 수동 UI PT 구독은 제외, 슬롯 압박 시 트레이딩 구독이 아닌 이 카테고리가 먼저 해지됨. 구독 목록 영속화로 크래시 잔재는 재시작 시 자동 정리. `program_capture_subscription_enabled`(기본 on).
  - 캡처 QC 리포트 추가 (2026-07-04): `scripts/analyze_backtest_microstructure_quality.py`로 `replay_microstructure_*.json`의 intraday/execution_strength/program overlay 커버리지, stale row, program DB/fallback 비율을 날짜별 집계하고 `--fail-on-gate`로 품질 게이트를 자동 판정한다.
  - 캡처 태스크 QC 노출 추가 (2026-07-04): `MicrostructureCaptureTask.last_result`에 `quality_gate_passed`, `quality_issues`, intraday/execution_strength/program/program_db coverage를 노출하고, 게이트 실패 시 warning 로그와 BACKGROUND/WARNING notification을 남긴다.
  - 체결강도 장중 시계열 캡처 배선 완료 (2026-07-04): WS 체결 틱(H0STCNT0)에 포함된 `체결강도`를 `PriceStreamService.on_price_tick`에서 종목당 60초 샘플링해 `es_history` SQLite(`data/execution_strength/`, `ExecutionStrengthRepository`)에 축적 — **신규 WS 구독 없음**(기존 PRICE 틱 무임승차, 슬롯 비간섭). 장마감 캡처가 `execution_strength_source=es_db`로 소비하고 DB 미스 종목은 기존 REST 스칼라 유지 + `metadata.execution_strength_fallback_codes` 기록. QC에 `execution_strength_db_coverage_pct`(임계 30% — 배선 전손 감지용) 노출, overlay 파일 `replay_execution_strength_intraday_*.json` 추가. `execution_strength_capture_enabled`(기본 on).
  - 최우선 호가·잔량 장중 시계열 캡처 배선 완료 (2026-07-21): 기존 PRICE 체결 틱(H0STCNT0/H0UNCNT0)에 포함된 `매도호가1`·`매수호가1`·1호가 잔량·총호가 잔량을 종목당 60초 샘플링해 `data/orderbook_snapshots/orderbook_snapshots.db`에 축적한다. 신규 WS 슬롯을 쓰지 않으며 장마감 캡처가 `replay_orderbook_intraday_YYYYMMDD.json`으로 내보낸다. QC에 `orderbook_db_coverage_pct`(임계 30%, 종목당 최소 30행)와 실패 이슈를 추가했다. `--microstructure-dir` replay는 분봉 시각 이전 최신 호가만 정렬하고 120초 초과 스냅샷을 폐기해 실제 bid/ask 스프레드를 체결 모델에 전달한다. 이는 fill 모델에 필요한 **top-of-book** 캡처이며, H0STASP0 별도 구독이 필요한 10단 전체 호가장은 슬롯 정책 확정 후 후속 검토한다. `orderbook_capture_enabled`(기본 on).
    - 운영 재시작 실측(12:11): 약 1분 내 19종목 20행 저장, 1호가/잔량 NULL 0건, 역전호가 0건. PRICE active 25/pending 0, price gap 0.2초 상태에서 별도 슬롯 증가 없이 누적 확인.
    - 후속 replay/QC 검증(12:45): 586행·19종목, NULL/역전호가 0건, 16종목이 QC 최소 30행 충족. replay bar는 날짜별 quality sidecar를 전역 manifest보다 우선하고, 미래 호가 및 120초 초과 stale 호가를 제외한 뒤 실제 bid/ask를 체결 스프레드에 사용한다.
    - 장후 전체 후보 검증(16:12): 31종목 분봉은 종목당 391행(총 12,121행)으로 100% 복구. 반면 원본 장중 시계열은 체결강도 17/31(54.8%), 호가 QC 충족 15/31(48.4%)로 부분 커버임을 확인했다. 후속 개선으로 기존 LOW PT 캡처 10종목을 30분 단위로 순환하고, 우선주는 PRICE 전용으로 포함한다. 원본 체결강도·호가 QC는 50% 미만 실패, 50~70% 경고로 강화했다.
  - QC 1주차 판정 (2026-07-08, 4거래일 07-03/06/07/08 실측): ① program fallback 2종목(07-06)→0→0 수렴 — PT 구독 배선 의도대로 작동, program_db 완전 커버 도달. ② ES fallback(일 4~6종목)은 3일 모두 `empty_minute_codes`(무거래/정지 종목)와 정확히 일치 — 거래가 있었던 후보는 ES 시계열 전량 커버, "무틱 ~55% 제한" 우려는 캡처 후보군에선 실측상 미발현(표본 9~12종목/일 단서). ③ stale row 필터 작동(033160 매일 57행 드랍). 이후 관찰은 이 기준선 대비 악화 여부로 판단.
  - 캡처 전용 후보 확장 (2026-07-08): 워치리스트 기근(Pool B 항목 참조)으로 코퍼스 폭이 9~12종목/일에 갇혀, `resolve_capture_codes`에 거래대금 상위 랭킹 보충(기본 20종목, ETF 프리픽스 제외, 조회 실패 시 무보충) 추가 — 장마감 캡처·장중 PT 구독 공통 적용, 트레이딩 후보/주문 경로 불변. 랭킹 API는 실전 전용이라 모의 환경에선 자동으로 기존 동작.
  - QC 2주차 판정 (2026-07-17, 07-09~16 6거래일 실측): 코퍼스 폭 34종목/일 안착(랭킹 보충 효과). ① program fallback 10→8→5→4 — 1주차 "0 수렴" 기준선과 다르나 후보 34 vs PT 구독 cap 10의 구조적 결과이며 program_db coverage는 48→88%로 상승 추세(pt_history 누적·구독 로테이션). ② ES fallback(일 14~19종목)이 empty_minute(9~11) 초과하는 초과분은 랭킹 보충 대형주(PRICE 미구독 → 설계된 EOD 스칼라 폴백)로 설명 가능. ③ stale 필터 정상(033160 57행/일, 07-16부터 019210 89행 추가).
  - **⚠ QC 게이트 실패 = 진짜 분봉 캡처 결함 (정정 2026-07-17)**: 07-09~16 6일 전부 `quality_gate_passed=false`(intraday_coverage 45~74% < 80%). **당초 "무거래/정지 종목 탓 구조적 오탐"으로 기록했으나 재검증 결과 오류.** empty_minute 종목(일 9~11개)은 무거래가 아니라 **매일 정상 거래되는 유동주인데 분봉만 0행**이다 — 삼성전자우·HPSP·원익IPS·주성엔지니어링·후성·SK증권·엠케이전자 등이 매일 재현되며, 이들 전부 program 순매수 nonzero + REST 체결강도 스칼라(매일 변동)를 보유(=거래 입증)하는데 `get_day_intraday_minutes_list`가 첫 배치부터 빈 응답/에러를 반환(stale 필터 아님, 대조군 에스엘 377행). intraday 30% 결손은 시장 상태가 아니라 캡처 결함이고 QC 게이트는 이를 정확히 잡고 있었다. → **다음 착수: empty-minute 원인(rt_cd/msg) 계측 후 근본원인 진단** (아래 신규 항목).
- [~] **(신규 2026-07-17) 분봉 캡처 결손 원인 계측·근본진단**: `get_day_intraday_minutes_list`가 특정 유동주(삼성전자우·HPSP·원익IPS 등 stable set)에 대해 첫 배치부터 empty/에러를 주는 원인을 진단.
  - 계측 배선 완료 (2026-07-18): `BacktestMicrostructureCaptureService._diagnose_empty_minutes`가 분봉 0행 종목을 `get_intraday_minutes_by_date` 단일 배치(end_hhmmss 기준=첫 배치와 동일)로 재조회해 `metadata.quality.empty_minute_reasons`에 원인 분류 기록 — `api_error:{rt_cd}:{msg}` / `empty_response`(무거래 확정) / `stale_date_only`(직전거래일 행만) / `has_rows_capture_empty`(단일 프로브엔 당일 행 있으나 페이지네이션 캡처는 빔=커서 갭) / `probe_failed` / `no_probe`. 프로브는 empty 종목만(일 ~10건) 대상, try/except로 캡처 불파괴. 태스크 `last_result.quality`로 자동 노출.
  - 원인 확정·수정 (2026-07-21): 20260720 런의 `empty_minute_reasons`는 `has_rows_capture_empty` 3건 + `stale_date_only` 6건. 운영 로그에서 모의투자 캡처가 오늘 날짜를 명시했다는 이유로 실전 전용 `inquire-time-dailychartprice`를 호출하고, KIS가 분봉 대신 투자자 일별 행을 반환해 전량 필터되는 경로를 확인. 오늘 날짜를 `date_ymd`로 명시해도 모의/실전 공통 당일 분봉 API를 사용하도록 수정.
  - 즉시 재검증 통과 (2026-07-21 10:02): 직전 결손 9종목만 재수집해 종목당 391행(총 3,519행, 09:00~15:30), intraday coverage 100%, empty 종목 0, stale 제거 0을 확인했고 분봉 QC 게이트를 통과. 호출 로그에서도 수정된 당일 `inquire-time-itemchartprice` 경로 사용을 확인. 단, 장중 모의 API가 장 종료 시각까지 행을 반환하므로 운영 전체 후보의 최종 판정은 아래 16:05 자동 캡처로 확인한다.
  - WebSocket 슬롯 보호 보정 (2026-07-21): 재시작 복원 시 PT 18종목이 36슬롯을 선점해 PRICE 요청 20종목 중 3종목만 활성화되던 문제를 보정. 현재 PRICE 요청 수(최소 10슬롯)를 먼저 예약한 뒤 남은 슬롯으로 PT 복원 상한을 동적 계산한다. 운영 재검증에서 persisted `program/legacy` 직접 복원과 캡처 정책 동기화가 같은 슬롯을 이중 계산해 churn하는 추가 원인도 확인 — 워치독은 명시적 `manual` PT만 직접 복원하고 `program`은 캡처 태스크가 단일 관리, `legacy`는 삭제 없이 대기시킨다. 상태 API에는 desired/active/pending/capacity_pending 개수를 분리 노출해 `subscribed_*`(legacy desired 계수) 오독을 방지. 최종 재시작 실측: PRICE active 25/pending 0(기존 active 3), PT active 13/pending 25, data gap 0.2초·price gap 0.1초.
  - 불완전 코퍼스 격리 (2026-07-21): 캡처 본문 `metadata.quality_gate.valid_for_backtest`와 `replay_quality_YYYYMMDD.json` sidecar를 영속화하고, QC 분석기에 `--output-manifest`를 추가. 기존 07-03~07-20 11거래일은 `microstructure_quality_manifest.json`에서 전부 invalid로 표시해 백테스트 사용 대상과 분리(원본 보존).
  - [x] 변경 반영 후 다음 16:05 캡처에서 intraday coverage ≥80% 및 `empty_minute_reasons` 축소 확인 (2026-07-22 통과): 16:12 자동 캡처(후보 30종목=base 12+ranking 18)에서 intraday_coverage 100%, empty_minute_codes 0, empty_minute_reasons `{}`, `valid_for_backtest=true`. 분봉 11,730행(30종목×391행, 09:00~15:30). 잔여 경고 2건(execution_strength_db 66.7%·orderbook_db 63.3%, 폴백 10종목=랭킹 보충 대형주+정지주 EOD 스칼라 폴백)은 설계된 정상 동작.
  - 캡처 후보 소스 구분 metadata 기록 (2026-07-17): `resolve_capture_codes_with_sources`로 base(보유+워치리스트) vs ranking_supplement를 구분해 `metadata.candidate_sources`에 기록, 태스크 `last_result.candidate_source_counts` 노출. 기존엔 info 로그에 개수만 남아 replay 파일 단독으로 PIT 후보(base) 식별이 불가능했던 갭 해소 — 1-8 해제 조건 (a)의 전제.
- [~] **(신규 2026-08-07) ES/호가 커버리지 붕괴로 코퍼스 10거래일 연속 백테스트 불가 — 진단/수정 진행**: 07-27~08-07 전 거래일 `valid_for_backtest=false`. 사유는 매일 동일한 `execution_strength_db_coverage_below_threshold` + `orderbook_db_coverage_below_threshold`(임계 50%). **분봉은 100% 정상**(07-21 수정 유효, `empty_minute_reasons={}`) — 07-22/23만 통과했고 그 뒤 전부 실패.
  - 실측: 커버 종목 수가 26~31 → 13~17로 반토막. 로테이션 절단이 아니다 — 커버된 종목은 종일 안정 수신(08-07 기준 17종목 전부 234~381행). 결손의 다수는 랭킹 보충분(08-07 20종목 중 15종목 ES 0행), base도 14 중 6종목 0행.
  - 구조적 원인: ES·호가는 PRICE 체결 틱에 무임승차하는데 `ProgramCaptureSubscriptionTask`는 보통주 후보에 **PT만** 붙이고 PRICE는 우선주에만 붙인다([program_capture_subscription_task.py:180](task/background/intraday/program_capture_subscription_task.py:180)). 따라서 보통주 후보의 ES/호가 커버리지는 트레이딩·즐겨찾기·보유 등 **타 목적 PRICE 구독과의 우연한 교집합**에만 의존하며, 캡처 설계가 보장하는 값이 아니다. QC 임계 50%는 후보 34종목 중 17종목 이상이 타 목적으로 구독돼야 통과하는데 그 보장 장치가 없다.
  - 미확정: 07-23→07-27 사이 교집합을 좁힌 변화(즐겨찾기 알림 구독 복원 PR이 07-29~08-04 집중, 슬롯 경합 의심)와 07-24 캡처 산출물 자체 부재·07-29 시계열 전손은 **로그 로테이션으로 사후 규명 불가**. 결손이 '미구독'인지 '구독했는데 무틱(2-4)'인지도 구독 상태 기록이 없어 구분 불가였다.
  - [x] **계측 배선 (2026-08-07)**: 장중 구독 태스크가 캡처 후보 ∩ PRICE 활성 종목을 `capture_price_observed_{YYYYMMDD}`에 당일 누적 기록(로테이션 미변경 tick 에서도 누적)하고, 장마감 캡처가 이를 읽어 체결강도 결손을 `metadata.quality.execution_strength_missing_reasons`(`not_subscribed` / `subscribed_no_tick`)로 분류한다. 관측 기록이 없으면 추측하지 않고 생략. `empty_minute_reasons` 와 같은 패턴.
  - [x] **미구독 vs 무틱 비중 확인 및 1차 수정 (2026-08-18)**: 08-18 산출물에서 `execution_strength_missing_reasons`는 `not_subscribed` 16건, `subscribed_no_tick` 3건으로 미구독이 지배적이었다. 이에 캡처 로테이션 후보 전체에 LOW PRICE 구독을 함께 요청하도록 변경하고, `SubscriptionPolicy`가 같은 종목의 PT+PRICE 요청을 독립 슬롯으로 동시에 유지하도록 보정했다. PT-only 요청은 기존처럼 PRICE를 자동 부착하지 않아 수동/기존 PT 구독 의미는 유지한다.
  - [x] **남은 검증 완료 (2026-08-26)**: 변경 반영 후 08-19~08-26 6거래일 캡처를 `scripts.analyze_backtest_microstructure_quality --date-from 20260819 --fail-on-gate`로 확인했다. 전체 `quality_gate_passed=true`, intraday/program overlay 100%, program_db 88.4%, ES DB 71.7%, orderbook DB 68.8%, stale minute 0. 08-18은 변경 반영 전 결함일로 남아 있어 08-18부터 묶으면 실패하는 것이 정상이다.
  - ※ 남은 한계: 체결강도 시계열 커버리지가 "PRICE 구독 중 + 유틱" 종목으로 제한(무틱 ~55% — 2-4 해소 시 개선, 미커버는 EOD 스칼라 폴백; 랭킹 보충분도 PRICE 미구독이면 EOD 스칼라). 남은 것: base 종목 기준 fallback 발생 여부 일일 관찰(신기준선), QC 게이트 coverage 정의 재조정.
- [x] **(2026-09-17 등재 → 2026-09-21 완료) #964 가 되돌린 ES/호가 커버리지 보장 복원**: 위 08-07 항목이 '미구독 지배(not_subscribed 16 vs subscribed_no_tick 3)' 를 근거로 **캡처 로테이션 후보 전체에 LOW PRICE 를 동반 구독**하게 고쳤고, 08-19~08-26 6거래일 `quality_gate_passed=true` 로 닫았다. #964(2026-09-08, `codex/program-pt-single-slot`)가 그 동반 구독을 걷어내 PRICE를 우선주 전용으로 만들었다.
  - PR 본문(요약 3줄)은 슬롯 정책만 말하고 **캡처 QC·코퍼스 유효성은 언급하지 않았다** — 08-07~08-26 의 진단·수정·검증 맥락과 연결되지 않은 채 머지됐다. 복원 시 태스크 docstring의 안전 설계도 후보 전체 PRICE 보장을 명시하도록 바로잡았다.
  - **영향 확인**: `python -m scripts.analyze_backtest_microstructure_quality --date-from 20260909 --date-to 20260918 --fail-on-gate` 결과, 8거래일 전부 실패했다. ES DB 커버리지는 종전 통과 기준선 71.7%에서 45.0%로, 호가 DB 커버리지는 68.8%에서 35.1%로 하락했다. intraday와 program overlay는 100%라 실패 축도 PRICE 의존 데이터로 한정됐다.
  - **정책 결정·수정**: 코퍼스 유효성을 우선해 `ProgramCaptureSubscriptionTask`가 회전 배치 전체를 LOW PRICE로 동반 구독하도록 복원했다. 우선주는 프로그램매매 tick이 없으므로 기존대로 PT에서는 제외하고 PRICE만 구독한다. 재시작 시에도 저장된 PRICE 후보 전체를 복원한다. 슬롯 압박은 코퍼스 계약을 제거하지 않고 로테이션 크기로 조정한다.
  - 후속: 변경 반영 뒤 새 캡처에서 품질 게이트 재통과를 확인해야 한다. 그 전까지 1-8 해제 조건 (a)는 충족된 것으로 보지 않는다.
- [x] **실제 replay fixture 통과 케이스 확장 (2026-09-30)** — 유효 캡처 12거래일 중 최신 20260929 산출물에서 실제 분봉 3행·호가 3행·품질 sidecar를 최소 fixture로 추출했다. `StockQueryIntradayReplayBarProvider`가 quality-gated 날짜에서 다음 봉 체결 정책과 시점 이전 최신 호가(bid/ask)를 함께 재생하는 회귀 테스트로 고정했다. 원본 출처는 fixture metadata에 기록했다.
- [blocked] 한국장 실전 microstructure fixture(bid/ask book·잔량·체결강도·프로그램매매 overlay)로 체결 모델 보정 + 시장가/최유리/지정가별 fill quality가 live journal과 얼마나 벌어지는지 리포트.
  - **2026-10-26 데이터 점검**: 실캡처 코퍼스는 존재하지만 로컬 `ExecutionQuality`/`execution_quality` 실체결 로그는 0건이다. 가상매매 DB도 주문유형별 예상가·실체결가·최초 체결지연을 보존하지 않아 대체 표본으로 쓸 수 없다. 시장가·최유리·지정가별 실체결 로그가 쌓이기 전에는 슬리피지·스프레드 정책을 보정하지 않는다.

주요 파일: `services/backtest_execution_simulator.py`, `services/backtest_replay_context.py`, `services/backtest_microstructure_capture.py`, `repositories/execution_strength_repo.py`, `scripts/run_backtest.py`, `tests/fixtures/backtest/`

### 1-8. 현행 전략 버전 백테스트 재실행 [진단 계측 완료 — replay 배선·실행 시각·walk-forward 데이터 대기]

- [x] **유효 캡처 파일럿 캠페인 러너 추가 (2026-10-01)** — 원본 replay 파일에서 품질 게이트를 매번 재계산해 stale manifest를 우회하고, 통과 날짜의 `metadata.candidate_sources.base`만 날짜별 PIT 후보로 재생한다. 활성 7전략을 독립 실행해 체결·거부 사유·0거래 상태를 한 JSON으로 집계하며, 20/5/5 walk-forward는 유효일 30개 미만이면 자동 대기 처리한다. (`scripts/run_validation_campaign.py`)
- [x] **로컬 유효 코퍼스 파일럿 실행·재진단 (2026-10-15)** — 유효 19거래일, 활성 7전략 모두 실행 완료. 전 전략 BUY/SELL/REJECTED 0건. PIT base 후보는 18/19일, 후보-일 관측 112건이므로 후보 부재가 아니라 후보 이후 신호/필터 단계로 원인을 좁혔다. 다만 period journal에 후보별 탈락 사유가 없어 정확한 필터 귀속은 아직 불가능하다. (`reports/validation_campaign_20261015.md`)
- [x] **PIT 후보 관측 계측 (2026-10-15)** — plan에 날짜별 base 후보 수·후보가 있는 날짜 수·후보-일 합계를 기록하고, 후보가 있는데 신호/거부가 0건인 경우를 `no_signal_observed`로 분리했다. 남은 관측 공백은 전략별 주요 필터 candidate funnel이다.
- [x] **후보 평가 진단 계측 (2026-10-24)** — 기간 실행·캠페인 결과에 날짜별 실제 평가 종목, 관측 필터 사유, 스캔 생략 사유, 미설명 후보를 기록한다. 거래 0건이어도 저장하며 주문 거부·손익 표본과 분리한다. 전체 필터 통과율은 추정하지 않는다. (`reports/validation_diagnostics_20261024.md`)
- [x] **계측 후 전체 재진단 완료 (2026-10-25, 10-26 정정)** — 캡처 분봉·시점 일치 체결강도와 로컬 기준일 일봉을 신호 평가에 배선했다. 동일 PP 단일일 실행은 약 60초→15.6초로 단축됐다. `TradeSignal.required_data` 감사 목록을 분봉 원시 컬럼으로 오인하던 체결 replay 계약 오류도 수정했다. 최초 26일·7전략 캠페인은 7개 모두 완료했지만 VBO 랭킹 API가 현재 응답을 과거에 위임한 시점 오염이 있었다. 이를 차단한 VBO 재실행은 매수 체결 2건·매도 체결 1건·미청산 1건·실현 순손익 약 -7,656원이었다. 최초 3번째 매수는 성과 근거에서 제외한다. 남은 블로커는 유효 캡처 26/30인 walk-forward 데이터뿐이다. (`reports/validation_diagnostics_20261024.md`)
- [x] **검증 운영 자동화·가시화 (2026-11-16 대조)** — 캠페인 결과 대시보드(#1081), 설정 버전 추적(#1082), 주간 캠페인 태스크(#1085)를 추가했다. 태스크는 유효일 30개 미만이면 `waiting_for_data`로 끝나며, 30개 도달 뒤 전략별 격리 subprocess로 캠페인을 실행한다.
- [x] 슬리피지/스프레드 CLI 노출 (#619) — `--market-slippage-pct`(MARKET/STOP 체결)·`--spread-pct`. LIMIT 체결엔 미적용(시뮬레이터 의미론).
- [blocked] 활성 전략 전체 walk-forward + Monte Carlo 재실행 + 민감도 표 — 새 point-in-time 프로그램매매 시계열 계약 기준 2026-12-06 현재 24/30이며, 최소 30개(20/5/5)가 필요하다. 운영 준비도는 구형 품질 sidecar를 제외하고 캠페인과 같은 유효일을 표시한다.
  - 과거 원인 ①은 이번 파일럿에서 무효화: 2026-07-03에는 **현재 시점** `data/premium_stocks.json`(PIT 아님)이 비어 후보가 없었지만, 2026-10-15 캠페인은 캡처의 날짜별 PIT base 후보를 사용했고 18/19일에 후보가 있었다.
  - 과거 원인 ②도 무효화: 6월 하순 양시장 MA 하락 → 마켓 타이밍 게이트가 스캔을 차단한다는 설명은 #766 이후 맞지 않는다. 현재 게이트는 스캔이 아니라 **매수 신호**를 막으며, 백테스트 쪽 parity는 #770/#844 후속으로 복원됐다.
  - **2026-11-02 준비도 정정**: 31일 도달 후 실제 walk-forward를 시작하자 `get_program_trade_by_stock_daily`가 과거 평가 중 현재 KIS API로 빠져 rate-limit과 시점 오염을 일으키는 것을 확인했다. 기존 `program_trades`는 장마감 최종 단일값이라 15:20 등 장중 평가에 사용할 수 없다. 캡처가 `pt_history`의 날짜별 시계열을 `program_trades_intraday`로 보존하고 replay가 평가 시각 이하 최신값만 사용하도록 수정했으며, 캡처 날짜에는 라이브 프로그램 API 폴백을 금지했다. 품질 게이트도 시계열 DB 커버리지 50%를 요구하므로 기존 31일은 전부 invalid다. (`reports/validation_program_intraday_20261102.md`)
  - **2026-11-02 첫 유효 캡처 확인**: 28종목, 분봉 10,948행, 프로그램 장중 시계열 13,436행. 품질 게이트 통과(intraday/program overlay 100%, program intraday DB 82.1%, ES DB 64.3%, orderbook DB 57.1%)로 validation plan의 `valid_dates=["20261102"]`, walk-forward 준비도 1/30을 확인했다.
  - **2026-11-02 부분 소급 복원**: `pt_history`(RETENTION_DAYS=7)가 지우기 전에 DB를 backup API로 고정하고 `scripts/backfill_program_trades_intraday.py`로 10-27~30 캡처에 시계열을 채웠다(커버리지 70.8~82.1%, 4일 모두 게이트 통과). 10-23/26은 원본이 없어 불가. 준비도 5/30. (`reports/validation_program_intraday_20261102.md`)
  - **2026-12-06 재실행·품질 진단**: 품질 통과 24거래일·PIT base 후보-일 101건으로 활성 8전략 캠페인이 8/8 완료됐지만 매수 체결은 모두 0건(`data/validation_campaign_20261206.json`). Minervini 백테스트의 로컬 종가 저장소 미배선과 종료 시 DB 연결 미해제는 #1154로 수정했다. 12-03 캡처는 호가 DB 11/23종목(47.8%), 12-04는 프로그램매매 장중 DB 11/27종목(40.7%)으로 50% 게이트에 미달했다. 원천 `top_of_book_history`·`pt_history`를 캡처와 대조해 추가 복원 가능한 행은 없었다. 장중 캡처 순환 구독 로그에서는 PT 배정이 0종목인 구간이 각각 4/15회·8/14회로, 슬롯 부족이 함께 확인됐다. 다음 장중에는 `SubscriptionPolicy` 슬롯 점유·대기 카테고리와 캡처 후보의 실제 구독/수신을 함께 확인해 캡처용 슬롯 확보 방안을 정한다. 기준을 낮추거나 REST 일별 값을 장중 시계열로 대체하지 않는다.
  - 남은 조건: 새 계약으로 유효 캡처를 6거래일 더 축적해야 한다. 10-27 이전 날짜는 `pt_history` 원본이 없어 소급 복원이 불가능하다. 분봉·일봉 replay 배선, 채널 돌파 실행 시각, VBO의 `required_data` 계약 오류는 2026-10-25 해소했다. 랭킹 보충분은 필터 통과 후보가 아닌 유동성 상위 종목이므로 계속 제외하고 `metadata.candidate_sources.base`만 PIT 후보로 해석한다.
  - 실행 메모: 첫 런이 REST 지배적(12거래일 ≈ 18~23분), **캐시 워밍 후 변형 런 ≈ 1분** — 후보만 갖춰지면 민감도 그리드는 저렴.
- [x] **(2026-11-07 등재 → 같은 날 완료) Minervini Stage2 전략을 캡처 replay 검증 경로에 편입** — 이름만 `ACTIVE_BACKTEST_STRATEGIES` 에 넣으면 무의미했다: ① 후보가 `get_stage2_list()` 의 **최신** 거래일 목록이라 과거 날짜에 오늘의 Stage2 목록이 섞이고(#1050 과 같은 시점 오염), ② 캡처 파일에 없는 종목은 replay 현재가가 없어 전부 `price_unavailable` 로 탈락한다. 조치: `services/minervini_stage2_pit.py` 가 평가일 **직전 저장 거래일**의 daily_prices Stage2 목록·소속으로 후보와 청산 Stage 를 재생하고(`get_latest_trade_date_before` 추가), 장마감 캡처가 같은 시점 목록에 전략과 같은 선별 함수(`select_stage2_candidates`)를 적용한 종목을 `candidate_sources.minervini_stage2` 로 **max_codes cap 밖에** 보충한다. 이 소스 전용 종목은 수급 오버레이가 필요 없어 품질 게이트 분모에서 빠지므로 기존 코퍼스 유효성은 그대로다. ablation(유니버스 교체 variant 제외)·민감도 preset 도 추가했다. **2026-11-16 현재 배포 후 유효 캡처는 6/30이고 그중 5일에 후보가 있다.** 따라서 전체 1-8 코호트(14/30)와 별개로 24일을 더 축적한 뒤 Minervini 정식 30일 코호트를 판정한다. 활성화 시 1-7 multiple testing 대상은 8개 전략이다. 보충 종목은 프로그램·체결강도 REST 폴백 대상이라 장마감 캡처의 REST 호출이 최대 30종목분 늘어난다. 미국 `intraday_minervini_stage2`(#1032)는 O-4 dry-run 표본 축으로 판정한다.

주요 파일: `scripts/run_backtest.py`, `services/backtest_walk_forward.py`, `docs/backtest.md`, `data/backtest_*.json`

### 1-6. 실전 수익성 데이터 확보와 profitability gate 운영 [라이브 축적 — 코드 착수 가능]

- [ ] shadow / paper / 소액 canary journal을 표준 포맷으로 누적하고, 전략별 profitability gate 통과 근거를 리포트한다. (journal은 `virtual_trade_service.get_standard_journal_records` ← polling scan + REST 가격 경로로 채워져 WS 틱 비의존 — 무틱 블로커와 독립적으로 축적 가능. shadow 하위 요소만 2-4와 동일 의존. 라이브 런타임 시간만 필요.)
  - 표준 journal 축적 현황 리포트 추가 (2026-07-04): 일일 전략 리포트에 source별 레코드 수, SOLD/진행중 status, 전략별 SOLD 표본 진행률(`min_trades` 대비)을 노출해 paper/canary 데이터가 gate 해제 기준까지 얼마나 쌓였는지 확인 가능.
  - 전략명 별칭 통합 (2026-07-09): 2026-05-26경 기록 전략명이 표시명→ID로 전환되며 표본이 두 표기로 갈라져 있던 것을 `normalize_virtual_trade` read-time 별칭 매핑으로 통합(래리윌리엄스VBO→larry_williams_vbo 등 4쌍, DB 불변). 통합 후 실측 진행률: VBO SOLD 34/100, RSI2 14, CB 4 — 7월은 마켓타이밍 차단으로 +3건뿐(설계된 정체). regime 태그는 62건 중 53건 null(태깅 도입 전)이라 regime별 최소 30은 사실상 신규 축적 필요.
  - **2026-10-26 재집계**: 전체 458건/SOLD 218건 중 강제종결 21건을 제외한 게이트 표본은 197건이다. VBO는 인정 SOLD 155건으로 최소 100건은 넘었지만 PF 0.709, payoff 1.054, 평균 순수익 -0.065%, 총 순손익 -797,056원이라 fail이다. 나머지 전략은 모두 16건 이하로 표본 부족이다. 모든 레코드의 source가 `virtual_trade`라 shadow/paper/canary 단계별 분리는 아직 불가능하다. (`reports/profitability_gate_snapshot_20261026.md`)
  - 신규 국내 broker 체결의 실행 환경 구분 추가 (2026-10-26): 매수 체결 시 `broker_paper`/`broker_live`를 원장에 영속화하고 표준 journal `source`로 노출한다. 과거 행은 소급 추정하지 않고 `virtual_trade`로 유지하며, `broker_live`를 canary로 간주하지 않는다. shadow와 canary 단계의 별도 식별은 아래 10-27 두 항목(`broker_canary` 등 운영 프로필 · `event_shadow` 통합)으로 해소됐다(2026-11-07 코드 확인).
  - 국내 실계좌 운영 프로필 구분 추가 (2026-10-27): 신규 매수 체결을 `broker_canary`/`broker_real_limited`/`broker_real_full`로 기록한다. paper는 `broker_paper`, 프로필을 알 수 없는 레거시 조립 경로는 `broker_live`로 유지한다. 과거 행은 변경하지 않는다.
  - event shadow 표준 journal 통합 (2026-10-27): `logs/strategies/event_shadow/*.jsonl`의 진입·청산 관찰 신호를 각각 `event_shadow`/`event_shadow_exit`, `status=SIGNAL`로 정규화해 일일 리포트의 source별 축적 현황에 합친다. 틱마다 반복된 동일 신호는 거래일·source·전략·종목·action 기준 첫 관찰만 세고 status/health 레코드는 제외한다. shadow 청산은 실제 polling 보유 포지션을 관찰한 신호라 독립적인 가상 체결 쌍이 아니므로 PnL을 만들거나 profitability gate 표본에 넣지 않는다.
  - 국내 전략 dry-run 원장 구분 추가 (2026-10-29): 스케줄러 dry-run 매수는 `journal_source=strategy_dry_run`으로 영속화해 기존 수동 가상매매(`virtual_trade`)와 분리한다. 매도는 원래 매수 행을 갱신하므로 동일 source를 유지하며, 표준 journal·일일 리포트는 기존 source 집계를 그대로 사용한다.
  - 국내 dry-run 설정·대사 보존 (#1060/#1074, 2026-10-28·11-05): `strategy_scheduler_dry_run`(기본 false)으로 스케줄러 전체를 dry-run 으로 돌릴 수 있고, 개장 포지션 대사가 실잔고에 없는 dry-run 포지션을 고아로 지우지 않는다. dry-run 표본이 쌓이면 `strategy_dry_run` source 로 gate 진행률과 분리해 읽는다.
- [ ] **(신규 2026-11-07) VBO gate 판정의 필터 버전 경계** — #1019(2026-10-07)가 VBO 진입에 20일 연환산 변동성 ≤70% 필터를 추가했다(조회 실패 시 fail-open). 10-26 재집계의 VBO 인정 SOLD 155건(PF 0.709)은 필터 전후가 섞인 표본이라, 다음 재집계에서는 10-07 이후 진입분을 분리해 함께 보고한다. 필터가 기존 손실을 본 뒤 추가된 조건이므로 이후 개선을 그대로 엣지로 읽지 않는다(1-7 과최적화 방어 대상). (2026-11-07 확인: #1019 가 `LarryWilliamsVBOConfig` 에 필드를 추가해 전후 진입의 `config_hash` 가 다르다. 원장이 `config_hash` 를 저장하고 운영자 대시보드 준비도 표가 config cohort 별 건수·`mixed_config` 를 이미 보여주므로 **새 코드 없이** 로컬 DB 에서 cohort 별로 나눠 집계하면 된다.) **2026-11-13 재집계**: 현행 해시 `dc425254acac` 는 10-12 진입 1건뿐이며 순수익률 -3.04%, PF 0.00이다. 표본 1건으로 필터 효과를 판정할 수 없으므로 이전 해시의 혼합 성과와 분리한 채 다음 진입을 기다린다.
  - 최소 유지 기준: 실전 override `min_trades=100`, `profit_factor>=1.3`, `payoff_ratio>=1.2`, `win_rate>=40%`, `max_drawdown<=12%`, regime별 최소 거래 30. parameter stability·Monte Carlo·regime balance·multiple testing 보정을 운영 편의로 낮추지 않는다.

주요 파일: `services/strategy_live_expansion_gate_service.py`, `services/strategy_profitability_gate_service.py`, `scheduler/strategy_scheduler.py`, `services/strategy_log_report_service.py`

### 1-7. Multiple testing / 과최적화 방어 고도화 [canary 데이터 후]

- [~] formal PBO/DSR의 profitability gate **hard 적용 정책** 결정 — PBO/adjusted-Sharpe hard gate 옵션과 real-mode overlay(`require_multiple_testing_adjustment=True`, `multiple_testing_max_pbo_probability=0.5`)는 구현됨. DSR hard threshold만 미정 → canary 성과 축적 후 enforce 기준 확정.
- [ ] 전략 수·필터 조합 증가 시 canary 통과 기준과 자금 확대 기준 분리(자금 확대 = formal 검증 + 실전 성과 + regime 일관성).
  - **2026-11-07 코드 확인 — 판단 재료**: 단계 라벨은 갖춰졌지만(`virtual_trade`/`strategy_dry_run`/`broker_paper`/`broker_canary`/`broker_real_*`, shadow 는 `status=SIGNAL` 이라 SOLD 표본에서 자연 제외) **gate 는 source 를 보지 않는다**. `StrategyLiveExpansionGateService`(실전 모드 신규 진입 허용 판정)와 일일 리포트가 모든 source 의 SOLD 를 한 표본으로 합친다. 따라서 ① 스케줄러 dry-run(#1060, 신호가 기준 가상 체결)의 would-be 체결만으로 실전 진입이 열릴 수 있고 ② "자금 확대 = 실전 성과" 를 판정하려 해도 canary·real 체결 표본을 따로 셀 수단이 없다. 어떤 source 를 어느 판정(진입 허용 / 자금 확대)에 넣을지가 이 항목의 정책 결정이다.
  - **2026-11-07 결정·적용 (진입 허용)**: `strategy_dry_run` 만 gate SOLD 표본에서 제외한다(`sold_sample_exclusion`, 실전 진입 gate·일일 리포트·준비도 대시보드 공통, 제외 건수는 `excluded_sold.strategy_dry_run` 으로 노출). `virtual_trade`/`broker_*` 는 유지 — 과거 표본 대부분이 `virtual_trade` 라 현 판정 변화는 작다. **남은 결정**: 자금 확대 판정을 canary·real 실체결(`broker_canary`/`broker_real_*`) 표본으로 따로 셀지.
- 우선순위 낮음: purged K-fold 별도 CV 러너(walk-forward+embargo·CSCV embargo로 실질 커버).

주요 파일: `services/multiple_testing_bias_service.py`, `services/strategy_ablation_service.py`, `scripts/run_backtest.py`

---

## P2. 시스템 성능

### 2-4. Polling → event-driven 전환 [최우선 블로커 — KIS 에스컬레이션]

- **[최우선 블로커] WebSocket price 피드 무틱 ≈55%**: 구독 종목 절반 이상이 종일 `subscribed_no_tick` → shadow parity 수집 불가 + 라이브 실시간 데이터 품질 문제. **이 레포의 코드 작업은 종결**(무틱 종목 격리 구현 완료). 진단 확정: 종목·상품군·계정 단위 **KIS측 프레임 미전송**(`a1_kis_no_send`).
  - 근거: 2026-06-19 로그 진단(`reports/no_tick_diagnosis_20260619.md`) + 2026-06-22 운영 실험 A~D(`reports/no_tick_operational_experiment_analysis_20260622_live.md`) — subscribe/ack/quality_reject 전부 0, received 5 vs no_tick 18. 보통주 일부만 0틱(종목 단위), ETF/우선주 전부 0틱(상품군 단위), 격리해도 0틱 지속(계정 단위), refresh 무효.
  - **정책 결정(2026-07-01)**: ETF/우선주는 WS tick 없음으로 **간주**(상품군 단위 무틱 수용) → B군 KIS 문의 **드롭**. REST 폴링 경로로 처리하고, 무틱 지표에서 ETF/우선주는 정상(예상된 무틱)으로 본다. 코드 변경 없음(사후 격리가 이미 churn 중단). ※ 실전 전략은 보통주 롱온리라 ETF/우선주 WS 구독은 부수적.
  - **다음 액션(코드 아님)**: 접수 준비 **완료**(#630, 패키지 완결성 재확인 2026-07-08 — 문의 문안·첨부 목록·완료 판정 기준 포함). 무틱 **보통주**만 대상 문의 패키지 `reports/kis_no_tick_common_stock_escalation_20260705.md`와 C군 runner 출력(`reports/no_tick_operational_experiment_result_C_no_tick_common_solo_20260622_live.{json,md}`) 첨부. **남은 액션: 실제 KIS 접수(사용자 외부 액션)뿐.** 완료 판정은 KIS 답변으로 서버/권한/종목 예외 확인 또는 재현 실험 요청 수신.
  - ※ 폴링 지연(5분 scan + stagger + limiter)은 돌파 전략의 실질 슬리피지로 작용 — 무틱 해소 → event-driven 전환이 VBO 계열 수익성의 전제 조건이기도 하다. (2026-07-02 리뷰)
- [ ] (블로커 해소 후) `event_shadow`/`event_shadow_exit` 5거래일 jsonl 수집 → `scripts/analyze_event_shadow_parity.py`로 entry/exit parity 리포트 → PR-3 진입 판정.
- [ ] event-driven signal은 별도 승인 전 shadow/latency 측정용으로만 운영(실주문은 polling + full gate 경로만). VBO fast path는 execution strength/program-buy 생략.
- [blocked] PR-3: 관찰 양호 시 VBO 실 적용 + OSB shadow 진입. / PR-4+: 단계적 확장.

구현 결정(`docs/event_driven_architecture.md` §9): event throttle 0.5s / stale snapshot 5s / shadow 운영 1주(5거래일) / `signal_source`=metadata JSON 키 / trigger crossing은 평가 허용·publish만 debounce.

주요 파일: `services/strategy_event_router.py`, `services/event_shadow_journal_service.py`, `services/price_stream_service.py`, `services/streaming_service.py`, `brokers/korea_investment/korea_invest_websocket_api.py`, `task/background/intraday/websocket_watchdog_task.py`, `scheduler/strategy_scheduler.py`

### 2-2. API 호출 최적화 [외부 — 운영 직전 재확인]

- [~] API budget limiter 운영 정책 — 동시성/rate 분리·emergency overlay·전역 8/s 등 구현 완료.
  - 남은 작업(외부): 실제 KIS 계정별 REST/WebSocket 유량 한도 숫자를 공식 포털/계정 공지로 **운영 직전 재확인** → 필요 시 `_global` 8/s 운영값 조정. 공개 자료가 갈리므로 코드 기본값은 보수값 유지.
  - [x] 남은 작업(내부) **종결** (2026-07-08): #635/#638 BudgetSnapshot 계측 3거래일(07-06/07/08) 실측 — `quotation_ohlcv`만 유의미 대기(콜당 0.87~1.02s, 일 1,250~1,540콜에 총 ~21분)이나 **그 99%가 장외 16:15~16:45 장마감 OHLCV 배치에 집중**, 장중 대기는 일 2~69s. 07-02 결론의 "폴링 지연=budget 슬리피지" 성분은 **장중에선 이미 해소된 것으로 실측 확인**(콜당 2.61s→0.87~1.02s, quotation 1.46s→0.01s). 배치 피크 구간 전역 사용률 ~3.2/s(8/s 대비 헤드룸 ~4.8/s)라 카테고리 한도 상향 여지는 있으나 실익이 배치 10~15분 단축뿐이라 **현행 유지 결정**. 잔여 관찰: 07-07 하루 `quotation` 세마포어 대기 578s 1회 관측 — 재발 시 동시성 4→6 검토.

주요 파일: `core/retry_queue/api_budget_limiter.py`, `docs/api_budget_coverage_matrix.md`

### 2-6. 라이브 핫패스 성능 — 잔여 [보류]

- [~] 활성 전략 `scan()` 잔여 순차 후보 처리를 `bounded_gather`로 전환 — **보류**(저비용 단계 대다수 탈락 + 전역 limiter 8/s 직렬화로 실익 marginal). 재개 시 2-pass(돌파 후보만 `execution_strength` bounded)가 외과적.

주요 파일: `strategies/larry_williams_vbo_strategy.py`

---

## P0. 실전 손실 방지

### 0-1. 실전 KIS `inquire-daily-ccld` 응답 필드 검증 [외부 데이터 의존 — 실전 전환 직전 필수]

- [~] 실전 submit response/체결통보(signing notice) raw fixture를 확보해 `BrokerOrderResponseMapper` 회귀를 보강한다.
  - 남은 것: 취소/거부 실전 row 포함 raw fixture 추가 확보 시 회귀 고정.
  - ※ 체결 대사가 실전 필드명에서 깨지면 킬스위치 손익 집계 자체가 틀어진다 — 실전 첫날 소액 검증 필수. (2026-07-02 리뷰)

주요 파일: `common/broker_order_response_mapper.py`, `services/order_execution_service.py`, `services/fill_reconciliation_service.py`, `tests/fixtures/kis/`

### 0-2. 강제청산 절반 유출 수정 사후 검증 [PR #700 실장 검증 완료 — 잔여는 고아 처리·기록 정리, 2026-07-23]

배경: 당일청산 전략이 포지션의 절반을 조용히 오버나이트로 넘기고, 잔량이 다음날 대사에서 `broker_reconciled` 고아로 등록되던 결함. 원인 2개(최종 force-exit tier 가 주문 컷오프 이후라 영구 미실행 / `log_sell` 이 qty 를 무시하고 lot 전체를 SOLD 처리) 수정 완료. 06-28 tiered 도입 이후 SOLD 15건 중 5건 오염(전부 VBO).

- [x] **개장 직후 실장 확인 완료 (2026-07-22)**: 달바글로벌(483650) 복구분 4주가 오버나이트 방어로 09:00:10에 전량 체결(평균 236,000원, 잔량 0). HOLD 에서 사라졌고 `broker_reconciled` 고아는 10종목 유지.
- [x] **15:10 / 15:15 확인 완료 (2026-07-22)**: 래리윌리엄스VBO/475150(trade_id=271, 30주)에서 15:10:04 1차 tier 가 15주 매도 후 잔량 15주 HOLD 유지(`부분 매도 분할` 로그), 15:15:10 2차 tier 가 잔여 15주를 마저 체결해 SOLD 로 flat 종료(수익률 -2.58%). 종목당 `strategy_force_exit` 이벤트 2회 확인 — 수정 실증 완료.
- [x] **익일 대사 완료 (2026-07-23)**: DB 조회로 `broker_reconciled` 고아 10종목이 07-22 이전과 동일하게 유지(증가 없음)됨을 확인 — 유출 종료.
- [ ] 기존 고아 10종목 처리 방침 결정. 7월 4건(031980·086790·001450 ×2)은 `scripts/repair_partial_sell_ledger.py` 로 복구 가능하나 원 전략이 전부 당일청산 VBO 라 **복구 = 익일 강제청산 지시**임 — 청산 의사 결정 후 실행. 5~6월 6건은 절반 패턴이 아니라 원인 미상, 별도 조사.
- [x] **강제청산 경로 계약 고정 (2026-09-30)**: 08-22~08-26의 #899(보유수량 상한)·#900(포지션 없음 대사)·#901(요약 집계 제외) 뒤 #1000(불명확 응답 후 잔고 없음 대사)이 추가되어 승격 조건을 충족했다. `docs/force_exit_contracts.md`에 시간 창·재시도 전 미체결/잔고 확인·`strategy_force_exit:` source 전파·불명확 응답 대사·원장 단일 종결 계약을 정리하고 `test_force_exit_contract_guard.py`로 고정했다. 구조 가드는 최종 tier 누적 비율 1.0, 주문 컷오프 이전 발화, source 소비 모듈 allowlist, coordinator→submitter source 전파를 감시하며 기존 동작 테스트를 계약표에 연결한다.
- [~] 오염된 성과 기록 5건(trade id 251·261·263·265·269) 의심 플래그. 나머지 절반이 미청산이라 소급 재구성 불가 — 재작성하지 말 것.
  - **코드 완료 (#831, 2026-08-13)**: `trades.data_quality_flag` 컬럼 + `/api/virtual/history` 노출 + 매도 기록 표 ⚠ 표식. 집계 수치는 의도적으로 불변(제외하면 과거 숫자가 조용히 바뀐다).
  - 남은 것: **프로덕션 DB 에 실제 적용** — `scripts/flag_suspect_trades.py --trade-id 251 --trade-id 261 --trade-id 263 --trade-id 265 --trade-id 269 --note "부분매도 전량기록 의심 (PR #700 이전)" --apply` (dry-run 기본, DB 는 WAL 이라 백업은 `sqlite3` backup API 로).
- [x] **운영 요약 오탐 수정 완료 (2026-08-06)**: `_build_operational_decision_report`(todo 원문의 `_build_decision_summary` 는 오기)가 `if execution_quality_section:` 으로 **섹션 존재 여부만** 검사해 슬리피지 0%에도 "체결 품질 후보: 별도 경고 확인"이 상시 노출됐다 → 임계 필터링된 `get_last_execution_quality_candidates()` 로 판정하도록 교체. "신규 진입 N건" 은 당일 청산분을 제외해 잔여 관리 대상만 표시(`신규 진입 2건 (당일청산 1건) — 잔여 1건 …` / 전량 청산 시 `관리 대상 없음`). ※ `degradation_section` 은 후보 0건이면 `None` 을 반환하므로 원래부터 오탐이 아니었다 — todo 원문의 "오탐 2건" 중 성과저하 쪽은 사실과 달랐다.
- [x] **"당일청산 전략인데 마감 후 보유 중" 직접 검출 추가 (2026-08-06)**: 거래 레코드의 `trailing_rule`(`same_day_*`)과 HOLD 상태의 모순을 운영 요약에서 직접 검출한다(`🚨 당일청산 미이행 N건` + 전략/종목/잔량/보유일수, `get_last_same_day_exit_violations()` 노출). 판정을 스케줄러 설정(`force_exit_on_close`)이 아니라 진입 시점에 기록된 규칙으로 하므로 리포트가 전략 구성에 결합되지 않고, 규칙 변경 전후 진입분이 각자 기준으로 판정된다. 전략 로그가 없는 날에도 검출한다(미청산 잔량은 남아 있을 수 있음).

주요 파일: `scheduler/strategy_scheduler.py`(FORCE_EXIT_TIERS/ORDER_CUTOFF), `repositories/virtual_trade_repository.py`(`_settle_hold_sale`), `services/strategy_log_report_service.py`, `scripts/repair_partial_sell_ledger.py`

※ 이 DB 는 WAL 모드다 — 백업은 반드시 `sqlite3` backup API 로. 파일 복사는 `-wal` 의 최신 커밋을 놓쳐 조용히 불완전한 스냅샷을 만든다.


### 0-3. KRX 시간외 단일가(애프터마켓) 주문 지원 [신규 등재 — 2026-09-17, #978]

미등재 상태로 머지됐고, **국내 실주문 경로를 넓히는 변경**이라 P0 에 둔다. `MarketClock.is_krx_after_market_hours()`(평일 16:00~20:00) 추가 → `MarketCalendarService.is_market_open_now(include_krx_after_market=True)` 로 장 운영 판정을 확장하고, 주문 타입·TR 분기(`korea_invest_trading_api.py`)와 주문 화면(`order.html`/`order.js`)에 시간외 단일가를 노출한다. `broker_order_submitter` · `order_submission_coordinator` · `order_execution_service` 가 함께 바뀌었다.

- [x] **자동 전략 경로에 새 시간대가 새지 않는지 확인 — 2026-10-03 완료**: 확인 결과 `include_krx_after_market=True` 호출자는 `order_execution_service` 매수·매도 2곳(시간외 주문구분일 때만)뿐이고 전략 스케줄러·강제청산·장마감 태스크는 기본값(False)이라 누출 경로는 없었다. 다만 "수동 주문 전용" 이 코드로 강제되지 않아, `strategy:`/`strategy_force_exit:` source 가 시간외 주문구분(41~47)을 들고 오면 브로커 호출 전에 `ORDER_POLICY_BLOCKED`(`krx_after_market_strategy_blocked`)로 거절하도록 했다. 호출자 허용 목록은 `test_krx_after_market_scope_guard.py`(AST 스캔)로, 시간대·open 판정 인자는 `test_order_execution_service.py` 로 고정했다. 원 확인 요청: 확장은 `include_krx_after_market=True` 를 **명시한 호출자에게만** 적용되는 opt-in 구조다. 전략 스케줄러·강제청산(0-2 의 `FORCE_EXIT_TIERS`/`ORDER_CUTOFF`)·장마감 태스크가 `is_market_open_now()` 를 기본 인자로 부르는지 확인해, **16:00 이후에도 장이 열린 것으로 보이는 경로가 없는지** 고정한다. 강제청산 계열은 0-2 에서 이미 한 번 데인 축이다.
- [ ] **시간외 단일가의 체결 의미 차이 반영 여부 판단** — 단일가는 10분 주기 체결이라 지정가/시장가 의미와 슬리피지 가정이 정규장과 다르다. 저널·체결 대사(`fill_reconciliation_service`)와 R-6 비용 모델이 이 주문을 정규장과 같은 가정으로 집계하면 성과가 왜곡된다. 현재 수동 주문 전용이면 영향은 작지만, **자동 경로에 열기 전에** 판단할 것.
- ※ 현재 범위는 **수동 주문 화면** 이다(전략 자동 경로에 시간외 주문을 내는 코드는 없고, 2026-10-03 부터 서비스 계층에서 거절한다). 자동 경로에 열려면 위 가드 테스트의 허용 목록과 거절 규칙을 함께 바꿔야 한다.

주요 파일: `core/market_clock.py`, `services/market_calendar_service.py`, `services/order_execution_service.py`, `services/order_submission_coordinator.py`, `services/broker_order_submitter.py`, `brokers/korea_investment/korea_invest_trading_api.py`, `view/web/routes/order.py`

---

## 해외주식 전략 적용 (VBO/PP/BGU/CB/RSI2/OSB — 일봉 dry-run + 장중 폴링 paper)

결론: 일봉 셋업형 전략 + 장중 REST 폴링 경로(#776) 적용 가능 — 해외는 웹소켓/분봉이 없어 폴링이 유일한 장중 틱 소스다. After-market dry-run suite 는 VBO/PP/BGU/CB/RSI2/OSB를 함께 기록·알림·분석하고, **2026-08-28(#932) 부터 같은 6종이 장중 폴링 경로에서도 돈다**(전 전략 `enabled: false` 기본, 하나의 태스크·하나의 폴링 패스 공유). Phase 1~4(데이터 어댑터·일봉 백테스트·dry-run·주문/사이징) 완료, 자동 전략 경로 `live_enabled=False` 잠금 유지.

**정정 (2026-08-11)**: 종전 "해외 주문 TR은 실전(TTTS6036U 등)만, 모의 주문 TR 없음"은 stale이다. #606에서 모의 미지원인 주간거래 TTTS603x → 모의 검증 가능한 정규장 TTTT100xU로 전환하며 `tr_ids_config.yaml`에 real/paper 쌍이 모두 추가됐고(VTTT1002U 매수 / VTTT1001U 매도 / VTTT1004U 정정취소), `trid_provider.py`가 `is_paper_trading`으로 분기한다. 따라서 "모의가 없어 배선=실계좌 발사"라는 잠금 명분은 무효이고, 남은 유효 사유는 Phase 5 미완과 엣지 부재(아래 스윕 결과)뿐이다. **2026-12-09 모의 주문 검증**: `/uapi/hashkey`가 `EGW00318`로 사용 중단을 알렸으므로 해외 주문의 hashkey 의존을 제거했다. 1주 체결 불가 지정가 매수 접수·즉시 취소가 모두 성공했다. 별도 1주 모의 매수·매도 체결과 최종 잔고 0주도 확인했다. `--send --fill` 자동 왕복은 주문번호 비교 문제로 완료되지 않았으며 수정 후 재검증이 필요하다(`reports/overseas_readiness_20261209.md`).

### O-1. 미국 휴장일/조기폐장 캘린더 [완료 — #621, 2026-07-03]

- [x] 규칙 기반 NYSE 캘린더 `USMarketCalendarService` 추가 — 전휴장 10종(신정 토요일 무관측·성금요일 computus·준틴스 2022~) + 조기폐장(13:00 ET) 3종(7/3·추수감사절 익일·12/24) + `get_close_time_str()`(Phase 5 EOD 청산 소비용). `time_dispatcher_us`/`OverseasDryRunTask`/`MarketCapGapReportTask` 3곳 주입. KIS에 해외 휴장일 TR이 없어 로컬 규칙 계산. 한계: 임시 특별휴장 미반영(docstring 명시).

주요 파일: `services/us_market_calendar_service.py`, `task/background/after_market/overseas_dryrun_task.py`, `view/web/bootstrap/service_container.py`

### O-2. dry-run 비용/진입가 가정 보정 [신규]

- [x] `scripts/analyze_overseas_dryrun.py`의 왕복 비용 기본값 0.2%를 미국주식 온라인 기본 수수료 0.25%/side 기준 0.5%로 보정 (2026-07-04). 환전 스프레드·SEC/TAF 등 매도 제비용은 별도이므로 리포트에 `commission_only` 가정으로 명시.
- [x] 일봉 기반 would-be 진입가의 낙관 편향(장중 실체결가 대비 유리하게 잡힘)을 dry-run Markdown 리포트 `가정/주의` 섹션에 명시.
- [x] **분석기 다전략 확장 (2026-08-22)**: `scripts/analyze_overseas_dryrun.py --all-sources`가 VBO/PP/BGU/CB/RSI2/OSB shadow source를 함께 읽고, 당일 실현손익이 없는 PP/BGU/CB/RSI2/OSB 신호도 표본에서 누락하지 않는다. JSON/Markdown 리포트와 멀티데이 리포트에 전략별 신호 수·실현 표본·승률/평균 수익률 집계를 추가했다.
- [x] **성과 판정 자동화 (2026-08-23)**: `scripts/analyze_overseas_dryrun.py`가 기본으로 `edge_judgement`를 생성해 5거래일 미만(`WAIT_DAYS`), 전략별 표본 부족(`WAIT_SAMPLE`), 비용후 평균 수익률 음수/0 이하(`FAIL_NEGATIVE_EDGE`), canary 후보(`PASS_CANDIDATE`)를 분리한다. 전체 판정은 `WAIT_DATA` / `NO_GO` / `CANARY_CANDIDATE`로 JSON·Markdown에 함께 노출한다.
- [x] **누적 표본 1차 점검 (2026-08-22)**: 20260722~20260821 shadow journal 통합 리포트(`reports/overseas_dryrun_all_sources_20260722_20260821.md`)를 생성했다. 현재 누적분은 VBO 523건뿐이며 PP/BGU/CB source는 아직 0건이다. VBO는 비용후 평균 −1.054%, 멀티데이 재구성 평균 −1.624%로 Phase 5 근거가 없고, PP/BGU/CB는 전략 불가 판정이 아니라 **표본 미축적** 상태다.
- [x] **08-22 이후 재집계 (2026-09-21)**: 20260824~20260921 shadow journal 18거래일을 최신 일봉으로 재구성해 `reports/overseas_dryrun_all_sources_20260824_20260921.md`를 생성했다. 비용 0.5% 반영 멀티데이 결과는 VBO 391건 **−1.873%**, PP 24건 **−2.792%**, RSI2 59건 **+0.762%**, OSB 1건 **−7.400%**이며 BGU/CB는 신호가 없다. 자동 판정은 RSI2 때문에 `CANARY_CANDIDATE`지만, 이는 일봉 재구성 판정이다.
  - RSI2 장중 paper 교차표본은 NVDA 1건뿐이다. 일봉 진입가 218.4282 대비 장중 진입가 218.615로 슬리피지 **+0.086%**, 장중 실현 −0.016%에서 왕복비용 0.5%를 빼면 **−0.516%**다. 표본 1건으로 일봉 +0.762%를 반증하거나 확정할 수 없으므로 canary 전환은 보류하고 장중 왕복 표본을 더 축적한다.
  - **(2026-11-18) 장중 RSI2 v1 표본은 판정에 쓰지 않는다**: v1 은 진입 창(마감 15분 전)이 태스크 EOD 청산 창(마감 10분 전)과 붙어 **최대 5분 보유 후 청산**됐다 — 위 NVDA −0.016% 도 이 구조의 결과다. `STRATEGY_VERSION=2` 부터 멀티데이 보유(hard stop −5% → trailing 8% → time stop 20거래일, 분석기 재구성 기본값과 동일)로 바꿨으므로 RSI2 장중 교차표본은 v2(설정 버전 기록 #1005 기준)부터 센다.
- [x] **RSI2 dry-run 추가 (2026-08-22)**: 돌파류와 다른 평균회귀 축을 보기 위해 해외 RSI2 Pullback dry-run을 suite에 추가했다. 국내 Minervini Stage2는 해외에 같은 데이터 소스가 없어 일봉 `close > 200MA` 장기 상승추세로 대체하고, RSI(2) ≤ 10 종가 신호를 기록한다. 실주문 경로 없음.
- [x] **OSB dry-run 추가 (2026-08-23)**: 국내 `OneilSqueezeBreakoutStrategy` 중 해외 일봉으로 재현 가능한 스퀴즈 + 20일 고점 돌파 + 거래량 폭증 + 캔들 품질 조건을 suite에 추가했다. 국내 전용 프로그램 순매수·체결강도·마켓타이밍 필터는 신호 metadata의 `excluded_filters`로 명시하고 실주문 경로는 두지 않는다.

주요 파일: `scripts/analyze_overseas_dryrun.py`, `services/overseas_{vbo,pocket_pivot,buyable_gap_up,channel_breakout,rsi2,squeeze_breakout}_dryrun_service.py`, `services/overseas_dryrun_suite_service.py`, `task/background/after_market/overseas_dryrun_task.py`

### O-3. 청산 편향 수정 + 장중 경로 + 파라미터 스윕 [완료 — #769/#776, 2026-08-05]

- [x] **청산 판정 편향 제거 (#769)**: 일봉은 저가 발생 시각이 없어 `저 <= 손절가` 를 손절 확정으로 처리하면 하향 편향된다(손절가 >= 시가인 돌파는 진입 전 가격대만으로 강제 성립 — 저널 414건 중 괴리 3%+ 116건이 전부 정확히 −3.00%). `undecided` 분리 + 비관·낙관 bracket 산출, 저널에 당일 봉 OHLC 동봉.
- [x] **장중 VBO paper 경로 (#776)**: dry-run 은 마감 후 사후 평가라 발사 대상이 없었다. REST 폴링(`OverseasIntradayVBOService`/`Task`)으로 장중 진입·청산 판정. 주문 서비스는 `live_enabled=False` 고정(자동 실주문 잠금 유지). config `overseas_stock.intraday_vbo` opt-in.
- [x] **파라미터 스윕 (2026-08-05)**: 50종목 × 100거래일(20260312~0804), K·손절·괴리상한 27조합. **전 조합에서 낙관 상한이 음수(−0.24% ~ −0.46%)** → 비용 후 엣지 없음. 비용 0% 기준 낙관값 +0.04~+0.26% 로, 엣지가 왕복비용 0.5% 보다 작다. 괴리 상한 필터 가설은 기각(낙관값 미개선). 상세: `reports/overseas_vbo_sweep_20260805.md`
- [x] **장중 paper vs 일봉 교차검증 (2026-08-17)**: 08-05~08-17 실측(`reports/overseas_intraday_vs_daily_20260817.md`). matched 13건에서 **진입 슬리피지 평균 +0.462%**, 장중 실현(비용후) 평균 **−0.268%**, 같은 구간 일봉 낙관 평균 +0.870% → **일봉 낙관이 실행 대비 1.138%p 과대**. 08-05 스윕의 "비용 0% 기준 낙관 +0.04~+0.26%" 는 이 슬리피지를 얹으면 음수로 내려간다 — **엣지 미확인 결론이 실측으로 강화됐다.**
  - **한계(단독 해석 금지)**: matched n=13(약 9거래일)이라 통계적 결론이 아니다. 장중 청산 사유가 eod 12 / stop 1 로 **손절 경로는 사실상 미검증**이다.
  - **daily_only 165건은 기계적 실패가 아니라 유니버스 크기 차이**다 — 장중은 config `top_n: 10`, 일봉 스윕은 50종목. 같은 축으로 비교하려면 top_n 을 올려야 하고, 그러면 콜 수가 약 4배(현재 10종 × 120초 ≈ 1,950콜/일)가 된다.
- [ ] **(사용자 결정 대기) 장중 유니버스 상향**: config 주석의 "첫 가동일에 진입 기록 확인 후 `top_n`/`poll` 상향" 조건은 충족됐다(진입 13건 = 당일 봉 시가 수신 정상). 다만 **기댓값이 음수인 전략에 API 부하를 4배 늘리는 판단**이라 자동 진행하지 않았다. 올리면 matched 표본이 커져 위 한계가 해소되고, 안 올리면 현 결론(엣지 없음)으로 Phase 5 를 계속 보류한다.
  - **비용 구조 정정 (2026-08-30, #932)**: 이 판단은 이제 VBO 단독 비용이 아니다. 6종이 **감시 심볼 합집합을 심볼당 1회만** 조회하는 단일 폴링 패스를 공유하므로, 콜 수는 전략 수가 아니라 **합집합 크기**에 비례한다. 즉 `top_n` 상향의 한계비용은 겹치는 심볼이 많을수록 작아지고, 반대로 전략마다 다른 종목을 보면 커진다 — 상향 판단 전에 실제 합집합 크기를 먼저 재보는 것이 맞다(현재 예시 config 는 전략별 `top_n: 20`).

주요 파일: `services/overseas_intraday_vbo_service.py`, `task/background/intraday/overseas_intraday_vbo_task.py`, `strategies/overseas_daily_vbo_backtest.py`, `scripts/{run_overseas_vbo_sweep,fetch_overseas_ohlcv,compare_overseas_intraday_vs_daily}.py`

### O-4. dry-run 전략 3종 확대 후속 [신규 등재 — 2026-08-22, #874/#875/#876/#877]

해외 dry-run 이 VBO 단일에서 4전략으로 늘었는데 todo 에는 미등재였다. `O'NeilPP_overseas`(#874) · `O'NeilBGU_overseas`(#875) · `LarryWilliamsCB_overseas`(#877) 를 `OverseasDryRunSuiteService` 가 한 after-market 태스크에서 합성 실행하고, 완료 알림은 전략 라벨(VBO/PP/BGU/CB)별 신호 수·예시 종목을 요약한다(#876). 주문 경로는 없다(dry-run 서비스는 `order_execution` 의존을 갖지 않는다).

- [~] **전략별 would-be 성과 축적·판정** — 2026-09-21 재집계에서 VBO·PP는 비용후 음수, RSI2는 일봉 기준 양수, OSB는 표본 부족, BGU·CB는 무신호로 갈렸다. 남은 것은 RSI2를 포함한 장중 paper 왕복 표본 축적과 일봉 낙관 편향 교차검증이다.
- [x] **전략별 실행 여부 가시화 (2026-08-26, #929)** — 표본 축적을 기다리는 축인데, 전략이 **실제로 돌았는지**를 확인할 신호가 없었다. `OverseasDryRunSuiteService` 가 서비스 예외를 삼키고 `continue` 했고(로그만), 완료 알림은 신호가 나온 라벨만 나열해 **0건 전략과 매일 죽는 전략과 배선 누락이 모두 "부재"로 똑같이 보였다**. suite 에 `last_run_report`(전략별 `ok`/`signals`/`error`)를 추가하고, 태스크가 이를 라벨 목록의 기준으로 삼아 `- PP: 0개` / `- CB: 실행 실패 (사유)` 까지 남기도록 했다. 실패가 있으면 알림 레벨을 WARNING 으로 올리고 `overseas_dryrun_strategy_failed` 를 전략별로 로깅한다. 리포트를 못 주는 서비스는 기존 신호 기반 요약으로 폴백한다.
- [~] **일봉 낙관 편향 보정치는 VBO 에서만 실측됐다 — 다른 전략도 실측 가능해졌다 (2026-08-30 갱신)**: O-3 교차검증의 진입 슬리피지 +0.462%p·낙관 과대 1.138%p 는 VBO 장중 paper 대조로 얻은 값이다. "신규 3전략에는 장중 paper 경로가 없다" 던 기록은 **#932 로 무효** — CB/RSI2/BGU/OSB/PP 전부 `services/overseas_intraday_*_service.py` 를 갖췄다. 따라서 남은 것은 경로가 아니라 표본이고, 전략별로 `compare_overseas_intraday_vs_daily` 와 같은 대조를 돌릴 수 있다.
  - 그때까지는 **여전히 일봉 수치를 실행 기대값으로 읽지 말 것** — 전략별 실측이 나오기 전에는 VBO 편향폭(1.138%p)을 하한 보정으로 얹어 해석한다.
  - ⚠ 주의: OSB/PP 는 캔들 상대위치를 쓰는데 장중 경로는 60초 폴링이라 봉 사이 고/저가 관측되지 않는다(#932 문서화된 한계). 이 두 전략은 dry-run 과 장중 paper 가 원리상 완전히 일치하지 않으므로, 괴리를 전부 실행 슬리피지로 귀속하면 과대 해석이 된다.
- ※ Phase 5(실주문 전환) 착수 조건은 불변이다. 전략 수가 는 것은 **후보 확대이지 엣지 입증이 아니다.**

주요 파일: `services/overseas_dryrun_suite_service.py`, `services/overseas_{pocket_pivot,buyable_gap_up,channel_breakout}_dryrun_service.py`, `task/background/after_market/overseas_dryrun_task.py`, `scripts/analyze_overseas_dryrun.py`

### O-5. 미국장 장중 전략 6종 승격 + 마켓타이밍 게이트 [신규 등재 — 2026-08-30, #930/#931/#932/#933/#938]

미등재 상태로 5건이 머지돼 이번 점검에서 등재한다. dry-run 은 마감 후 완성봉 사후 평가라 발사 대상이 없어, 같은 규칙을 장중 폴링으로 재현한 paper 경로를 VBO 외 5종(CB/RSI2/BGU/OSB/PP)까지 넓혔다.

- **#932 장중 5종 승격 + 세션 거래량 환산**: 승격을 막던 이유("당일 거래량이 장중에 확정되지 않는다")는 구조적 제약이 아니라 미구현이었다 — 국내가 쓰는 누적거래량 환산(경과 비율 + 시간대별 허들)을 `services/us_session_volume_service.py` 로 해외에 옮겼다. 전략 공통부는 `overseas_intraday_strategy_base.py` 가 갖고 전략은 세션 상수 산출·진입 판정만 구현한다.
- **전 전략이 하나의 폴링 패스를 공유한다** — 감시 심볼 합집합으로 심볼당 1회 조회 후 fan-out. 전략별 태스크였다면 겹치는 심볼을 전략 수만큼 중복 조회했다(전략당 약 7,800콜/세션). 이 구조가 O-3 의 `top_n` 상향 비용 판단을 바꾼다(O-3 참조).
- **#931 미국장 마켓타이밍 게이트**: KIS 에 해외 지수 TR 이 없어 프록시 ETF(QQQ/NASD) 일봉으로 국내와 같은 MA 로직을 돌린다(`USMarketRegimeService` 가 `MarketRegimeService` 를 상속, 데이터 소스·캘린더만 교체). 소비처는 **장중 신규 진입 1곳**뿐이고 fail-closed. 손절·EOD 청산은 국면과 무관하게 동작한다. dry-run 6종은 차단하지 않고 국면 라벨만 기록한다 — 차단하면 bear 구간 표본이 통째로 비어 게이트의 사후 검증이 불가능해지기 때문.
- [ ] **프록시 대체의 유효성 확인** — QQQ(나스닥100)는 다우/러셀 계열 종목의 국면을 대표하지 않는다. 현재 감시 유니버스가 나스닥 대형주에 얼마나 치우쳐 있는지에 따라 게이트가 엉뚱한 종목을 막거나 통과시킬 수 있다. 표본이 쌓이면 **게이트 판정과 실제 결과의 정합성**(bear 라벨 구간의 dry-run 성과가 실제로 나쁜지)을 dry-run 국면 라벨로 사후 검증한다 — 라벨 기록은 #931 이 이미 남기고 있다.
- **운영 가시성 (#930/#933)**: 해외 주문 실행에 알림을 붙이고(#930), PP dry-run 알림에 판정 근거를 실었다(#933). 자동 경로가 paper 라 지금 나가는 알림은 **would-be 기록**이지, 실체결 알림이 아니라는 점에 유의한다.
- [x] **빈 감시목록 latch 로 전략이 하루 통째로 죽던 버그 (2026-09-03)**: `prepare_session` 이 감시목록이 0개여도 `_session_date` 를 고정해, 개장 직후 한 번의 실패가 그날 전 폴링 패스를 no-op 으로 만들었다. 재시도 경로가 없어 **전략이 켜져 있어도 아무것도 하지 않는** 상태가 됐다. VBO 는 당일 시가가 필요해(당일 봉 미생성 시 전 종목 제외) 특히 잘 걸린다. 빈 결과는 latch 하지 않고 폴링 패스 기준 10회까지 재구축한다(`EMPTY_SESSION_RETRY_PASSES`). 재시도 패스가 보유를 지우지 않도록 상태 복원·포지션 초기화는 거래일당 1회로 제한했다.
- [x] **장중 태스크가 왜 idle 인지 화면에서 구분되지 않던 문제 (2026-09-03)**: #929 가 dry-run 에서 고친 것과 같은 증상 — 폴링 루프는 패스 사이에 IDLE 로 돌아오므로 `상태 idle` 만으로는 **장 마감·휴장·워밍업·감시 0개**가 전부 똑같이 보였다. `OverseasIntradayTask.get_progress()` 가 `phase`/`phase_detail`/`watch_count`/`session_date` 를 노출하고 스케줄러 화면이 마지막 패스의 사유를 표시한다. (프론트가 `progress.watch_count` 를 읽는 코드는 이미 있었는데 태스크가 채워주지 않아 항상 폴백 문구가 나왔다.)
- [x] **`0/2 실행`·`정지` 가 정상 가동을 멈춘 것처럼 보이던 문제 (2026-09-06)**: 시장 태스크의 `running` 은 실행 순간(폴링 틱·티켓 처리 중)에만 참이라, 정상 가동 중인 태스크도 화면에서는 거의 항상 `대기` / `0/2 실행` / `정지` 로 보였다 — **가동 중 대기와 미기동이 구분되지 않았다.** 태스크가 `armed`(장중=루프 살아있음, dry-run=WorkerPool 핸들러 등록됨)를 보고하고, 화면은 `태스크 가동 중` / `2/2 가동 (실행 중 0)` / 카드 배지 `가동 중(대기)` vs `미기동` 으로 가른다. 주말은 `정규장 시간이 아님` 이 아니라 `주말 — 미국장 휴장` 으로 적고, 평일 장외는 현재 ET 시각을 함께 싣는다. dry-run 카드에도 트리거 시각·마지막 실행 이력을 표시한다.
- **(2026-09-17 등재) 위 세 개선의 머지 번호와 그 뒤 추가분**: 빈 세션 재시도·idle 사유 노출은 **#956**, armed/stopped 구분은 **#962**, 섹션 헤더 표시는 **#965**, 해외 스케줄러 상태 문구는 **#952**, 미국장 태스크 배선 진단은 **#975** 다. 이 축의 재발 계측은 S-1 에 모았다.
- **(2026-09-17 등재) #940 해외 VBO MACD 필터 옵션** — `config` opt-in 으로 진입 필터를 하나 더 건다(dry-run·장중 양쪽). **전략 규칙이 바뀌었으므로 표본의 비교 기준이 갈라진다** — O-4 의 전략별 판정 집계 시 MACD on/off 를 구분하지 않으면 같은 라벨 아래 다른 규칙의 표본이 섞인다.
- **(2026-09-17 등재) #967/#968 RSI2 일봉 상한** — RSI2 의 200MA 추세 필터가 KIS 해외 일봉 **단일 응답 상한**을 넘겨 입력이 잘리던 것을 #967 이 상한 안으로 맞추고, #968 이 `market_data_service` 에 페이지네이션을 넣어 상한 너머까지 되감게 했다. 즉 **그 이전 RSI2 표본은 추세 필터 입력이 달랐을 수 있다** — O-4 판정 시 기준일을 확인할 것.
- **(2026-09-17 등재) #970/#971 호출량 구조 변경** — 모의 서버 해외 시세 budget 을 조이고(#970), 후보 스코어링 유니버스를 호출자 간 재사용한다(#971). O-3 의 `top_n` 상향 비용 판단 입력이 **또 바뀌었다**(합집합 크기 + 스코어링 재사용). 상향을 재검토할 때 08-30 의 '합집합 크기 먼저 재보기' 에 이 두 변경을 함께 반영할 것.
- **(2026-09-30 등재) #997/#999 기동 지연·신호 가시성 보정** — 모의 해외시세 공유 큐의 정상 대기를 timeout으로 오인하던 5초 제한을 15초로 늘리고 장중 후보 유니버스를 50종목으로 제한했으며, 준비 단계와 전략별 신호/차단 사유를 상태에 노출했다. 이는 엣지 개선이 아니라 관측·가동 신뢰성 보정이므로 기존 O-4 표본과 전략 규칙을 갈라놓지 않는다.
- ※ 잔여 리스크 신호: #932 직후 #938(장중 VBO 거래량 계약 불일치 — `on_price` 시그니처에 `volume` 누락)이 났다. 공통 base 로 6종을 묶으면서 전략별 인터페이스가 어긋난 사례이므로, 이후 전략 추가 시 base 계약 준수를 테스트로 확인할 것.

주요 파일: `services/overseas_intraday_strategy_base.py`, `services/overseas_intraday_{vbo,channel_breakout,rsi2,buyable_gap_up,squeeze_breakout,pocket_pivot}_service.py`, `services/us_session_volume_service.py`, `services/us_market_regime_service.py`, `task/background/intraday/overseas_intraday_task.py`, `task/background/intraday/us_market_timing_daily_update_task.py`

### O-6. 해외 실전 전환 안전장치 P0/P1 [신규 등재 — 2026-08-30, #934/#935]

`docs/canary_procedure.md` 의 진입 조건이 기대하는데 해외 경로에만 없던 컴포넌트 7건을 배선했다. **자동 경로 `live_enabled=False` 잠금은 두 PR 모두에서 유지**되고, 조립부(`overseas_bootstrap.py`)는 자동 경로에 `broker=None` 까지 넘겨 구조적으로 잠근다.

- P0-1 포지션 영속화(`StrategyStateIO` 재사용, 전일 미청산 포지션은 버리지 않고 경고 복원) · P0-2 kill switch 자동 경로 배선 · P0-3 `OverseasRiskGateService`(USD→원화 환산 후 동일 한도, 매도 무차단, 환율 미확인 시 매수 fail-closed, 동시 보유 한도는 전 전략 합계) · P0-4 청산 지정가 재시도(−0.3%→−1.0%, 끝내 실패해도 포지션을 지우지 않음)
- P1-2 개장 대사 자동화(비교만, 자동 보정 없음) · P1-3 체결 대사 자동화(17:00 ET) · P1-4 리스크 기반 사이징(총자산·손절가 미상이면 고정 슬롯 폴백)
- [ ] **paper 에서는 검증되지 않는 항목이 남는다** — 리스크게이트·kill switch·청산 재시도는 `live_enabled=False` 에서 live 분기를 타지 않는다. 즉 이 7건은 **단위 테스트로만 검증된 상태**이고 실주문 경로에서 한 번도 돌지 않았다. canary 진입 시 첫 거래일에 이 경로들이 실제로 발동/차단하는지 확인 항목을 별도로 둘 것(국내 0-1 의 "실전 첫날 소액 검증" 과 같은 성격).
- [ ] **환율 소스의 실패 모드 확인** — P0-3 은 환율 미확인을 매수 fail-closed 로 처리한다. 환율 조회가 자주 실패하면 게이트가 아니라 **가동 중단**으로 나타난다. canary 전에 환율 조회 실패율을 관찰할 것.
- ※ 이 7건은 Phase 5 의 안전 항목을 대부분 소진했다 — 남은 것은 canary 자동 발사 배선과 `live_enabled=True` 전환뿐이고, 그 둘은 **엣지 입증에 종속**이다(Phase 5 참조).

주요 파일: `services/overseas_risk_gate_service.py`, `services/overseas_intraday_strategy_base.py`, `services/overseas_position_sizing_service.py`, `task/background/intraday/overseas_opening_reconcile_task.py`, `task/background/after_market/overseas_fill_reconcile_task.py`, `view/web/bootstrap/overseas_bootstrap.py`

### Phase 5. 안전/canary [**보류 — 사유가 하나로 좁혀졌다**, 2026-08-30 갱신]

- [~] **Phase 5 안전/canary**: `get_overseas_balance`/`ccnl` reconcile · risk gate/kill switch/canary USD 확장 · 실전 소액 canary · canary auto-fire 배선 + `live_enabled=True` 전환.
  - **안전 항목은 #934/#935 로 완료** (O-6). 남은 것은 **canary auto-fire 배선 + `live_enabled=True` 전환** 둘뿐이고, 둘 다 엣지 입증에 종속이라 지금 착수 대상이 아니다.
  - **착수 조건 미충족 (2026-08-17 재확인)**: O-3 스윕이 전 조합 음의 기댓값을 보였고, 장중 paper 교차검증(위 O-3)에서 일봉 낙관이 실행 대비 1.138%p 과대임이 실측됐다 — 현 규칙으로 실주문 전환할 근거가 없다. 남은 경로는 **유니버스/규칙 자체를 바꿔 엣지를 먼저 입증**하는 것뿐이다.
  - **수동 주문 경로는 선반영 (#830, 2026-08-13)**: `POST /api/overseas/order` 가 broker 를 직접 호출해 kill-switch 와 기록을 우회하던 문제를 수정. 수동 전용 `OverseasOrderExecutionService` 인스턴스(`overseas_manual_order_service`, `live_enabled=True`) 경유로 전환했고 **자동 경로는 별도 인스턴스라 `live_enabled=False` 잠금 불변**. 취소는 리스크 축소 행위라 게이트 대상에서 제외. 주문 저널은 EventShadowJournal(`journal_strategy_name="수동매매_해외"`).
  - **USD 전용 원장 Phase 1 (#833, 2026-08-13)**: 통화 설계는 **별도 원장**으로 확정(사용자 결정) — `repositories/overseas_trade_repository.py` + `GET /api/overseas/trades`. `VirtualTradeRepository` 는 원화·국내 대사 원장이라 USD 편입 시 성과·대사가 오염되므로 영구 분리한다. 부분매도 lot 분할과 미국 비용 모델(0.25%/side)을 처음부터 적용했다.
  - **USD 원장 Phase 2 — 체결 대사 (2026-08-17)**: 기록 시점이 주문 접수라 미체결 지정가도 HOLD 로 잡히던 것을 `OverseasFillReconcileService`(브로커 체결내역 `inquire_overseas_ccnl` 대조)로 사후 보정한다. `POST /api/overseas/trades/reconcile` — 기본은 판정만, `apply=true` 일 때만 원장 변경. 보정은 **줄이는 방향만**(미체결 → `CANCELED` 표시로 행 유지, 부분체결 → 체결분으로 qty 축소)이고 매칭 실패는 `unfilled` 가 아니라 `unknown` 무조작이다 — 판정 불가를 미체결로 단정하면 실제 보유가 원장에서 사라진다. lot 단위 매칭을 위해 원장에 `order_no` 컬럼을 추가했다(같은 심볼 lot 이 여러 개면 수량 총합으로는 구분 불가). `get_summary()` 는 CANCELED 를 total 에서 제외한다.
  - **USD 원장 Phase 2 — UI 성과 요약 (2026-08-17)**: `GET /api/overseas/trades` 를 소비하는 화면이 없어 `get_summary()` 가 노출되지 않던 것을 해소. 미국장 `보유·주문` 탭에 성과 요약(총/청산/승률/평균수익률) + 거래 목록을 붙였다. 원장은 로컬 DB 읽기라 탭 진입 시 자동 로드한다(잔고·미체결은 브로커 호출이라 버튼 유지). CANCELED lot 은 흐리게 + `취소` 라벨로 보유와 구분하고, 취소 건수는 "집계 제외"로 따로 밝힌다.
  - **USD 원장 Phase 2 — 대사 실행 UI (2026-08-18)**: `보유·주문` 탭 `체결 대사` 버튼. 조회 구간·거래소를 입력받지 않고 **원장 HOLD lot 에서 끌어낸다** — 손으로 넣으면 구간 밖 lot 이 조용히 `판정불가` 로 빠지고 거래소를 하나만 고르면 나머지가 아예 판정되지 않는데, 둘 다 화면상 '대사 끝남' 으로 보이는 실패다. 기본은 판정만이고 보정 대상(`unfilled`/`partial`)이 있을 때만 `보정 적용` 버튼이 나오며 confirm 을 거친다. `unknown` 은 버튼을 띄우지 않는다(무조작이 계약). Phase 2 종결.
  - **USD 원장 Phase 3 — 자동 전략 기록 경로 (2026-09-02, #954 · 커버리지 보강 #959)**: 장중 전략이 실제로 돌아 진입·청산 알림과 would-be 저널이 남는데도 미국장 모의투자 화면은 항상 "기록 없음" 이었다. **원인은 원장에 쓰는 경로가 웹 수동주문(`view/web/routes/order.py::_record_overseas_trade`) 하나뿐이었던 것** — 자동 경로는 `OverseasOrderExecutionService` 가 저널·알림만 남기고 원장에 쓰지 않았고, 국내 원장은 `is_domestic_virtual_trade_code`(#943)로 6자리 숫자 코드만 받아 미국 티커를 구조적으로 배제한다. #946 은 이 사실을 화면 문구로 설명만 했다. 기록은 주문 경로의 초크포인트인 `OverseasOrderExecutionService`(VBO 독립 구현 + 베이스 상속 5종이 모두 경유)에 `trade_repository` 주입으로 붙였고, 접수 성공(rt_cd=0)만 남긴다. `source` 는 주문별 `signal["strategy"]` — 자동 인스턴스 하나를 전략 6종이 공유하므로 인스턴스의 `journal_strategy_name` 으로는 전략을 구분할 수 없다. 청산은 `log_sell(source=...)` 로 **같은 출처 lot 만** 닫는다(심볼만으로 닫으면 전략 청산이 같은 심볼의 수동 보유를 대신 청산한다). 수동 주문 서비스에는 주입하지 않는다 — 라우트가 이미 기록해 이중기록이 된다.
- [x] **(2026-08-30 등재·같은 날 정정 완료) 잠금 사유가 코드에서 stale 했다**: `view/web/bootstrap/overseas_bootstrap.py:_build_intraday_strategies` docstring 은 잠금 근거를 두 가지로 적는데 **둘 다 이제 사실이 아니다** — ① "해외 주문 TR 은 실전만 존재" 는 #606 에서 모의 쌍이 추가돼 2026-08-11 에 이 문서가 이미 정정한 내용이고, ② "Phase 5(canary/kill-switch/reconcile) 가 미완" 은 #934/#935 로 kill-switch·reconcile 이 배선되며 대부분 해소됐다. 실제 잠금 사유(**스윕·교차검증에서 음의 기댓값**)는 코드 어디에도 적혀 있지 않고 이 문서와 `reports/` 에만 있다.
  - 위험: 코드를 읽고 판단하는 사람에게는 **적힌 두 사유가 모두 충족된 것처럼 보이고**, 잠금 해제는 플래그 한 줄이었다.
  - **정정 완료 (2026-08-30)**: `_build_intraday_strategies` docstring 에서 낡은 두 사유를 걷어내고, 실제 사유(**엣지 미입증**)와 근거 리포트 2건, 그리고 플래그를 여는 조건이 "안전장치가 갖춰졌는가" 가 아니라 **"전략별 would-be 성과가 왕복비용(0.5%)을 넘겼는가"** 임을 명시했다. 동작 변경 없음.
  - 남은 같은 성격의 사례: Pool B 항목의 `_passes_validity_filter` docstring("fallback 시 fail-closed")이 #936 이후 실제 동작과 어긋난다. **이쪽은 주석만 고치면 문제를 덮는 꼴이라** 아래 시총 하한 확인 항목의 결정과 함께 처리한다.

주요 파일: `brokers/korea_investment/korea_invest_overseas_stock_api.py`, `brokers/broker_api_wrapper.py`, `services/overseas_order_execution_service.py`, `services/overseas_position_sizing_service.py`, `services/overseas_reconcile_service.py`, `services/overseas_fill_reconcile_service.py`, `services/stock_query_service.py`, `repositories/overseas_trade_repository.py`, `view/web/routes/{order,overseas_market}.py`, `view/web/bootstrap/{service_container,strategy_factory}.py`, `config/tr_ids_config.yaml`

---

## M. 유지보수 / 구조 [신규 섹션 — 2026-07-02 리뷰]

### M-1. 포지션 사이징 단일화 [재조사 완료 2026-07-05 — 필수 게이트 아님으로 하향]

- [x] **재조사 결과: "4곳 분산"은 과장된 진단이었다.** 실측 결과 3곳은 이미 하나의 파이프라인(`PositionSizingService._compute_buy_qty`)으로 수렴되어 있었다.
  - `position_sizer`는 "후주입 옵션"이 아니라 `service_container.py`에서 상시 구성되어 프로덕션 경로에 항상 주입됨 — canary/real_mode별 `per_trade_risk_pct` 계층(0.25%/0.5%)까지 이미 존재.
  - RiskGate `max_order_amount_won`은 `_calc_max_order_amount_qty`를 통해 이미 이 파이프라인의 `min()` 후보 중 하나로 통합되어 있음 — 별도 경로 아님.
  - `order_qty=1`(스케줄러 config)은 신규 진입 사이징과 무관 — 강제청산 시 보유수량 조회 실패 폴백 전용([strategy_scheduler.py:68](scheduler/strategy_scheduler.py:68)에 주석 명시).
  - 남은 유일한 잠재적 중복은 `position_size_pct`(전략 config, 7곳)인데, `final_qty = min(candidates.values())` 구조상 이는 `signal_cap`으로만 참여해 risk 기반 계산보다 **더 타이트해질 수만 있고 느슨해질 수 없음**을 코드 구조로 증명([position_sizing_service.py:222](services/position_sizing_service.py:222)에 주석 명시) — 자금 확대 시 사고 위험 없음.
  - 로그 실측(최근 3일 `[PositionSizing]` 결정 로그)은 캐너리 신호 자체가 희소해(3일간 1건) 표본 부족으로 보류 — 위 구조적 증명으로 안전성 판정을 대체.
- [ ] (저위험, 선택) `position_size_pct` 필드가 risk 기반 계산에 의해 사실상 항상 지배되는지 canary 신호가 쌓인 뒤 재확인하고, 지배 확정 시 7개 전략 config에서 deprecate 검토(안전 문제 아닌 정리 과제).

주요 파일: `services/position_sizing_service.py`, `scheduler/strategy_scheduler.py`, `view/web/bootstrap/strategy_factory.py`, `strategies/oneil_common_types.py` 등 전략 config 계열, `config/config_loader.py`

### M-2. 문서 동기화 + 구조 감시 [저위험 상시]

- [x] `docs/backtest.md`(본문은 #619 슬리피지/스프레드 CLI까지 이미 반영, 날짜만 동기화)·`CODEBASE_SUMMARY.md`(bootstrap 분해 진전·EventShadowManager 분리·해외/테마 계층·브로커 계층 계측 4곳 반영) 갱신 완료 (2026-07-05).
- [x] **`service_container.py` 비대화 경고 해소 — bootstrap 분해 + 의존성 경계 테스트 추가 (2026-07-12)**: #659(서비스↔전략 의존성 경계 강제, `oneil_common_types.py`를 `strategies/`→`common/`으로 이관, `test_architecture_dependencies.py` 신규) · #660(`backtest_task_bootstrap.py` 추출) · #661(`repository_bootstrap.py` 추출) · #662(`market_data_bootstrap.py` 추출) · #663(`query_bootstrap.py` 추출) · #664(`realtime_bootstrap.py` 추출) 6개 PR로 `service_container.py`가 962→**710줄**로 감소, 07-05까지의 증가 추세 반전.
- [x] **해외 조립 분해 (2026-08-22)**: `service_container.py` 의 해외(미국장) 조립 4경로(관심종목 등락 알림 · dry-run 파이프라인 · 수동 주문 게이팅 · 장중 VBO 폴링, 220줄)를 `view/web/bootstrap/overseas_bootstrap.py`(`OverseasBootstrap`)로 이관했다 — **1,174→936줄**. #659~664 와 같은 bootstrap 추출 패턴이고 조립 순서·조건·후주입은 불변, 자동 경로 `live_enabled=False` 잠금과 수동 경로 `live_enabled=True` 의 인스턴스 분리도 그대로다(이제 이 파일이 유일한 조립 지점). 테스트는 patch 대상 모듈만 이관하되 양쪽 모듈이 공유하는 `USMarketCalendarService` 는 **`overseas_bootstrap.<이름>` 접두 키**로 등록했다 — 같은 키로 두 번 패치하면 나중 것이 앞의 것을 덮어써 어느 모듈의 mock 인지 알 수 없어지기 때문.
- [x] **체결 품질 섹션 분리 (2026-08-22)**: `strategy_log_report_service.py` 의 체결 품질·후보 유동성 섹션과 그 헬퍼(최신 레코드 선별·기간 라벨·임계 판정, 446줄)를 `services/strategy_execution_quality_report.py`(`ExecutionQualityReportBuilder`)로 이관했다 — **2,716→2,243줄**. 두 모듈이 함께 쓰는 포맷 헬퍼(`_esc`/`_to_float`/`_format_eok_won`/`_first_number`)와 행 수 상수는 `services/strategy_report_format.py` 로 빼 단방향 의존(format ← service·builder)을 만들었다. 비활성화 후보 상태는 빌더가 소유하되 서비스의 `get_last_execution_quality_candidates()` 는 그대로라 소비처(`strategy_log_report_task`)는 무변경.
- 감시(조치 아님, 2026-08-22 실측 — 07-18 이후 갱신되지 않아 실제 증가폭이 문서에 반영되지 않고 있었다): `scheduler/strategy_scheduler.py` 2,426→**2,499줄**(+73, 08-18 이후 정체) / `services/strategy_log_report_service.py` 2,298→2,716줄(+418, 08-18 2,549 → 08-21 2,716 로 증가 가속) 후 위 분리로 **2,243줄** / `view/web/bootstrap/service_container.py` 746→1,174줄(+428; 08-18 1,078 → 08-21 1,126)까지 늘어 **#659~664 분해로 얻은 962→710 감소가 상쇄되고 분해 이전(962줄)보다 커졌다가**, 위 해외 분해로 **936줄**로 내렸다. 다만 신규 서비스 조립이 계속 이 파일에 쌓이는 구조 자체는 그대로라 분해만으로는 재발을 막지 못한다 — 다음 증가 시엔 조립 지점 규약(신규 서비스군은 전용 bootstrap 모듈에 넣는다)을 함께 정할 것. 남은 god class 분해는 3-4 재승격과 함께 진행.
- [x] **조립 지점 규약을 테스트로 고정 (2026-08-23)**: 위 감시 항목이 수기 계측이라 07-18~08-22 한 달간 갱신되지 않았던 문제를 해소한다. `tests/unit_test/view/web/bootstrap/test_assembly_point_guard.py` 가 `service_container.py` 의 **services/task import 개수(53 → 예산 56)** 와 **줄수(936 → 예산 980)** 를 고정하고, 초과 시 "신규 서비스군은 `view/web/bootstrap/<이름>_bootstrap.py` 로 분리한다(#659~664 · overseas_bootstrap 패턴)" 를 실패 메시지로 안내한다. 줄수보다 import 개수가 조립 누적의 직접 신호라 두 지표를 함께 건다(줄수만 보면 주석·docstring 이 신호를 흐린다). 예산을 올리려면 이 문서의 계측도 함께 갱신해야 하므로 문서 동기화가 강제된다. `strategy_scheduler.py`·`strategy_log_report_service.py` 는 조립 지점이 아니라 이번 가드 대상에서 제외 — 3-4 재승격 시 함께 판단한다.
- **계측 갱신 (2026-08-30 실측)**: `service_container.py` 936→**943줄 / services·task import 53개**(예산 980줄·56개 — 가드는 아직 여유가 있다) · `scheduler/strategy_scheduler.py` 2,499→**2,526줄** · `strategy_log_report_service.py` 2,243줄(변동 없음).
- **계측 갱신 (2026-09-17 실측)**: `service_container.py` 943→**964줄 / import 54개** — 예산(980줄·56개)에 **줄수 16줄·import 2개 남았다**. 다음 서비스군 조립부터는 예산을 올리는 게 아니라 전용 bootstrap 으로 빼야 한다(가드 실패 메시지가 안내하는 경로). `overseas_bootstrap.py` 481→**515줄 / import 30개**(가드 대상 아님 — 아래 사각지대 항목) · `scheduler/strategy_scheduler.py` **2,526줄**(변동 없음) · `strategy_log_report_service.py` 2,243→**2,270줄**. 신규 관측: `services/trade_trend_service.py` **1,082→1,634줄**(D-1, 3주 만에 +51%) — 조립부가 아니라 가드 밖이고, 현재 god class 감시 목록에도 없다. 다음 증가 시 감시 대상에 넣을지 판단한다.
- **예산 조정 (2026-11-07)**: `service_container.py` 980→**981줄** 예산. 기존 `MicrostructureCaptureTask` 조립에 kwarg 1줄(1-8 Stage2 후보 보충)을 더한 것으로 서비스군 추가가 아니다. 새 서비스군은 여전히 전용 bootstrap 으로 뺀다.
- **예산 조정 (2026-11-17)**: `service_container.py` 981→**982줄** 예산. 기존 `OperationalBackupTask` 조립에 `backup_root` kwarg 1줄(설정으로 백업·코퍼스 아카이브를 데이터 디스크 밖에 두기)을 더한 것으로 서비스군 추가가 아니다.
- **예산 조정 (2026-11-19)**: `service_container.py` 982→**984줄** 예산. 장전 코스피 방향 예측 서비스군은 규약대로 `premarket_direction_bootstrap.py`(예산 40줄 / import 2개)로 분리했고, `service_container.py` 에는 그 import 1줄과 `build_premarket_direction(...)` 호출 1줄만 더했다 (`index_flow_bootstrap` 과 같은 패턴).
- **예산 조정 (2026-11-20)**: `premarket_direction_bootstrap.py` (40줄, import 2개)→**(45줄, import 3개)**. 같은 서비스군의 장마감 채점 태스크(`PremarketDirectionResultTask`)를 같은 모듈에서 조립 — 31줄. `service_container.py` 는 호출 인자만 바뀌어 줄수 불변.
- **(2026-09-17) 운영 문서 동기화 2건**: #963 이 에이전트 지침(AGENTS/CLAUDE)의 **머지 게이트를 테스트 CI 단독**으로 명확히 했고(리뷰 봇은 게이트 아님), #961 이 `__Run.bat` 기동 전 갱신 절차를 손봤다. 코드 축은 아니지만 이 문서의 '게시 흐름' 과 짝이라 기록만 남긴다.
- [x] **(2026-08-30 등재 → 2026-09-17 완료) 가드의 사각지대 — 조립이 `overseas_bootstrap.py` 로 옮겨가 그대로 쌓이고 있었다**: 08-22 추출 당시 220줄이던 파일이 #931/#932/#934/#935 를 거치며 **481줄 / services·task import 30개**가 됐다(9일 만에 2.2배). `service_container.py` 의 예산이 지켜진 이유의 상당 부분이 "해외 조립이 저기로 갔기 때문" 이라 **가드가 측정하는 곳과 실제로 누적되는 곳이 어긋났다**. #888 이 고정한 것은 파일 하나이지 규약이 아니다.
    - **2026-10-16 계측 갱신**: 미국 Minervini Stage 2 전략 추가 시 기존 예산을 올리지 않고 Pocket Pivot·Minervini 조립을 `overseas_growth_strategy_bootstrap.py` 로 분리했다. 구조 가드는 새 모듈을 **80줄 / services·task import 3개** 예산으로 함께 감시한다.
    - **2026-11-23 계측 갱신**: 미국 RSI2 국면 게이트 비교 관찰 경로의 조립은 `overseas_rsi2_shadow_bootstrap.py`(40줄 / services·task import 2개)로 분리했다. 호출·import 때문에 `overseas_bootstrap.py` 는 565줄이 되어 예산을 560→565줄로 조정했다(import 예산 33개 유지).
    - **2026-12-09 계측 갱신**: 미국 VBO 국면 게이트 비교 관찰 경로의 조립은 `overseas_vbo_shadow_bootstrap.py`(28줄 / services·task import 2개)로 분리했다. 호출·import 때문에 `overseas_bootstrap.py` 는 572줄이 되어 예산을 565→572줄로 조정했다(import 예산 33개 유지).
  - **결정·완료 (2026-09-17): 가드를 넓혔다.** `MODULE_BUDGETS` 로 bootstrap 디렉터리 14개 모듈 전체에 (줄수, services·task import) 예산을 걸고, **목록에 없는 새 모듈이 생기면 실패**시킨다 — 사각지대가 다시 열리는 것을 구조로 막는다. 재분해(선택지 2)는 조립 순서를 건드려 위험이 더 크고, 예산을 넘겼을 때 판단해도 늦지 않다.
    - 등록 예산(2026-09-17 실측→예산): `overseas_bootstrap` 515→560줄 / 30→33 · `service_container` 964→980줄 / 54→56(기존 유지) · `strategy_factory` 252→300 / 2→4 · `scheduler_bootstrap` 206→250 / 0→2 · 나머지 9개 모듈도 동일 방식.
    - 검증: 미등록 모듈 추가 → 등록 가드 실패, `broker_bootstrap.py` 에 60줄 추가 → 예산 가드 실패. 둘 다 확인 후 원복.
- [x] **`CODEBASE_SUMMARY.md` 헤더·규모 실측 갱신 (2026-10-25)**: `git ls-files` 기준 프로덕션 Python(`tests/`·`scripts/` 제외) 419개 파일 / 104,652 물리 LoC, `test_*.py` 테스트 모듈 단위 488개·통합 35개로 갱신했다. 헤더에 측정 공식을 함께 남겨 후속 실측이 같은 기준을 재사용할 수 있게 했다.

- [x] **커버리지 캠페인 완료 (2026-08-26 기록, #894/#895/#905)**: 70% 미만 6개 파일(#894) → 80% 미만 22개 파일(#895) → **90% 미만 0개 / 전체 95.19%**(#905)로 단계적으로 해소했다. M-2 의 구조 감시와 같은 축(코드 품질 상시)이라 여기에 기록한다.
- [x] **커버리지 회귀 방지 가드 — 완료 (2026-09-17)**: CI 테스트 스텝에 `--cov-fail-under=94` 를 걸었다.
  - **`.coveragerc` 가 아니라 CI 에 둔 이유**: `[report] fail_under` 는 **부분 실행 커버리지에도 걸린다** — `2.integration_test_with_coverage.bat`(통합만 실행)이 항상 실패하게 되고, 그런 가드는 무시하는 법을 가르친다. 하한은 전체 스위트를 도는 머지 게이트에만 의미가 있다. 예산 테스트(#888 방식)도 검토했으나 `coverage.xml` 이 없는 실행에서는 판정이 불가능해 취약하다.
  - **⚠ 숫자 함정 — 뱃지와 하한은 다른 값을 본다**: `.coveragerc` 가 `branch = True` 라 `--cov-fail-under` 는 **line+branch 합산값**과 비교한다. 2026-09-17 실측 **합산 94.69% / line-rate 96.21%**(뱃지는 line-rate). 뱃지 숫자를 보고 하한을 96 으로 올리면 통과할 수 없다. CI 주석에도 같은 경고를 남겼다.
  - 하한 94 는 현재값(94.69%)에 약 0.7%p 여유다. 내릴 일이 생기면 **왜 내리는지 여기 남길 것** — 조용히 내리면 이 가드는 계측이 아니라 장식이 된다.

### M-3. 시가총액/미국주식 UI 하드닝 후속 [#653 코드리뷰 xhigh, 2026-07-11]

#653(marketcap/overseas UI 하드닝) 후속 검토에서 나온 즉시 수정 2건·하드닝 보완 4건·중복 정리 6건 전부 완료(2026-07-11, jsdom 회귀 테스트 동반). 남은 액션 없음 — 상세는 git 이력 참조.

주요 파일: `view/web/templates/marketcap.html`, `view/web/static/js/marketcap.js`, `view/web/static/js/overseas.js`, `view/web/static/js/common.js`, `view/web/routes/stock.py`, `view/web/bootstrap/service_container.py`, `services/market_cap_gap_service.py`, `tests/frontend/`

### M-4. 히트맵(트리맵) [완료 — 미국·국내 장중 실시간 + 업종 축, 2026-08-14]

홈 화면 히트맵 2종 + 전용 페이지(`/heatmap`). 공용 렌더러는 `view/web/static/js/market_heatmap.js`.

- 미국: `/api/overseas/top-market-cap` 스냅샷 재사용(섹터 블록 2단). 화면이 60초로 폴링하고 서버 TTL 45초 (#834).
- 국내: `/api/heatmap/domestic`. **장중에는 네이버 시총 페이지 실시간, 장외에는 daily_prices 종가** (#841).
  - 응답의 `realtime` 으로 캡션이 `실시간 HH:MM 기준` / `기준일 … 종가` 를 구분하고, 실시간일 때만 60초 폴링한다.
  - 스크래핑이 비거나 터지면 저장소로 폴백한다(화면이 통째로 비지 않게).
  - **유니버스는 장중/장외가 같다** (#842). 네이버 시총 페이지는 ETF·ETN·우선주를 함께 싣는데
    `daily_prices` 는 담지 않아, 장이 열리면 KODEX 200·TIGER 미국S&P500 이 타일로 뜨고 중복 계상됐다.
    `get_snapshot_codes()` 로 저장소 유니버스를 넘겨 자른다.
  - **업종 블록** (#843): 네이버 업종(`sise_group.naver?type=upjong`) 79개를 `category_type='industry'` 로
    적재하고 라우트가 item 에 `sector` 를 채운다. 업종은 **배타적**(두 업종 이상 소속 0건)이라
    임의 배정 규칙이 필요 없다. top500 커버리지 99.6%. 수집 전이면 예전처럼 단일 그리드.
  - 수집은 `ThemeClassificationTask` 가 테마에 이어 같은 실행에서 한다(전역 수집시각 가드를 공유하므로).

기록 — 못 쓰는 소스와 그 이유 (2026-08-14 실측):
- `pykrx` 전반, FDR 비캐시 경로: `data.krx.co.kr/comm/bldAttendant/getJsonData.cmd` 를 치는데 KRX 가
  막아 세션 쿠키를 세워도 `LOGOUT` 을 돌려준다. **버전 업그레이드로 해결되지 않는다.**
- FDR `StockListing('KRX')`: GitHub 일별 CSV 캐시라 장중 값이 아니고 NXT 도 없다.
- NAVER **테마**를 대표 1개로 강제 배정하는 안은 채택하지 않는다(종목당 평균 2.7개 소속 → 화면 해석 왜곡).
  업종은 배타적이라 이 문제가 없어 채택했다.

관련 — `PykrxKoreanMarketCapProvider`(`services/market_cap_gap_service.py`)도 같은 차단으로 무력화 상태다. `_fetch_local_db` 가 먼저 채우므로 데이터가 틀리진 않지만, 부족분에 대해 8회 warning 만 남기고 빈손으로 반환한다.

### M-5. 알림 파이프라인 신뢰성 [신규 — 2026-08-07, 반복 수정 집중 신호]

07-28~08-06 에 알림 계열이 대폭 확장됐다(관심종목 가격 임계 · 시장 안전장치 사이드카/서킷브레이커 · 지수 임계 · 미국장 관심종목 등락 · report bot 분리). 기능 자체는 완료라 등재 대상이 아니지만, **같은 계열에서 수정이 반복된 것**은 남은 과제 신호다.

- 실측 집계(07-24~08-07 커밋): 관심종목 알림 8건(구독 복원 · 코드 정규화 2건 · startup fallback · 중복 제거 2건 · 임계 상태 영속화 · 신뢰성), 지수 임계 알림 3건(플래핑 · 복구 안정화 · 히스테리시스), 시장 안전장치/사이드카 3건, PT 재구독 3건.
- [x] **정규화·재시작 복원 회귀 커버리지 보강 (2026-08-18)**: 관심종목 알림 서비스의 기존 국내 zero-pad 계약에 더해 미국장 심볼 대소문자 정규화를 추가했다. 저장소에 `aapl`처럼 소문자로 남은 관심 심볼도 관심종목 저장/상세조회·브로커 조회·알림 판정·상태 복원에서는 `AAPL`로 통일한다. 재시작 상태 파일의 소문자 bucket이 당일 중복 알림을 막는지까지 테스트로 고정했다.
- [x] **알림 계약 문서화 (2026-08-18)**: 알림 종류별 발신 조건 · 중복 억제 · 재시작 복원 정책을 `docs/notification_alert_contracts.md`에 정리했다. 새 알림 추가 시 입력 키 정규화, `dedup_key`, 외부 전파 metadata, 상태 복원 테스트를 체크리스트로 확인한다.
- [x] **(2026-08-22 등재 → 2026-08-26 승격 판정 완료) 인접 계열에서 같은 신호 재발 — 관찰 항목**: 아래 관찰 조건이 충족되어 **M-9 로 승격**했다. 관찰은 종료하고 실행 항목은 M-9 에서 관리한다. 원 관찰 기록은 근거로 남긴다: 08-18 문서화 이후 나흘(08-19~08-22)에 **시세 갱신·캐시 키·구독 슬롯 계열 수정 7건**이 다시 몰렸다 — #858 NXT 현재가가 종목코드 키 KRX 캐시로 제공 · #859 웹소켓 슬롯 계정이 KIS 등록분과 drift · #860 공통 페이지 지수 조회 hang · #863 즐겨찾기 자동 갱신·미국 히트맵 폴링 정지 · #864 히트맵 자동 갱신이 캐시를 우회 · #865 즐겨찾기 알림 부호 처리 · #867 즐겨찾기 가격 stale. M-5 가 정리한 것은 **알림** 계약이고, 이번 재발은 그 앞단인 **시세 캐시 키·갱신 주기·슬롯 회계** 계약이다(#871/#872 의 거래소 분리도 같은 축이며 M-8 미검증 항목이 남아 있다). 조치는 아직 열지 않는다 — 다음 문서 점검에서 이 계열 수정이 계속 쌓이면 캐시 키(코드 vs 코드+거래소)·갱신 주체·슬롯 회계 계약을 알림 계약과 같은 방식으로 문서화·테스트 고정하는 항목으로 승격한다.

- [x] **(신규 2026-09-17 등재 → 같은 날 완료) 계약표가 낡았다: 08-18 이후 늘어난 알림 5계열이 미등재**
  - 실측: `docs/notification_alert_contracts.md` 의 계약표는 **7행 그대로**(관심종목 국내 등락률·상한가, 미국장 등락률, 시장 안전장치/사이드카, 지수 임계, 마켓타이밍 일간, 운영자 알림). 그 뒤 추가·변경된 알림 계열은 **무역 트렌드 릴리스**(#947 제주 pending · #948/#949 MoM · #950 중복 첨부 · #951 Motie PDF 폴백 · #957 release dedup 키 · #977 확장) · **공시 점수 필터**(#966) · **장중 거래량 급증**(#974 신규 태스크 285줄 · #979 문구 정리) · **YouTube 다이제스트**(#977) · **즐겨찾기 알림 source 처리**(#955) 다섯이다.
  - 재발 근거(이게 승격이 아니라 '지금 하면 되는 일' 인 이유): #950 은 같은 첨부 문구가 두 번 실리는 것, #957 은 릴리스 dedup 키가 표기 차이로 갈라지는 것 — **둘 다 이 문서가 이미 '중복 억제' 와 '입력 키 정규화' 로 정리해 둔 실패 모드**다. 계약표에 없던 계열에서 그대로 반복됐다.
  - 가드 부재: M-9 는 문서 + 구조 가드(`test_quote_subscription_contract_guard.py`)로 고정했는데 **알림 쪽엔 가드가 없다**(실측 `grep -rn notification_alert_contracts tests/` → 0건). M-9 가드는 문서의 '관련 테스트' 표가 가리키는 파일 실재까지 검사해 **문서가 낡는 것 자체**를 막는데, 알림 문서에는 그 장치가 없어 한 달 만에 5계열이 빠졌다.
  - 할 일: ① 계약표에 위 5계열 추가(발신 조건 · dedup key · 재시작 복원 · 테스트 기준). ② 새 알림이 계약표에 없으면 실패하는 가드 추가 — 검출축 후보는 `services/telegram_notifier.py` 의 발신 메서드 집합과 `dedup_key` 사용처. ③ M-9 도입 때와 같이 **가드가 비어 있지 않음**을 합성 위반으로 함께 고정한다(allowlist 가드의 주 실패 모드가 '아무것도 안 잡는 가드' 이므로).
  - **완료 (2026-09-17)**: 계약표에 7행 추가(무역 트렌드 릴리스 · 제주 반도체 무역 · 제주 무역 pending · 장중 거래량 급증 · 공시 즉시 알림 · 공시 일일 요약 · YouTube 다이제스트)하고, 각 행에 **코드 진입점**을 백틱으로 명시했다. 공통 규칙에는 이번 점검에서 근거가 나온 두 가지를 추가했다 — ① **발송 성공 뒤에만 '보냄' 을 영속화한다**(#969: 감지와 발송 사이 1800초 창에서 죽어 거래일 20260908 해외 dry-run 티켓이 유실됐다) ② **점수 필터는 즉시 발송과 일일 요약에 같은 하한을 건다**(#966).
  - **가드 신설**: `tests/unit_test/services/test_notification_alert_contract_guard.py`. 검출축은 `telegram_notifier.py` 의 `send_*`(AST 수집 — 문자열 검색은 docstring 의 이름을 함께 잡는다). 새 발신 메서드는 **이벤트성 알림 / 정기 리포트** 중 하나로 분류되지 않으면 실패하고, 알림으로 분류하면 계약표에 진입점이 등장해야 통과한다. 계약표 빈 칸 금지와 '문서가 가리키는 테스트 파일 실재' 도 함께 건다.
  - **가드가 비어 있지 않음을 실제 코드로 확인했다**: ① 계약표에서 진입점 표기 1건 제거 → `test_contracted_alert_senders_appear_in_the_contract_table` 실패 ② `telegram_notifier.py` 에 미분류 `send_*` 1건 추가 → `test_every_telegram_sender_is_classified` 실패. 둘 다 확인 후 원복했다.
  - **남은 범위 한계(의도)**: `notification_service` 만 거치는 내부 알림은 detector 가 잡지 않는다(YouTube 다이제스트가 그 경우 — 계약표 행은 있으나 자동 검출 대상이 아니다). 내부 알림까지 넓히면 거의 모든 태스크가 걸려 신호가 죽는다. 가드 docstring 에 명시했다.
  - ※ 범위: 무역 계열의 **데이터 소스·엔드포인트** 축은 D-1 에 남기고, 여기서는 **알림 계약** 축만 다룬다.
- [x] **(2026-09-30) 구조 가드 이후 동일 사건 판정 재발 — 의미 계약 보강**: #984는 같은 기간 릴리스에 반도체 등 보강 필드가 뒤늦게 채워지면 한 번 더 보내야 하는 요구를 추가했고, #998은 서로 다른 URL/소스가 같은 `(phase, period_label)`을 가리킬 때 중복 발송되는 경로를 막았다. 둘 다 기존 `send_national_trade_trend_report` 안의 사건 동일성 문제라 #981의 "새 sender 분류" 가드는 통과했다. `(phase, period_label)`을 URL보다 우선하는 동일 사건 키로 보고, 과거 sent 레코드 전체에 없던 보강 필드가 생긴 경우에만 1회 재발송한다는 계약을 `docs/notification_alert_contracts.md`, 구조 가드, 저장소 회귀 테스트로 고정했다.
- **2026-11-16 관찰**: #1086/#1087(공시 중간·분기 비교)과 #1088(VI 상세)는 알림 내용 보강이며, 동일 사건 중복·dedup 실패는 재발하지 않았다. 새 실행 항목으로 승격하지 않는다.

### M-6. 공개 배포 표면 안전 기준 [완료 — 2026-08-18]

- [x] public demo mode · exact-origin CORS · 페이지 `Cache-Control: no-store` 를 "운영 안전 기준 현황"에 편입했다. 실전 계좌가 붙은 프로세스의 외부 접근 표면이므로 신규 공개 배포 변경은 이 기준을 함께 갱신한다. (`use_login=false` 에서 전 `/api` 가 401 로 막히던 버그도 이 표면에서 나왔다.)

### M-7. 마켓 타이밍/레짐 변경 정합성 확인 [신규 — 2026-08-07]

- [x] **확인 결과: 실제 parity 갭이었고 복원 완료 (2026-08-07)**. #766 이 마켓타이밍 게이트를 전략에서 `StrategyScheduler._filter_market_timing_blocked_buys` 로 옮겼는데, **백테스트는 스케줄러를 거치지 않는다**(`scripts/run_backtest.py`·`backtest_walk_forward.py` 에 스케줄러 참조 0건). 그 결과 08-04 이후 백테스트에서 마켓타이밍 게이트가 통째로 사라져, 라이브보다 느슨한 조건으로 성과를 산출하고 있었다 — 1-5 의 원래 동기("백테스트가 검증하는 전략 ≠ 라이브가 거래하는 전략")가 마켓타이밍 축에서 재발한 것.
  - 복원: `BacktestPeriodRunner._filter_market_timing_blocked_buys` 를 라이브와 동일 지점(진입 신호 → 사이징 직전)에 추가. `MarketRegimeService.classify_on_date`(#770 에서 만들어졌으나 **사용처가 0건이었다**)로 **그 거래일 기준** 레짐을 쓴다 — 오늘 레짐으로 과거를 판정하면 look-ahead. 시장 판정은 라이브와 같이 `stock_code_repository.is_kosdaq()`. 레짐 서비스/resolver 미주입과 조회 실패는 라이브와 동일하게 fail-open.
  - **1-8 blocked 사유 ② 무효화**: "6월 하순 MA 하락 → `market_timing_off_both` 로 스캔 차단"은 #766 이후 백테스트에서 발생하지 않는다(전략의 스캔 스킵 코드가 삭제됨). 이제 게이트는 스캔이 아니라 **매수 신호**를 막으므로, 전 구간 0거래의 원인은 재확인이 필요하다.
- [x] **잔여: 전략에 남은 죽은 마켓타이밍 호출 — 제거 완료 (#844)**. `larry_williams_vbo_strategy.py`·`larry_williams_channel_breakout_strategy.py` 의 미사용 `is_market_timing_ok` 조회를 걷어냈다.
  - **전제 정정**: "scan 마다 2회 호출"은 낭비가 아니었다. `is_market_timing_ok` 는 `_market_timing_date != today` 일 때만 계산하는 **하루 1회 캐시**라 이후는 dict 조회다. 제거 이유는 성능이 아니라 코드가 "이 전략은 시장 국면을 본다"고 거짓말하는 것을 없애기 위함.
  - **우려했던 로그 소실은 발생하지 않는다**: 유니버스 서비스는 전 전략이 공유하는 단일 인스턴스(`ctx.oneil_universe_service`)라 나머지 5개 전략의 첫 호출이 `market_timing_updated` 를 그대로 발생시키고, 소비처(`strategy_log_report_service`)는 시장별 최신 이벤트만 본다.
  - 남은 좁은 경우 — **이 두 전략만 켜진 날**에는 이벤트·일간 알림이 나지 않는다. 일간 알림이 전략 스캔의 캐시 미스에 얹혀 있는 구조가 원인이다(아래 별도 항목).
  - `oneil_pocket_pivot_strategy.py:728` 은 실제 게이트로 쓰므로 유지.
- [x] **마켓타이밍 일간 알림·로그 태스크 분리 (2026-08-18)**: `MarketTimingDailyUpdateTask`를 추가해 KOSPI/KOSDAQ 일간 `market_timing_updated` 로그와 외부 알림을 장전 태스크가 담당하게 했다. 전략의 `is_market_timing_ok()` 호출은 캐시만 데우고 발행하지 않으므로, 어떤 전략이 먼저 스캔하느냐에 따라 발신 주체가 바뀌거나 전략 구성 때문에 알림이 빠지는 경로를 막았다.
- [x] **profitability gate regime 태깅 정합성 확인·보정 (2026-08-19)**: 실측 결과 백테스트 마켓타이밍 게이트는 #770 의 `MarketRegimeService.classify_on_date()` 를 쓰지만, 체결 journal 에는 해당 날짜의 `market_regime` 이 전달되지 않아 profitability gate 의 regime 분해 표본이 비는 경로가 있었다. `BacktestPeriodRunner` 가 BUY 시점의 KOSPI/KOSDAQ 지수 regime snapshot 과 종목 시장(`stock_market`)을 journal 에 남기고, SOLD record 에도 매수 시점 regime 을 이어가도록 보정했다. 이제 profitability gate 의 regime bucket 입력이 백테스트 게이트 판정과 같은 날짜 기준을 쓴다.

### M-8. 현재가 거래소 분리 실계좌 검증 [신규 — 2026-08-21, #871/#872]

통합(H0UNCNT0) 틱이 KRX 표시값·종목코드 단위 캐시를 덮어쓰던 문제를 고치고(#871), KRX/NXT 탭에
거래소별 체결 스트림(H0STCNT0/H0NXCNT0)을 붙였다(#872). 코드 경로와 테스트로는 확인했으나 아래는
실계좌 장중에서만 확인 가능하다.

- [ ] 통합 구독과 거래소 지정 구독을 같은 종목에 동시에 유지할 수 있는지(KIS가 거절하지 않는지) 확인.
      거절되면 해당 탭은 갱신 없이 조회 시점 시세로 degrade한다(기존 동작).
- [ ] 모의투자에서 `H0NXCNT0` 틱이 실제로 수신되는지 확인. 미수신이면 NXT 탭 실시간은 실전 전용으로 표기.
- [ ] 장중 슬롯 사용량이 40 한도 안에 있는지 `/api/streaming/status`로 확인. 거래소 지정 구독은
      `SubscriptionPolicy` 슬롯 계산 밖이라 화면을 열어둔 동안 1슬롯을 추가로 쓴다.
- [ ] (엣지) SSE 종료 시점에 웹소켓이 끊겨 있으면 해지 요청이 실패해 재연결 복구 목록에 남을 수 있다.
      틱은 큐가 없어 무시되지만 슬롯 1개가 앱 재시작 전까지 유지된다. 실측되면 정리 경로 추가 검토.

### M-9. 시세 갱신 / 캐시 키 / 구독 슬롯 계약 고정 [M-5 에서 승격 — 2026-08-26]

M-5 가 관찰 항목으로 걸어둔 승격 조건("다음 문서 점검에서 이 계열 수정이 계속 쌓이면")이 **충족됐다**. 08-19~08-22 7건에 이어 08-22~08-26 나흘간 같은 계열에서 **9건**이 더 나왔다 — 빈도가 줄지 않았다.

실측 집계(#878~#923):

| 하위 축 | 머지 | 건수 |
|---|---|---|
| 수동 PT 구독 수명주기·슬롯 선점 | #906 구독 보존 · #907 슬롯 선점 · #908 REST 가격 갱신 · #910 가격 동반 구독 | 4 |
| 즐겨찾기 시세 갱신 주체·기준 | #897 폴백 신선도 검증 · #902 장외 등락률 기준 통일 | 2 |
| 구독 진단 | #909 즐겨찾기 알림 구독 진단 | 1 |
| 정적자산 캐시버스팅 | #913 v6 범프 · #915 버전 잠금 가드 | 2 |

판정 근거 — 이 계열이 반복되는 이유는 **계약이 코드에 흩어져 있고 문서·테스트로 고정된 적이 없기 때문**이다. M-5 의 알림 계열은 `docs/notification_alert_contracts.md` 로 고정한 뒤 재발이 잦아들었는데, 시세·구독 계열에는 대응 문서가 **없다**(`docs/` 확인 결과 캐시·구독·슬롯 계약 문서 부재).

- [x] **캐시버스팅 하위 축은 구조로 자체 해소됨 (#915)** — `view/web/asset_versions.json` 잠금 + `test_static_asset_versions.py` 가 템플릿 `?v=N` 과 파일 해시 불일치를 잡는다. 나머지 3개 하위 축에는 대응 가드가 없다.
- [x] **`docs/quote_subscription_contracts.md` 신설 (2026-08-26)** — 알림 계약 문서와 같은 형식으로 3개 계약을 고정했다. 추측이 아니라 코드 실상을 읽어 기술했다.
  - **계약 1 캐시 키** (#858/#871 축): 종목코드 단위 공유 캐시(`stock_price_repository`)는 **통합(H0UNCNT0) 시세 전용**이다. 거래소 지정 틱은 `price_stream_service._handle_tick` 이 공유 캐시를 건드리지 않고 `(code, exchange)` SSE 큐로만 fanout 하고, `stock_query_service.get_current_price` 는 `exchange != Exchange.KRX` 를 캐시 우회로 처리한다(`exchange_specific_bypass` 계측).
  - **계약 2 폴백 체인** (#897/#902 축): `rt_cd=="0"` 은 충분조건이 아니고 **값이 실제로 찼는지**로 다음 단계를 정한다(`_apply_price_rate` 3상태 — 없음/부분/완전). 단계 순서는 장 운영 여부에 종속된다(장외에 일봉을 먼저 두는 이유는 KIS 가 장전에 등락률 `0.00` 을 돌려주기 때문).
  - **계약 3 슬롯 회계** (#906~#910 축): 진실 소스는 **브로커 원장**이고 내부 장부는 폴백이다. `CRITICAL`(PT)은 밀어내기 대신 **거절**한다 — 조용한 강등은 진단이 불가능하기 때문. 정책 밖 구독은 `set_external_reserved_slots` 로 예약분에 반영해야 한다.
- [x] **신규 구독·시세 경로 체크리스트 (2026-08-26)** — 위 문서의 "추가 전 체크리스트" 9항목으로 붙였다(캐시 키 축·우회 계측·폴백 판정·부분 값·기준일 일관성·슬롯 포함 여부·슬롯 회수·우선순위·정적자산).
- [x] **계약을 테스트로 고정 완료 (2026-08-30)** — `tests/unit_test/services/test_quote_subscription_contract_guard.py`. `test_assembly_point_guard.py`(#888)·`test_static_asset_versions.py`(#915) 형식을 따라 **동작이 아니라 구조**를 건다. 기존 동작 테스트(`test_price_stream_service.py` 등)는 **현재 경로만** 덮어서, 새 서비스가 공유 캐시에 쓰거나 폴백 단계를 끼우거나 정책 밖에서 구독을 걸어도 전부 통과했다 — 계약이 반복해서 깨진 지점이 정확히 그 "새로 추가되는 경로" 였다.
  - 계약 1: 공유 현재가 캐시 쓰기 모듈 allowlist(현재 `market_data_service` · `price_stream_service` 2개) + 거래소 지정 틱 조기 반환이 공유 저장소 쓰기보다 **앞에 오는지**(AST 줄번호 비교 — 문자열 검색은 docstring 에 적힌 이름을 잡아 순서 판정이 뒤집힌다).
  - 계약 2: 장중/장외 폴백 단계 **순서 고정** + 모든 `_fill_from_*` 가 `_apply_price_rate` 를 거치는지 + `_apply_price_rate` 3상태(없음/부분/완전).
  - 계약 3: `MAX_WS_SLOTS == 40` · 우선순위 4단계 값 고정(새 우선순위 금지) · 정책 밖 직접 구독 모듈 allowlist · `set_external_reserved_slots` 호출처 고정 · `_calculate_used_slots` 가 내부 장부보다 브로커 원장을 먼저 보는지.
  - **가드가 비어 있지 않음을 함께 고정한다** — detector 를 합성 위반 소스로 검증하는 케이스를 넣었고, 도입 시 실제 코드를 일시 변형해(새 캐시 쓰기 1건 · 장외 순서 뒤집기 1건) 두 가드가 실제로 실패하는 것을 확인한 뒤 원복했다. allowlist 가드의 주된 실패 모드는 "아무것도 안 잡는 가드" 이기 때문이다.
  - 문서 자체가 낡는 것도 막는다: 계약 문서의 '관련 테스트' 표가 가리키는 파일이 실재하는지 검사한다.
  - ※ 실패는 "코드가 틀렸다" 가 아니라 **"계약을 확인하고 목록을 갱신하라"** 는 뜻이다 — 실패 메시지에 계약 요지와 문서 경로를 함께 싣는다.
- **(2026-09-17 갱신) 가드 도입 이후 이 계열 수정 3건 — 가드는 버텼고, 계약 밖에서 하나가 샜다**: #941(계약 가드 신설 머지 번호) · #958(`unmark` 를 스트림 타입 단위로 — 통합/거래소 지정 구독이 같은 종목에서 서로의 활성 표시를 지우던 문제) · #964(캡처 후보 PT/PRICE 동반 구독 회수). 세 건 모두 계약 가드를 통과했고 실제로 계약 위반도 아니다 — **다만 #964 는 '슬롯 회계' 계약 밖에 있는 것(캡처 코퍼스 커버리지)을 바꿨다**. 슬롯을 아끼는 변경이 다른 축의 보장을 걷어낸 사례이므로, 계약 3(슬롯 회계)에 "LOW 우선순위 구독을 줄이거나 회수할 때 그 구독에 얹혀 있는 캡처(ES·호가) 커버리지 영향을 함께 판단한다" 를 체크리스트 항목으로 추가할지 1-5 결론과 함께 정한다.
- **(2026-09-30 갱신) #990 슬롯 예산 보정**: 캡처 PRICE/PT 요청이 외부 예약 슬롯을 고려하지 않아 40슬롯을 넘길 수 있던 경로를 닫았다. M-9 계약 3의 기존 가드가 새 위반을 자동으로 막은 사례는 아니고 동작 테스트로 보정됐다. 신규 직접 구독 모듈은 생기지 않아 allowlist 변경은 없다.
- ※ 범위 주의: M-8 의 실계좌 확인 4건과 겹치는 부분(거래소 지정 구독의 슬롯 회계)은 **문서·테스트 고정까지만** 여기서 하고, 실계좌 실측은 M-8 에 남긴다.

### M-10. 미국장 현재가 전용 페이지 [신규 등재 — 2026-08-26, #885/#893]

`view/web/templates/overseas_stock.html` + `overseas_stock.js` 로 미국장 현재가 화면을 분리하고, 미국장 목록의 종목명(심볼) 클릭 시 이 화면으로 이동하도록 연결했다(#893). jsdom 회귀(`run_overseas_stock_dom_tests.mjs`) 동반. 기능은 완료 상태이고 남은 실행 항목은 없다 — M-3(시가총액/미국주식 UI 하드닝)과 같은 성격의 완료 축으로 기록만 남긴다.

- **(2026-09-17 등재) #953 미국장 기능 커버리지 표기** — 해외 현재가 응답에 `feature_coverage`(지원/미지원 기능 목록)를 실어 화면이 "국내장에 있는 이 기능은 미국장에 없다" 를 밝힌다. ⚠ 이 목록은 `view/web/routes/stock.py` 의 **손으로 유지하는 상수**(`_OVERSEAS_STOCK_FEATURE_COVERAGE`)라, 기능이 늘거나 줄어도 자동으로 따라가지 않는다 — 이 문서가 반복해서 잡아온 "코드가 낡은 사실을 말한다" 패턴(Phase 5 잠금 사유 · Pool B docstring)과 같은 형태다. 미국장 기능이 추가될 때 이 상수를 함께 고치는 것을 잊으면 화면이 거짓말을 한다.

### M-11. 홈 시장지수 카드 [신규 등재 — 2026-08-30, #911/#913/#916/#923/#927]

홈 화면 지수 카드가 5건에 걸쳐 확장·조정됐는데 todo 미등재였다 — M-3/M-10 과 같은 성격의 UI 축이라 **완료 축 기록**으로 남긴다. 남은 실행 항목은 없다.

- #911 스파크라인을 시가 기준으로 색칠 · #916 국내 카드 크기를 해외와 일치 · #923 암호화폐·국채 그룹 추가 · #927 국채를 ETF 가격에서 **금리(%)** 로 교체 + 카드 세로 압축 · #913 캐시버스팅 v6.
- **보존 가치 있는 실측 (2026-08-30 기준, #927)**: TradingView 임베드에서 `TVC:US10Y`/`TVC:US02Y` 는 위젯 3종(mini-symbol-overview·symbol-overview·advanced-chart) **전부 차단**되고 `FRED:DGS10`/`FRED:DGS2` 는 렌더된다(대조군 `NASDAQ:SOXX`·`TVC:GOLD` 정상 → 환경 문제 아님). FRED 는 일 1회 갱신이라 `dateRange: '1D'` 로는 그릴 점이 없어 항목별 dateRange 가 필요하다. **같은 심볼을 다시 시도하기 전에 이 기록을 볼 것.**
- ※ 정적자산 축(#913)은 M-9 계약 4(캐시버스팅)가 이미 `asset_versions.json` + `test_static_asset_versions.py` 로 고정한 경로다 — #927 도 같은 잠금을 갱신했다. 이 하위 축은 구조로 해소된 상태가 유지되고 있다.

- **(2026-09-17 등재) 축이 아직 닫히지 않았다 — 2건 추가**: #942 카드에 차트 추가 · #973 지수 5분 주기 자동 갱신. 08-30 에 "남은 실행 항목 없음" 으로 적었으나 그 뒤로도 확장이 이어진다. #973 은 **갱신 주체·주기**를 프런트에 하나 더 얹는 변경이라 M-9 계약 2(폴백 체인)·계약 4(캐시버스팅)와 인접하다 — 지수 갱신이 서버 캐시를 우회하지 않는지는 #864(히트맵 자동 갱신이 캐시를 우회) 와 같은 실패 모드이므로, 다음 점검 때 이 축에서 수정이 또 나오면 M-9 계약표에 '지수/히트맵 자동 갱신 주기' 행을 추가할지 판단한다.

주요 파일: `view/web/static/js/market_indices.js`, `view/web/static/css/style.css`, `view/web/asset_versions.json`, `tests/frontend/run_market_indices_dom_tests.mjs`, `tests/unit_test/view/web/test_market_indices_contracts.py`

### M-12. 앱 기동·조립 순서 견고성 [신규 등재 — 2026-09-17, #972/#976]

기동 경로에서 2건이 났고 둘 다 **조립 순서/외부 의존** 축이라 함께 등재한다.

- #972 API budget 을 **거래 모드(실전/모의)가 확정된 뒤에** 만든다 — 그 전에 만들면 모드별 한도가 잘못 잡힌다. #970(모의 서버 해외 시세 budget 축소)과 같은 시기 변경이라 함께 볼 것.
- #976 외부 의존(종목코드 저장소 등) 실패에도 웹 기동이 죽지 않게 한다.
- #992 Windows 예약 작업 기반 무인 재기동과 장마감 태스크 catch-up 정책을 추가했다. 장애 뒤 재시작은 최신 거래일 1회 또는 누락 거래일별 복구로 태스크마다 명시하며, 미등록 태스크는 종전처럼 자동 소급하지 않는다.
- [x] **기동 시 degrade 상태가 화면·로그에서 드러나는지 확인 — 2026-10-03 완료**: 확인 결과 브로커 초기화 실패는 콘솔 배너뿐, 종목코드 DB 최소 폴백(= 유니버스 빈 상태)은 logger.warning 뿐이었다. `view/web/bootstrap/startup_health.py` 가 기동(lifespan)과 `/api/environment` 재시도 직후 두 상태를 운영자 알림(`AlertSource.STARTUP`, 대시보드 active alert + 텔레그램)으로 올리고, 정상이면 지난 기동의 알림을 해제한다(`startup:stock_code_db` error / `startup:broker` critical). 원 확인 요청: #976 은 '죽지 않는다' 를 만든 변경이다. 조용히 degrade 로 뜨면 **비어 있는 유니버스로 전략이 도는** 상태를 못 알아챈다(1-5 의 "empty 를 무거래로 오인" 과 같은 실패 모드). 기동 시 어떤 의존이 빠진 채 떴는지 운영자 알림·스케줄러 화면 중 한 곳에는 남는지 확인한다.
- [x] **정상 기동 시 오래된 전역 킬스위치 active 알림 대사 (#1092, 2026-11-15)** — 실제 킬스위치 상태가 정상인데 이전 프로세스의 active 알림만 남은 경우 기동 시 해제한다. 기존 startup health 대사 계약의 보강이며 새 실행 항목은 없다.
- ※ M-2 의 조립 지점 가드(`test_assembly_point_guard.py`)는 **크기**를 재지 **순서**를 재지 않는다. #972 같은 순서 결함은 그 가드로 잡히지 않는다.

주요 파일: `view/web/web_app_initializer.py`, `view/web/web_main.py`, `repositories/stock_code_repository.py`, `core/retry_queue/api_budget_limiter.py`

### M-13. 모의매매 화면 국내/해외 분리 + 당일 수익률 [신규 등재 — 2026-09-17, #943~#946/#960]

M-10/M-11 과 같은 성격의 **완료 축 기록**이다. 남은 실행 항목은 아래 1건.

- #943 국내 모의매매 저널에 국내 코드만 들어가도록 가드(`is_domestic_virtual_trade_code`) · #944 국내 화면을 한국장 아래로 이동 · #945 미국장 전용 모의매매 페이지 신설 · #946 USD 성과 요약이 빈 이유를 화면에 설명 · #960 전략별 **당일** 수익률 표시.
- ※ 이 분리가 Phase 5 의 "원장은 통화별로 영구 분리" 결정을 화면까지 밀어낸 것이다 — #946 이 설명 문구로 덮었던 "자동 전략 기록이 원장에 안 남는다" 는 원인은 #954 가 실제로 고쳤다(Phase 5 항목).
- [x] 1-6 의 **표준 journal 축적 진행률**과 이 화면의 집계가 같은 표본을 보는지 확인 — **2026-10-03 확인: 같은 `trades` 행을 읽지만 세 경로가 같은 행을 다르게 센다.** → **같은 날 정합화 완료**: gate·readiness 는 `sold_sample_exclusion()` 으로 강제종결·오염 플래그 SOLD 행을 표본·지표에서 빼고 전략별 `excluded_sold` 건수로 노출(운영자 대시보드 SOLD 칸에 표시), 화면은 `/api/virtual/history`·`/api/virtual/strategies` 에서 전략명을 `STRATEGY_IDENTITY_RESOLVER.to_id` 로 정규화한다. 강제종결 비율 기반 차단 규칙은 넣지 않았다(건수 노출만). ③ 오염 플래그 제외는 0-2 의 `flag_suspect_trades.py --apply` 를 운영 DB 에 실행해야 효력이 생긴다.
  - ① 전략명: gate·readiness 는 `normalize_virtual_trade` 가 레거시 표시명 4쌍(래리윌리엄스VBO→larry_williams_vbo 등)을 합치지만, 화면(`/api/virtual/history` 집계)은 원본 `strategy` 로 묶는다 — 화면은 전략별 표본을 **두 줄로 쪼개 적게** 보여준다.
  - ② 강제종결(`reason=reconciled_force_close`, sell_price=0): 화면 요약은 승률·평균에서 제외, 화면 전략별 집계는 eval_price 를 매수가로 대체해 **0%**, gate 는 SOLD 로 세고 **−100%**(net_pnl 전액 손실)로 집계한다 — gate 표본 수는 부풀고 PF/MDD 는 과대 손실로 왜곡된다.
  - ③ 오염 플래그(`data_quality_flag`, 0-2/#831): 어느 경로도 소비하지 않는다 — 표준 journal 에 필드가 실리지 않아 gate 가 플래그 거래를 그대로 쓴다.
  - 원 확인 요청: 화면은 원장(`VirtualTradeRepository`/`OverseasTradeRepository`), gate 는 `get_standard_journal_records` 로 소스가 다르다. 진행률을 화면으로 읽다가 gate 기준과 어긋나면 오판한다.

주요 파일: `repositories/virtual_trade_repository.py`, `repositories/overseas_trade_repository.py`, `services/virtual_trade_market_guard.py`, `view/web/routes/virtual.py`, `view/web/templates/{virtual,overseas_virtual}.html`

### M-14. 전체 코드 리뷰 후속 — 운영 안정성 [신규 등재 — 2026-11-18, #1095~#1098]

전체 코드 탐색 리뷰에서 todo 에 없던 공백 5건을 찾아 처리했다. 코드는 완료, 남은 것은 운영 설정과 관찰이다.

- [x] **replay 코퍼스 백업 (#1095)**: `data/backtest_microstructure/replay_*.json` 이 운영 백업 대상에 없었다(원천 DB 는 7/30일 보존 후 삭제 → 코퍼스가 유일 사본). `<backup_root>/archive/` 에 append-only 누적, 복사 실패 시 백업 failed.
- [ ] **(사용자 액션) `operational_backup.backup_root` 를 데이터 디스크 밖으로 지정** — 비우면 `data/operational_backups`(같은 디스크)라 디스크 장애에 무방비다.
- [x] **외부 생존 감시 heartbeat (#1096)**: 모든 알림이 프로세스 내부라 크래시·호스트 다운 시 무알림이던 것. TRADING 런타임이 `heartbeat.url` 로 주기 ping(suspend 무시).
- [ ] **(사용자 액션) healthchecks.io 호환 감시 생성 후 `heartbeat.url` 설정** — 기본 비활성. 장중만 감시하려면 감시 서비스 cron 스케줄 사용. URL 은 비밀값.
- [x] **국내 미체결 조회·취소 (#1097)**: `GET /api/orders/unfilled`, `POST /api/order/cancel`(상태머신 경유, 실전 가드 동일) + 주문 화면 카드. 앱 외부(HTS) 주문은 거절.
- [ ] **(실계좌 확인) 미체결 취소의 `ord_gno_brno` → 주문채번지점번호 전달이 실전에서 수락되는지** 첫 사용 시 확인 — 단위 테스트로만 검증됨.
- [x] **의존성 분리 + Python 3.12 관찰 CI (#1098)**: `requirements-dev.txt` 분리(가드 테스트), CI `python-compat (3.12)` 는 `continue-on-error` 관찰 전용.
- [ ] **3.12 에서 실패하는 기존 테스트 2건 수정 → 기준 버전 전환 검토** (Python 3.10 은 2026-10 EOL): `test_size_time_rotating_handler_backup_limit`(백업 파일 순서 단언), `TestSubmitSuccess::test_pending_count_zero_after_completion`(`pending_count` 1≠0). 3.13 에서는 여기에 `test_force_exit_circuit_breaker_retries_after_safe_preflight`·`test_get_ohlcv_caching` 2건이 더 실패한다(2026-11-17 로컬 실측).
- [x] **문서 정정 (ad9ecd4)**: momentum/GapUpPullback/program_buy_follow/volume_breakout*/strategy_executor 는 운영 import 0건인 레거시로 표기(삭제는 "레거시 전략 백테스트 통합 여부" 결정 대기), 수동매매 기록 시점(체결 확인 후) 정정.

주요 파일: `services/operational_backup_service.py`, `task/background/always_on/heartbeat_ping_task.py`, `view/web/routes/order.py`, `.github/workflows/ci.yml`, `requirements-dev.txt`

---

## S. 스케줄러

### S-1. 전략 스케줄러 시장(국내/미국) 분리 [완료 — 2026-09-17]

전략 스케줄러를 시장별로 갈랐다 — 미등재 상태로 4건이 머지돼 이번 점검에서 등재한다.

- #904 스케줄러 자체를 시장별로 분리 · #903 미국장 태스크 상태 노출 · #918 페이지를 상단 시장 탭(한국장/미국장)으로 분리(`/scheduler` 국내 전용 + `/overseas-scheduler` 신설, `?market=` 전파) · #919 미국장 태스크 배선 수정.
- [x] **(신규 2026-09-17 등재 → 같은 날 완료) 교차 경로·상태 표기 테스트 고정 — 같은 증상이 4번 반복됐다**: 08-30 이후 이 축에서 6건이 더 났다. #952 해외 스케줄러 태스크 상태 문구 · #956 빈 세션 재시도 + idle 사유 노출 · #962 armed 와 stopped 구분 · #965 섹션 헤더의 armed 표시 · #975 미국장 태스크 스케줄링 진단(배선) · #969 디스패치 날짜를 티켓 발행 뒤에만 영속화.
  - 성격 구분: **4건(#952/#956/#962/#965)이 "정상 가동인데 화면엔 정지·대기로 보인다" 는 동일 증상의 반복 수정**이고, 2건(#975/#969)은 배선·디스패치 상태 오염이다. #919(분리 직후 배선 결함) 이후 이 축이 잦아들지 않았다.
  - **완료 (2026-09-17)**: `tests/integration_test/test_it_scheduler_market_cross_control.py` 신설(10케이스). 기존 `test_it_scheduler_status_market_tasks.py` 는 **상태 조회만** 덮었고 정작 위험한 제어 경로가 비어 있었다 — 미국장 버튼이 국내 스케줄러를 멈추면 실주문 전략이 조용히 죽는다.
    - 고정한 계약 3개: ① 시장 인자가 대상 인스턴스를 고른다(시작·정지·전략 start/stop, `market` 생략 시 국내 — 하위 호환) ② **없는 시장은 폴백하지 않는다** — 미국장 스케줄러 부재 시 503 이고 국내 스케줄러를 건드리지 않는다(`_get_strategy_scheduler` 의 `market == "domestic"` 폴백이 비도메스틱까지 번지는 것이 이 계열의 전형적 실패다) ③ 상태 표기 — `armed` 를 알려주는 태스크는 IDLE 이어도 '가동 중 대기', 알려주지 않으면 `running` 폴백, STOPPED 는 둘 다 false.
    - **가드가 비어 있지 않음을 실제 코드로 확인했다**: ① `_get_strategy_scheduler` 의 비도메스틱 차단을 제거 → 폴백 테스트 2건 실패 ② `armed` 폴백을 `running` 고정으로 되돌림 → 표기 테스트 1건 실패. 둘 다 확인 후 원복했다.
    - **판단 결과 — 별도 계약 문서는 두지 않는다**: 표기 계약이 `running`/`armed`/`state` 세 값뿐이라 M-9·M-5 처럼 문서를 세우면 문서가 낡는 비용이 계약 자체보다 커진다. 같은 증상이 또 반복되면 그때 문서로 올린다.
- ※ 3-4 lifecycle 분해와 대상 파일(`scheduler/strategy_scheduler.py`)이 겹친다. 3-4 재승격 시 이 분리 구조를 전제로 범위를 잡을 것.

---

## D. 외부 데이터 소스 [신규 섹션 — 2026-08-26]

이번 점검에서 발견한 **todo 미등재 신규 데이터 축 2건**. 둘 다 기존 섹션(P/M/X)에 속하지 않아 새 섹션으로 연다.

### D-1. 관세청 / 무역 통계 [신규 등재 — 2026-08-26, #912/#914/#917/#922 · +#925/#928]

`services/trade_trend_service.py`(1,082줄) + `view/web/routes/trade_trend.py`(266줄) + `trade_trends.html`. 관세청 수출입 통계를 수집·표시한다.

- 머지 4건 중 **3건이 외부 장애·스펙 대응**이다: #912 API 실패 처리 · #914 제주 무역 업스트림 장애를 unavailable 로 · #917 관세청 시도 무역 API 엔드포인트 수정 · #922 HS 코드 chapter 폴백.
- [x] **외부 API 계약 안정성 판단 — 수렴 쪽, 승격 보류 (2026-08-30)**: 판정 근거는 **분포이지 총량이 아니다.** 누적 6건(#912/#914/#917/#922/#925/#928)이지만 시간축을 보면 08-25~08-26 이틀에 4건이 몰렸고, 이후 #925(제주 월별 API 처리)·#928(캐싱, 장애 대응 아님) 뒤 **08-28~08-30 3일간 0건**이다. 초기 통합의 정상적 수렴 형태이고, M-5→M-9 승격을 정당화했던 "빈도가 줄지 않는다" 조건에 해당하지 않는다.
  - 다음 판정 기준(더 구체화): **새 엔드포인트를 추가하지 않은 상태에서** 기존 경로의 장애·스펙 수정이 다시 나오면 그때 승격한다. 새 엔드포인트를 붙이면서 나는 수정은 수렴 과정으로 계산한다.
- [x] **재판정 (2026-09-17): 승격 보류 유지 — 단 알림 하위 축은 M-5 로 분리**. 08-30 이후 이 계열에서 7건이 더 났다: #947 제주 무역 pending 알림 · #948 월별 무역 MoM 파싱 · #949 국가 일평균 MoM 보정 · #950 관세 첨부 문구 중복 제거 · #951 **Motie PDF 폴백**(국가 일일 수출 변동의 업스트림 포맷 변경 대응) · #957 release dedup 키 정규화 · #977 알림·다이제스트 확장.
  - 08-30 이 정한 기준은 "**새 엔드포인트를 추가하지 않은 상태에서** 기존 경로의 장애·스펙 수정이 재발하면 승격" 이다. 7건 중 #948/#949/#947/#977 은 신규 파싱·신규 알림 동반이고, 순수 외부 대응은 #951 하나다 — **기준 미충족**이라 데이터 소스 축의 승격은 보류한다.
  - 다만 #950(중복 문구)·#957(dedup 키)은 데이터 소스 문제가 아니라 **알림 계약 문제**다. 이 둘은 M-5 계약표 공백에서 나온 것이므로 D-1 이 아니라 **M-5 에서 처리**한다(우선순위 5-②).
  - 다음 판정 기준은 그대로 두되, **#951 이후 Motie/관세청 포맷 변경 대응이 한 번 더 나오면** 그때는 신규 엔드포인트 동반 여부와 무관하게 승격 후보로 본다(외부 포맷이 계속 움직인다는 신호이므로).
- [ ] 전략·매매 경로와의 연결 여부 미정 — 현재는 조회 화면 전용이다. 매매 신호로 쓸 계획이 있는지 결정 대기.

### D-2. YouTube 다이제스트 [신규 등재 — 2026-08-26, #920/#921]

`services/youtube_digest_service.py` · `youtube_transcript_collector_service.py` · `gemini_youtube_video_analyzer_service.py` + `task/background/intraday/youtube_digest_task.py`(346줄).

- #920 부분 실패 알림 추가 · #921 이벤트 구동으로 전환(폴링 → 이벤트).
- [x] **AI 한도 소비 경로 확인 (2026-09-21)** — 일반 자막 요약은 `AiClient.complete(..., usage_type="youtube")`, Gemini 영상 폴백은 같은 `AiUsageLimiter.reserve("youtube")`를 사용하므로 `/api/ai/usage`의 `by_type`에 함께 잡힌다. `data/ai_usage.db` 실측(2026-08-09~09-19 Pacific 한도 기간)에서 `youtube`는 25일·365회, 일평균 14.6회·최대 21회였다. YouTube가 실행된 날 인터랙티브 사용량은 합계 535회 중 YouTube 365회(68.2%)였지만 일 최대가 33/80(41.3%, 잔여 47회), 전체 사용량 최대도 41/100이라 한도 차단이나 공시 예약분 침범은 없었다. 현재 채널 규모에서는 별도 YouTube 하위 한도를 두지 않고 공통 인터랙티브 풀을 유지한다. 채널·실행 주기를 늘릴 때는 일 최대치를 다시 확인한다.
- **(2026-09-17 등재) #977 이 다이제스트를 함께 건드렸다** — 무역 트렌드 알림 확장과 같은 PR 에서 `youtube_digest_service` 가 수정됐다. 알림 계약표 공백(M-5)에 다이제스트도 포함되므로 위 5-② 에서 함께 다룬다.
- [x] **수집 대상 채널·주기 운영정책 문서화 (2026-09-21)** — [`docs/youtube_digest_operations.md`](docs/youtube_digest_operations.md)에 채널 선정·제외 기준, 현재 5개 채널 기준선, 07:30 KST 일 1회·6시간 catch-up·24~96시간 lookback·채널당 3편 제한, 수동 실행/차단 재시도/Gemini 폴백 규칙을 고정했다. AI 예산은 `youtube` 일 30회 또는 전체 인터랙티브 일 60회를 운영 경보선으로 두고, 채널은 한 번에 하나씩 추가해 7회 예약 실행 후 유지 여부를 판단한다.

---

## K. 브로커 확장

### K-1. 키움 REST API 연동 [신규 등재 — 2026-08-22, 계획 문서 + 스켈레톤 #866]

`docs/kiwoom_api_integration_plan.md`(Phase 0~9)와 스켈레톤이 머지됐는데 todo 에는 미등재였다. 현재 머지 범위는 **환경/토큰/HTTP base + wrapper 진입점**뿐이다 — `brokers/kiwoom/{kiwoom_env,kiwoom_token_provider,kiwoom_api_base,kiwoom_client}.py`, `BrokerAPIWrapper(broker="kiwoom")` 분기, `config.yaml.example` 의 `kiwoom.paper/real` 블록, 단위·통합 테스트.

- 현 상태의 안전성: `KiwoomApiClient` 는 시세·계좌·주문 전 메서드가 `ErrorCode.API_ERROR` + "기능 미구현" 을 돌려주는 골격이고, `BrokerBootstrap` 은 `broker=` 를 넘기지 않아 앱 조립 경로에서 키움이 선택되지 않는다. **조용히 잘못된 값이 흐르는 경로는 없다.**
- [~] **Phase 4 시세 API 완료 (2026-08-23)**: `kiwoom_quotations_api.py`(+`kiwoom_url_provider`/`kiwoom_params_provider`) 로 현재가·일봉·분봉을 구현하고 `KiwoomApiClient` 에 위임 연결했다. 스펙은 추측하지 않고 **키움 공식 저장소 `Kiwoom-Securities/kiwoom-rest-api` 의 `kiwoom/_data/kiwoom_api_spec.json`(337 API)** 에서 확인했다 — ka10001 `POST /api/dostk/stkinfo` · ka10081/ka10080 `POST /api/dostk/chart`, 응답 배열 키 `stk_dt_pole_chart_qry`/`stk_min_pole_chart_qry`.
  - 실측 함정 2건: ① 키움 시세 값은 **부호 접두**가 붙는다(`+70100`/`-69500`) — OHLC·현재가는 절대값 정규화, 전일대비는 부호 보존. ② `ResStockFullInfoApiOutput` 에 **없는 키로 매핑하면 pydantic 이 조용히 버린다** — 실제로 `hts_kor_isnm`(종목명)·`roe` 를 매핑했다가 값이 소리 없이 유실되는 것을 확인했고, 매핑 대상이 모델에 실재하는지 검사하는 테스트로 고정했다. 종목명은 KIS 경로와 동일하게 `StockCodeRepository` 담당.
  - 키움에는 KIS `inquire-price` 대응 API 가 없어 현재가도 ka10001 로 처리하되, data 형태는 KIS 계약(`{'output': ...}`)에 맞췄다. 주/월/년봉은 별도 api-id 라 명시적으로 거절한다(1차 범위는 일봉).
  - `BrokerBootstrap` 은 여전히 `broker=` 를 넘기지 않아 앱 조립 경로 영향 없음. 계좌·주문은 `_unsupported` 유지(테스트로 고정).
- [~] **Phase 5 계좌 API 완료 (2026-08-23)**: `kiwoom_account_api.py` 가 kt00018(계좌평가잔고내역) + kt00001(예수금상세현황)을 합쳐 KIS `get_account_balance` 계약(`{"output1": [...], "output2": [{...}]}`)으로 변환한다. 소비처(`order_execution_service`·`fill_reconciliation_service`·`balance.js`)가 KIS 필드명을 직접 읽으므로 브로커 교체 시에도 그대로 동작해야 한다.
  - 실측 함정 2건: ① 금액·수량이 **0 좌측패딩**으로 온다(`000000025789890`, 부호는 앞에 `-00000000196888`) — 평문 정수로 정규화. ② **종목코드에 `A` 접두**가 붙는다(`A005930`) — 떼지 않으면 `pdno` 로 종목을 찾지 못한다.
  - 예수금은 별도 API 라 실패해도 잔고 조회는 살린다(전량매도 같은 output1 소비 경로가 막히지 않게). 단 모르는 예수금을 0 으로 채우지 않고 **키 자체를 넣지 않는다**. ⚠️ 현재 `balance.js` 가 `summary.dnca_tot_amt || 0` 로 읽어 화면에는 0원으로 보인다 — 예수금 장애를 화면에서 구분하려면 프런트 후속 작업 필요.
  - 계좌번호는 body 에 없다 — 키움은 토큰(appkey)에 계좌가 묶여 있어 KIS 의 `CANO`/`ACNT_PRDT_CD` 에 해당하는 자리가 없다(계획서 "계좌번호를 KiwoomEnv 에서 공급" 항목은 이 API 들에는 해당 없음).
- [~] **Phase 6 주문 API 완료 (2026-08-23)**: `kiwoom_trading_api.py` 가 kt10000(매수)·kt10001(매도)·kt10003(취소)를 감싼다. 응답의 `ord_no` 는 소비처가 읽는 KIS 계약 키(`data["output"]["ODNO"]`)로 변환한다.
  - **주문 판정 규칙을 KIS 경로와 일부러 동일하게 맞췄다** — 브로커를 바꿨다고 같은 요청이 다른 주문이 되면 안 된다: `order_price > 0` 이면 지정가(`trde_tp=0`)·아니면 시장가(`trde_tp=3`), 지정가는 `adjust_price` 호가단위 보정, NXT 시장가는 거절. 시장가에는 `ord_uv` 를 아예 싣지 않는다.
  - **주문번호 없는 성공 응답은 성공으로 통과시키지 않는다**(PARSING_ERROR) — 통과시키면 이후 체결 대사가 조용히 빈다.
  - 취소는 스펙대로 `cncl_qty="0"` 이 잔량 전부 취소다. 테스트는 실제 주문을 호출하지 않는다(계획서 Phase 6 검증 기준).
- [x] **Phase 4~6 완료로 `KiwoomApiClient` 의 REST `_unsupported` 경로는 모두 해소됐다.** WebSocket 계열은 Phase 8 미착수라 여전히 골격이며, "성공한 척하지 않는다"(`connect_websocket`/`subscribe_realtime_price` 가 False 반환)를 테스트로 고정했다 — 무틱을 정상으로 오인하지 않기 위함. 서비스 계층에는 `ResCommonResponse`/공통 도메인 타입으로 변환해 넘기고, 키움 전용 기능은 공통 인터페이스에 끼워 넣지 말고 `capabilities`/브로커별 확장으로 분리(계획서 방침).
- [~] **Phase 7 배선 검증 완료 (2026-08-23, 앱 조립 잠금 유지)**: wrapper 분기 자체는 스켈레톤(#866)에 이미 있었으므로 남은 실질 작업은 **전 계층 통과 검증**이었다. `tests/integration_test/brokers/test_it_kiwoom_wrapper_pipeline.py` 가 httpx 만 mock 하고 `BrokerAPIWrapper("kiwoom") → ClientWithCache → ClientWithRetryQueue → KiwoomApiClient → 하위 API → KiwoomApiBase` 를 실제로 통과시킨다(현재가·분봉·잔고+예수금 병합·주문).
  - **주문이 재시도 큐를 타지 않는다는 것을 구조로 고정했다** — 호출 횟수만 세면 비즈니스 오류가 애초에 재시도 대상이 아니라 통과해버리므로, 래퍼가 큐 경로(`queued`)를 반환하지 않는지를 본다. `place_stock_order` 를 `_EXCLUDED_METHODS` 에서 빼고 돌려 실제로 실패하는 것을 확인했다. 재시도되면 중복 주문이 난다.
  - `_METHOD_BUDGET_CATEGORIES` 미등록 메서드(`get_intraday_minutes`)는 기본값 `quotation` 으로 떨어져 budget 우회 구멍은 없음을 확인했다.
  - **`BrokerBootstrap` 잠금 유지** — 여전히 `broker=` 를 넘기지 않아 앱 조립 경로에서 키움이 선택되지 않는다. 이 잠금이 풀리는 것을 테스트로 감시한다(`test_broker_bootstrap_does_not_select_kiwoom`). 실계좌 스모크 검증 전까지 운영 경로에 넣지 않는다.
  - ⚠️ **1차 완료 선언은 보류한다.** 계획서 완료 기준의 mock 항목은 모두 충족했으나 **실제 키움 서버 응답을 한 번도 보지 못했다** — 전부 공식 스펙 예시 기반이다. 스펙만으로도 함정 4건(부호 접두·0 좌측패딩·종목코드 `A` 접두·매핑 유실)이 나왔으므로 실 응답에서 추가 발견 가능성이 높다. 아래 키 발급 후 스모크가 끝나야 1차 완료다.
- [ ] ~~Phase 7~~ 1차 완료 판정 (스모크 후)  — 계획서의 1차 완료 기준(토큰·현재가/일봉/분봉·잔고/예수금·매수/매도 mock 테스트 + 단위·통합 전체 통과) 충족.
- [ ] 외부 선행 조건(**사용자 액션**): 키움 계좌 · `openapi.kiwoom.com` API 사용신청(실전/모의 키 별도) · 모의투자 신청 · 실전 호출 IP 등록 확인 → `config/config.yaml` 의 `kiwoom.paper/real` 입력. 이게 없으면 Phase 4 이후는 mock 테스트까지만 진행 가능하고 스모크 테스트는 막힌다.
- [ ] Phase 8~9(2차): WebSocket · 조건검색 등 키움 특화 기능 — 1차 완료 후 재판단.
- ※ 우선순위: 크리티컬 패스는 여전히 **엣지(수익성) 입증**이라 K-1 은 그 아래다. 다만 2-4 무틱(≈55%)이 KIS측 계정·상품군 단위 미전송으로 확정돼 자체 코드로 해소 불가이므로, **키움 실시간이 대체 틱 소스가 되는지**는 2-4 의 유일한 자체 우회로로서 평가 가치가 있다(계획서 2차 범위). 이 각도를 세우려면 Phase 8 까지 가야 하므로 착수 결정 시 범위를 그렇게 잡을지 먼저 정할 것.

주요 파일: `docs/kiwoom_api_integration_plan.md`, `brokers/kiwoom/`, `brokers/broker_api_wrapper.py`, `view/web/bootstrap/broker_bootstrap.py`, `config/config.yaml.example`

---

## 테마/분류 데이터

네이버 테마(주 소스)는 `ThemeClassificationTask` 자동 수집 가동 중(BATCH 모드 장마감 후, 기본 7일 간격). 수동 트리거 `POST /api/background/theme-classification/force-update`. 분류 데이터는 네이버 단일 소스로 충분 — 키움 등 추가 소스 연동 계획 없음(T-1 드롭). ※ 이 드롭은 **분류 데이터 소스** 이야기이며, K-1 의 키움 **브로커 REST** 연동과는 별개 축이다. 멀티소스 병합 인프라는 `StockClassificationRepository`에 잔존하나 신규 소스 연결 계획 없음.

### T-0. StockEasy 섹터RS taxonomy 참고 (선택)

- [x] **StockEasy 섹터RS taxonomy 참고자료 정리 (2026-08-19)**: StockEasy 종합 RS 화면(`stockeasy.intellio.kr/stock-analysis`)의 섹터/테마 분류를 네이버 테마 alias/표시명 후보 참고자료(`docs/theme_taxonomy_reference.md`)로 정리했다. StockEasy 자체는 자동 수집 원천이나 구성종목 truth source 로 고정하지 않고, 실제 구성종목 데이터는 네이버 등 수집 가능한 source 에 귀속한다.
  - 주요 후보: 반도체소재, 지주사, 메모리, 비메모리/팹리스, 전력기기, 반도체장비, 보험, 건설, 테스트소켓, 유통, 로봇/자동화, 미용기기, 산업기계, 완성차, SW/AI, 자동차부품, 증권, 우주항공, 배터리셀, 통신, 원자력, 양극재, 신재생, 전자장비, 조선기자재, 조선, 타이어, 바이오신약, 방위산업, 음극재/소재, 은행, 정유/화학, 철강/비철, 의료기기, 해운, 여행/레저, 음식료, 패션/의류, 제약, 인터넷/플랫폼, 유틸리티, 리츠/부동산, 게임, CDMO, 화장품, 엔터/미디어.

---

## 조건부 / 정책 결정 대기

### Pool B 튜닝 (후보 부족 지속 — **2026-08-28 #936 으로 트레이딩 경로에도 랭킹 보충이 들어왔다**)

- **기근 지속**: 07-02 KOSPI 1/KOSDAQ 0 → 07-03 0/0 → 07-07 1/1 → 07-08 1/0. 양시장 MA 하락 구간이라 마켓 타이밍 게이트가 어차피 스캔을 차단 중 — 하락장에서 Stage 2+RS 필터가 마르는 것은 설계상 자연스러운 면이 있어, 완화가 실익(추가 진입 기회)으로 이어지는지는 시장 회복 국면의 후보 수로 판단할 것.
- **funnel 실측 (2026-07-08, 프리미엄 배치 3일 07-02/07/08 동일 패턴)**: 1차 통과 812~839종목 → **거래대금 100억 필터에서 596~620종목(73%) 탈락** → 통과 ~216종목 중 **정배열(current>ma20>ma50)에서 201종목(93%) 탈락** → 52주고가·스퀴즈 → 최종 1~2종목. what-if: 100억→50억 완화 시 +98~110종목이 정배열 관문으로 진행하나 최종 생존 추정 +2~7종목/일에 그침.
- **결정 (2026-07-08)**: 트레이딩 필터 완화는 보류 — 마켓타이밍 차단 중이라 진입 실익이 없고, 기근이 물고 있던 캡처 코퍼스 폭·1-8 PIT 후보 문제는 1-5 캡처 전용 랭킹 보충(주문 경로 불변)으로 우회 해결.
- **정책 변경 (2026-08-28, #936 — 이번 점검에서 발견·등재)**: `LarryWilliamsVBOStrategy._load_pool_b` 가 universe watchlist 에 **장중 랭킹 후보(거래대금·상승률·거래량 상위)를 항상 병합**하고, `_passes_validity_filter` 는 `source == "intraday_rank"` 이고 당일 거래대금이 `min_intraday_trading_value`(기본 100억) 이상이면 통과시킨다. 07-08 결정의 "랭킹 보충은 캡처 전용, **주문 경로 불변**" 이라는 범위를 넘긴 변경이다 — 07-08 이 우회로 미뤄둔 트레이딩 완화가 다른 형태로 들어온 셈이라 여기에 등재한다.
  - 판단: 기근(1~2종목/일)이 계속되는 한 방향 자체는 합리적이다. 문제는 **완화의 범위가 어디까지인지 문서에 없다**는 점이다.
- [x] **(2026-08-30 등재 → 2026-09-17 해소 확인) 랭킹 보충 후보의 시총 하한 우회 — #979 로 fail-closed 복원** — `_passes_validity_filter` 의 시총 검사는 `if market_cap > 0 and market_cap < min` 이라 **`market_cap == 0` 이면 통과**한다. 랭킹 응답에 `hts_avls`/`stck_avls`/`stck_llam` 이 없으면 `_parse_market_cap` 이 0 을 돌려주고, 그 다음 `intraday_rank` 조기 통과가 걸려 **시총 2,000억 하한이 한 번도 적용되지 않은 채** VBO 진입 평가까지 간다. 종전 fallback 경로는 `avg_5d_tv <= 0` fail-closed 가 backstop 이었는데, 조기 통과가 그 backstop 보다 앞에 있다.
  - 확인할 것: 세 랭킹 API 응답이 각각 시총 필드를 싣는지(특히 `get_top_volume_stocks`). 안 싣는다면 fail-closed(시총 미상 = 거절)로 되돌릴지, 별도 조회로 채울지 결정한다. **실계좌 주문 경로라 결정 전까지는 관찰이 아니라 확인 대상이다.**
  - 함께: `_passes_validity_filter` docstring 이 아직 "fallback 시: avg_5d_tv 미제공이면 fail-closed로 차단한다" 라고 적혀 있어 새 경로와 어긋난다.
  - **해소 (#979, 2026-09-16)**: `_passes_validity_filter` 가 `source == "intraday_rank"` 이고 `min_market_cap > 0` 인데 `market_cap <= 0` 이면 `market_cap_unknown` 으로 **거절**한다. 즉 시총 미상이 조기 통과로 하한을 건너뛰던 경로가 닫혔고, docstring 도 새 동작에 맞춰 갱신됐다("시총 미상은 fail-closed"). 08-30 이 제기한 "랭킹 API 가 시총 필드를 싣는지" 는 **싣지 않아도 안전한 쪽**으로 결론났다 — 다만 그만큼 랭킹 보충 후보가 통째로 탈락할 수 있으므로, 보충 경로의 실효 후보 수는 전략 로그로 확인할 것.
- **후속 후보 정제 (#994/#995, 2026-09-28)**: 장중 랭킹 후보에서 ETF/ETN을 제외하고, VBO 런타임 평가 전에 정적·저비용 조건을 선필터한다. 정책 완화가 아니라 주문 후보의 오염과 API 비용을 줄이는 변경이며, 위 "실효 후보 수를 전략 로그로 확인" 과 함께 탈락 사유 분포를 관찰한다.
- **PIT replay 출처 계측·누출 차단 (2026-10-26)**: `pool_b_loaded`/`pool_b_filtered`에 후보 출처별 수를 기록했다. 캡처 날짜의 과거 replay에서 현재 시점 세 랭킹 API가 원본 서비스로 위임되던 경로를 차단했다. 26일 재실행의 로드 153건·정적 필터 통과 138건은 모두 `pool_a`, `intraday_rank`는 0건이었다. 이는 PIT base 기준선이며 라이브 랭킹 보충의 실효성 자체는 장중 전략 로그로 계속 확인해야 한다.
- [ ] (시장 회복 후 재판단) 거래대금 기준 완화 — Pool B 장중 임계 50억→30억 및 프리미엄 배치 임계 100억→50억(기근의 실측 관문은 배치 100억 쪽). ※ #936 이 "당일 거래대금 100억" 이라는 **다른 축의 완화**를 먼저 넣었으므로, 이 항목을 재개할 때는 두 완화가 중복 적용되는지 함께 볼 것.
- [ ] (시장 회복 후 재판단) 정배열 조건을 Pool B 전용 `current > ma_20d` 중심으로 완화 검토.

### R-2. 전략 상관 / 단일 regime 집중 [엣지 도입 — Phase 1~3 완료, Phase 4 데이터 대기]

- 활성 7전략 전부 long-only 모멘텀/돌파/눌림목 → 단일 "상승/추세 regime 베팅". 상관행렬·regime 분해는 일일 리포트에 노출 완료.
- 비상관 엣지 = **인버스 ETF 레짐 슬리브**(KOSPI bear에서만 -1x 인버스 ETF 추세추종 매수, long-only와 음의 상관). 직접 숏(공매도)은 개인 비현실적이라 제외.
  - 완료: Phase 1 전략(#594) · Phase 2 다중 베어 사이클 백테스트(#595, 실데이터 46거래 복리 +20% MDD −11.8%) · Phase 3 factory 배선 `enabled=False`(#596, shadow/paper 관찰). 일봉+REST라 ETF 무틱(2-4) 무관.
- [x] **(2026-11-16 갱신) 현행 로직으로 Phase 2 백테스트 재실행** — #1025(진입)·#1053(수익보호)·#1058(장중 반전가드)·#1073(실호가 진입)에 더해 #1083(외국인+기관 순매도·삼성전자/하이닉스 음봉 확인)을 일봉 종가 시점 근사로 반영했다. KIS 시장별 투자자 일별 수급과 FDR 반도체 일봉은 기본 후보일 63/63일에 존재했고, 확인 필터 통과일은 29일이었다. 결과는 29거래·승률 44.8%·복리 +38.25%·MDD −5.83%(직전 #1079: 47거래·36.2%·+24.39%·−7.77%)다. 다만 #1083은 기존 결과를 본 뒤 추가된 필터라 개선을 독립 엣지로 읽지 않는다. 과거 매도 1호가가 없어 종가 진입으로 근사하고 0.1% 비용에 슬리피지를 포함했다. Phase 4는 앞당기지 않고 베어 paper 데이터와 독립 에피소드 축적을 계속 기다린다. 상세 `docs/inverse_etf_regime_backtest.md`. 미국 인버스 ETF는 dry-run(#1075)으로 별도 표본을 쌓는다.
- [ ] **Phase 4 (베어 paper 데이터 + 정책 후 구현)**: profitability gate는 전역 단일 config(per-strategy override 없음)라 인버스 슬리브가 표준 gate와 구조적으로 충돌한다(① min_trades 30/100 vs regime-conditional ② regime-balance vs BEAR 단일). 현행 백테스트 승률 44.8%는 표준 win_rate 0.35/0.40을 넘지만, 같은 과거 구간을 보고 추가한 필터의 결과라 독립 근거가 아니며 추세추종 디코릴레이터의 주 기준으로도 부적합하다. **방향 A 확정**: gate에 per-strategy override 추가 + 인버스 전용 프로파일(win_rate 완화/제거, payoff·profit_factor·양(+)PnL 유지, min_trades 완화+≥2 독립 베어 에피소드, regime-balance 면제). 임계값 보정할 paper 베어 데이터가 없어 **다음 베어장 paper 축적 후 구현**(선구현 금지). 이후 canary → `enabled=True` 전환.

주요 파일: `strategies/inverse_etf_regime_strategy.py`, `strategies/inverse_etf_regime_backtest.py`, `services/strategy_profitability_gate_service.py`, `services/market_regime_service.py`, `view/web/bootstrap/strategy_factory.py`

### R-6. 비용 모델 — capacity/시장충격 [관찰]

- [x] **후보 유동성/capacity 관찰 섹션 추가 (2026-08-19)**: 전략 로그에 후보별 `avg_trading_value_5d` 와 주문금액(`planned_order_amount_won`/`order_amount_won` 또는 qty×price)이 실리면 일일 전략 리포트가 전략별 5일 평균 거래대금 평균/P25/최소와 주문금액 대비 5일 평균 거래대금 비율(평균/최대)을 노출한다. 기존 `max_top_of_book_participation_pct` 는 실주문 최우선호가 차단으로 유지하고, 이 항목은 후보군 liquidity/capacity 관찰용으로만 둔다.

### 보류 — 정책 합의 후 재승격

- [ ] **3-4 active strategy lifecycle 7단계 분해**(`get_watchlist`/`filter_candidates`/`evaluate_entries_bounded`/`evaluate_exits_bounded`/`emit_metrics`) — 현재 `scan`/`check_exits`에 묻혀 있어 대형 리팩토링. checklist 테스트는 적용 완료. 공통 흐름이 더 쌓이면 재승격. (M-2의 god class 줄수 계측이 재승격 근거 — `strategy_scheduler.py` 2,499줄, 2026-08-22 실측.)
- [ ] 기타 정책/임계값 결정: RiskGate 실패 주문 cap 정책 / 전략별 min trading value·market cap 하한 / 매도 RiskGate 우회 / volatility hard gate / 성과 저하 자동 해제·수량 축소 / 레거시 전략 백테스트 통합 여부.

주요 파일: `interfaces/live_strategy.py`, `tests/unit_test/strategies/test_live_strategy_lifecycle_contract.py`

---

## 운영 안전 기준 현황

표기: `[x]` 완료, `[~]` 부분 완료/진행 필요, `[ ]` 미완료

- [x] 실전 모드에서 주문 접수만으로 보유/체결이 확정되지 않는다. (`SUBMITTED` 유지)
- [x] 모든 주문은 Risk Gate 통과 전 broker API를 호출하지 않는다.
- [x] 서비스 재시작 후 미체결 주문·잔고를 복원/reconcile한다. (`restore_state_from_broker`/`reconcile_orders_with_broker`)
- [x] paper/real URL·TR ID·토큰·계좌 분기가 테스트로 검증된다.
- [x] 장애·데이터 지연·websocket 끊김·reconcile 실패 시 신규 주문 차단 또는 경고 전환.
- [x] 킬스위치 상태(연속손실·일손실 카운터)는 atomic JSON으로 영속화되어 재시작 시 유지된다.
- [x] 공개 배포 표면은 public/demo mode, exact-origin CORS, 페이지 `Cache-Control: no-store`, 공개 모드 위험 API 차단 기준에 묶여 있다.
  - 2026-11-07 대조: 웹 `POST /api/system/update-and-restart`(#1020)가 추가됐다 — 실계좌 프로세스에서 `git pull --ff-only` 후 재시작한다. `shutdown`/`restart` 와 같은 관리자 위험 API 목록(`view/web/authorization.py` `_ADMIN_UNSAFE_EXACT`)에 묶였고 추적 파일 변경이 있으면 409 로 거절한다. 재시작은 장중 미체결·reconcile 복원 경로를 타므로 장중 사용은 기존 재시작과 같은 기준으로 다룬다.
- [~] 해외(미국장) **자동** 전략 경로는 `live_enabled=False` + 자동 인스턴스에 `broker=None` 으로 구조적으로 잠겨 있고, 수동 주문 경로(`live_enabled=True`)와 별도 인스턴스다. 조립 지점은 `view/web/bootstrap/overseas_bootstrap.py` 하나다.
  - 진행 필요: 잠금은 유효하나 **코드에 적힌 잠금 사유가 stale** 하다(Phase 5 항목). 안전장치(risk gate·kill switch·청산 재시도)는 배선됐지만 `live_enabled=False` 라 **실주문 경로에서 한 번도 발동한 적이 없다**(O-6).
- [~] 전략 성과는 수수료·세금·슬리피지 반영 순수익 기준으로 추적된다.
  - 진행 필요: `MomentumStrategy` 등 비활성/레거시 독립 백테스트 경로까지 동일 체결 리포트/장부 통합할지 결정.

---

## 해소된 리뷰 결론 (참고 — 코드 후속 없음)

> 상세는 git/PR·리포트 파일로 추적. 결론만 보존.

- **R-1 생존편향 [해소]**: 의무 손절이 PnL 생존편향을 방어(손절-5%/트레일8% 멀티데이 시뮬 GAP ≈ -0.15%p/거래). 손절 규율 자체가 방어선. 상세 `data/survivorship/survivorship_exposure_report.md`.
- **R-3 포트폴리오 heat [해소]**: 전 포지션 합산 open-risk 한도 도입(profile별 1%/3%/6%). 재승격 조건: flat full-sum을 분산 크레딧 모델로 바꾸기로 정책 결정할 때 상관 가중 함께 설계.
- **R-4 갭 스톱 [해소]**: 백테스트 `OrderType.STOP` 갭 관통 보수 체결(매도=`min(stop,open)`). 잔여: 실제 forward gap 정량 측정은 종목별 OHLCV 조인 필요(R-1과 동일 맥락, 미구현).
- **R-5 증권거래세율 [해소]**: 0.20%(0.002) 현행 정확값 — 변경 없음.
- **S-1~S-10 StrategyScheduler 리뷰**: S-1~S-8 버그/수명/구조 수정 완료, S-3/S-10 의도된 설계 확인, S-9는 `EventShadowManager`(`scheduler/event_shadow_manager.py`) 추출 완료(2026-06-28).
- **tiered force-exit window [해소 판정 오류 — 0-2 로 재개]**: 단계화 청산(`FORCE_EXIT_TIERS=[(30,0.5),(15,1.0)]`) 도입(2026-06-28) 당시 "잔여 작업 없음"으로 종결했으나, 최종 tier(마감 15분 전)가 주문 컷오프(20분 전) 이후라 **영구 미실행**이었다. 도입 직후부터 당일청산 포지션의 절반이 오버나이트로 유출됐고 3주간 무경보로 지나갔다. 수정은 PR #700, 사후 검증은 0-2. ※ "완료" 판정 시 상수 간 상호작용(tier 시각 vs 컷오프 시각)까지 확인해야 한다는 교훈.
- **운영 guard 일부 [해소]**: KillSwitch auto-trigger, WebSocket watchdog/health 계열, daily cap 계열은 구현 확인. 잔여는 위 "보류"의 정책/임계값 결정만 추적.
- **T-1 키움 테마 REST [드롭]**: 네이버 테마(`ThemeClassificationCollectorService`) 자동 수집으로 분류 데이터 충분, 키움 추가 소스 불필요.
