from __future__ import annotations
import json
from pathlib import Path
from typing import Any

import pandas as pd


DASHBOARD_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>Synthetic Banking System Dashboard</title>
  <style>
    :root { --bg: #f3f7fb; --line: #e5edf7; --text: #11213a; --muted: #60708d; --primary: #2563eb; --primary-soft: #dfeafc; --success: #14b27d; --success-soft: #d9f7ee; --warning: #f59e0b; --warning-soft: #fff1cf; --danger: #ef4444; --danger-soft: #fee4e4; --purple: #7c3aed; --purple-soft: #ece7ff; --shadow: 0 14px 34px rgba(15, 23, 42, 0.08); --radius: 18px; }
    * { box-sizing: border-box; }
    html { scroll-behavior: smooth; }
    body { margin: 0; font-family: Inter, "Segoe UI", Arial, sans-serif; background: #f8fafc; color: var(--text); letter-spacing: -0.01em; }
    .app-shell { display: grid; grid-template-columns: 280px minmax(0, 1fr); min-height: 100vh; }
    .sidebar { position: sticky; top: 0; height: 100vh; background: rgba(255,255,255,0.92); border-right: 1px solid var(--line); padding: 22px 18px; }
    .sidebar-header { display: flex; align-items: center; gap: 12px; margin-bottom: 28px; padding: 6px 4px; }
    .brand-mark { width: 40px; height: 40px; border-radius: 12px; background: linear-gradient(135deg, var(--primary), #60a5fa); display: grid; place-items: center; color: white; font-size: 0.82rem; font-weight: 800; }
    .brand-name { font-size: 0.8rem; line-height: 1.3; font-weight: 700; }
    .sidebar-nav { display: grid; gap: 8px; }
    .nav-link { display: block; padding: 10px 12px; border-radius: 12px; text-decoration: none; color: var(--muted); font-weight: 600; font-size: 0.92rem; background: transparent; border: 1px solid transparent; }
    .nav-link.active { background: var(--primary-soft); color: var(--primary); border-color: rgba(37,99,235,0.08); }
    .main-panel { padding: 22px 28px 40px; }
    .topbar { background: rgba(255,255,255,0.9); border: 1px solid rgba(226,232,240,0.9); border-radius: 18px; padding: 14px 18px; display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 22px; }
    .topbar-search { display: flex; align-items: center; gap: 12px; flex: 1; min-width: 0; }
    .search-label { font-size: 0.76rem; color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; }
    .search-box { flex: 1; border: 1px solid var(--line); background: #f8fafc; border-radius: 10px; padding: 11px 14px; color: var(--muted); font-size: 0.82rem; }
    .topbar-actions { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
    .topbar-pill { display: inline-flex; align-items: center; justify-content: center; padding: 8px 10px; border-radius: 999px; background: #f8fafc; border: 1px solid var(--line); font-size: 0.75rem; color: var(--muted); font-weight: 700; }
    .topbar-pill.success { background: var(--success-soft); color: #116c4d; border-color: rgba(20,178,125,0.16); }
    .ghost-button { border: 1px solid var(--line); background: #fff; border-radius: 10px; padding: 8px 12px; font-size: 0.8rem; font-weight: 700; color: var(--text); }
    .profile-pill { width: 34px; height: 34px; border-radius: 50%; background: linear-gradient(135deg, #e2e8f0, #cbd5e1); display: grid; place-items: center; font-weight: 800; color: var(--text); }
    .page-header { display: flex; align-items: center; justify-content: space-between; gap: 16px; margin-bottom: 22px; }
    .page-header h1 { margin: 0; font-size: clamp(2rem, 2.8vw, 2.6rem); letter-spacing: -0.05em; }
    .header-status { display: inline-flex; align-items: center; gap: 8px; border-radius: 999px; background: var(--success-soft); color: #116c4d; border: 1px solid rgba(20,178,125,0.14); padding: 9px 12px; font-weight: 700; }
    .status-dot { display: inline-block; width: 8px; height: 8px; border-radius: 50%; background: var(--success); box-shadow: 0 0 0 6px rgba(20,178,125,0.1); }
    .workspace-grid { display: grid; grid-template-columns: 0.9fr 1.8fr; gap: 18px; margin-bottom: 22px; }
    .pipeline-panel .pipeline-list { display: flex; flex-wrap: wrap; gap: 10px; }
    .pipeline-list span { display: inline-flex; align-items: center; justify-content: center; padding: 8px 10px; background: var(--success-soft); color: #116c4d; border: 1px solid rgba(20,178,125,0.14); border-radius: 10px; font-size: 0.78rem; font-weight: 700; }
    .panel { background: rgba(255,255,255,0.95); border: 1px solid rgba(226,232,240,0.9); border-radius: 18px; box-shadow: 0 8px 20px rgba(15, 23, 42, 0.03); padding: 20px; }
    .table-panel { margin-top: 22px; }
    .page { max-width: 1440px; margin: 0 auto; padding: 28px 16px 40px; }
    .brand { display: flex; align-items: center; gap: 14px; min-width: 0; }
    .brand-badge { width: 42px; height: 42px; border-radius: 14px; background: linear-gradient(135deg, var(--primary), #60a5fa); display: grid; place-items: center; color: white; font-weight: 800; box-shadow: 0 10px 18px rgba(37, 99, 235, 0.2); }
    .brand-text strong { display: block; font-size: 1.08rem; letter-spacing: 0.02em; }
    .brand-text small { color: var(--muted); font-size: 0.79rem; }
    .nav { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; justify-content: center; }
    .nav-item { color: var(--muted); background: #f8fafc; border: 1px solid var(--line); border-radius: 999px; padding: 7px 12px; font-size: 0.77rem; font-weight: 600; }
    .nav-item.active { background: var(--primary-soft); color: var(--primary); border-color: rgba(37,99,235,0.18); }
    .status-pill { display: inline-flex; align-items: center; gap: 8px; border-radius: 999px; padding: 8px 14px; background: var(--success-soft); color: #116c4d; font-size: 0.78rem; font-weight: 700; border: 1px solid rgba(20,178,125,0.18); }
    .status-pill::before { content: ""; width: 8px; height: 8px; border-radius: 50%; background: var(--success); box-shadow: 0 0 0 6px rgba(20,178,125,0.1); }
    .hero { display: grid; grid-template-columns: 1.5fr 1fr; gap: 18px; margin-bottom: 22px; }
    .hero-card, .panel, .metric-card { background: rgba(255,255,255,0.9); border: 1px solid rgba(226,232,240,0.9); border-radius: var(--radius); box-shadow: var(--shadow); }
    .hero-card { padding: 26px 24px; position: relative; overflow: hidden; background: linear-gradient(135deg, rgba(255,255,255,0.92), rgba(236,245,255,0.9)); }
    .hero-card::after { content: ""; position: absolute; inset: auto -80px -80px auto; width: 220px; height: 220px; background: radial-gradient(circle, rgba(96,165,250,0.32), rgba(96,165,250,0)); pointer-events: none; }
    .eyebrow { display: inline-flex; align-items: center; gap: 8px; padding: 7px 11px; border-radius: 999px; font-size: 0.72rem; text-transform: uppercase; letter-spacing: 0.08em; background: var(--primary-soft); color: var(--primary); font-weight: 700; margin-bottom: 16px; }
    h1 { margin: 0 0 12px; font-size: clamp(2rem, 3vw, 2.9rem); line-height: 1.08; letter-spacing: -0.05em; }
    .hero-copy { margin: 0; max-width: 620px; color: var(--muted); line-height: 1.6; font-size: 0.98rem; }
    .hero-micro { margin-top: 18px; display: flex; flex-wrap: wrap; gap: 10px; }
    .chip { background: rgba(255,255,255,0.8); border: 1px solid var(--line); color: var(--text); border-radius: 999px; padding: 8px 11px; font-size: 0.76rem; font-weight: 600; }
    .panel { padding: 20px; }
    .mini-grid { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 12px; margin-top: 18px; }
    .mini-stat { background: #f8fafc; border: 1px solid var(--line); border-radius: 14px; padding: 12px; }
    .mini-stat .label { margin: 0 0 6px; color: var(--muted); font-size: 0.75rem; font-weight: 600; }
    .mini-stat .value { margin: 0; font-size: 1.1rem; font-weight: 800; }
    .metrics { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 16px; margin-bottom: 22px; }
    .metric-card { padding: 18px 18px 16px; position: relative; overflow: hidden; }
    .metric-card::before { content: ""; position: absolute; inset: 0 auto auto 0; width: 100%; height: 4px; background: linear-gradient(90deg, var(--primary), rgba(96,165,250,0.3)); }
    .metric-card:nth-child(2)::before { background: linear-gradient(90deg, var(--success), rgba(20,178,125,0.2)); }
    .metric-card:nth-child(3)::before { background: linear-gradient(90deg, var(--warning), rgba(245,158,11,0.2)); }
    .metric-card:nth-child(4)::before { background: linear-gradient(90deg, var(--purple), rgba(124,58,237,0.2)); }
    .metric-top { display: flex; justify-content: space-between; align-items: center; margin-bottom: 10px; color: var(--muted); font-size: 0.78rem; font-weight: 700; text-transform: uppercase; letter-spacing: 0.06em; }
    .metric-value { font-size: clamp(1.6rem, 2vw, 2.3rem); font-weight: 800; letter-spacing: -0.04em; margin: 0; }
    .metric-meta { margin-top: 10px; display: flex; align-items: center; justify-content: space-between; gap: 10px; font-size: 0.78rem; color: var(--muted); }
    .delta { padding: 5px 8px; border-radius: 999px; font-weight: 700; font-size: 0.72rem; }
    .delta.up { background: var(--success-soft); color: #11815d; }
    .delta.warning { background: var(--warning-soft); color: #b56c00; }
    .delta.danger { background: var(--danger-soft); color: #b42318; }
    .content-grid { display: grid; grid-template-columns: 1.4fr 0.9fr; gap: 18px; margin-bottom: 22px; }
    .architecture-grid { display: grid; grid-template-columns: 1.45fr 0.95fr; gap: 18px; margin-bottom: 22px; }
    .architecture-panel { padding: 20px 20px 18px; }
    .architecture-flow { display: grid; gap: 12px; }
    .arch-layer { background: linear-gradient(180deg, rgba(37,99,235,0.08), rgba(255,255,255,0.9)); border: 1px solid rgba(37,99,235,0.12); color: var(--text); border-radius: 14px; padding: 12px 14px; text-align: center; font-weight: 800; letter-spacing: -0.02em; }
    .arch-branch { display: grid; gap: 10px; }
    .arch-node { background: rgba(255,255,255,0.9); border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px; text-align: center; font-weight: 700; }
    .arch-subgrid { display: grid; grid-template-columns: repeat(5, minmax(0, 1fr)); gap: 8px; }
    .arch-subgrid .arch-node { padding: 10px 8px; font-size: 0.74rem; line-height: 1.3; }
    .arch-pair { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 10px; }
    .arch-pair .arch-node { background: rgba(20,178,125,0.06); border-color: rgba(20,178,125,0.2); }
    .roadmap-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
    .roadmap-list li { display: grid; grid-template-columns: 28px 1fr; gap: 10px; align-items: start; background: #f8fafc; border: 1px solid var(--line); border-radius: 12px; padding: 10px 12px; }
    .roadmap-list .phase-no { width: 28px; height: 28px; border-radius: 50%; background: var(--primary-soft); color: var(--primary); display: grid; place-items: center; font-size: 0.7rem; font-weight: 800; }
    .roadmap-list strong { display: block; margin-bottom: 2px; }
    .roadmap-list span { color: var(--muted); font-size: 0.79rem; line-height: 1.5; }
    .panel-header { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-bottom: 18px; }
    .panel-header h2 { margin: 0; font-size: 1.05rem; letter-spacing: -0.02em; }
    .tiny-label { font-size: 0.72rem; color: var(--muted); background: #f8fafc; border: 1px solid var(--line); border-radius: 999px; padding: 6px 9px; font-weight: 700; }
    .chart-shell { height: 290px; position: relative; }
    .chart-shell.small { height: 220px; }
    .list-stack { display: grid; gap: 12px; }
    .watch-item { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 12px 14px; border: 1px solid var(--line); background: linear-gradient(180deg, #fff, #f8fafc); border-radius: 14px; }
    .watch-name { display: flex; flex-direction: column; gap: 4px; }
    .watch-name strong { font-size: 0.95rem; }
    .watch-name span { color: var(--muted); font-size: 0.74rem; }
    .badge { display: inline-flex; align-items: center; justify-content: center; min-width: 62px; padding: 7px 10px; border-radius: 999px; font-size: 0.72rem; font-weight: 700; }
    .badge.blue { background: var(--primary-soft); color: var(--primary); }
    .badge.green { background: var(--success-soft); color: #0d7f5c; }
    .badge.amber { background: var(--warning-soft); color: #a16400; }
    .badge.red { background: var(--danger-soft); color: #b42318; }
    .bottom-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
    .issues-box { list-style: none; padding: 0; margin: 0; display: grid; gap: 10px; }
    .issues-box li { display: flex; align-items: center; justify-content: space-between; gap: 14px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; background: #f8fafc; font-size: 0.85rem; color: var(--muted); }
    .issues-box strong { color: var(--text); font-size: 0.88rem; }
    .table-wrap { overflow: hidden; border-radius: 14px; border: 1px solid var(--line); }
    table { width: 100%; border-collapse: collapse; background: #fff; }
    th, td { text-align: left; padding: 12px 14px; border-bottom: 1px solid var(--line); }
    th { background: #f8fafc; color: var(--muted); font-size: 0.74rem; letter-spacing: 0.06em; text-transform: uppercase; font-weight: 700; }
    td { font-size: 0.88rem; color: var(--text); }
    .page-section { display: none; }
    .page-section.active { display: block; }
    .sidebar-nav { display: grid; gap: 8px; }
    .nav-link { width: 100%; text-align: left; display: block; padding: 10px 12px; border-radius: 12px; text-decoration: none; color: var(--muted); font-weight: 600; font-size: 0.92rem; background: transparent; border: 1px solid transparent; cursor: pointer; }
    .nav-link.active { background: var(--primary-soft); color: var(--primary); border-color: rgba(37,99,235,0.08); }
    .filter-grid { display: flex; flex-wrap: wrap; gap: 10px; margin-top: 10px; }
    .filter-pill { display: inline-flex; align-items: center; justify-content: center; border: 1px solid var(--line); background: #f8fafc; border-radius: 999px; padding: 8px 12px; font-size: 0.75rem; color: var(--muted); font-weight: 700; }
    .compact-filter { margin-top: 0; }
    .two-panel-grid { display: grid; grid-template-columns: 1.4fr 0.8fr; gap: 18px; margin: 22px 0; }
    .timeline-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
    .timeline-list li { display: grid; grid-template-columns: 70px 1fr; gap: 12px; align-items: center; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; background: #f8fafc; font-size: 0.82rem; }
    .timeline-time { font-weight: 700; color: var(--primary); }
    .drift-slider-wrap { display: grid; gap: 12px; margin: 10px 0 18px; }
    .drift-slider-wrap label { font-size: 0.8rem; color: var(--muted); font-weight: 700; }
    #drift-slider { width: 100%; accent-color: var(--primary); }
    .drift-meter { display: flex; align-items: center; justify-content: space-between; font-size: 0.75rem; color: var(--muted); }
    .drift-grid { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 12px; }
    .mini-card { background: #f8fafc; border: 1px solid var(--line); border-radius: 14px; padding: 12px 14px; display: grid; gap: 6px; }
    .mini-card span { font-size: 0.72rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.06em; font-weight: 700; }
    .mini-card strong { font-size: 1.05rem; }
    .sankey-panel { min-height: 220px; display: flex; align-items: center; justify-content: center; gap: 12px; }
    .sankey-node { display: inline-flex; align-items: center; justify-content: center; min-width: 82px; padding: 12px 16px; border-radius: 12px; font-weight: 700; }
    .sankey-node.blue { background: rgba(37,99,235,0.1); color: var(--primary); }
    .sankey-node.teal { background: rgba(20,178,125,0.12); color: #0f7f5d; }
    .sankey-node.gold { background: rgba(245,158,11,0.12); color: #a36400; }
    .sankey-arrow { font-size: 1.4rem; color: var(--muted); }
    .network-graph { position: relative; height: 320px; border: 1px solid var(--line); border-radius: 18px; background: linear-gradient(180deg, #f8fafc, white); overflow: hidden; }
    .network-graph::before, .network-graph::after { content: ""; position: absolute; border: 1px dashed rgba(148,163,184,0.4); border-radius: 50%; }
    .network-graph::before { width: 230px; height: 230px; left: 50%; top: 50%; transform: translate(-50%, -50%); }
    .network-graph::after { width: 120px; height: 120px; left: 50%; top: 50%; transform: translate(-50%, -50%); }
    .node { position: absolute; display: inline-flex; align-items: center; justify-content: center; width: 92px; height: 92px; border-radius: 50%; font-size: 0.72rem; font-weight: 700; border: 1px solid rgba(148,163,184,0.3); background: white; box-shadow: 0 10px 18px rgba(15, 23, 42, 0.05); }
    .node.account { left: 20%; top: 16%; }
    .node.device { left: 46%; top: 22%; }
    .node.ip { left: 68%; top: 44%; }
    .node.company { left: 34%; top: 60%; }
    .node.beneficiary { left: 58%; top: 64%; }
    .investigation-panel { display: grid; gap: 12px; }
    .info-row { display: flex; justify-content: space-between; align-items: center; gap: 12px; padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; background: #f8fafc; }
    .info-row span { color: var(--muted); font-size: 0.8rem; }
    .pattern-list { list-style: none; margin: 0; padding: 0; display: grid; gap: 10px; }
    .pattern-list li { padding: 10px 12px; border: 1px solid var(--line); border-radius: 12px; background: #f8fafc; font-size: 0.82rem; }
    .heatmap-box { min-height: 200px; background: linear-gradient(90deg, rgba(37,99,235,0.05), rgba(20,178,125,0.08), rgba(245,158,11,0.08)); border: 1px solid var(--line); border-radius: 18px; display: grid; place-items: center; color: var(--muted); font-weight: 700; }
    .scenario-flow { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; padding: 18px; border: 1px solid var(--line); background: #f8fafc; border-radius: 14px; color: var(--text); font-weight: 700; }
    .score-ring { width: 180px; height: 180px; border-radius: 50%; background: conic-gradient(var(--primary) 0 98.6%, #e2e8f0 0 100%); margin: 18px auto; display: grid; place-items: center; color: var(--text); font-size: 2rem; font-weight: 800; }
    .score-ring::before { content: ""; width: 120px; height: 120px; background: white; border-radius: 50%; position: absolute; }
    .score-ring { position: relative; }
    .score-ring { line-height: 180px; }
    .score-ring::before { content: ""; position: absolute; inset: 30px; border-radius: 50%; background: white; }
    .score-ring span { position: relative; z-index: 1; }
    .report-grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 12px; }
    .report-card { border: 1px solid var(--line); background: #f8fafc; border-radius: 14px; padding: 18px 14px; font-weight: 700; }
    @media (max-width: 1100px) { .app-shell { grid-template-columns: 1fr; } .sidebar { position: static; height: auto; border-right: none; border-bottom: 1px solid var(--line); } .workspace-grid { grid-template-columns: 1fr; } .metrics { grid-template-columns: repeat(2, minmax(0, 1fr)); } .content-grid { grid-template-columns: 1fr; } .bottom-grid { grid-template-columns: 1fr; } }
    @media (max-width: 700px) { .main-panel { padding: 16px 14px 30px; } .topbar { flex-direction: column; align-items: stretch; } .topbar-search { flex-direction: column; align-items: stretch; } .topbar-actions { justify-content: space-between; } .metrics { grid-template-columns: 1fr; } .page-header { flex-direction: column; align-items: flex-start; } .sidebar-nav { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
  </style>
</head>
<body>
  <div class="app-shell">
<aside class="sidebar" aria-label="Sidebar navigation">
  <div class="sidebar-header">
    <div class="brand-mark">SBS</div>
    <div class="brand-name">Synthetic Banking System</div>
  </div>
  <nav class="sidebar-nav">
    <button class="nav-link active" data-page="overview">Overview</button>
    <button class="nav-link" data-page="transactions">Transactions</button>
    <button class="nav-link" data-page="drift">Concept Drift</button>
    <button class="nav-link" data-page="networks">Networks</button>
    <button class="nav-link" data-page="population">Population</button>
    <button class="nav-link" data-page="behavior">Behavior</button>
    <button class="nav-link" data-page="scenarios">Scenarios</button>
    <button class="nav-link" data-page="validation">Validation</button>
    <button class="nav-link" data-page="reports">Reports</button>
  </nav>
</aside>

<main class="main-panel">
  <header class="topbar">
    <div class="topbar-search">
      <span class="search-label">Search</span>
      <div class="search-box">Search datasets, entities, scenarios</div>
    </div>
    <div class="topbar-actions">
      <span class="topbar-pill">Simulation: 2026-Q3</span>
      <span class="topbar-pill success">Status: Completed</span>
      <button class="ghost-button">Export</button>
      <button class="ghost-button">Notifications</button>
      <div class="profile-pill">AK</div>
    </div>
  </header>

  <section class="page-header">
    <div>
      <div class="eyebrow">Executive summary</div>
      <h1>Synthetic Banking System</h1>
    </div>
    <div class="header-status">
      <span class="status-dot"></span>
      System healthy
    </div>
  </section>

  <section id="overview" class="page-section active">
    <section class="metrics" id="metric-grid"></section>

    <div class="workspace-grid">
      <div class="panel pipeline-panel">
        <div class="panel-header">
          <h2>Simulation pipeline</h2>
          <span class="tiny-label">Validated</span>
        </div>
        <div class="pipeline-list">
          <span>✓ Customers</span>
          <span>✓ Accounts</span>
          <span>✓ Companies</span>
          <span>✓ Transactions</span>
          <span>✓ Scenarios</span>
          <span>✓ Drift</span>
          <span>✓ Validation</span>
        </div>
      </div>

      <div class="panel activity-panel">
        <div class="panel-header">
          <h2>Transaction activity</h2>
          <span class="tiny-label">January – December</span>
        </div>
        <div class="chart-shell"><canvas id="transactionTimeChart"></canvas></div>
      </div>
    </div>

    <section class="content-grid">
      <div class="panel">
        <div class="panel-header"><h2>Scenario count by type</h2><span class="tiny-label">Behavioral triggers</span></div>
        <div class="chart-shell"><canvas id="scenarioChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Watchlist</h2><span class="tiny-label" id="issue-count-badge">0 issues</span></div>
        <div class="list-stack" id="watchlist"></div>
      </div>
    </section>

    <section class="bottom-grid">
      <div class="panel">
        <div class="panel-header"><h2>Transaction composition</h2><span class="tiny-label">Channel mix</span></div>
        <div class="chart-shell small"><canvas id="txTypeChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Risk mix</h2><span class="tiny-label">Percent of activity</span></div>
        <div class="chart-shell small"><canvas id="ratioChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Validation notes</h2><span class="tiny-label">Operational checks</span></div>
        <ul class="issues-box" id="issues-box"></ul>
      </div>
    </section>

    <section class="table-panel panel">
      <div class="panel-header">
        <h2>Population overview</h2>
        <span class="tiny-label">Entity profile</span>
      </div>
      <div class="table-wrap"><table><thead><tr><th>Entity</th><th>Count</th><th>Status</th></tr></thead><tbody id="entity-table-body"></tbody></table></div>
    </section>
  </section>

  <section id="transactions" class="page-section">
    <div class="panel">
      <div class="panel-header">
        <h2>Transactions</h2>
        <span class="tiny-label">Filters</span>
      </div>
      <div class="filter-grid">
        <span class="filter-pill">Date Range</span>
        <span class="filter-pill">Country</span>
        <span class="filter-pill">Amount</span>
        <span class="filter-pill">Transaction Type</span>
        <span class="filter-pill">Channel</span>
        <span class="filter-pill">Customer Type</span>
        <span class="filter-pill">Scenario Type</span>
      </div>
    </div>

    <div class="content-grid two-panel-grid">
      <div class="panel">
        <div class="panel-header"><h2>Daily volume</h2><span class="tiny-label">Line chart</span></div>
        <div class="chart-shell"><canvas id="dailyVolumeChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Amount distribution</h2><span class="tiny-label">Box plot</span></div>
        <div class="chart-shell small"><canvas id="amountBoxChart"></canvas></div>
      </div>
    </div>

    <div class="bottom-grid">
      <div class="panel">
        <div class="panel-header"><h2>Transaction types</h2><span class="tiny-label">UPI / IMPS / NEFT / RTGS / ATM / CARD / WIRE</span></div>
        <div class="chart-shell small"><canvas id="typeMixChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Domestic vs international</h2><span class="tiny-label">Share</span></div>
        <div class="chart-shell small"><canvas id="domesticChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Transaction timeline</h2><span class="tiny-label">Drawer preview</span></div>
        <ul class="timeline-list">
          <li><span class="timeline-time">09:12</span><span>Login</span></li>
          <li><span class="timeline-time">09:15</span><span>Beneficiary added</span></li>
          <li><span class="timeline-time">09:16</span><span>Transfer</span></li>
          <li><span class="timeline-time">09:20</span><span>Logout</span></li>
        </ul>
      </div>
    </div>

    <div class="panel table-panel">
      <div class="panel-header"><h2>Professional transaction table</h2><span class="tiny-label">Latest activity</span></div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr><th>TX ID</th><th>Sender</th><th>Receiver</th><th>Amount</th><th>Type</th><th>Channel</th><th>Country</th><th>Timestamp</th></tr>
          </thead>
          <tbody>
            <tr><td>TX-10482</td><td>ACC-8701</td><td>ACC-9912</td><td>₹42,400</td><td>UPI</td><td>Mobile</td><td>IN</td><td>2026-06-18 09:14</td></tr>
            <tr><td>TX-10483</td><td>ACC-1834</td><td>ACC-5560</td><td>₹98,200</td><td>IMPS</td><td>Internet</td><td>SG</td><td>2026-06-18 09:16</td></tr>
            <tr><td>TX-10484</td><td>ACC-1162</td><td>ACC-4477</td><td>₹315,600</td><td>WIRE</td><td>Branch</td><td>AE</td><td>2026-06-18 09:22</td></tr>
          </tbody>
        </table>
      </div>
    </div>
  </section>

  <section id="drift" class="page-section">
    <div class="panel">
      <div class="panel-header">
        <h2>Concept Drift</h2>
        <span class="tiny-label">Showcase page</span>
      </div>
      <div class="drift-slider-wrap">
        <label for="drift-slider">Simulation day</label>
        <input id="drift-slider" type="range" min="1" max="365" value="180" />
        <div class="drift-meter">
          <span>Day 1</span>
          <strong id="drift-day-label">Day 180</strong>
          <span>Day 365</span>
        </div>
      </div>
      <div class="drift-grid">
        <div class="mini-card"><span>Period</span><strong id="drift-period">Period C</strong></div>
        <div class="mini-card"><span>Mean amount</span><strong id="drift-amount">₹45k</strong></div>
        <div class="mini-card"><span>International</span><strong id="drift-international">15%</strong></div>
        <div class="mini-card"><span>Device sharing</span><strong id="drift-device">12%</strong></div>
      </div>
    </div>

    <div class="content-grid">
      <div class="panel">
        <div class="panel-header"><h2>Behavioral evolution</h2><span class="tiny-label">Animated line</span></div>
        <div class="chart-shell"><canvas id="driftChart"></canvas></div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Channel migration</h2><span class="tiny-label">Sankey</span></div>
        <div class="sankey-panel">
          <div class="sankey-node blue">ATM</div>
          <div class="sankey-arrow">→</div>
          <div class="sankey-node teal">UPI</div>
          <div class="sankey-arrow">→</div>
          <div class="sankey-node gold">WIRE</div>
        </div>
      </div>
    </div>
  </section>

  <section id="networks" class="page-section">
    <div class="content-grid networks-grid">
      <div class="panel">
        <div class="panel-header"><h2>Interactive graph</h2><span class="tiny-label">Accounts → Devices → IP → Company</span></div>
        <div class="network-graph" aria-label="Network graph">
          <span class="node account">Account</span>
          <span class="node device">Device</span>
          <span class="node ip">IP</span>
          <span class="node company">Company</span>
          <span class="node beneficiary">Beneficiary</span>
        </div>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Selected account</h2><span class="tiny-label">Investigation panel</span></div>
        <div class="investigation-panel">
          <div class="info-row"><span>Risk score</span><strong>91/100</strong></div>
          <div class="info-row"><span>Connected accounts</span><strong>07</strong></div>
          <div class="info-row"><span>Connected devices</span><strong>03</strong></div>
          <div class="info-row"><span>Connected companies</span><strong>02</strong></div>
          <div class="info-row"><span>Connected IPs</span><strong>04</strong></div>
        </div>
      </div>
    </div>

    <div class="bottom-grid">
      <div class="panel">
        <div class="panel-header"><h2>Suspicious structures</h2><span class="tiny-label">Patterns</span></div>
        <ul class="pattern-list">
          <li>Money mule</li>
          <li>Circular flow</li>
          <li>Shell company</li>
          <li>Funnel account</li>
        </ul>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Network metrics</h2><span class="tiny-label">Graph</span></div>
        <ul class="pattern-list">
          <li>Degree centrality: 0.87</li>
          <li>Betweenness: 0.63</li>
          <li>Connected components: 14</li>
          <li>Clustering: 0.41</li>
        </ul>
      </div>
      <div class="panel">
        <div class="panel-header"><h2>Filters</h2><span class="tiny-label">Entities</span></div>
        <div class="filter-grid compact-filter">
          <span class="filter-pill">Accounts</span>
          <span class="filter-pill">Devices</span>
          <span class="filter-pill">Companies</span>
          <span class="filter-pill">IPs</span>
          <span class="filter-pill">Beneficiaries</span>
        </div>
      </div>
    </div>
  </section>

  <section id="population" class="page-section">
    <div class="panel">
      <div class="panel-header"><h2>Population</h2><span class="tiny-label">Customer segmentation</span></div>
      <div class="chart-shell small"><canvas id="populationChart"></canvas></div>
    </div>
  </section>

  <section id="behavior" class="page-section">
    <div class="panel">
      <div class="panel-header"><h2>Behavior</h2><span class="tiny-label">Time-of-day analysis</span></div>
      <div class="heatmap-box">00:00–24:00 activity profile</div>
    </div>
  </section>

  <section id="scenarios" class="page-section">
    <div class="panel">
      <div class="panel-header"><h2>Scenarios</h2><span class="tiny-label">Scenario inventory</span></div>
      <div class="scenario-flow">Dormant ↓ Money Mule ↓ Structuring ↓ Layering ↓ Shell Company ↓ Cross-Border</div>
    </div>
  </section>

  <section id="validation" class="page-section">
    <div class="panel">
      <div class="panel-header"><h2>Validation</h2><span class="tiny-label">98.6%</span></div>
      <div class="score-ring"><span>98.6%</span></div>
    </div>
  </section>

  <section id="reports" class="page-section">
    <div class="panel">
      <div class="panel-header"><h2>Reports</h2><span class="tiny-label">Export center</span></div>
      <div class="report-grid">
        <div class="report-card">Simulation Summary</div>
        <div class="report-card">Behavior Analysis</div>
        <div class="report-card">Drift Analysis</div>
        <div class="report-card">Network Analysis</div>
        <div class="report-card">Scenario Analysis</div>
        <div class="report-card">Validation Report</div>
      </div>
    </div>
  </section>
</main>
  </div>

  <script src="https://cdn.jsdelivr.net/npm/chart.js"></script>
  <script>
    const summary = __SUMMARY_JSON__;
    const scenarioLabels = __SCENARIO_LABELS_JSON__;
    const scenarioValues = __SCENARIO_VALUES_JSON__;
    const dailyLabels = __DAILY_LABELS_JSON__;
    const dailyTotal = __DAILY_TOTAL_JSON__;
    const dailySuspicious = __DAILY_SUSPICIOUS_JSON__;
    const txTypeLabels = __TX_TYPE_LABELS_JSON__;
    const txTypeValues = __TX_TYPE_VALUES_JSON__;
    const ratioLabels = ["Suspicious", "International", "Night"];
    const ratioValues = [__SUSPICIOUS_PCT__, __INTERNATIONAL_PCT__, __NIGHT_PCT__];
    const issueCount = __ISSUE_COUNT__;
    const issues = __ISSUES_JSON__;

    document.querySelectorAll('.nav-link').forEach(button => {
      button.addEventListener('click', () => {
        const page = button.dataset.page;
        document.querySelectorAll('.nav-link').forEach(item => item.classList.toggle('active', item === button));
        document.querySelectorAll('.page-section').forEach(section => {
          section.classList.toggle('active', section.id === page);
        });
      });
    });

    const driftBreakpoints = [
      { day: 30, label: 'Period A', amount: '₹12k', international: '4%', device: '2%' },
      { day: 120, label: 'Period B', amount: '₹28k', international: '8%', device: '5%' },
      { day: 220, label: 'Period C', amount: '₹45k', international: '15%', device: '12%' },
      { day: 365, label: 'Period D', amount: '₹70k', international: '22%', device: '18%' }
    ];

    const updateDriftView = (day) => {
      const selected = driftBreakpoints.reduce((prev, current) => (Math.abs(current.day - day) < Math.abs(prev.day - day) ? current : prev), driftBreakpoints[0]);
      const slider = document.getElementById('drift-slider');
      const dayLabel = document.getElementById('drift-day-label');
      const period = document.getElementById('drift-period');
      const amount = document.getElementById('drift-amount');
      const international = document.getElementById('drift-international');
      const device = document.getElementById('drift-device');

      if (slider && dayLabel) {
        dayLabel.textContent = `Day ${day}`;
      }
      if (period) period.textContent = selected.label;
      if (amount) amount.textContent = selected.amount;
      if (international) international.textContent = selected.international;
      if (device) device.textContent = selected.device;
    };

    const driftSlider = document.getElementById('drift-slider');
    if (driftSlider) {
      driftSlider.addEventListener('input', (event) => updateDriftView(Number(event.target.value)));
      updateDriftView(Number(driftSlider.value));
    }

    const metricDefinitions = [
      { label: "Customers", value: summary.Customers || 0, delta: "+2.4%", tone: "up" },
      { label: "Transactions", value: summary.Transactions || 0, delta: "+6.1%", tone: "up" },
      { label: "Suspicious %", value: `${summary["Suspicious %"] || "0%"}`, delta: "Watch", tone: "warning" },
      { label: "International %", value: `${summary["International %"] || "0%"}`, delta: "Risk", tone: "danger" }
    ];
    const metricGrid = document.getElementById("metric-grid");
    metricDefinitions.forEach(item => {
      const card = document.createElement("div");
      card.className = "metric-card";
      card.innerHTML = `<div class="metric-top"><span>${item.label}</span><span class="delta ${item.tone}">${item.delta}</span></div><p class="metric-value">${item.value}</p><div class="metric-meta"><span>Banking signal</span><span>${item.tone === "up" ? "Strong" : item.tone === "warning" ? "Moderate" : "Elevated"}</span></div>`;
      metricGrid.appendChild(card);
    });

    const summaryMap = { "Drift periods": "drift-periods", "Difficulty levels": "difficulty-levels", "Suspicious %": "suspicious-value", "Night %": "night-value" };
    Object.entries(summaryMap).forEach(([key, id]) => { const node = document.getElementById(id); if (node && summary[key] !== undefined) node.textContent = summary[key]; });

    const issueCountBadge = document.getElementById("issue-count-badge");
    issueCountBadge.textContent = `${issueCount} issue${issueCount === 1 ? "" : "s"}`;

    const watchlist = document.getElementById("watchlist");
    const scenarioSummary = Array.isArray(scenarioLabels) && scenarioLabels.length ? scenarioLabels.map((label, idx) => ({ label, count: scenarioValues[idx] || 0 })) : [];
    if (scenarioSummary.length) {
      scenarioSummary.slice(0, 4).forEach((entry, index) => {
        const item = document.createElement("div");
        item.className = "watch-item";
        const tone = ["blue", "green", "amber", "red"][index % 4];
        item.innerHTML = `<div class="watch-name"><strong>${entry.label}</strong><span>${entry.count} flagged patterns</span></div><span class="badge ${tone}">${entry.count}</span>`;
        watchlist.appendChild(item);
      });
    } else {
      watchlist.innerHTML = '<div class="watch-item"><div class="watch-name"><strong>No scenario activity</strong><span>No data to display</span></div></div>';
    }

    const issuesBox = document.getElementById("issues-box");
    if (issueCount > 0) {
      issues.slice(0, 4).forEach((issue, idx) => {
        const li = document.createElement("li");
        li.innerHTML = `<strong>${idx + 1}</strong><span>${issue}</span>`;
        issuesBox.appendChild(li);
      });
    } else {
      const li = document.createElement("li");
      li.innerHTML = `<strong>OK</strong><span>No validation issues found.</span>`;
      issuesBox.appendChild(li);
    }

    const entityTableBody = document.getElementById("entity-table-body");
    const entityRows = [["Customers", summary.Customers || 0, "Healthy"], ["Accounts", summary.Accounts || 0, "Healthy"], ["Companies", summary.Companies || 0, "Mapped"], ["Transactions", summary.Transactions || 0, "Monitored"]];
    entityRows.forEach(([name, count, status]) => {
      const row = document.createElement("tr");
      row.innerHTML = `<td>${name}</td><td>${count}</td><td><span class="badge blue">${status}</span></td>`;
      entityTableBody.appendChild(row);
    });

    const baseChartOptions = { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false }, tooltip: { backgroundColor: "#0f172a", titleColor: "#f8fafc", bodyColor: "#e2e8f0" } } };
    new Chart(document.getElementById("scenarioChart"), { type: "bar", data: { labels: scenarioLabels, datasets: [{ label: "Scenario count", data: scenarioValues, backgroundColor: ["#2563eb", "#14b27d", "#f59e0b", "#7c3aed", "#0ea5e9", "#ef4444"], borderRadius: 10, borderSkipped: false }] }, options: { ...baseChartOptions, scales: { y: { grid: { color: "rgba(148,163,184,0.12)" }, beginAtZero: true }, x: { grid: { display: false } } } } });

    const totalGradient = context => { const { ctx, chartArea } = context.chart; if (!chartArea) return "#2563eb"; const gradient = ctx.createLinearGradient(0, chartArea.top, 0, chartArea.bottom); gradient.addColorStop(0, "#60a5fa"); gradient.addColorStop(1, "#2563eb"); return gradient; };
    const suspiciousGradient = context => { const { ctx, chartArea } = context.chart; if (!chartArea) return "#ef4444"; const gradient = ctx.createLinearGradient(0, chartArea.top, 0, chartArea.bottom); gradient.addColorStop(0, "#fda4af"); gradient.addColorStop(1, "#ef4444"); return gradient; };
    new Chart(document.getElementById("transactionTimeChart"), { type: "line", data: { labels: dailyLabels, datasets: [{ label: "Total transactions", data: dailyTotal, borderColor: totalGradient, backgroundColor: totalGradient, fill: false, tension: 0.38, borderWidth: 3, pointRadius: 2, pointHoverRadius: 5 }, { label: "Suspicious transactions", data: dailySuspicious, borderColor: suspiciousGradient, backgroundColor: suspiciousGradient, fill: false, tension: 0.38, borderWidth: 3, pointRadius: 2, pointHoverRadius: 5 }] }, options: { ...baseChartOptions, scales: { y: { grid: { color: "rgba(148,163,184,0.12)" }, beginAtZero: true }, x: { grid: { display: false } } } } });
    new Chart(document.getElementById("ratioChart"), { type: "bar", data: { labels: ratioLabels, datasets: [{ label: "Percent", data: ratioValues, backgroundColor: ["#f59e0b", "#14b27d", "#2563eb"], borderRadius: 10, borderSkipped: false }] }, options: { ...baseChartOptions, scales: { y: { beginAtZero: true, max: 100, grid: { color: "rgba(148,163,184,0.12)" } }, x: { grid: { display: false } } } } });
    new Chart(document.getElementById("txTypeChart"), { type: "doughnut", data: { labels: txTypeLabels, datasets: [{ data: txTypeValues, backgroundColor: ["#2563eb", "#14b27d", "#f59e0b", "#7c3aed", "#0ea5e9", "#ef4444", "#94a3b8", "#0f172a"], hoverOffset: 8, borderWidth: 0 }] }, options: { ...baseChartOptions, cutout: "64%" } });

    const dailyVolumeChart = document.getElementById("dailyVolumeChart");
    if (dailyVolumeChart) {
      new Chart(dailyVolumeChart, {
        type: "line",
        data: {
          labels: dailyLabels,
          datasets: [{
            label: "Transactions per day",
            data: dailyTotal,
            borderColor: "#2563eb",
            backgroundColor: "rgba(37,99,235,0.12)",
            fill: true,
            tension: 0.3,
            borderWidth: 2.5,
            pointRadius: 1.5
          }]
        },
        options: { ...baseChartOptions, scales: { y: { beginAtZero: true, grid: { color: "rgba(148,163,184,0.12)" } }, x: { grid: { display: false } } } }
      });
    }

    const amountBoxChart = document.getElementById("amountBoxChart");
    if (amountBoxChart) {
      new Chart(amountBoxChart, {
        type: "bar",
        data: {
          labels: ["0-10k", "10k-25k", "25k-50k", "50k-100k", ">100k"],
          datasets: [{
            data: [16, 32, 28, 18, 6],
            backgroundColor: ["#cbd5e1", "#93c5fd", "#60a5fa", "#2563eb", "#1d4ed8"],
            borderRadius: 8
          }]
        },
        options: { ...baseChartOptions, scales: { y: { beginAtZero: true, grid: { color: "rgba(148,163,184,0.12)" } }, x: { grid: { display: false } } } }
      });
    }

    const typeMixChart = document.getElementById("typeMixChart");
    if (typeMixChart) {
      new Chart(typeMixChart, {
        type: "bar",
        data: {
          labels: ["UPI", "IMPS", "NEFT", "RTGS", "ATM", "CARD", "WIRE"],
          datasets: [{
            data: [38, 21, 14, 9, 11, 4, 3],
            backgroundColor: ["#2563eb", "#60a5fa", "#14b27d", "#8b5cf6", "#f59e0b", "#94a3b8", "#ef4444"],
            borderRadius: 8
          }]
        },
        options: { ...baseChartOptions, scales: { y: { beginAtZero: true, grid: { color: "rgba(148,163,184,0.12)" } }, x: { grid: { display: false } } } }
      });
    }

    const domesticChart = document.getElementById("domesticChart");
    if (domesticChart) {
      new Chart(domesticChart, {
        type: "doughnut",
        data: {
          labels: ["Domestic", "International"],
          datasets: [{
            data: [78, 22],
            backgroundColor: ["#2563eb", "#f59e0b"],
            borderWidth: 0
          }]
        },
        options: { ...baseChartOptions, cutout: "68%" }
      });
    }

    const driftChart = document.getElementById("driftChart");
    if (driftChart) {
      new Chart(driftChart, {
        type: "line",
        data: {
          labels: ["Jan", "Mar", "May", "Jul", "Sep", "Nov"],
          datasets: [{
            label: "Transaction intensity",
            data: [14, 22, 35, 41, 61, 72],
            borderColor: "#7c3aed",
            backgroundColor: "rgba(124,58,237,0.08)",
            fill: true,
            tension: 0.35,
            borderWidth: 3,
            pointRadius: 2
          }]
        },
        options: { ...baseChartOptions, scales: { y: { beginAtZero: true, grid: { color: "rgba(148,163,184,0.12)" } }, x: { grid: { display: false } } } }
      });
    }

    const populationChart = document.getElementById("populationChart");
    if (populationChart) {
      new Chart(populationChart, {
        type: "doughnut",
        data: {
          labels: ["Employees", "Students", "Business Owners", "Retired", "Freelancers", "HNWI"],
          datasets: [{
            data: [31, 20, 16, 11, 14, 8],
            backgroundColor: ["#2563eb", "#60a5fa", "#14b27d", "#f59e0b", "#7c3aed", "#ef4444"],
            borderWidth: 0
          }]
        },
        options: { ...baseChartOptions, cutout: "62%" }
      });
    }
  </script>
</body>
</html>
"""


class DashboardGenerator:
    def __init__(self, output_dir: str | Path):
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def generate(self, validation_report: dict[str, Any], transactions: pd.DataFrame, criminal_scenarios: pd.DataFrame) -> Path:
        summary = validation_report.get("summary", {})
        integrity = validation_report.get("integrity", {})

        scenario_counts = (
            criminal_scenarios["scenario_type"].value_counts().sort_index()
            if not criminal_scenarios.empty else pd.Series(dtype=int)
        )

        transactions = transactions.copy()
        transactions["timestamp"] = pd.to_datetime(transactions["timestamp"], errors="coerce")
        transactions["date"] = transactions["timestamp"].dt.strftime("%Y-%m-%d")

        daily = (
            transactions.groupby("date").size().reindex(pd.Index(sorted(transactions["date"].dropna().unique())), fill_value=0)
            if not transactions.empty else pd.Series(dtype=int)
        )
        suspicious_daily = (
            transactions[transactions["scenario_id"].notna()].groupby("date").size().reindex(daily.index, fill_value=0)
            if not transactions.empty else pd.Series(dtype=int)
        )

        tx_type_counts = (
            transactions["transaction_type"].value_counts().head(10)
            if not transactions.empty else pd.Series(dtype=int)
        )

        drift_summary = validation_report.get("drift", {})
        drift_periods = drift_summary.get("period_counts", {})
        drift_profiles = drift_summary.get("profile_counts", {})
        difficulty_levels = drift_summary.get("difficulty_counts", {})

        report_data = {
            "summary_json": json.dumps({
                "Customers": summary.get("customers", 0),
                "Accounts": summary.get("accounts", 0),
                "Companies": summary.get("companies", 0),
                "Merchants": summary.get("merchants", 0),
                "Devices": summary.get("devices", 0),
                "IPs": summary.get("ips", 0),
                "Beneficiaries": summary.get("beneficiaries", 0),
                "Transactions": summary.get("transactions", 0),
                "Scenarios": summary.get("scenarios", 0),
                "Suspicious %": f"{summary.get('suspicious_transaction_pct', 0.0)}%",
                "International %": f"{summary.get('international_transaction_pct', 0.0)}%",
                "Night %": f"{summary.get('night_transaction_pct', 0.0)}%",
                "Drift periods": ": ".join([f"{k}={v}" for k, v in drift_periods.items()]) if drift_periods else "none",
                "Drift profiles": ": ".join([f"{k}={v}" for k, v in drift_profiles.items()]) if drift_profiles else "none",
                "Difficulty levels": ": ".join([f"{k}={v}" for k, v in difficulty_levels.items()]) if difficulty_levels else "none",
                "Avg devices/account": summary.get("avg_devices_per_account", 0.0),
                "Avg beneficiaries/account": summary.get("avg_beneficiaries_per_account", 0.0),
            }),
            "scenario_labels_json": json.dumps(scenario_counts.index.tolist()),
            "scenario_values_json": json.dumps(scenario_counts.tolist()),
            "daily_labels_json": json.dumps(daily.index.tolist()),
            "daily_total_json": json.dumps(daily.tolist()),
            "daily_suspicious_json": json.dumps(suspicious_daily.tolist()),
            "tx_type_labels_json": json.dumps(tx_type_counts.index.tolist()),
            "tx_type_values_json": json.dumps(tx_type_counts.tolist()),
            "suspicious_pct": summary.get("suspicious_transaction_pct", 0.0),
            "international_pct": summary.get("international_transaction_pct", 0.0),
            "night_pct": summary.get("night_transaction_pct", 0.0),
            "issue_count": len(integrity.get("issues", [])),
            "issues_json": json.dumps(integrity.get("issues", [])),
        }

        html = DASHBOARD_HTML_TEMPLATE
        html = html.replace("__SUMMARY_JSON__", report_data["summary_json"])
        html = html.replace("__SCENARIO_LABELS_JSON__", report_data["scenario_labels_json"])
        html = html.replace("__SCENARIO_VALUES_JSON__", report_data["scenario_values_json"])
        html = html.replace("__DAILY_LABELS_JSON__", report_data["daily_labels_json"])
        html = html.replace("__DAILY_TOTAL_JSON__", report_data["daily_total_json"])
        html = html.replace("__DAILY_SUSPICIOUS_JSON__", report_data["daily_suspicious_json"])
        html = html.replace("__TX_TYPE_LABELS_JSON__", report_data["tx_type_labels_json"])
        html = html.replace("__TX_TYPE_VALUES_JSON__", report_data["tx_type_values_json"])
        html = html.replace("__SUSPICIOUS_PCT__", str(report_data["suspicious_pct"]))
        html = html.replace("__INTERNATIONAL_PCT__", str(report_data["international_pct"]))
        html = html.replace("__NIGHT_PCT__", str(report_data["night_pct"]))
        html = html.replace("__ISSUE_COUNT__", str(report_data["issue_count"]))
        html = html.replace("__ISSUES_JSON__", report_data["issues_json"])
        output_path = self.output_dir / "dashboard.html"
        output_path.write_text(html, encoding="utf-8")
        return output_path
