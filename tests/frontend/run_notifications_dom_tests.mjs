import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { JSDOM } from "jsdom";
import { test, assert, run } from "./harness.mjs";

const script = readFileSync(resolve(import.meta.dirname, "../../view/web/static/js/notifications.js"), "utf8");
const stylesheet = readFileSync(resolve(import.meta.dirname, "../../view/web/static/css/style.css"), "utf8");

test("장마감 참고 예측의 적중과 실패를 웹 알림에서 색으로 구분한다", () => {
  const dom = new JSDOM('<div id="notification-list"></div>', { runScripts: "dangerously" });
  const { window } = dom;
  window.escapeHtml = value => String(value ?? "").replace(/[&<>"']/g, char => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[char]);
  const tag = window.document.createElement("script");
  tag.textContent = script;
  window.document.body.append(tag);
  const message = "🔴 참고·실패 | 양음봉: 코스피 <실패>\n🟢 참고·적중 | 양음봉: SK하이닉스\n✅ 적중 | 전일 대비: 상승";
  const notification = {
    category: "STRATEGY", level: "info", title: "장마감 결과", message,
    metadata: { event: "premarket_direction_result" },
  };
  window.eval(`_notifications = ${JSON.stringify([notification])}; renderNotifications();`);
  const list = window.document.getElementById("notification-list");
  assert(list.querySelectorAll(".notif-result-miss").length === 1, `실패 색상 행 누락: ${list.innerHTML}`);
  assert(list.querySelectorAll(".notif-result-hit").length === 2, "적중 색상 행 누락");
  assert(list.querySelector(".notif-message").textContent === message, "알림 문구가 바뀜");
  assert(!list.querySelector("실패"), "본문이 HTML로 해석됨");
  assert(stylesheet.includes(".notif-result-hit") && stylesheet.includes(".notif-result-miss"), "결과 색상 스타일 누락");
  list.innerHTML = "";
  window._appendSingleNotification(notification);
  assert(list.querySelectorAll(".notif-result-miss").length === 1, "실시간 알림의 실패 색상 누락");
  assert(list.querySelectorAll(".notif-result-hit").length === 2, "실시간 알림의 적중 색상 누락");
  list.innerHTML = "";
  window._appendSingleNotification({ ...notification, metadata: { event: "other" } });
  assert(!list.querySelector(".notif-result-hit, .notif-result-miss"), "다른 알림까지 색상 변경됨");
  dom.window.close();
});

run();
