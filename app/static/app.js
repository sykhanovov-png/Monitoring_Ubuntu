"use strict";

/**
 * Фронтенд system-monitor.
 *
 * Все запросы — по ОТНОСИТЕЛЬНЫМ путям (api/metrics), поэтому дашборд
 * корректно работает и по http://localhost:8000, и по http://10.100.30.222:8000.
 */
(() => {
  const MAX_POINTS = 60;
  const POLL_MS = 2000;

  // В шапке показываем фактический host — видно, что открыто через нужный адрес.
  const hostEl = document.getElementById("host");
  if (hostEl) hostEl.textContent = window.location.host || "localhost";

  // Опциональный токен доступа: если в URL есть ?token=... — добавляем его
  // к запросам API (работает, когда на сервере включён AUTH_TOKEN).
  const TOKEN = new URLSearchParams(window.location.search).get("token") || "";
  const METRICS_URL = "api/metrics" + (TOKEN ? "?token=" + encodeURIComponent(TOKEN) : "");

  // --- Утилиты ------------------------------------------------------------

  function fmtBytes(bytes) {
    if (bytes === null || bytes === undefined) return "—";
    const units = ["B", "KB", "MB", "GB", "TB", "PB"];
    let value = Number(bytes);
    let idx = 0;
    while (value >= 1024 && idx < units.length - 1) {
      value /= 1024;
      idx += 1;
    }
    return value.toFixed(1) + " " + units[idx];
  }

  function fmtUptime(seconds) {
    if (!seconds && seconds !== 0) return "—";
    const d = Math.floor(seconds / 86400);
    const h = Math.floor((seconds % 86400) / 3600);
    const m = Math.floor((seconds % 3600) / 60);
    const parts = [];
    if (d) parts.push(d + "д");
    if (h) parts.push(h + "ч");
    parts.push(m + "м");
    return parts.join(" ");
  }

  function toast(message, kind) {
    const box = document.getElementById("toasts");
    if (!box) return;
    const el = document.createElement("div");
    el.className = "toast" + (kind === "info" ? " info" : "");
    el.textContent = message;
    box.appendChild(el);
    setTimeout(() => el.remove(), 4500);
  }

  // --- Графики Chart.js ---------------------------------------------------

  function chartConfig(label, color) {
    return {
      type: "line",
      data: {
        labels: [],
        datasets: [
          {
            label,
            data: [],
            borderColor: color,
            backgroundColor: color + "33",
            fill: true,
            tension: 0.35,
            pointRadius: 0,
            borderWidth: 2,
          },
        ],
      },
      options: {
        responsive: true,
        animation: false,
        maintainAspectRatio: false,
        scales: {
          x: { display: false },
          y: {
            min: 0,
            max: 100,
            ticks: { color: "#9aa4b2" },
            grid: { color: "#2a2f3a" },
          },
        },
        plugins: { legend: { labels: { color: "#e6e6e6" } } },
      },
    };
  }

  let cpuChart = null;
  let ramChart = null;

  if (window.Chart) {
    cpuChart = new Chart(document.getElementById("cpuChart"), chartConfig("CPU %", "#4ade80"));
    ramChart = new Chart(document.getElementById("ramChart"), chartConfig("RAM %", "#60a5fa"));
  } else {
    toast("Chart.js не загрузился (нет доступа к CDN)", "info");
  }

  function pushPoint(chart, value) {
    if (!chart) return;
    const dataset = chart.data.datasets[0];
    chart.data.labels.push(new Date().toLocaleTimeString());
    dataset.data.push(value);
    while (dataset.data.length > MAX_POINTS) {
      dataset.data.shift();
      chart.data.labels.shift();
    }
    chart.update();
  }

  // --- Отрисовка ----------------------------------------------------------

  function render(data) {
    const cpuData = data.cpu || {};
    const memData = data.memory || {};
    const diskData = data.disk || {};
    const sysData = data.system || {};
    const healthData = data.health || {};

    // CPU
    const cpuPercent = Number(cpuData.percent || 0);
    setText("cpu-value", cpuPercent.toFixed(1) + " %");
    const load = cpuData.load_avg || {};
    const temp = cpuData.temperature_c;
    setText(
      "cpu-sub",
      "load: " + (load["1min"] ?? "—") + " / " + (load["5min"] ?? "—") + " / " + (load["15min"] ?? "—") +
        " · ядер: " + (cpuData.count ?? "—") +
        " · t: " + (temp !== null && temp !== undefined ? temp + "°C" : "n/a")
    );

    // RAM
    const ramPercent = Number(memData.percent || 0);
    setText("ram-value", ramPercent.toFixed(1) + " %");
    setText(
      "ram-sub",
      "used " + fmtBytes(memData.used) + " / " + fmtBytes(memData.total) +
        " · cached " + fmtBytes(memData.cached)
    );

    // Swap
    const swap = memData.swap;
    if (swap) {
      setText("swap-value", Number(swap.percent || 0).toFixed(1) + " %");
      setText(
        "swap-sub",
        "used " + fmtBytes(swap.used) + " / " + fmtBytes(swap.total) +
          " · free " + fmtBytes(swap.free)
      );
    } else {
      setText("swap-value", "n/a");
      setText("swap-sub", "swap не сконфигурирован");
    }

    // Disk — самый заполненный раздел
    const parts = diskData.partitions || [];
    let worst = null;
    for (const part of parts) {
      if (!worst || Number(part.percent) > Number(worst.percent)) worst = part;
    }
    setText("disk-value", worst ? Number(worst.percent).toFixed(1) + " %" : "—");
    setText(
      "disk-sub",
      worst
        ? worst.mountpoint + " (" + fmtBytes(worst.used) + " / " + fmtBytes(worst.total) + "), разделов: " + parts.length
        : "нет данных"
    );

    // Health
    const score = healthData.score;
    const status = healthData.status || "red";
    const healthValue = document.getElementById("health-value");
    if (healthValue) {
      healthValue.textContent = score !== undefined ? score + " / 100" : "—";
      healthValue.className = "value status-" + status;
    }
    const failed = (healthData.checks || []).filter((check) => !check.ok).map((check) => check.name);
    setText(
      "health-sub",
      failed.length ? "проблемы: " + failed.join(", ") : "все проверки в норме"
    );

    // Графики
    pushPoint(cpuChart, cpuPercent);
    pushPoint(ramChart, ramPercent);

    // Топ процессов. Строим DOM-узлы через textContent — это безопасно
    // от HTML-инъекций и не требует ручного экранирования.
    const procs = ((sysData.processes || {}).top_cpu) || [];
    const tbody = document.getElementById("proc-table");
    if (tbody) {
      tbody.textContent = "";
      if (!procs.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = 5;
        cell.textContent = "Нет данных";
        row.appendChild(cell);
        tbody.appendChild(row);
      } else {
        for (const proc of procs) {
          const row = document.createElement("tr");
          appendCell(row, proc.pid ?? "");
          appendCell(row, proc.name ?? "");
          appendCell(row, proc.username ?? "");
          appendCell(row, Number(proc.cpu_percent || 0).toFixed(1), "num");
          appendCell(row, Number(proc.memory_percent || 0).toFixed(1), "num");
          tbody.appendChild(row);
        }
      }
    }

    // Запущенные приложения (процессы, сгруппированные по имени)
    const apps = sysData.apps || [];
    setText("apps-total", "(всего: " + (sysData.apps_total ?? apps.length) + ")");
    const appsBody = document.getElementById("apps-table");
    if (appsBody) {
      appsBody.textContent = "";
      if (!apps.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");
        cell.colSpan = 5;
        cell.textContent = "Нет данных";
        row.appendChild(cell);
        appsBody.appendChild(row);
      } else {
        for (const app of apps) {
          const row = document.createElement("tr");
          appendCell(row, app.name ?? "");
          appendCell(row, app.count ?? 0, "num");
          appendCell(row, Number(app.cpu_percent || 0).toFixed(1), "num");
          appendCell(row, Number(app.memory_percent || 0).toFixed(1), "num");
          appendCell(row, (app.pids || []).join(", "));
          appsBody.appendChild(row);
        }
      }
    }
  }

  function setText(id, text) {
    const el = document.getElementById(id);
    if (el) el.textContent = text;
  }

  function appendCell(row, text, className) {
    const cell = document.createElement("td");
    if (className) cell.className = className;
    cell.textContent = String(text);
    row.appendChild(cell);
  }

  // --- Опрос API ----------------------------------------------------------

  async function tick() {
    try {
      const response = await fetch(METRICS_URL, { cache: "no-store" });
      if (response.status === 401) {
        throw new Error("требуется токен (открой страницу с ?token=...)");
      }
      if (!response.ok) throw new Error("HTTP " + response.status);
      const data = await response.json();
      render(data);
    } catch (error) {
      toast("Не удалось получить метрики: " + error.message);
    }
  }

  tick();
  setInterval(tick, POLL_MS);
})();
