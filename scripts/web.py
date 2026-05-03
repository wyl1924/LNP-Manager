from __future__ import annotations

import json
import os
import platform
import subprocess
import threading
import urllib.parse
import webbrowser
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .service import CodexService


HTML = """<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>LNP Manager - 号池管理</title>
  <link rel="icon" href='data:image/svg+xml,<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 72 72"><defs><linearGradient id="g" x1="10" y1="10" x2="62" y2="62" gradientUnits="userSpaceOnUse"><stop stop-color="%2360a5fa"/><stop offset=".5" stop-color="%233b82f6"/><stop offset="1" stop-color="%232563eb"/></linearGradient></defs><ellipse cx="36" cy="42" rx="28" ry="22" fill="url(%23g)" opacity="0.9"/><ellipse cx="36" cy="38" rx="28" ry="22" fill="url(%23g)"/><circle cx="24" cy="40" r="3.5" fill="%2334d399"/><circle cx="36" cy="38" r="3.5" fill="%2334d399"/><circle cx="48" cy="40" r="3.5" fill="%2334d399"/></svg>'>
  <style>
    :root {
      --bg-deep: #08080c;
      --bg-sidebar: #0c0c12;
      --bg-card: #12121a;
      --bg-card-hover: #181824;
      --panel: rgba(255, 255, 255, 0.05);
      --border: rgba(255, 255, 255, 0.08);
      --border-strong: rgba(255, 255, 255, 0.15);
      --text: #ffffff;
      --text-muted: #8a8a9e;
      --cyan: #2bd09d;
      --purple: #a855f7;
      --blue: #3b82f6;
      --red: #f87171;
      --shadow-sm: 0 4px 12px rgba(0, 0, 0, 0.5);
      --shadow-lg: 0 12px 40px rgba(0, 0, 0, 0.6);
      --radius-xl: 16px;
      --radius-lg: 12px;
      --radius-md: 8px;
    }

    * { box-sizing: border-box; }
    html, body { 
      height: 100%; 
      margin: 0; 
      padding: 0;
      background-color: var(--bg-deep);
      color: var(--text);
      font-family: "Inter", "SF Pro Display", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      overflow: hidden;
    }

    .app-container {
      display: flex;
      height: 100vh;
      width: 100vw;
    }

    /* Sidebar */
    .sidebar {
      width: 240px;
      background: var(--bg-sidebar);
      border-right: 1px solid var(--border);
      display: flex;
      flex-direction: column;
      flex: none;
      z-index: 100;
    }

    .brand {
      padding: 24px;
      display: flex;
      align-items: center;
      gap: 12px;
    }

    .brand-icon {
      width: 32px;
      height: 32px;
      background: linear-gradient(135deg, #3b82f6, #2bd09d);
      border-radius: 8px;
      display: grid;
      place-items: center;
      font-weight: 900;
      font-size: 18px;
    }

    .brand h1 {
      margin: 0;
      font-size: 18px;
      font-weight: 800;
      background: linear-gradient(90deg, #60a5fa, #34d399);
      -webkit-background-clip: text;
      -webkit-text-fill-color: transparent;
      letter-spacing: -0.02em;
    }

    .pool-manager-box {
      margin: 0 16px 24px;
      padding: 16px;
      background: rgba(255, 255, 255, 0.03);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
    }

    .pool-manager-box .label {
      font-size: 11px;
      font-weight: 700;
      color: var(--text-muted);
      text-transform: uppercase;
      letter-spacing: 0.05em;
      content: "号池管理";
    }

    .pool-manager-box .value {
      margin-top: 4px;
      font-size: 13px;
      font-weight: 600;
      color: #e2e2e2;
    }

    .sidebar-nav {
      flex: 1;
      padding: 0 12px;
    }

    .nav-group-label {
      padding: 12px 12px 8px;
      font-size: 10px;
      font-weight: 800;
      color: var(--text-muted);
      text-transform: uppercase;
      letter-spacing: 0.1em;
    }

    .nav-item {
      display: flex;
      align-items: center;
      gap: 12px;
      padding: 10px 12px;
      margin: 2px 0;
      border-radius: var(--radius-md);
      color: var(--text-muted);
      font-size: 13px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s ease;
      border: 1px solid transparent;
    }

    .nav-item:hover {
      background: rgba(255, 255, 255, 0.04);
      color: var(--text);
    }

    .nav-item.active {
      background: rgba(59, 130, 246, 0.1);
      color: var(--blue);
      border-color: rgba(59, 130, 246, 0.2);
    }

    .nav-item.active-antigravity {
      background: rgba(43, 208, 157, 0.1);
      color: var(--cyan);
      border-color: rgba(43, 208, 157, 0.2);
    }

    /* Main Content */
    .main-content {
      flex: 1;
      display: flex;
      flex-direction: column;
      min-width: 0;
      background: var(--bg-deep);
      position: relative;
    }

    /* Top Navigation */
    .top-nav {
      height: 64px;
      padding: 0 24px;
      border-bottom: 1px solid var(--border);
      display: flex;
      align-items: center;
      justify-content: space-between;
      flex: none;
    }

    .top-menu {
      display: flex;
      gap: 32px;
    }

    .top-menu-item {
      font-size: 13px;
      font-weight: 600;
      color: var(--text-muted);
      cursor: pointer;
      position: relative;
      padding: 22px 0;
    }

    .top-menu-item:hover { color: var(--text); }
    .top-menu-item.active { color: var(--text); }
    .top-menu-item.active::after {
      content: "";
      position: absolute;
      bottom: -1px;
      left: 0;
      right: 0;
      height: 2px;
      background: var(--cyan);
    }

    .top-actions {
      display: flex;
      align-items: center;
      gap: 16px;
    }

    .icon-btn {
      color: var(--text-muted);
      cursor: pointer;
      display: flex;
      align-items: center;
      justify-content: center;
      min-width: 36px;
      height: 36px;
      padding: 0 8px;
      border-radius: var(--radius-md);
      transition: all 0.2s;
      white-space: nowrap;
      font-size: 12px;
      font-weight: 600;
    }
    .icon-btn:hover { background: var(--panel); color: var(--text); }
    .icon-btn.active { color: var(--cyan); background: rgba(43, 208, 157, 0.1); }

    .btn-login {
      background: rgba(59, 130, 246, 0.05);
      border: 1px solid rgba(59, 130, 246, 0.2);
      color: var(--blue);
      padding: 6px 14px;
      border-radius: 6px;
      font-size: 12px;
      font-weight: 700;
      cursor: pointer;
    }

    /* Dashboard Header */
    .header-section {
      padding: 24px 24px 16px;
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
    }

    .header-text h2 {
      margin: 0;
      font-size: 20px;
      font-weight: 700;
    }

    .header-text p {
      margin: 4px 0 0;
      color: var(--text-muted);
      font-size: 13px;
    }

    .action-group {
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      justify-content: flex-end;
    }

    /* Summary Bar */
    .summary-bar {
      margin: 0 24px 24px;
      padding: 16px 24px;
      background: linear-gradient(90deg, rgba(168, 85, 247, 0.04), rgba(59, 130, 246, 0.04));
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      display: grid;
      grid-template-columns: repeat(6, 1fr);
      gap: 20px;
      box-shadow: var(--shadow-sm);
    }

    .summary-item {
      display: flex;
      flex-direction: column;
      gap: 6px;
      min-width: 0;
    }

    .summary-label {
      font-size: 10px;
      font-weight: 800;
      color: var(--text-muted);
      text-transform: uppercase;
      letter-spacing: 0.08em;
    }

    .summary-value {
      font-size: 14px;
      font-weight: 700;
      white-space: nowrap;
      overflow: hidden;
      text-overflow: ellipsis;
    }

    .summary-value.cyan { color: var(--cyan); }
    .summary-value.purple { color: var(--purple); }

    .summary-progress {
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .summary-progress-track {
      flex: 1;
      height: 4px;
      background: rgba(255, 255, 255, 0.05);
      border-radius: 2px;
      overflow: hidden;
    }

    .summary-progress-fill {
      height: 100%;
      background: var(--red);
      border-radius: 2px;
    }

    /* Content Area */
    .scroll-area {
      flex: 1;
      overflow-y: auto;
      padding: 0 24px 24px;
      scrollbar-width: thin;
      scrollbar-color: rgba(255, 255, 255, 0.1) transparent;
    }

    .scroll-area::-webkit-scrollbar { width: 6px; }
    .scroll-area::-webkit-scrollbar-thumb { background: rgba(255, 255, 255, 0.1); border-radius: 3px; }

    /* Cards Grid */
    .grid {
      display: grid;
      grid-template-columns: repeat(auto-fill, minmax(340px, 1fr));
      gap: 16px;
    }

    .card {
      background: var(--bg-card);
      border: 1px solid var(--border);
      border-radius: var(--radius-lg);
      padding: 20px;
      position: relative;
      transition: all 0.2s ease;
      overflow: hidden;
    }

    .card:hover {
      background: var(--bg-card-hover);
      border-color: var(--border-strong);
      transform: translateY(-2px);
      box-shadow: var(--shadow-lg);
    }

    .card.active-border {
      border-color: rgba(43, 208, 157, 0.4);
      box-shadow: 0 0 20px rgba(43, 208, 157, 0.1);
    }

    .card-header {
      display: flex;
      justify-content: space-between;
      align-items: flex-start;
      margin-bottom: 16px;
    }

    .card-title-box {
      min-width: 0;
    }

    .card-alias {
      font-size: 15px;
      font-weight: 700;
      margin-bottom: 2px;
      display: flex;
      align-items: center;
      gap: 8px;
    }

    .card-email {
      font-size: 13px;
      color: var(--text-muted);
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .badge {
      font-size: 9px;
      font-weight: 800;
      padding: 2px 6px;
      border-radius: 4px;
      text-transform: uppercase;
      letter-spacing: 0.05em;
    }

    .badge.default {
      background: rgba(43, 208, 157, 0.1);
      color: var(--cyan);
      border: 1px solid rgba(43, 208, 157, 0.2);
    }

    .status-dot {
      width: 8px;
      height: 8px;
      border-radius: 50%;
      background: #333;
      display: inline-block;
    }
    .status-dot.active {
      background: var(--cyan);
      box-shadow: 0 0 8px var(--cyan);
    }

    /* Progress Section */
    .quota-section {
      display: flex;
      flex-direction: column;
      gap: 12px;
      margin-bottom: 20px;
    }

    .quota-item {
      display: flex;
      flex-direction: column;
      gap: 6px;
    }

    .quota-label-row {
      display: flex;
      justify-content: space-between;
      font-size: 12px;
    }

    .quota-name { font-weight: 600; color: var(--text-muted); }
    .quota-value { font-weight: 700; }

    .progress-track {
      height: 6px;
      background: rgba(255, 255, 255, 0.05);
      border-radius: 3px;
      overflow: hidden;
    }

    .progress-fill {
      height: 100%;
      border-radius: 3px;
      background: var(--blue);
      transition: width 0.3s ease;
    }

    .progress-fill.cyan { background: linear-gradient(90deg, #2bd09d, #34d399); }
    .progress-fill.purple { background: linear-gradient(90deg, #a855f7, #3b82f6); }
    .progress-fill.red { background: linear-gradient(90deg, #f87171, #ef4444); }

    /* Card Actions */
    .card-footer {
      display: flex;
      justify-content: space-between;
      align-items: center;
      padding-top: 16px;
      border-top: 1px solid var(--border);
    }

    .btn-group {
      display: flex;
      gap: 6px;
    }

    .mini-btn {
      padding: 6px 10px;
      background: var(--panel);
      border: 1px solid var(--border);
      border-radius: 6px;
      color: var(--text);
      font-size: 11px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s;
    }
    .mini-btn:hover { background: var(--border); }
    .mini-btn.danger { color: #fca5a5; }
    .mini-btn.danger:hover { background: rgba(239, 68, 68, 0.1); border-color: rgba(239, 68, 68, 0.2); }

    /* Utility Buttons */
    .btn {
      padding: 8px 14px;
      border-radius: var(--radius-md);
      font-size: 12px;
      font-weight: 600;
      cursor: pointer;
      transition: all 0.2s;
      border: 1px solid transparent;
      display: flex;
      align-items: center;
      gap: 6px;
      background: var(--panel);
      color: var(--text);
      white-space: nowrap;
    }

    .btn:hover { background: var(--border); }
    .btn:disabled { opacity: 0.5; cursor: not-allowed; }

    .btn.outline {
      background: transparent;
      border-color: var(--border-strong);
    }

    .btn.primary {
      background: rgba(255, 255, 255, 0.08);
      border-color: var(--border-strong);
    }

    .btn.blue { border-color: rgba(59, 130, 246, 0.3); color: #93c5fd; }
    .btn.red { border-color: rgba(239, 68, 68, 0.3); color: #fca5a5; }

    /* Dialogs */
    .overlay {
      position: fixed;
      inset: 0;
      background: rgba(0, 0, 0, 0.8);
      backdrop-filter: blur(8px);
      display: none;
      align-items: center;
      justify-content: center;
      z-index: 1000;
    }
    .overlay.show { display: flex; }

    .dialog {
      background: var(--bg-card);
      border: 1px solid var(--border-strong);
      border-radius: var(--radius-xl);
      padding: 24px;
      width: 480px;
      max-width: 90vw;
      box-shadow: var(--shadow-lg);
    }

    .dialog h3 { margin: 0 0 8px; font-size: 18px; }
    .dialog p { margin: 0 0 20px; color: var(--text-muted); font-size: 13px; line-height: 1.5; }

    .dialog input {
      width: 100%;
      background: var(--bg-deep);
      border: 1px solid var(--border);
      border-radius: var(--radius-md);
      padding: 12px;
      color: var(--text);
      font-size: 14px;
      margin-bottom: 12px;
      outline: none;
    }

    .dialog-actions {
      display: flex;
      justify-content: flex-end;
      gap: 12px;
      margin-top: 24px;
    }

    /* Toast */
    .toast {
      position: fixed;
      bottom: 24px;
      left: 24px;
      background: var(--bg-card);
      border: 1px solid var(--border-strong);
      padding: 12px 20px;
      border-radius: var(--radius-md);
      font-size: 13px;
      font-weight: 600;
      display: flex;
      align-items: center;
      gap: 12px;
      box-shadow: var(--shadow-lg);
      transform: translateY(100px);
      opacity: 0;
      transition: all 0.3s cubic-bezier(0.175, 0.885, 0.32, 1.275);
      z-index: 2000;
    }
    .toast.show { transform: translateY(0); opacity: 1; }
    .toast-dot { width: 8px; height: 8px; border-radius: 50%; background: var(--blue); }
    .toast.success .toast-dot { background: var(--cyan); }
    .toast.error .toast-dot { background: var(--red); }

    /* Guide View */
    .guide-view { padding-top: 10px; }
    .guide-card { background: var(--bg-card); border: 1px solid var(--border); border-radius: var(--radius-lg); padding: 24px; margin-bottom: 16px; }
    .guide-card h3 { margin: 0 0 16px; font-size: 18px; }
    .guide-card p, .guide-card li { color: var(--text-muted); font-size: 14px; line-height: 1.6; }
    .guide-card ol, .guide-card ul { padding-left: 20px; margin: 12px 0; }

    /* Hide tab specific actions */
    body[data-active-tab="codex"] .action-antigravity,
    body[data-active-tab="codex"] .action-claude,
    body[data-active-tab="antigravity"] .action-codex,
    body[data-active-tab="antigravity"] .action-claude,
    body[data-active-tab="claude"] .action-codex,
    body[data-active-tab="claude"] .action-antigravity {
      display: none !important;
    }

    .empty-state { padding: 80px 0; text-align: center; color: var(--text-muted); font-size: 14px; }
  </style>
</head>
<body data-active-tab="codex">
  <div class="app-container">
    <!-- Sidebar -->
    <aside class="sidebar">
      <div class="brand">
        <div class="brand-icon" style="background: linear-gradient(135deg, #3b82f6, #10b981);">
          <svg width="20" height="20" fill="#fff" viewBox="0 0 16 16">
            <path d="M1 2.5A1.5 1.5 0 0 1 2.5 1h11A1.5 1.5 0 0 1 15 2.5v11a1.5 1.5 0 0 1-1.5 1.5h-11A1.5 1.5 0 0 1 1 13.5v-11zM2.5 2a.5.5 0 0 0-.5.5v11a.5.5 0 0 0 .5.5h11a.5.5 0 0 0 .5-.5v-11a.5.5 0 0 0-.5-.5h-11z"/>
            <path d="M4 4h8v2H4V4zm0 3h8v2H4V7zm0 3h8v2H4v-2z"/>
          </svg>
        </div>
        <h1 style="background: linear-gradient(90deg, #3b82f6, #10b981); -webkit-background-clip: text; -webkit-text-fill-color: transparent;">LNP Manager</h1>
      </div>
      
      <div class="pool-manager-box">
        <div class="label">号池管理</div>
        <div id="poolStatusValue" class="value">活跃节点: 0</div>
      </div>
      
      <nav class="sidebar-nav">
        <div class="nav-group-label">功能导航</div>
        <div id="tabCodexBtn" class="nav-item active" onclick="switchTab('codex')">
          <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M8 1a.5.5 0 0 1 .5.5v11.793l3.146-3.147a.5.5 0 0 1 .708.708l-4 4a.5.5 0 0 1-.708 0l-4-4a.5.5 0 0 1 .708-.708L7.5 13.293V1.5A.5.5 0 0 1 8 1z"/></svg>
          CODEX (ChatGPT 账户)
        </div>
        <div id="tabAntigravityBtn" class="nav-item" onclick="switchTab('antigravity')">
          <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M8 16a6 6 0 0 0 6-6c0-1.657-1.343-3-3-3s-3 1.343-3 3 1.343 3 3 3 3-1.343 3-3a6 6 0 0 0-6-6 6 6 0 0 0-6 6c0 1.657 1.343 3 3 3s3-1.343 3-3-1.343-3-3-3-3 1.343-3 3a6 6 0 0 0 6 6z"/></svg>
          ANTIGRAVITY (谷歌账户)
        </div>
        <div id="tabClaudeBtn" class="nav-item" onclick="switchTab('claude')">
          <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M11 2a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3H5a3 3 0 0 1-3-3V5a3 3 0 0 1 3-3h6zM5 1a4 4 0 0 0-4 4v6a4 4 0 0 0 4 4h6a4 4 0 0 0 4-4V5a4 4 0 0 0-4-4H5z"/></svg>
          CLAUDE (Claude 账户)
        </div>
        <div id="toggleEmailMaskBtn" class="nav-item" onclick="toggleEmailMask()">
          <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M10.5 8a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0z"/><path d="M0 8s3-5.5 8-5.5S16 8 16 8s-3 5.5-8 5.5S0 8 0 8zm8 3.5a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7z"/></svg>
          显示完整邮箱
        </div>
        <div id="tabGuideBtn" class="nav-item" onclick="switchTab('guide')">
          <svg width="16" height="16" fill="currentColor" viewBox="0 0 16 16"><path d="M8 15A7 7 0 1 1 8 1a7 7 0 0 1 0 14zm0 1A8 8 0 1 0 8 0a8 8 0 0 0 0 16z"/><path d="M5.255 5.786a.237.237 0 0 0 .241.247h.825c.138 0 .248-.113.266-.25.09-.656.54-1.134 1.342-1.134.686 0 1.314.343 1.314 1.168 0 .635-.374.927-.965 1.371-.673.489-1.206 1.06-1.168 1.987l.003.217a.25.25 0 0 0 .25.246h.811a.25.25 0 0 0 .25-.25v-.105c0-.718.273-.927 1.01-1.486.609-.463 1.244-.977 1.244-2.056 0-1.511-1.276-2.241-2.673-2.241-1.267 0-2.655.59-2.75 2.286zm1.557 5.763c0 .533.425.927 1.01.927.609 0 1.028-.394 1.028-.927 0-.552-.42-.94-1.029-.94-.584 0-1.009.388-1.009.94z"/></svg>
          操作指南
        </div>
      </nav>
    </aside>

    <!-- Main -->
    <main class="main-content">
      <!-- Top Bar -->
      <header class="top-nav">
        <div class="top-menu">
          <div class="top-menu-item active">使用统计</div>
        </div>
        <div class="top-actions">
          <div id="status" style="font-size: 12px; color: var(--text-muted); font-weight: 600;">就绪</div>
          <div class="icon-btn" onclick="refreshAllAccounts(false)"><svg width="18" height="18" fill="currentColor" viewBox="0 0 16 16"><path fill-rule="evenodd" d="M8 3a5 5 0 1 0 4.546 2.914.5.5 0 0 1 .908-.417A6 6 0 1 1 8 2v1z"/><path d="M8 4.466V.534a.25.25 0 0 1 .41-.192l2.36 1.966c.12.1.12.284 0 .384L8.41 4.658A.25.25 0 0 1 8 4.466z"/></svg></div>
          <div id="toggleKeepaliveBtn" class="icon-btn" onclick="toggleKeepalive()"><svg width="18" height="18" fill="currentColor" viewBox="0 0 16 16"><path d="M11 5.5a.5.5 0 0 1 .5.5v5a.5.5 0 0 1-1 0V6a.5.5 0 0 1 .5-.5z"/><path d="M2 4.5A1.5 1.5 0 0 1 3.5 3h9A1.5 1.5 0 0 1 14 4.5V14a2 2 0 0 1-2 2H4a2 2 0 0 1-2-2V4.5zM3.5 4a.5.5 0 0 0-.5.5V14a1 1 0 0 0 1 1h8a1 1 0 0 0 1-1V4.5a.5.5 0 0 0-.5-.5h-9z"/></svg></div>
          <div class="icon-btn" onclick="shutdownPanel()"><svg width="18" height="18" fill="currentColor" viewBox="0 0 16 16"><path d="M7.5 1v7h1V1h-1z"/><path d="M3 8.812a4.999 4.999 0 0 1 2.578-4.375l-.485-.874A6 6 0 1 0 11 3.616l-.501.865A5 5 0 1 1 3 8.812z"/></svg></div>
        </div>
      </header>

      <!-- Dashboard Header -->
      <section class="header-section">
        <div class="header-text">
          <h2 id="viewTitle">号池管理</h2>
          <p id="viewDesc">管理并监控您的活跃账号池与配额。</p>
        </div>
        <div class="action-group">
          <button class="btn outline" onclick="refreshAllAccounts(false)">刷新额度</button>
          <button class="btn primary" onclick="refreshAllAccounts(true)">精准刷新</button>
          <div id="addCurrentAntigravityWrap" class="action-antigravity" style="display: none;">
            <button id="addCurrentAntigravityBtn" class="btn outline" onclick="addCurrentAntigravityAccount()">导入当前 Antigravity</button>
          </div>
          <div id="addCurrentClaudeWrap" class="action-claude" style="display: none;">
            <button id="addCurrentClaudeBtn" class="btn outline" onclick="addCurrentClaudeAccount()">导入当前 Claude</button>
          </div>
          <button class="btn primary action-antigravity" onclick="startAntigravityOAuth()">Google 登录导入</button>
          <button class="btn primary action-claude" onclick="startClaudeOAuth()">Claude 登录导入</button>
          <button class="btn outline action-antigravity" onclick="addAntigravityAccount()">手动添加 Antigravity</button>
          <button class="btn outline action-codex" onclick="addAccount()">添加 ChatGPT 账号</button>
          <div id="switchDefaultAccountWrap">
             <button id="switchDefaultAccountBtn" class="btn blue" onclick="switchDefaultAccount()">切换默认账号</button>
          </div>
          <button class="btn red" onclick="switchDefault()">切换默认环境</button>
        </div>
      </section>

      <!-- Summary Header -->
      <section id="summary" class="summary-bar">
        <!-- Dynamic Summary Items -->
      </section>

      <!-- Main Board -->
      <section class="scroll-area">
        <div id="dashboardView" class="view active">
          <div id="detachedAlert" class="empty-state" style="display:none; margin-bottom: 20px; padding: 20px; background: rgba(59, 130, 246, 0.05); border: 1px solid rgba(59, 130, 246, 0.1); border-radius: 12px; text-align: left;">
             <div style="font-weight: 700; color: #fff; margin-bottom: 4px;">未检测到已保存账号的登录态</div>
             <div style="font-size: 12px; color: var(--text-muted); margin-bottom: 12px;">您当前在 IDE 中登录的账号尚未保存到此管理面板。</div>
             <button class="btn blue" onclick="addAccount()" style="padding: 4px 12px;">保存当前账号</button>
          </div>
          <div id="boardContainer" class="grid"></div>
        </div>
        <div id="guideView" class="view" style="display:none">
          <div class="guide-view">
            <div class="guide-card">
              <h3>核心概念</h3>
              <p>本工具用于在多个 AI 账号间实现一键切换，并实时监控各账号间额度消耗。</p>
              <ul>
                <li><strong>本地备份</strong>：账号信息保存在 <code>~/.codex/LNP</code> 目录下。</li>
                <li><strong>自动同步</strong>：支持自动从 Antigravity 配置中检测账号。</li>
                <li><strong>额度预警</strong>：实时计算剩余配额。</li>
              </ul>
            </div>
            <div class="guide-card">
              <h3>操作说明</h3>
              <ol>
                <li><strong>导入账号</strong>：在 IDE 中登录账号，回到本页对应标签点击“导入”或“添加”按钮。</li>
                <li><strong>一键切换</strong>：点击账号卡片上的“切换”按钮。后台会自动维护登录凭据。</li>
                <li><strong>OAuth 登录</strong>：推荐使用 Google / Claude 的 OAuth 流程直接导入，获取长效 Token。</li>
                <li><strong>获取额度</strong>：优先点击“刷新额度”；仅在需要和官方后台严格对齐时使用“精准刷新”。</li>
                <li><strong>环境隔离</strong>：登录全新账号前，请点击“切换默认环境”清理当前环境，防止串号。</li>
                <li><strong>失效处理</strong>：若提示凭据失效，请切换至该账号，在原平台重新登录后再次点击“导入”覆盖保存。</li>
              </ol>
            </div>
          </div>
        </div>
      </section>
    </main>
  </div>

  <!-- Overlay/Dialog -->
  <div id="overlay" class="overlay">
    <div class="dialog">
      <h3 id="dialogTitle"></h3>
      <p id="dialogText"></p>
      <div id="dialogBody"></div>
      <div id="dialogActions" class="dialog-actions"></div>
    </div>
  </div>

  <!-- Toast -->
  <div id="toast" class="toast">
    <div class="toast-dot"></div>
    <span id="toastText">就绪</span>
  </div>
  <script>
    const summaryEl = document.getElementById("summary");
    const boardContainer = document.getElementById("boardContainer");
    const statusEl = document.getElementById("status");
    const toastEl = document.getElementById("toast");
    const toastTextEl = document.getElementById("toastText");
    const overlay = document.getElementById("overlay");
    const dialogTitle = document.getElementById("dialogTitle");
    const dialogText = document.getElementById("dialogText");
    const dialogBody = document.getElementById("dialogBody");
    const dialogActions = document.getElementById("dialogActions");
    const dashboardView = document.getElementById("dashboardView");
    const toggleEmailMaskBtn = document.getElementById("toggleEmailMaskBtn");
    const toggleKeepaliveBtn = document.getElementById("toggleKeepaliveBtn");
    const addCurrentAntigravityBtn = document.getElementById("addCurrentAntigravityBtn");
    const addCurrentAntigravityWrap = document.getElementById("addCurrentAntigravityWrap");
    const addCurrentClaudeBtn = document.getElementById("addCurrentClaudeBtn");
    const addCurrentClaudeWrap = document.getElementById("addCurrentClaudeWrap");
    const switchDefaultAccountBtn = document.getElementById("switchDefaultAccountBtn");
    const switchDefaultAccountWrap = document.getElementById("switchDefaultAccountWrap");
    const detachedAlert = document.getElementById("detachedAlert");
    let maskEmailsEnabled = false;
    let keepaliveEnabled = false;
    let currentTab = "codex";
    let lastStateData = null;

    function switchTab(tab) {
      currentTab = tab;
      document.body.setAttribute("data-active-tab", tab);
      
      // Sidebar highlighting
      document.querySelectorAll('.nav-item').forEach(el => el.classList.remove('active', 'active-antigravity', 'active-claude'));
      const activeNav = document.getElementById(`tab${tab.charAt(0).toUpperCase() + tab.slice(1)}Btn`);
      if (activeNav) {
        activeNav.classList.add('active');
        if (tab === 'antigravity') activeNav.classList.add('active-antigravity');
        if (tab === 'claude') activeNav.classList.add('active-claude');
      }

      // Views visibility
      const dashboardView = document.getElementById("dashboardView");
      const guideView = document.getElementById("guideView");
      
      if (tab === 'guide') {
        if (dashboardView) dashboardView.style.display = 'none';
        if (guideView) guideView.style.display = 'block';
        document.getElementById('viewTitle').textContent = '操作指南';
        document.getElementById('viewDesc').textContent = '了解如何更高效地管理您的 AI 账户。';
      } else {
        if (dashboardView) dashboardView.style.display = 'block';
        if (guideView) guideView.style.display = 'none';
        document.getElementById('viewTitle').textContent = 
          tab === 'antigravity' ? 'Antigravity (Google) 账号' : 
          tab === 'claude' ? 'Claude 账号' : 
          'Codex (ChatGPT) 账号';
        document.getElementById('viewDesc').textContent = '管理并监控您的活跃账号池与配额。';
        
        // Hide specific elements based on tab
        if (addCurrentAntigravityWrap) addCurrentAntigravityWrap.style.display = tab === 'antigravity' ? 'block' : 'none';
        if (addCurrentClaudeWrap) addCurrentClaudeWrap.style.display = tab === 'claude' ? 'block' : 'none';
      }

      // Re-render
      if (lastStateData) {
        renderSummary(lastStateData);
        renderCards(lastStateData);
      }
    }

    function appIconSvg(idSeed) {
      const gradientId = `cardIconGradient-${String(idSeed || "account").replace(/[^a-zA-Z0-9_-]/g, "_")}`;
      const accentId = `cardAccentGradient-${String(idSeed || "account").replace(/[^a-zA-Z0-9_-]/g, "_")}`;
      return `
      <svg viewBox="0 0 72 72" aria-hidden="true">
        <defs>
          <linearGradient id="${gradientId}" x1="10" y1="10" x2="62" y2="62" gradientUnits="userSpaceOnUse">
            <stop stop-color="#60a5fa"/>
            <stop offset=".5" stop-color="#3b82f6"/>
            <stop offset="1" stop-color="#2563eb"/>
          </linearGradient>
          <linearGradient id="${accentId}" x1="20" y1="20" x2="52" y2="52" gradientUnits="userSpaceOnUse">
            <stop stop-color="#34d399"/>
            <stop offset="1" stop-color="#10b981"/>
          </linearGradient>
        </defs>
        <ellipse cx="36" cy="42" rx="28" ry="22" fill="url(#${gradientId})" opacity="0.9"/>
        <ellipse cx="36" cy="38" rx="28" ry="22" fill="url(#${gradientId})"/>
        <path d="M 12 38 Q 24 34, 36 38 T 60 38" fill="none" stroke="#93c5fd" stroke-width="2" opacity="0.6"/>
        <path d="M 15 42 Q 27 39, 36 42 T 57 42" fill="none" stroke="#93c5fd" stroke-width="2" opacity="0.5"/>
        <circle cx="24" cy="40" r="3.5" fill="url(#${accentId})"/>
        <circle cx="36" cy="38" r="3.5" fill="url(#${accentId})"/>
        <circle cx="48" cy="40" r="3.5" fill="url(#${accentId})"/>
        <circle cx="30" cy="46" r="3" fill="#60a5fa" opacity="0.8"/>
        <circle cx="42" cy="46" r="3" fill="#60a5fa" opacity="0.8"/>
        <ellipse cx="36" cy="30" rx="28" ry="22" fill="none" stroke="#1e40af" stroke-width="2" opacity="0.3"/>
      </svg>
    `;
    }

    function sleep(ms) {
      return new Promise(resolve => setTimeout(resolve, ms));
    }

    let toastTimer = null;

    function toastType(message) {
      if (/失败|错误|failed|error/i.test(message)) return "error";
      if (/正在|中|loading|saving|switching|removing|shutting/i.test(message)) return "loading";
      return "success";
    }

    function showToast(message) {
      if (!toastEl || !toastTextEl) return;
      const type = toastType(message);
      toastTextEl.textContent = message;
      toastEl.className = `toast show ${type}`;
      if (toastTimer) clearTimeout(toastTimer);
      const delay = type === "loading" ? 2400 : 3400;
      toastTimer = setTimeout(() => {
        toastEl.classList.remove("show");
      }, delay);
    }

    function setStatus(message) {
      if (statusEl) {
        statusEl.textContent = message;
      }
      showToast(message);
    }

    function closeDialog() {
      overlay.classList.remove("show");
      dialogBody.innerHTML = "";
      dialogActions.innerHTML = "";
    }

    function openDialog({ title, text = "", body = null, actions = [] }) {
      dialogTitle.textContent = title;
      dialogText.textContent = text;
      dialogBody.innerHTML = "";
      dialogActions.innerHTML = "";
      if (body) dialogBody.appendChild(body);
      actions.forEach(action => {
        const button = document.createElement("button");
        button.className = `btn ${action.className || "soft"}`.trim();
        button.textContent = action.label;
        button.onclick = action.onClick;
        dialogActions.appendChild(button);
      });
      overlay.classList.add("show");
    }

    function maskEmail(email) {
      if (!email || !email.includes("@")) return email || "N/A";
      const [local, domain] = email.split("@");
      const keep = local.length <= 3 ? 1 : 3;
      return `${local.slice(0, keep)}**@${domain}`;
    }

    function displayEmail(email) {
      return maskEmailsEnabled ? maskEmail(email) : (email || "N/A");
    }

    function updateEmailMaskButton() {
      if (!toggleEmailMaskBtn) return;
      toggleEmailMaskBtn.textContent = maskEmailsEnabled ? "显示完整邮箱" : "隐藏账户邮箱";
      toggleEmailMaskBtn.classList.toggle("active", !maskEmailsEnabled);
    }

    function updateKeepaliveButton(settings = {}) {
      keepaliveEnabled = Boolean(settings.token_keepalive_enabled);
      if (!toggleKeepaliveBtn) return;
      toggleKeepaliveBtn.textContent = keepaliveEnabled ? "保活已开启" : "保活已关闭";
      toggleKeepaliveBtn.classList.toggle("active", keepaliveEnabled);
    }

    function updateIntegrationButtons(data) {
      const antigravity = (data.integrations && data.integrations.antigravity) || {};
      if (addCurrentAntigravityBtn) {
        const enabled = Boolean(antigravity.current_available);
        addCurrentAntigravityBtn.disabled = !enabled;
        addCurrentAntigravityBtn.textContent = enabled ? "导入当前 Antigravity" : "未检测到 Antigravity";
      }
      if (addCurrentAntigravityWrap) {
        addCurrentAntigravityWrap.dataset.tip = antigravity.current_available
          ? `从 Antigravity 当前登录态导入账号${antigravity.current_email ? `：${antigravity.current_email}` : ""}。`
          : `没有检测到可导入的 Antigravity 登录态。当前检查位置：${antigravity.state_db_path || antigravity.config_path || "N/A"}`;
      }
      if (switchDefaultAccountBtn) {
        const defaultAlias = data.settings && data.settings.default_account_alias;
        switchDefaultAccountBtn.disabled = !defaultAlias;
      }
      if (switchDefaultAccountWrap) {
        const defaultAlias = data.settings && data.settings.default_account_alias;
        switchDefaultAccountWrap.dataset.tip = defaultAlias
          ? `切换到默认账号：${defaultAlias}`
          : "还没有设置默认账号，先在某张账号卡片上点“设默认”。";
      }
    }

    function planSupportsFiveHour(plan) {
      const normalized = String(plan || "").trim().toLowerCase();
      return !["", "n/a", "unknown", "free"].includes(normalized);
    }

    function limitsMap(account) {
      const lookup = {};
      (account.usage_limits || []).forEach(limit => {
        lookup[limit.label] = limit;
      });
      return lookup;
    }

    function primaryLimit(account) {
      const lookup = limitsMap(account);
      const isAntigravity = (account.account_type || "chatgpt") === "antigravity";
      if (isAntigravity) {
        return lookup["Claude"] || lookup["Gemini Pro"] || lookup["Gemini Flash"] || lookup["Gemini"] || Object.values(lookup)[0] || null;
      }
      const preferred = account.is_member || planSupportsFiveHour(account.plan) ? "5h" : "Weekly";
      return lookup[preferred] || Object.values(lookup)[0] || null;
    }

    function summaryCard(label, value, colorClass = "") {
      const isProgress = String(value).includes("%");
      if (isProgress) {
        const percent = parseInt(value) || 0;
        return `
          <div class="summary-item">
            <div class="summary-label">${label}</div>
            <div class="summary-progress">
              <div class="summary-value ${colorClass}">${value}</div>
              <div class="summary-progress-track">
                <div class="summary-progress-fill" style="width: ${percent}%; background: ${percent > 50 ? 'var(--cyan)' : percent > 20 ? 'var(--purple)' : 'var(--red)'}"></div>
              </div>
            </div>
          </div>
        `;
      }
      return `
        <div class="summary-item">
          <div class="summary-label">${label}</div>
          <div class="summary-value ${colorClass}">${value || "N/A"}</div>
        </div>
      `;
    }

    function formatTime(isoStr) {
      if (!isoStr || isoStr === "N/A" || isoStr === "暂无") return isoStr;
      try {
        const d = new Date(isoStr);
        if (isNaN(d.getTime())) return isoStr;
        return d.toLocaleString("zh-CN", { hour12: false }).split('/').join('-');
      } catch (e) {
        return isoStr;
      }
    }

    function usageBlock(limit, plan) {
      const fallbackTitle = planSupportsFiveHour(plan) ? "5小时限额" : "周限额";
      const title = limit ? (limit.label === "5h" ? "5小时限额" : limit.label === "Weekly" ? "周限额" : limit.label) : fallbackTitle;
      const percent = limit ? Math.max(0, Math.min(100, Number(limit.left_percent || 0))) : 0;
      const resetAt = limit ? formatTime(limit.reset_at || "N/A") : "N/A";
      
      const colorClass = percent > 60 ? "cyan" : percent > 25 ? "purple" : "red";
      
      return `
        <div class="quota-item">
          <div class="quota-label-row">
            <span class="quota-name">${title}</span>
            <span class="quota-value">${percent.toFixed(0)}%</span>
          </div>
          <div class="progress-track">
            <div class="progress-fill ${colorClass}" style="width: ${percent}%"></div>
          </div>
          <div style="font-size: 10px; color: var(--text-muted); margin-top: 2px;">重置时间: ${resetAt}</div>
        </div>
      `;
    }

    function renderSummary(data) {
      lastStateData = data;
      if (currentTab === "guide") {
        summaryEl.innerHTML = "";
        return;
      }

      const isAntigravityTab = currentTab === "antigravity";
      const isClaudeTab = currentTab === "claude";
      const tabAccounts = data.accounts.filter(acc =>
        isAntigravityTab ? (acc.account_type || "chatgpt") === "antigravity" :
        isClaudeTab ? (acc.account_type || "chatgpt") === "claude" :
        (acc.account_type || "chatgpt") === "chatgpt"
      );

      const tabCurrent = tabAccounts.find(acc => acc.is_current || acc.is_active_provider)
        || tabAccounts.find(acc => acc.is_current)
        || tabAccounts[0]
        || {};
      
      const currentInfo = tabCurrent;
      const limit = primaryLimit({ ...tabCurrent, plan: currentInfo.plan || tabCurrent.plan });
      
      const antigravityFallbackLabel = (() => {
        const firstLimit = (tabCurrent.usage_limits || [])[0];
        return firstLimit ? `${firstLimit.label} 剩余` : "额度";
      })();
      
      const quotaLabel = limit
        ? `${limit.label} 剩余`
        : (isAntigravityTab ? antigravityFallbackLabel : (planSupportsFiveHour(currentInfo.plan || tabCurrent.plan) ? "5 小时额度" : "周限额"));
      
      const planDisplay = (() => {
        const p = String(currentInfo.plan || "N/A");
        if (p.toLowerCase() === "google") return "待刷新";
        return p.length > 10 ? p : p.toUpperCase();
      })();
      
      const quotaCount = tabAccounts.filter(account => {
        const accountLimit = primaryLimit(account);
        return accountLimit && Number(accountLimit.left_percent || 0) > 0;
      }).length;
      
      const currentType = (currentInfo.account_type === "antigravity" ? "谷歌账户" : currentInfo.account_type === "claude" ? "Claude 账户" : "OpenAI 账户") || "无";
      
      const claudeLimit = isAntigravityTab ? (tabCurrent.usage_limits || []).find(l => l.label === "Claude") : null;
      const gpt4oLimit = !isAntigravityTab ? (tabCurrent.usage_limits || []).find(l => l.label && l.label.includes("GPT-4o")) : null;
      
      const mainLimit = isAntigravityTab ? claudeLimit : gpt4oLimit;
      const mainLimitLabel = isAntigravityTab ? "Claude 剩余" : "GPT-4o 剩余";
      const resetTimeValue = mainLimit ? formatTime(mainLimit.reset_at || "暂无") : "暂无";

      summaryEl.innerHTML = [
        summaryCard("当前账户", currentInfo.alias || "无", "cyan"),
        summaryCard("账户类型", currentType),
        summaryCard("账户邮箱", currentInfo.email || "无"),
        summaryCard(mainLimitLabel, mainLimit ? `${Number(mainLimit.left_percent || 0).toFixed(0)}%` : "0%"),
        summaryCard("重置时间", resetTimeValue, "purple"),
        summaryCard("账户总数", String(tabAccounts.length))
      ].join("");

      // Update Sidebar Pool Manager Info
      const poolValueEl = document.getElementById("poolStatusValue");
      if (poolValueEl) {
        poolValueEl.textContent = `活跃节点: ${tabAccounts.length}`;
      }
    }

    function updateDetachedAlert(data) {
      if (!detachedAlert) return;
      const hasSavedCurrent = data.accounts.some(account => account.is_current);
      const hasActiveLogin = Boolean(data.current && data.current.email && data.current.email !== "N/A");
      detachedAlert.classList.toggle("show", hasActiveLogin && !hasSavedCurrent);
    }

    function renderCards(data) {
      if (currentTab === "guide") return;
      
      const isAntigravityTab = currentTab === "antigravity";
      const isClaudeTab = currentTab === "claude";
      const tabAccounts = data.accounts.filter(acc => 
        isAntigravityTab ? (acc.account_type || "chatgpt") === "antigravity" :
        isClaudeTab ? (acc.account_type || "chatgpt") === "claude" :
        (acc.account_type || "chatgpt") === "chatgpt"
      );

      if (!tabAccounts.length) {
        boardContainer.innerHTML = '<div class="empty-state">暂无对应类型的账号，请先添加或导入。</div>';
        return;
      }

      boardContainer.innerHTML = tabAccounts.map(account => {
        const limit = primaryLimit(account);
        const aliasArg = encodeAlias(account.alias);
        const isAntigravity = (account.account_type || "chatgpt") === "antigravity";
        const isClaude = (account.account_type || "chatgpt") === "claude";
        const isCurrent = account.is_current || account.is_active_provider;
        
        const planName = account.plan || (isAntigravity ? "Google" : isClaude ? "Claude" : "OpenAI");
        const planDisplay = planName.length > 12 ? planName : planName.toUpperCase();

        return `
          <article class="card ${isCurrent ? "active-border" : ""}">
            <div class="card-header">
              <div class="card-title-box">
                <div class="card-alias">
                  <span class="status-dot ${isCurrent ? "active" : ""}"></span>
                  ${account.alias}
                  ${account.is_default ? `<span class="badge default">默认</span>` : ""}
                </div>
                <div class="card-email" title="${account.email}">${displayEmail(account.email)}</div>
              </div>
              <div class="badge" style="background: rgba(43, 208, 157, 0.1); color: var(--cyan); border: 1px solid rgba(43, 208, 157, 0.2);">
                ${planDisplay}
              </div>
            </div>
            
            <div class="quota-section">
              ${isAntigravity && account.usage_limits && account.usage_limits.length > 0 
                  ? account.usage_limits.map(l => usageBlock(l, account.plan)).join("") 
                  : usageBlock(limit, account.plan)}
            </div>

            <div class="card-footer">
              <div style="font-size: 11px; font-weight: 700; color: var(--text-muted);">
                ${isAntigravity ? "ANTIGRAVITY" : isClaude ? "CLAUDE" : "CODEX"}
              </div>
              <div class="btn-group">
                <button class="mini-btn" onclick='setDefaultAccount(${aliasArg})'>设为默认</button>
                <button class="mini-btn" onclick='refreshAccount(${aliasArg})'>刷新</button>
                ${isAntigravity 
                   ? `<button class="mini-btn" style="color: var(--cyan);" onclick='switchAntigravityAccount(${aliasArg})'>切换环境</button>` 
                   : isClaude
                   ? `<button class="mini-btn" style="color: var(--cyan);" onclick='switchClaudeAccount(${aliasArg})'>切换账号</button>`
                   : `<button class="mini-btn" style="color: var(--cyan);" onclick='switchAccount(${aliasArg})'>切换账号</button>`}
                <button class="mini-btn danger" onclick='removeAccount(${aliasArg})'>删除</button>
              </div>
            </div>
          </article>
        `;
      }).join("");
    }

    async function request(path, method = "GET", payload = null) {
      const response = await fetch(path, {
        method,
        cache: "no-store",
        headers: { "Content-Type": "application/json" },
        body: payload ? JSON.stringify(payload) : null
      });
      const text = await response.text();
      let data = {};
      try {
        data = text ? JSON.parse(text) : {};
      } catch (error) {
        throw new Error(text ? `服务返回了非 JSON 内容：${text.slice(0, 120)}` : "服务没有返回 JSON 内容");
      }
      if (!response.ok || data.ok === false) {
        throw new Error(data.error || "请求失败");
      }
      return data;
    }

    async function loadState(message = "已加载", notify = true) {
      const data = await request("/api/state");
      updateEmailMaskButton();
      updateKeepaliveButton(data.settings || {});
      updateIntegrationButtons(data);
      updateDetachedAlert(data);
      renderSummary(data);
      renderCards(data);
      if (notify) {
        setStatus(`${message} · 当前共 ${data.accounts.length} 个账号`);
      }
      return data;
    }

    async function toggleEmailMask() {
      maskEmailsEnabled = !maskEmailsEnabled;
      try {
        const data = await request("/api/state");
        updateEmailMaskButton();
        updateKeepaliveButton(data.settings || {});
        renderSummary(data);
        renderCards(data);
        setStatus(maskEmailsEnabled ? "已隐藏账户邮箱" : "已显示完整邮箱");
      } catch (error) {
        setStatus(`切换邮箱显示失败：${error.message}`);
      }
    }

    async function toggleKeepalive() {
      const target = !keepaliveEnabled;
      try {
        const result = await request("/api/settings/token-keepalive", "POST", { enabled: target });
        keepaliveEnabled = Boolean(result.settings && result.settings.token_keepalive_enabled);
        updateKeepaliveButton(result.settings || {});
        await loadState("已更新页面", false);
        setStatus(keepaliveEnabled ? "已开启保活刷新" : "已关闭保活刷新");
      } catch (error) {
        setStatus(`切换保活刷新失败：${error.message}`);
      }
    }

    function refreshWarningText(precise) {
      return precise
        ? "精准刷新会逐个账号直连官网接口获取最新额度，数据更实时，但速度更慢，也更容易触发官网限制。请不要频繁点击。"
        : "刷新全部会同步全部账号的额度视图，速度更快，适合日常查看。请不要频繁点击，以免可能触发官网限制。";
    }

    function buildRiskTip(precise) {
      const wrap = document.createElement("div");
      wrap.className = "dialog-tip";
      wrap.innerHTML = `
        <strong>${precise ? "精准刷新风险提示" : "刷新全部风险提示"}</strong>
        <ul>
          <li>不要频繁刷新，以免可能触发官网限制。</li>
          <li>${precise ? "精准刷新会逐个账号直连官网接口，数据更实时，但耗时更长。" : "刷新全部会先同步当前状态，再更新全部账号视图，速度更快。"}</li>
          <li>建议只在数据明显过期、切换账号后或需要核对最新额度时使用。</li>
        </ul>
      `;
      return wrap;
    }

    function buildDialogHero(precise) {
      const wrap = document.createElement("div");
      wrap.className = "dialog-hero";
      wrap.innerHTML = `
        <strong>${precise ? "将执行精准刷新" : "将执行普通刷新"}</strong>
        <span>${precise ? "精准刷新会逐个账号调用官网接口，数据更准，但更慢，也更容易触发限制。" : "普通刷新会先同步当前状态，再统一更新全部账户，速度更快。"}<br>如果只是日常查看，优先使用普通刷新。</span>
      `;
      return wrap;
    }

    function encodeAlias(alias) {
      return JSON.stringify(String(alias ?? ""));
    }

    async function refreshSingleAccount(alias, precise) {
      try {
        setStatus(`${precise ? "正在精准刷新" : "正在刷新"}：${alias}`);
        const state = await request("/api/state");
        const current = state.accounts.find(item => item.is_current);
        const endpoint = !precise && current && String(current.alias) === String(alias)
          ? "/api/refresh"
          : "/api/refresh-precise";
        if (endpoint === "/api/refresh") {
          await request(endpoint, "POST");
        } else {
          await request(endpoint, "POST", { alias });
        }
        await loadState("已更新页面", false);
        setStatus(`${precise ? "精准刷新" : "刷新"}完成：${alias}`);
      } catch (error) {
        setStatus(`${precise ? "精准刷新" : "刷新"}失败：${alias} / ${error.message}`);
      }
    }

    function refreshAccount(alias) {
      return refreshSingleAccount(alias, false);
    }

    function refreshAccountPrecise(alias) {
      return refreshSingleAccount(alias, true);
    }

    function refreshAllAccounts(precise = false) {
      const body = document.createElement("div");
      body.appendChild(buildDialogHero(precise));
      body.appendChild(buildRiskTip(precise));
      openDialog({
        title: precise ? "确认精准刷新全部账户" : "确认刷新全部账户",
        text: refreshWarningText(precise),
        body,
        actions: [
          { label: "先取消", onClick: closeDialog },
          {
            label: precise ? "确认精准刷新" : "确认刷新全部",
            className: "blue",
            onClick: async () => {
              closeDialog();
              try {
                setStatus(precise ? "正在精准刷新全部账户..." : "正在刷新全部账户...");
                const result = precise
                  ? await request("/api/refresh-all-precise", "POST")
                  : await request("/api/refresh-all", "POST");
                await loadState("已更新页面", false);
                const total = Number(result.total || 0);
                const refreshed = Number(result.refreshed || 0);
                const failed = Number(result.failed || 0);
                const suffix = total ? `：成功 ${refreshed}/${total}${failed ? `，失败 ${failed}` : ""}` : "";
                setStatus(`${precise ? "精准刷新" : "刷新"}全部账户完成${suffix}`);
              } catch (error) {
                setStatus(`${precise ? "精准刷新" : "刷新"}全部账户失败：${error.message}`);
              }
            }
          }
        ]
      });
    }

    function addAccount() {
      const input = document.createElement("input");
      input.placeholder = "例如：work / gmail / h10";
      openDialog({
        title: "添加当前 ChatGPT 账号",
        text: "输入一个易识别的别名；如果别名已存在，系统会用当前登录信息覆盖更新。",
        body: input,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "确认添加",
            className: "blue",
            onClick: async () => {
              const alias = input.value.trim();
              if (!alias) {
                input.focus();
                return;
              }
              closeDialog();
              try {
                setStatus("正在保存当前账号...");
                await request("/api/add", "POST", { alias });
                setStatus(`已保存 ${alias}，正在刷新页面...`);
                try {
                  await loadState("已更新页面", false);
                  setStatus(`已保存 ${alias}`);
                } catch (error) {
                  setStatus(`已保存 ${alias}，但页面刷新失败：${error.message}`);
                }
              } catch (error) {
                setStatus(`保存失败：${error.message}`);
              }
            }
          }
        ]
      });
      setTimeout(() => input.focus(), 20);
    }

    function addAntigravityAccount() {
      const form = document.createElement("div");
      form.innerHTML = `
        <input id="antigravity-alias" placeholder="别名，例如：google-work" style="margin-bottom: 10px;">
        <input id="antigravity-email" placeholder="Google 邮箱" style="margin-bottom: 10px;">
        <input id="antigravity-refresh-token" placeholder="Refresh Token" style="margin-bottom: 10px;">
        <input id="antigravity-project-id" placeholder="Project ID (可选)" style="margin-bottom: 10px;">
      `;
      
      const tip = document.createElement("div");
      tip.className = "dialog-tip";
      tip.innerHTML = `
        <strong>如何获取 Refresh Token？</strong>
        <ul>
          <li>1. 访问 Google OAuth Playground 或使用 opencode auth login</li>
          <li>2. 授权后从响应中获取 refresh_token</li>
          <li>3. Project ID 可在 Google Cloud Console 中查看（可选）</li>
        </ul>
      `;
      
      const container = document.createElement("div");
      container.appendChild(form);
      container.appendChild(tip);
      
      openDialog({
        title: "添加 Antigravity (Google) 账号",
        text: "添加 Google 账号以访问 Claude 和 Gemini 模型。",
        body: container,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "确认添加",
            className: "blue",
            onClick: async () => {
              const alias = document.getElementById("antigravity-alias").value.trim();
              const email = document.getElementById("antigravity-email").value.trim();
              const refresh_token = document.getElementById("antigravity-refresh-token").value.trim();
              const project_id = document.getElementById("antigravity-project-id").value.trim();
              
              if (!alias || !email || !refresh_token) {
                setStatus("请填写必填项：别名、邮箱和 Refresh Token");
                return;
              }
              
              closeDialog();
              try {
                setStatus("正在保存 Antigravity 账号...");
                await request("/api/add-antigravity", "POST", { 
                  alias, 
                  email, 
                  refresh_token,
                  project_id: project_id || null
                });
                setStatus(`已保存 Antigravity 账号 ${alias}，正在刷新页面...`);
                try {
                  await loadState("已更新页面", false);
                  setStatus(`已保存 Antigravity 账号 ${alias}`);
                } catch (error) {
                  setStatus(`已保存 ${alias}，但页面刷新失败：${error.message}`);
                }
              } catch (error) {
                setStatus(`保存 Antigravity 账号失败：${error.message}`);
              }
            }
          }
        ]
      });
      setTimeout(() => document.getElementById("antigravity-alias").focus(), 20);
    }

    function removeAccount(alias) {
      openDialog({
        title: "删除账号",
        text: `确认删除账号 ${alias} 吗？这会移除本地保存的认证备份。`,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "确认删除",
            className: "red",
            onClick: async () => {
              closeDialog();
              try {
                setStatus(`正在删除 ${alias}...`);
                await request("/api/remove", "POST", { alias });
                await loadState("已更新页面", false);
                setStatus(`已删除 ${alias}`);
              } catch (error) {
                setStatus(`删除失败：${error.message}`);
              }
            }
          }
        ]
      });
    }

    async function switchAccount(alias) {
      try {
        setStatus(`正在切换到 ${alias}...`);
        await request("/api/switch", "POST", { alias });
        await loadState("已更新页面", false);
        setStatus(`已切换到 ${alias}`);
        setTimeout(() => window.location.reload(), 900);
      } catch (error) {
        setStatus(`切换失败：${error.message}`);
      }
    }

    async function switchAntigravityAccount(alias) {
      try {
        setStatus(`正在切换 Antigravity 账号到 ${alias}...`);
        await request("/api/switch-antigravity", "POST", { alias });
        await loadState("已更新页面", false);
        setStatus(`已切换 Antigravity 账号到 ${alias}`);
      } catch (error) {
        setStatus(`切换 Antigravity 账号失败：${error.message}`);
      }
    }

    async function switchClaudeAccount(alias) {
      try {
        setStatus(`正在切换 Claude 账号到 ${alias}...`);
        await request("/api/switch-claude", "POST", { alias });
        await loadState("已更新页面", false);
        setStatus(`已切换 Claude 账号到 ${alias}`);
        setTimeout(() => window.location.reload(), 900);
      } catch (error) {
        setStatus(`切换 Claude 账号失败：${error.message}`);
      }
    }

    async function setDefaultAccount(alias) {
      try {
        setStatus(`正在将 ${alias} 设为默认账号...`);
        await request("/api/default-account", "POST", { alias });
        await loadState("已更新页面", false);
        setStatus(`已将 ${alias} 设为默认账号`);
      } catch (error) {
        setStatus(`设置默认账号失败：${error.message}`);
      }
    }

    async function switchDefaultAccount() {
      try {
        setStatus("正在切换到默认账号...");
        await request("/api/switch-default-account", "POST");
        await loadState("已更新页面", false);
        setStatus("已切换到默认账号");
        setTimeout(() => window.location.reload(), 900);
      } catch (error) {
        setStatus(`切换默认账号失败：${error.message}`);
      }
    }

    async function addCurrentAntigravityAccount() {
      const input = document.createElement("input");
      input.placeholder = "例如：ag-work / ag-personal";
      openDialog({
        title: "添加当前 Antigravity 账号",
        text: "自动检测 ~/.config/opencode/antigravity-accounts.json 中的当前账号并添加。",
        body: input,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "确认添加",
            className: "blue",
            onClick: async () => {
              const alias = input.value.trim();
              if (!alias) {
                input.focus();
                return;
              }
              closeDialog();
              try {
                setStatus("正在添加当前 Antigravity 账号...");
                await request("/api/add-current-antigravity", "POST", { alias });
                setStatus(`已保存 Antigravity 账号 ${alias}，正在刷新页面...`);
                try {
                  await loadState("已更新页面", false);
                  setStatus(`已保存 Antigravity 账号 ${alias}`);
                } catch (error) {
                  setStatus(`已保存 ${alias}，但页面刷新失败：${error.message}`);
                }
              } catch (error) {
                setStatus(`添加 Antigravity 账号失败：${error.message}`);
              }
            }
          }
        ]
      });
      setTimeout(() => input.focus(), 20);
    }

    async function addCurrentClaudeAccount() {
      const input = document.createElement("input");
      input.placeholder = "别名，例如：claude-work / claude-personal";
      openDialog({
        title: "导入当前 Claude",
        text: "提取本地正在使用的 Claude 账号配置并加入管理池。请设置一个易记的别名：",
        body: input,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "导入",
            className: "blue",
            onClick: async () => {
              const alias = input.value.trim();
              if (!alias) {
                input.focus();
                return;
              }
              closeDialog();
              try {
                setStatus("正在提取并导入 Claude 账号...");
                const resp = await request("/api/add-current-claude", "POST", { alias });
                await loadState("已更新页面", false);
                setStatus(`已成功导入当前 Claude 账号为 ${alias} (${resp.email})`);
              } catch (error) {
                setStatus(`导入失败：${error.message}`);
              }
            }
          }
        ]
      });
      setTimeout(() => input.focus(), 20);
    }

    function startAntigravityOAuth() {
      const input = document.createElement("input");
      input.placeholder = "别名，例如：ag-work / ag-personal";
      openDialog({
        title: "Google 登录导入 Antigravity 账号",
        text: "将生成 Google 授权链接。你可以复制并在浏览器打开，登录后将跳转的网址或 code 填回此处。",
        body: input,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "生成授权链接",
            className: "blue",
            onClick: async () => {
              const alias = input.value.trim();
              if (!alias) {
                input.focus();
                return;
              }
              closeDialog();
              try {
                setStatus("正在生成 Google 授权链接...");
                const resp = await request("/api/start-antigravity-oauth", "POST", { alias });
                if (resp.auth_url) {
                  const linkDiv = document.createElement("div");
                  linkDiv.style.marginBottom = "15px";
                  
                  const link = document.createElement("a");
                  link.href = resp.auth_url;
                  link.target = "_blank";
                  link.innerText = "👉 点击这里 或 复制本链接在浏览器中打开";
                  link.style.display = "block";
                  link.style.wordBreak = "break-all";
                  link.style.color = "var(--cyan)";
                  link.style.fontWeight = "bold";
                  
                  const codeInput = document.createElement("input");
                  codeInput.placeholder = "请在此粘贴授权后跳转的完整 URL 或 code 参数";
                  codeInput.style.width = "100%";
                  
                  linkDiv.appendChild(link);
                  
                  const wrap = document.createElement("div");
                  wrap.appendChild(linkDiv);
                  wrap.appendChild(codeInput);
                  
                  openDialog({
                    title: "完成 Google 授权",
                    text: "请在新窗口中完成授权。授权后页面可能显示“无法访问此网站”，请复制地址栏中的完整 URL 粘贴到下方：",
                    body: wrap,
                    actions: [
                      { label: "取消", onClick: closeDialog },
                      {
                        label: "确认授权",
                        className: "blue",
                        onClick: async () => {
                          const codeText = codeInput.value.trim();
                          if (!codeText) {
                            codeInput.focus();
                            return;
                          }
                          closeDialog();
                          setStatus("正在换取长效 Token...");
                          try {
                            await request("/api/finish-antigravity-oauth", "POST", {
                                alias: alias,
                                code_text: codeText
                            });
                            await loadState("已更新页面", false);
                            setStatus(`已成功导入 Antigravity 账号 ${alias}`);
                          } catch (e) {
                            setStatus(`授权失败: ${e.message}`);
                          }
                        }
                      }
                    ]
                  });
                  setTimeout(() => codeInput.focus(), 20);
                }
              } catch (error) {
                setStatus(`启动 Google 授权失败：${error.message}`);
              }
            }
          }
        ]
      });
      setTimeout(() => input.focus(), 20);
    }

    function startClaudeOAuth() {
      const input = document.createElement("input");
      input.placeholder = "别名，例如：claude-work / claude-personal";
      openDialog({
        title: "Claude 登录导入账号",
        text: "将生成 Claude 授权链接。你可以复制并在浏览器打开，登录后将跳转的网址或 code 填回此处。",
        body: input,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "生成授权链接",
            className: "blue",
            onClick: async () => {
              const alias = input.value.trim();
              if (!alias) {
                input.focus();
                return;
              }
              closeDialog();
              try {
                setStatus("正在生成 Claude 授权链接...");
                const resp = await request("/api/start-claude-oauth", "POST", { alias });
                if (resp.auth_url) {
                  const linkDiv = document.createElement("div");
                  linkDiv.style.marginBottom = "15px";
                  
                  const link = document.createElement("a");
                  link.href = resp.auth_url;
                  link.target = "_blank";
                  link.innerText = "👉 点击这里 或 复制本链接在浏览器中打开";
                  link.style.display = "block";
                  link.style.wordBreak = "break-all";
                  link.style.color = "var(--cyan)";
                  link.style.fontWeight = "bold";
                  
                  const codeInput = document.createElement("input");
                  codeInput.placeholder = "请在此粘贴授权后跳转的完整 URL 或 code 参数";
                  codeInput.style.width = "100%";
                  
                  linkDiv.appendChild(link);
                  
                  const wrap = document.createElement("div");
                  wrap.appendChild(linkDiv);
                  wrap.appendChild(codeInput);
                  
                  openDialog({
                    title: "完成 Claude 授权",
                    text: "请在新窗口中完成授权。授权后页面可能显示“无法访问此网站”或者直接跳转回 claude.com，请复制地址栏中的完整 URL 粘贴到下方：",
                    body: wrap,
                    actions: [
                      { label: "取消", onClick: closeDialog },
                      {
                        label: "确认授权",
                        className: "blue",
                        onClick: async () => {
                          const codeText = codeInput.value.trim();
                          if (!codeText) {
                            codeInput.focus();
                            return;
                          }
                          closeDialog();
                          setStatus("正在换取长效 Token...");
                          try {
                            await request("/api/finish-claude-oauth", "POST", {
                                alias: alias,
                                code_text: codeText
                            });
                            await loadState("已更新页面", false);
                            setStatus(`已成功导入 Claude 账号 ${alias}`);
                          } catch (e) {
                            setStatus(`授权失败: ${e.message}`);
                          }
                        }
                      }
                    ]
                  });
                  setTimeout(() => codeInput.focus(), 20);
                }
              } catch (error) {
                setStatus(`启动 Claude 授权失败：${error.message}`);
              }
            }
          }
        ]
      });
      setTimeout(() => input.focus(), 20);
    }

    function switchDefault() {
      openDialog({
        title: "切换默认环境",
        text: `确认清除当前 ${currentTab === "antigravity" ? "Antigravity" : currentTab === "claude" ? "Claude" : "Codex"} 的默认干净环境吗？切换后可以重新登录新账号。`,
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "确认切换",
            className: "red",
            onClick: async () => {
              closeDialog();
              try {
                setStatus("正在切换到默认环境...");
                await request(`/api/default-${currentTab}`, "POST");
                await loadState("已更新页面", false);
                setStatus("默认环境已就绪");
              } catch (error) {
                setStatus(`切换失败：${error.message}`);
              }
            }
          }
        ]
      });
    }

    function shutdownPanel() {
      openDialog({
        title: "关闭服务",
        text: "确认关闭当前本地页面服务吗？关闭后本页面将不可继续操作。",
        actions: [
          { label: "取消", onClick: closeDialog },
          {
            label: "确认关闭",
            className: "red",
            onClick: async () => {
              closeDialog();
              setStatus("正在关闭服务...");
              try {
                await request("/api/shutdown", "POST");
              } catch (error) {
              }
              setStatus("服务已停止，可以关闭当前页面。");
              setTimeout(() => window.close(), 900);
            }
          }
        ]
      });
    }

    loadState().catch(error => setStatus(`加载失败：${error.message}`));
  </script>
</body>
</html>
"""


class DashboardState:
    def __init__(self, service: CodexService | None = None):
        self.service = service or CodexService()

    @staticmethod
    def _fallback_limits(account):
        limits = []
        reset_map = {}
        for part in str(account.get("reset_at") or "").split(" / "):
            if ":" not in part:
                continue
            label, value = part.split(":", 1)
            reset_map[label.strip()] = value.strip()
        for part in str(account.get("usage_left") or "").split(" / "):
            if ":" not in part:
                continue
            label, value = part.split(":", 1)
            try:
                left_percent = float(value.strip().replace("%", ""))
            except Exception:
                continue
            limits.append(
                {
                    "label": label.strip(),
                    "left_percent": left_percent,
                    "reset_at": reset_map.get(label.strip(), "N/A"),
                }
            )
        return limits

    def snapshot(self):
        snapshot = self.service.build_dashboard_snapshot(include_live_current_snapshot=True)
        for item in snapshot.get("accounts", []):
            item["usage_limits"] = item.get("usage_limits") or self._fallback_limits(item)
        return snapshot


def _json_response(handler, status, payload):
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    handler.send_response(status)
    handler.send_header("Content-Type", "application/json; charset=utf-8")
    handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
    handler.send_header("Pragma", "no-cache")
    handler.send_header("Expires", "0")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


def _html_response(handler):
    body = HTML.encode("utf-8")
    handler.send_response(HTTPStatus.OK)
    handler.send_header("Content-Type", "text/html; charset=utf-8")
    handler.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
    handler.send_header("Pragma", "no-cache")
    handler.send_header("Expires", "0")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)


_oauth_sessions = {}


def _make_handler(app, server_ref):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, _format, *_args):
            return

        def do_GET(self):
            try:
                if self.path in ("/", "/index.html"):
                    _html_response(self)
                    return
                if self.path == "/api/state":
                    _json_response(self, HTTPStatus.OK, app.snapshot())
                    return
                # OAuth 回调处理
                if self.path.startswith("/oauth2callback"):
                    parsed = urllib.parse.urlparse(self.path)
                    params = urllib.parse.parse_qs(parsed.query)
                    code = params.get("code", [None])[0]
                    alias = params.get("state", [""])[0]  # 用 state 参数传递 alias
                    if code:
                        try:
                            port = self.server.server_address[1]
                            redirect_uri = f"http://127.0.0.1:{port}/oauth2callback"
                            code_verifier = _oauth_sessions.pop(alias, None)
                            result = app.service.exchange_antigravity_auth_code(code, redirect_uri, alias, code_verifier)
                            email = result.get("email", "")
                            saved_alias = result.get("alias", alias)
                            html = f"""<html><body style="font-family:system-ui;text-align:center;padding:60px;background:#1a1a2e;color:#e0e0e0">
                            <h1 style="color:#4ade80">✅ 授权成功</h1>
                            <p>已保存账号 <strong>{saved_alias}</strong> ({email})</p>
                            <p style="color:#888">可关闭此页面，回到管理面板刷新。</p>
                            <script>setTimeout(()=>window.close(),3000)</script>
                            </body></html>"""
                            self.send_response(200)
                            self.send_header("Content-Type", "text/html; charset=utf-8")
                            self.end_headers()
                            self.wfile.write(html.encode("utf-8"))
                        except Exception as exc:
                            html = f"""<html><body style="font-family:system-ui;text-align:center;padding:60px;background:#1a1a2e;color:#e0e0e0">
                            <h1 style="color:#f87171">❌ 授权失败</h1>
                            <p>{str(exc)}</p>
                            </body></html>"""
                            self.send_response(400)
                            self.send_header("Content-Type", "text/html; charset=utf-8")
                            self.end_headers()
                            self.wfile.write(html.encode("utf-8"))
                    else:
                        err_msg = params.get("error", ["unknown"])[0]
                        html = f"""<html><body style="font-family:system-ui;text-align:center;padding:60px;background:#1a1a2e;color:#e0e0e0">
                        <h1 style="color:#f87171">❌ 授权取消</h1><p>{err_msg}</p>
                        </body></html>"""
                        self.send_response(400)
                        self.send_header("Content-Type", "text/html; charset=utf-8")
                        self.end_headers()
                        self.wfile.write(html.encode("utf-8"))
                    return
                _json_response(self, HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})
            except Exception as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0") or 0)
            raw = self.rfile.read(length) if length else b"{}"
            try:
                payload = json.loads(raw.decode("utf-8") or "{}")
            except Exception:
                payload = {}

            try:
                if self.path == "/api/refresh":
                    app.service.refresh_current_account_usage_snapshot(wait_seconds=1.0, retries=1)
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/refresh-all":
                    result = app.service.refresh_all_accounts_local_snapshot(wait_seconds=1.0, retries=1)
                    _json_response(self, HTTPStatus.OK, result)
                    return
                if self.path == "/api/refresh-precise":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias:
                        raise ValueError("Alias is required")
                    
                    # 检查账号类型
                    account_type = app.service.get_account_type(alias)
                    if account_type == "antigravity":
                        snapshot = app.service.refresh_antigravity_account_usage(alias)
                    else:
                        snapshot = app.service.refresh_precise_usage_for_alias(alias)
                    
                    _json_response(self, HTTPStatus.OK, {"ok": True, "snapshot": snapshot})
                    return
                if self.path == "/api/refresh-all-precise":
                    result = app.service.refresh_all_accounts_precise(throttle_seconds=1.0)
                    _json_response(self, HTTPStatus.OK, result)
                    return
                if self.path == "/api/settings/token-keepalive":
                    enabled = bool(payload.get("enabled"))
                    settings = app.service.set_token_keepalive_enabled(enabled)
                    _json_response(self, HTTPStatus.OK, {"ok": True, "settings": settings})
                    return
                if self.path == "/api/add":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias or not app.service.add_account(alias):
                        raise ValueError("Add account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/add-antigravity":
                    alias = str(payload.get("alias") or "").strip()
                    email = str(payload.get("email") or "").strip()
                    refresh_token = str(payload.get("refresh_token") or "").strip()
                    project_id = str(payload.get("project_id") or "").strip() or None
                    if not alias or not email or not refresh_token:
                        raise ValueError("Alias, email and refresh_token are required")
                    if not app.service.add_antigravity_account(alias, email, refresh_token, project_id):
                        raise ValueError("Add Antigravity account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/start-antigravity-oauth":
                    alias = str(payload.get("alias") or "").strip()
                    redirect_uri = "http://127.0.0.1:8085/callback"
                    scopes = " ".join([
                        "https://www.googleapis.com/auth/cloud-platform",
                        "https://www.googleapis.com/auth/userinfo.email",
                        "https://www.googleapis.com/auth/userinfo.profile",
                        "https://www.googleapis.com/auth/cclog",
                        "https://www.googleapis.com/auth/experimentsandconfigs"
                    ])
                    import os, base64, hashlib
                    code_verifier = base64.urlsafe_b64encode(os.urandom(32)).decode('utf-8').rstrip('=')
                    code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode('utf-8')).digest()).decode('utf-8').rstrip('=')
                    _oauth_sessions[alias] = code_verifier
                    
                    params = urllib.parse.urlencode({
                        "response_type": "code",
                        "client_id": app.service.ANTIGRAVITY_CLIENT_ID,
                        "redirect_uri": redirect_uri,
                        "scope": scopes,
                        "access_type": "offline",
                        "prompt": "consent",
                        "state": alias,
                        "code_challenge": code_challenge,
                        "code_challenge_method": "S256",
                        "include_granted_scopes": "true",
                    })
                    auth_url = f"https://accounts.google.com/o/oauth2/v2/auth?{params}"
                    _json_response(self, HTTPStatus.OK, {"ok": True, "auth_url": auth_url})
                    return
                if self.path == "/api/finish-antigravity-oauth":
                    alias = str(payload.get("alias") or "").strip()
                    code_text = str(payload.get("code_text") or "").strip()
                    if not alias or not code_text:
                        raise ValueError("Alias and code_text are required")
                    
                    if "code=" in code_text:
                        parsed = urllib.parse.urlparse(code_text)
                        query = urllib.parse.parse_qs(parsed.query)
                        if "code" in query:
                            code_text = query["code"][0]
                            
                    code_verifier = _oauth_sessions.pop(alias, None)
                    redirect_uri = "http://127.0.0.1:8085/callback"
                    
                    app.service.exchange_antigravity_auth_code(code_text, redirect_uri, alias, code_verifier)
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/start-claude-oauth":
                    alias = str(payload.get("alias") or "").strip()
                    redirect_uri = "https://platform.claude.com/oauth/code/callback"
                    scopes = "org:create_api_key user:profile user:inference user:sessions:claude_code user:mcp_servers user:file_upload"
                    import os, base64, hashlib
                    code_verifier = base64.urlsafe_b64encode(os.urandom(32)).decode('utf-8').rstrip('=')
                    code_challenge = base64.urlsafe_b64encode(hashlib.sha256(code_verifier.encode('utf-8')).digest()).decode('utf-8').rstrip('=')
                    _oauth_sessions[alias] = code_verifier
                    
                    encoded_redirect_uri = urllib.parse.quote(redirect_uri, safe='')
                    encoded_scope = urllib.parse.quote(scopes, safe='').replace("%20", "+")
                    client_id = app.service.CLAUDE_CLIENT_ID
                    
                    auth_url = f"https://claude.ai/oauth/authorize?code=true&client_id={client_id}&response_type=code&redirect_uri={encoded_redirect_uri}&scope={encoded_scope}&code_challenge={code_challenge}&code_challenge_method=S256&state={alias}"
                    _json_response(self, HTTPStatus.OK, {"ok": True, "auth_url": auth_url})
                    return
                if self.path == "/api/finish-claude-oauth":
                    alias = str(payload.get("alias") or "").strip()
                    code_text = str(payload.get("code_text") or "").strip()
                    if not alias or not code_text:
                        raise ValueError("Alias and code_text are required")
                    
                    if "code=" in code_text:
                        parsed = urllib.parse.urlparse(code_text)
                        query = urllib.parse.parse_qs(parsed.query)
                        if "code" in query:
                            code_text = query["code"][0]
                            
                    code_verifier = _oauth_sessions.pop(alias, None)
                    redirect_uri = "https://platform.claude.com/oauth/code/callback"
                    
                    app.service.exchange_claude_auth_code(code_text, redirect_uri, alias, code_verifier)
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/add-current-claude":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias:
                        raise ValueError("Alias is required")
                    res = app.service.add_current_claude_account(alias)
                    _json_response(self, HTTPStatus.OK, res)
                    return
                if self.path == "/api/switch-claude":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias:
                        raise ValueError("Alias is required")
                    success = app.service.switch_claude_account(alias)
                    _json_response(self, HTTPStatus.OK, {"ok": success})
                    return
                    alias = str(payload.get("alias") or "").strip()
                    if not alias:
                        raise ValueError("Alias is required")
                    if not app.service.add_current_antigravity_account(alias):
                        raise ValueError("Add current Antigravity account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/switch-antigravity":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias or not app.service.switch_antigravity_account(alias):
                        raise ValueError("Switch Antigravity account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/default-account":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias:
                        raise ValueError("Alias is required")
                    settings = app.service.set_default_account(alias)
                    _json_response(self, HTTPStatus.OK, {"ok": True, "settings": settings})
                    return
                if self.path == "/api/switch-default-account":
                    if not app.service.switch_to_default_account():
                        raise ValueError("Switch default account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/remove":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias or not app.service.remove_account(alias):
                        raise ValueError("Remove account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/switch":
                    alias = str(payload.get("alias") or "").strip()
                    if not alias or not app.service.switch_account(alias):
                        raise ValueError("Switch account failed")
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/default-codex":
                    app.service.switch_to_default_codex()
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/default-antigravity":
                    app.service.switch_to_default_antigravity()
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/default-claude":
                    app.service.switch_to_default_claude()
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    return
                if self.path == "/api/shutdown":
                    _json_response(self, HTTPStatus.OK, {"ok": True})
                    threading.Thread(target=server_ref.shutdown, daemon=True).start()
                    return
                _json_response(self, HTTPStatus.NOT_FOUND, {"ok": False, "error": "Not found"})
            except Exception as exc:
                _json_response(self, HTTPStatus.BAD_REQUEST, {"ok": False, "error": str(exc)})

    return Handler


def _open_browser(url: str) -> None:
    try:
        if webbrowser.open(url, new=1):
            return
    except Exception:
        pass

    try:
        if os.name == "nt":
            subprocess.Popen(["cmd", "/c", "start", "", url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            return
        opener = "open" if platform.system() == "Darwin" else "xdg-open"
        subprocess.Popen([opener, url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception:
        pass


def launch_dashboard() -> None:
    app = DashboardState()
    # 从环境变量读取端口，默认使用 0（自动分配）
    port = int(os.environ.get("WYL_CODEX_PORT", "0"))
    server = ThreadingHTTPServer(("0.0.0.0" if port else "127.0.0.1", port), None)
    server.RequestHandlerClass = _make_handler(app, server)
    url = f"http://127.0.0.1:{server.server_port}/"
    threading.Timer(0.35, lambda: _open_browser(url)).start()
    print(f"Launching web UI at {url}")
    print("Press Ctrl+C to stop the local server.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
