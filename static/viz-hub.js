/* global Chart, CFBCharts */
(function () {
  'use strict';

  const payload = window.__VIZ__;
  const activeView = window.__VIZ_VIEW__;
  if (!payload) return;

  const charts = {};

  function destroy(id) {
    if (charts[id]) {
      charts[id].destroy();
      delete charts[id];
    }
  }

  function weekLabels(weeks) {
    return weeks.map(function (w) { return 'W' + w; });
  }

  function initTimeline() {
    const canvas = document.getElementById('chart-timeline');
    const toggleRoot = document.getElementById('timeline-toggles');
    if (!canvas || !toggleRoot) return;

    const series = payload.timeline.series;
    const ids = payload.timeline.team_ids;
    const enabled = {};

    ids.forEach(function (tid) {
      enabled[tid] = true;
      const s = series[tid];
      if (!s) return;
      const label = document.createElement('label');
      label.className = 'viz-team-toggle';
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.checked = true;
      input.dataset.teamId = tid;
      const swatch = document.createElement('span');
      swatch.className = 'viz-swatch';
      swatch.style.background = s.color || '#4a9eff';
      const text = document.createElement('span');
      text.textContent = s.team_name;
      label.appendChild(input);
      label.appendChild(swatch);
      label.appendChild(text);
      toggleRoot.appendChild(label);
      input.addEventListener('change', function () {
        enabled[tid] = input.checked;
        refresh();
      });
    });

    function datasets() {
      const labels = weekLabels(
        ids.length && series[ids[0]] ? series[ids[0]].weeks : payload.weeks
      );
      const out = [];
      ids.forEach(function (tid) {
        if (!enabled[tid]) return;
        const s = series[tid];
        if (!s) return;
        const c = s.color || '#4a9eff';
        out.push({
          label: s.team_name,
          data: s.overall,
          borderColor: c,
          backgroundColor: CFBCharts.hexToRgba(c, 0.08),
          spanGaps: true,
          tension: 0.25,
          pointRadius: 2,
          pointHoverRadius: 5,
          borderWidth: 2,
        });
      });
      return { labels, datasets: out };
    }

    function refresh() {
      destroy('timeline');
      const built = datasets();
      CFBCharts.initDefaults();
      charts.timeline = new Chart(canvas, {
        type: 'line',
        data: built,
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: { display: true, position: 'bottom' },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  const v = ctx.parsed.y;
                  if (v == null) return ctx.dataset.label + ': —';
                  return ctx.dataset.label + ': ' + v.toFixed(1);
                },
              },
            },
          },
          scales: {
            x: { title: { display: true, text: 'Week' } },
            y: { title: { display: true, text: 'Overall margin' } },
          },
        },
      });
    }

    refresh();
  }

  function initOddsTimeline() {
    const canvas = document.getElementById('chart-odds-timeline');
    const toggleRoot = document.getElementById('odds-timeline-toggles');
    if (!canvas || !toggleRoot) return;

    const block = payload.odds_timeline;
    const series = block.series;
    const ids = block.team_ids;
    const enabled = {};

    ids.forEach(function (tid) {
      enabled[tid] = true;
      const s = series[tid];
      if (!s) return;
      const label = document.createElement('label');
      label.className = 'viz-team-toggle';
      const input = document.createElement('input');
      input.type = 'checkbox';
      input.checked = true;
      input.dataset.teamId = tid;
      const swatch = document.createElement('span');
      swatch.className = 'viz-swatch';
      swatch.style.background = s.color || '#4a9eff';
      const text = document.createElement('span');
      text.textContent = s.team_name;
      label.appendChild(input);
      label.appendChild(swatch);
      label.appendChild(text);
      toggleRoot.appendChild(label);
      input.addEventListener('change', function () {
        enabled[tid] = input.checked;
        refresh();
      });
    });

    function refresh() {
      destroy('odds_timeline');
      const labels = weekLabels(
        ids.length && series[ids[0]] ? series[ids[0]].weeks : payload.weeks
      );
      const datasets = [];
      ids.forEach(function (tid) {
        if (!enabled[tid]) return;
        const s = series[tid];
        if (!s) return;
        const c = s.color || '#4a9eff';
        datasets.push({
          label: s.team_name,
          data: s.rank,
          borderColor: c,
          backgroundColor: CFBCharts.hexToRgba(c, 0.08),
          spanGaps: true,
          tension: 0.25,
          pointRadius: 2,
          pointHoverRadius: 5,
          borderWidth: 2,
          playoff_pct_now: s.playoff_pct_now,
          title_pct_now: s.title_pct_now,
        });
      });
      CFBCharts.initDefaults();
      charts.odds_timeline = new Chart(canvas, {
        type: 'line',
        data: { labels, datasets },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          interaction: { mode: 'index', intersect: false },
          plugins: {
            legend: { display: true, position: 'bottom' },
            tooltip: {
              callbacks: {
                label: function (ctx) {
                  const v = ctx.parsed.y;
                  if (v == null) return ctx.dataset.label + ': —';
                  const lines = [ctx.dataset.label + ': rank ' + v];
                  if (ctx.dataset.playoff_pct_now != null) {
                    lines.push('Playoff ' + ctx.dataset.playoff_pct_now.toFixed(1) + '% (latest sim)');
                  }
                  if (ctx.dataset.title_pct_now != null) {
                    lines.push('Title ' + ctx.dataset.title_pct_now.toFixed(1) + '% (latest sim)');
                  }
                  return lines;
                },
              },
            },
          },
          scales: {
            x: { title: { display: true, text: 'Week' } },
            y: {
              reverse: true,
              title: { display: true, text: 'Resume rank (lower is better)' },
              ticks: { stepSize: 1 },
            },
          },
        },
      });
    }

    refresh();
  }

  function initCutline() {
    const canvas = document.getElementById('chart-cutline');
    const wrap = document.getElementById('cutline-chart-wrap');
    if (!canvas || !wrap) return;
    const pts = payload.cutline.points;
    const cut = payload.cutline.resume_cutline;
    wrap.style.height = CFBCharts.rankChartHeight(pts.length, 18) + 'px';
    destroy('cutline');
    const labels = pts.map(function (p) { return p.team_name; });
    CFBCharts.initDefaults();
    charts.cutline = new Chart(canvas, {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          data: pts.map(function (p) { return p.gap; }),
          backgroundColor: pts.map(function (p) {
            return CFBCharts.hexToRgba(p.gap >= 0 ? '#3ecf8e' : '#f05d5e', 0.85);
          }),
        }],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                const p = pts[ctx.dataIndex];
                return [
                  'Resume ' + p.resume.toFixed(1),
                  'Gap vs #12 ' + (p.gap >= 0 ? '+' : '') + p.gap.toFixed(1),
                  'Playoff ' + p.playoff_pct.toFixed(1) + '%',
                ];
              },
              title: function (items) {
                return items[0].label;
              },
              beforeBody: function () {
                if (cut == null) return [];
                return ['12th resume: ' + cut.toFixed(1)];
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Resume margin vs 12th-best' },
            grid: { color: 'rgba(245, 165, 36, 0.35)' },
          },
          y: { grid: { display: false } },
        },
      },
    });
  }

  function initMovers() {
    const canvas = document.getElementById('chart-movers');
    const wrap = document.getElementById('movers-chart-wrap');
    if (!canvas || !wrap) return;
    const gainers = payload.movers.gainers || [];
    const losers = payload.movers.losers || [];
    const items = gainers.concat(losers);
    wrap.style.height = CFBCharts.rankChartHeight(Math.max(items.length, 4), 20) + 'px';
    destroy('movers');
    const labels = items.map(function (p) {
      const sign = p.delta > 0 ? '▲' : '▼';
      return sign + Math.abs(p.delta) + ' · ' + p.team_name;
    });
    CFBCharts.initDefaults();
    charts.movers = new Chart(canvas, {
      type: 'bar',
      data: {
        labels,
        datasets: [{
          data: items.map(function (p) { return p.delta; }),
          backgroundColor: items.map(function (p) {
            return CFBCharts.hexToRgba(p.delta > 0 ? '#3ecf8e' : '#f05d5e', 0.85);
          }),
        }],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                const p = items[ctx.dataIndex];
                return 'Now #' + (p.rank != null ? p.rank : '—') + ' · ' + p.conference;
              },
            },
          },
        },
        scales: {
          x: {
            title: { display: true, text: 'Rank change (positive = up)' },
            grid: { display: true },
          },
          y: { grid: { display: false }, ticks: { font: { size: 11 } } },
        },
      },
    });
  }

  function initScatter() {
    const canvas = document.getElementById('chart-scatter');
    if (!canvas) return;
    const pts = payload.resume_scatter.points;
    destroy('scatter');
    CFBCharts.initDefaults();
    const data = pts.map(function (p) {
      return {
        x: p.overall,
        y: p.resume,
        r: Math.max(4, Math.min(14, 4 + p.playoff_pct / 12)),
        team: p.team_name,
        conf: p.conference,
        playoff: p.playoff_pct,
      };
    });

    charts.scatter = new Chart(canvas, {
      type: 'bubble',
      data: {
        datasets: [{
          label: 'FBS teams',
          data: data,
          backgroundColor: pts.map(function (p) {
            return CFBCharts.hexToRgba(p.color, 0.55);
          }),
          borderColor: pts.map(function (p) { return p.color; }),
          borderWidth: 1,
        }],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        parsing: false,
        plugins: {
          legend: { display: false },
          tooltip: {
            callbacks: {
              label: function (ctx) {
                const raw = ctx.raw;
                return [
                  raw.team,
                  raw.conf,
                  'Overall ' + raw.x.toFixed(1),
                  'Resume ' + raw.y.toFixed(1),
                  'Playoff ' + raw.playoff.toFixed(1) + '%',
                ];
              },
            },
          },
        },
        scales: {
          x: { title: { display: true, text: 'Overall margin' } },
          y: { title: { display: true, text: 'Resume margin' } },
        },
      },
    });
  }

  const inits = {
    timeline: initTimeline,
    odds_timeline: initOddsTimeline,
    cutline: initCutline,
    movers: initMovers,
    scatter: initScatter,
  };

  if (inits[activeView]) {
    inits[activeView]();
  }
})();