// NavPredict — Phase 6 Historical Traffic Analytics Dashboard

document.addEventListener("DOMContentLoaded", async () => {
    const periodBadge = document.getElementById("historyDataPeriodBadge");
    const errorAlert = document.getElementById("historyErrorAlert");
    const emptyAlert = document.getElementById("historyEmptyAlert");
    const summaryRow = document.getElementById("historySummaryRow");
    const chartsSection = document.getElementById("historyChartsSection");

    try {
        const resp = await fetch("/api/history/analytics");
        const data = await resp.json();
        if (!resp.ok || !data.success) {
            errorAlert.textContent = data.error || "Failed to load historical analytics.";
            errorAlert.classList.remove("d-none");
            return;
        }

        periodBadge.textContent = data.data_period
            ? `Data Period: ${data.data_period.start} to ${data.data_period.end}`
            : "Data Period: No observations recorded";

        summaryRow.innerHTML = `
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3">
                    <div class="text-muted small">Stored Observations</div>
                    <h4 class="fw-bold mb-0">${data.observation_count}</h4>
                </div>
            </div>
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3">
                    <div class="text-muted small">Routes Searched</div>
                    <h4 class="fw-bold mb-0">${data.route_history.length}</h4>
                </div>
            </div>
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3">
                    <div class="text-muted small">Corridor Analyses</div>
                    <h4 class="fw-bold mb-0">${data.corridor_analyses.length}</h4>
                </div>
            </div>
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3">
                    <div class="text-muted small">Recorded Incidents</div>
                    <h4 class="fw-bold mb-0">${data.incidents.length}</h4>
                </div>
            </div>
        `;

        if (!data.has_observations) {
            emptyAlert.classList.remove("d-none");
        } else {
            chartsSection.classList.remove("d-none");

            // 1. Speed Trend Chart
            new Chart(document.getElementById("historySpeedChart").getContext("2d"), {
                type: "line",
                data: {
                    labels: data.speed_trend.map((s) => s.timestamp),
                    datasets: [
                        {
                            label: "Current Speed (km/h)",
                            data: data.speed_trend.map((s) => s.current_speed),
                            borderColor: "#2563eb",
                            tension: 0.25,
                        },
                        {
                            label: "Free-Flow Speed (km/h)",
                            data: data.speed_trend.map((s) => s.free_flow_speed),
                            borderColor: "#16a34a",
                            borderDash: [5, 5],
                            tension: 0.25,
                        },
                    ],
                },
                options: { responsive: true, scales: { y: { beginAtZero: true } } },
            });

            // 2. Hourly Congestion Chart
            new Chart(document.getElementById("historyHourlyChart").getContext("2d"), {
                type: "bar",
                data: {
                    labels: data.hourly_trends.map((h) => h.hour),
                    datasets: [
                        {
                            label: "Avg Congestion (%)",
                            data: data.hourly_trends.map((h) => h.avg_congestion),
                            backgroundColor: "#f97316",
                        },
                    ],
                },
                options: { responsive: true, scales: { y: { beginAtZero: true, max: 100 } } },
            });

            // 3. Day of Week Chart
            new Chart(document.getElementById("historyDowChart").getContext("2d"), {
                type: "bar",
                data: {
                    labels: data.dow_trends.map((d) => d.day),
                    datasets: [
                        {
                            label: "Avg Congestion (%)",
                            data: data.dow_trends.map((d) => d.avg_congestion),
                            backgroundColor: "#2563eb",
                        },
                    ],
                },
                options: { responsive: true, scales: { y: { beginAtZero: true, max: 100 } } },
            });

            // 4. Congested Roads Table
            document.getElementById("congestedRoadsBody").innerHTML =
                data.frequently_congested_roads
                    .map(
                        (r) => `
                        <tr>
                            <td>${r.road}</td>
                            <td><strong>${r.avg_congestion}%</strong></td>
                            <td>${r.observations}</td>
                        </tr>`
                    )
                    .join("") || `<tr><td colspan="3" class="text-muted">No road data yet.</td></tr>`;
        }

        // Route History Table
        document.getElementById("routeHistoryBody").innerHTML =
            data.route_history
                .map(
                    (r) => `
                    <tr>
                        <td>${r.source} &rarr; ${r.destination}</td>
                        <td>${r.distance_km ?? "--"} km</td>
                        <td>${r.estimated_duration_min ?? "--"} min</td>
                        <td class="text-muted">${r.searched_at}</td>
                    </tr>`
                )
                .join("") || `<tr><td colspan="4" class="text-muted">No routes searched yet.</td></tr>`;

        // Corridor History Table
        document.getElementById("corridorHistoryBody").innerHTML =
            data.corridor_analyses
                .map(
                    (c) => `
                    <tr>
                        <td>${c.source} &rarr; ${c.destination}</td>
                        <td>${c.departure_time}</td>
                        <td>${c.corridor_health_score !== null ? c.corridor_health_score + "/100" : "N/A"}</td>
                        <td>${c.traffic_risk_score !== null ? c.traffic_risk_score + "/100" : "N/A"}</td>
                        <td class="text-muted">${c.analyzed_at}</td>
                    </tr>`
                )
                .join("") || `<tr><td colspan="5" class="text-muted">No corridor analyses yet.</td></tr>`;

        // Incidents Summary
        const incEl = document.getElementById("incidentHistoryBody");
        if (data.incidents.length === 0) {
            incEl.innerHTML = `<p class="text-muted mb-0">No historical traffic incidents stored yet.</p>`;
        } else {
            incEl.innerHTML = data.incidents
                .slice(0, 8)
                .map(
                    (i) => `
                    <div class="p-2 rounded bg-light mb-2">
                        <strong class="text-danger">${i.category} (${i.severity})</strong>: ${i.description}
                        <div class="text-muted" style="font-size:0.75rem;">${i.recorded_at}</div>
                    </div>`
                )
                .join("");
        }

        // Model Training History
        document.getElementById("trainingHistoryBody").innerHTML =
            data.training_history
                .map(
                    (t) => `
                    <tr>
                        <td>${t.model_name}</td>
                        <td>${t.training_data_count}</td>
                        <td>${t.mae ?? "N/A"}</td>
                        <td>${t.rmse ?? "N/A"}</td>
                        <td>${t.r2_score ?? "N/A"}</td>
                        <td class="text-muted">${t.trained_at}</td>
                    </tr>`
                )
                .join("") || `<tr><td colspan="6" class="text-muted">Model has not been trained yet.</td></tr>`;
    } catch (err) {
        errorAlert.textContent = "Network error while loading historical analytics.";
        errorAlert.classList.remove("d-none");
    }
});
