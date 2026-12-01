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

  function initBlend() {
    const canvas = document.getElementById('chart-blend');
    const select = document.getElementById('blend-team-select');
    if (!canvas || !select) return;

    const points = payload.blend.points.slice().sort(function (a, b) {
      return a.team_name.localeCompare(b.team_name);
    });

    const avgOpt = document.createElement('option');
    avgOpt.value = '__avg__';
    avgOpt.textContent = 'FBS average (by games played)';
    select.appendChild(avgOpt);

    points.forEach(function (p) {
      const opt = document.createElement('option');
      opt.value = p.team_id;
      opt.textContent = p.team_name;
      select.appendChild(opt);
    });

    function leagueAverages() {
      const buckets = {};
      payload.blend.points.forEach(function (p) {
        const g = p.games;
        if (!buckets[g]) {
          buckets[g] = { n: 0, overall: 0, algo: 0, pre: 0, wt: 0 };
        }
        const b = buckets[g];
        b.n += 1;
        b.overall += Number(p.overall) || 0;
        b.algo += Number(p.algorithm) || 0;
        b.pre += Number(p.some_preseason) || 0;
        b.wt += Number(p.preseason_weight) || 0;
      });
      const games = Object.keys(buckets).map(Number).sort(function (a, b) { return a - b; });
      return games.map(function (g) {
        const b = buckets[g];
        return {
          games: g,
          overall: b.overall / b.n,
          algorithm: b.algo / b.n,
          some_preseason: b.pre / b.n,
          preseason_weight: b.wt / b.n,
        };
      });
    }

    function draw(teamId) {
      destroy('blend');
      let rows;
      if (teamId === '__avg__') {
        rows = leagueAverages();
      } else {
        const p = payload.blend.points.find(function (x) { return x.team_id === teamId; });
        rows = p ? [p] : [];
      }
      if (!rows.length) return;

      const labels = rows.map(function (r) { return String(r.games); });
      CFBCharts.initDefaults();
      charts.blend = new Chart(canvas, {
        type: 'bar',
        data: {
          labels,
          datasets: [
            {
              label: 'Overall',
              data: rows.map(function (r) { return r.overall; }),
              backgroundColor: CFBCharts.hexToRgba('#4a9eff', 0.85),
            },
            {
              label: 'No preseason (algorithm)',
              data: rows.map(function (r) { return r.algorithm; }),
              backgroundColor: CFBCharts.hexToRgba('#3ecf8e', 0.85),
            },
            {
              label: 'Preseason blend',
              data: rows.map(function (r) { return r.some_preseason; }),
              backgroundColor: CFBCharts.hexToRgba('#f5a524', 0.85),
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          plugins: { legend: { position: 'top' } },
          scales: {
            x: {
              title: { display: true, text: teamId === '__avg__' ? 'FBS games played' : 'Team games played' },
            },
            y: { title: { display: true, text: 'Margin' } },
          },
        },
      });
    }

    select.addEventListener('change', function () { draw(select.value); });
    draw('__avg__');
  }

  function initEquity() {
    const confs = payload.equity.conferences;
    const titleItems = confs.map(function (c) {
      return { label: c.conference, value: c.title_pct };
    });
    const playoffItems = confs.map(function (c) {
      return { label: c.conference, value: c.playoff_pct };
    });
    const champItems = confs.map(function (c) {
      return { label: c.conference, value: c.conf_champ_pct };
    });

    function mount(id, canvasId, items, color, max) {
      const wrap = document.getElementById(id);
      const canvas = document.getElementById(canvasId);
      if (!wrap || !canvas) return;
      wrap.style.height = CFBCharts.rankChartHeight(items.length, 16) + 'px';
      destroy(canvasId);
      charts[canvasId] = CFBCharts.makeHorizontalRank(canvas, items, color, {
        valueSuffix: '',
        max: max,
        xTitle: 'Sum of team %',
      });
    }

    const top = confs[0] ? confs[0].title_pct * 1.15 : 100;
    mount('equity-title-wrap', 'chart-equity-title', titleItems, '#4a9eff', top);
    mount('equity-playoff-wrap', 'chart-equity-playoff', playoffItems, '#3ecf8e', null);
    mount('equity-conf-wrap', 'chart-equity-conf', champItems, '#f5a524', null);
  }

  function initWins() {
    const canvas = document.getElementById('chart-wins');
    const select = document.getElementById('wins-team-select');
    if (!canvas || !select) return;

    const teams = Object.values(payload.wins.teams).sort(function (a, b) {
      return a.team_name.localeCompare(b.team_name);
    });

    teams.forEach(function (t) {
      const opt = document.createElement('option');
      opt.value = t.team_id;
      opt.textContent = t.team_name;
      select.appendChild(opt);
    });

    function draw(tid) {
      const t = payload.wins.teams[tid];
      if (!t) return;
      destroy('wins');
      charts.wins = CFBCharts.makeDistributionChart(
        canvas,
        payload.wins.labels,
        t.histogram,
        t.color,
        {
          label: 'Simulations',
          xTitle: 'Wins',
          referenceIndex: CFBCharts.closestLabelIndex(payload.wins.labels, t.record_wins),
          referenceColor: '#f5a524',
        }
      );
    }

    select.addEventListener('change', function () { draw(select.value); });
    if (teams.length) {
      select.value = teams[0].team_id;
      draw(teams[0].team_id);
    }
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

  function initPlayoffWorthiness() {
    const canvas = document.getElementById('chart-pw');
    const wrap = document.getElementById('pw-chart-wrap');
    if (!canvas || !wrap) return;
    const pts = payload.playoff_worthiness.points.slice(0, 18);
    wrap.style.height = CFBCharts.rankChartHeight(pts.length, 20) + 'px';

    destroy('pw');
    const labels = pts.map(function (p) { return p.team_name; });
    CFBCharts.initDefaults();
    charts.pw = new Chart(canvas, {
      type: 'bar',
      data: {
        labels,
        datasets: [
          {
            label: 'Hypo resume (PW)',
            data: pts.map(function (p) { return p.hypo; }),
            backgroundColor: CFBCharts.hexToRgba('#4a9eff', 0.85),
          },
          {
            label: 'Actual resume',
            data: pts.map(function (p) { return p.actual; }),
            backgroundColor: CFBCharts.hexToRgba('#f5a524', 0.85),
          },
        ],
      },
      options: {
        indexAxis: 'y',
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { position: 'top' },
          tooltip: {
            callbacks: {
              afterBody: function (items) {
                const i = items[0].dataIndex;
                const p = pts[i];
                return 'Δ ' + p.delta.toFixed(1) + ' · ranks ' + p.resume_rank + ' → ' + p.hypo_rank;
              },
            },
          },
        },
        scales: {
          x: { title: { display: true, text: 'Resume margin' } },
          y: { grid: { display: false } },
        },
      },
    });
  }

  const inits = {
    timeline: initTimeline,
    blend: initBlend,
    equity: initEquity,
    wins: initWins,
    scatter: initScatter,
    playoff_worthiness: initPlayoffWorthiness,
  };

  if (inits[activeView]) {
    inits[activeView]();
  }
})();