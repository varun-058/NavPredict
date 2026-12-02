// NavPredict — Phase 4 Predictions Dashboard & Chart.js Trend

document.addEventListener("DOMContentLoaded", () => {
    const form = document.getElementById("predictionForm");
    const sourceInput = document.getElementById("predSource");
    const destInput = document.getElementById("predDestination");
    const predictBtn = document.getElementById("predictBtn");
    const predictSpinner = document.getElementById("predictSpinner");
    const errorAlert = document.getElementById("predictionErrorAlert");

    const resultsContainer = document.getElementById("predictionResultsContainer");
    const methodBadge = document.getElementById("predictionMethodBadge");
    const overviewRow = document.getElementById("overviewCardsRow");
    const timelineRow = document.getElementById("timelineCardsRow");
    const riskCategoryBadge = document.getElementById("riskCategoryBadge");
    const riskBody = document.getElementById("riskAnalysisBody");
    const recsRow = document.getElementById("predRecommendationsRow");
    const compBody = document.getElementById("predRouteComparisonBody");

    const trainBtn = document.getElementById("trainModelBtn");
    const trainSpinner = document.getElementById("trainSpinner");
    const trainFeedback = document.getElementById("trainFeedbackAlert");
    const modelPerfBody = document.getElementById("modelPerformanceBody");

    let trendChart = null;

    async function loadModelPerformance() {
        try {
            const resp = await fetch("/api/predictions/model-performance");
            const data = await resp.json();
            if (!data.success) return;

            const m = data.model;
            const readyText =
                data.stored_observations >= data.minimum_required
                    ? "Sufficient observations for training"
                    : `Need ${data.minimum_required - data.stored_observations} more observations`;

            const baselineText = m.baseline_metrics
                ? `<div class="col-12"><div class="p-2 rounded bg-light small text-muted">
                       <strong>Baseline Comparison (DummyRegressor):</strong>
                       MAE = ${m.baseline_metrics.mae}, RMSE = ${m.baseline_metrics.rmse}, R&sup2; = ${m.baseline_metrics.r2_score}
                   </div></div>`
                : "";

            modelPerfBody.innerHTML = `
                <div class="col-md-3">
                    <div class="p-3 rounded bg-light h-100">
                        <div class="text-muted">Algorithm</div>
                        <strong>${m.model_name}</strong>
                    </div>
                </div>
                <div class="col-md-3">
                    <div class="p-3 rounded bg-light h-100">
                        <div class="text-muted">Stored Observations</div>
                        <strong>${data.stored_observations}</strong>
                        <div class="text-muted" style="font-size:0.75rem;">${readyText}</div>
                    </div>
                </div>
                <div class="col-md-2">
                    <div class="p-3 rounded bg-light h-100">
                        <div class="text-muted">MAE</div>
                        <strong>${m.mae !== null ? m.mae : "N/A"}</strong>
                    </div>
                </div>
                <div class="col-md-2">
                    <div class="p-3 rounded bg-light h-100">
                        <div class="text-muted">RMSE</div>
                        <strong>${m.rmse !== null ? m.rmse : "N/A"}</strong>
                    </div>
                </div>
                <div class="col-md-2">
                    <div class="p-3 rounded bg-light h-100">
                        <div class="text-muted">R&sup2; Score</div>
                        <strong>${m.r2_score !== null ? m.r2_score : "N/A"}</strong>
                        <div class="text-muted" style="font-size:0.72rem;">${m.trained_at || "Not trained"}</div>
                    </div>
                </div>
                ${baselineText}
            `;
        } catch (err) {
            modelPerfBody.innerHTML = `<div class="col-12 text-muted">Unable to load model metrics.</div>`;
        }
    }

    function renderOverview(primary) {
        const pred = primary.prediction;
        const p30 = primary.predicted_30m;

        methodBadge.textContent = pred.method;
        overviewRow.innerHTML = `
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3 h-100">
                    <span class="badge bg-success-subtle text-success-emphasis align-self-start mb-2">LIVE OBSERVATION</span>
                    <div class="text-muted small">Current Condition</div>
                    <h5 class="fw-bold mb-1">${primary.current_condition}</h5>
                    <div class="small text-muted">Speed: ${primary.current_speed !== null ? primary.current_speed + " km/h" : "N/A"}</div>
                </div>
            </div>
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3 h-100">
                    <span class="badge bg-primary-subtle text-primary-emphasis align-self-start mb-2">MACHINE LEARNING PREDICTION</span>
                    <div class="text-muted small">Predicted Condition (+30m)</div>
                    <h5 class="fw-bold mb-1">${p30 ? p30.predicted_condition : "Unavailable"}</h5>
                    <div class="small text-muted">Expected Speed: ${p30 ? p30.predicted_speed + " km/h" : "N/A"}</div>
                </div>
            </div>
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3 h-100">
                    <span class="badge bg-primary-subtle text-primary-emphasis align-self-start mb-2">MACHINE LEARNING PREDICTION</span>
                    <div class="text-muted small">Expected Travel Duration</div>
                    <h5 class="fw-bold mb-1">${p30 ? p30.predicted_travel_time_min + " min" : "N/A"}</h5>
                    <div class="small text-muted">Expected Delay: ${p30 ? "+" + p30.predicted_delay_min + " min" : "N/A"}</div>
                </div>
            </div>
            <div class="col-sm-6 col-lg-3">
                <div class="card border-0 shadow-sm p-3 h-100">
                    <span class="badge bg-secondary-subtle text-secondary-emphasis align-self-start mb-2">HISTORICAL DATA</span>
                    <div class="text-muted small">Historical Avg Speed</div>
                    <h5 class="fw-bold mb-1">${primary.historical_avg_speed !== null ? primary.historical_avg_speed + " km/h" : "No History"}</h5>
                    <div class="small text-muted">Past observations: ${primary.historical_observations_count}</div>
                </div>
            </div>
        `;
    }

    function renderTimelineChart(primary) {
        const timeline = primary.prediction?.timeline || [];
        const ctx = document.getElementById("predictionTrendChart").getContext("2d");

        if (trendChart) trendChart.destroy();

        if (timeline.length === 0) {
            timelineRow.innerHTML = `<div class="col-12 text-muted small">Prediction timeline unavailable (missing live/historical speed).</div>`;
            return;
        }

        trendChart = new Chart(ctx, {
            type: "line",
            data: {
                labels: timeline.map((t) => `+${t.horizon_minutes} min (${t.target_time_label})`),
                datasets: [
                    {
                        label: "Predicted Congestion (%)",
                        data: timeline.map((t) => t.predicted_congestion),
                        borderColor: "#2563eb",
                        backgroundColor: "rgba(37, 99, 235, 0.12)",
                        fill: true,
                        tension: 0.3,
                    },
                    {
                        label: "Predicted Speed (km/h)",
                        data: timeline.map((t) => t.predicted_speed),
                        borderColor: "#16a34a",
                        backgroundColor: "transparent",
                        tension: 0.3,
                    },
                ],
            },
            options: {
                responsive: true,
                plugins: { legend: { position: "bottom" } },
                scales: { y: { beginAtZero: true } },
            },
        });

        timelineRow.innerHTML = timeline
            .map(
                (t) => `
                <div class="col-6 col-sm-3">
                    <div class="p-2 rounded bg-light text-center small">
                        <div class="fw-bold">+${t.horizon_minutes} min</div>
                        <div class="text-muted" style="font-size:0.74rem;">${t.target_time_label}</div>
                        <div class="fw-semibold mt-1" style="color:${t.color};">${t.predicted_congestion}%</div>
                        <div class="text-muted">${t.predicted_speed} km/h</div>
                    </div>
                </div>`
            )
            .join("");
    }

    function renderRisk(primary) {
        const risk = primary.risk;
        if (!risk || !risk.available) {
            riskCategoryBadge.textContent = "Unavailable";
            riskCategoryBadge.className = "badge bg-secondary";
            riskBody.innerHTML = `<p class="text-muted mb-0">${risk?.explanation || "Risk score unavailable."}</p>`;
            return;
        }

        riskCategoryBadge.textContent = risk.category;
        riskCategoryBadge.style.backgroundColor = risk.color;
        riskCategoryBadge.style.color = "#ffffff";

        const factorsHtml = risk.factors
            .map(
                (f) => `
                <div class="d-flex justify-content-between py-1 border-bottom">
                    <span>${f.name} (${f.normalized_weight_pct}%)</span>
                    <strong>${f.factor_score}/100 (+${f.contribution})</strong>
                </div>`
            )
            .join("");

        riskBody.innerHTML = `
            <div class="d-flex align-items-baseline gap-2 mb-2">
                <span class="display-6 fw-bold font-heading" style="color:${risk.color};">${risk.score}</span>
                <span class="text-muted">/ 100</span>
            </div>
            <div class="progress mb-3" style="height: 10px;">
                <div class="progress-bar" role="progressbar" style="width:${risk.score}%;background-color:${risk.color};"></div>
            </div>
            <p class="text-muted mb-2">${risk.explanation}</p>
            <div class="mt-2">${factorsHtml}</div>
        `;
    }

    function renderRouteComparison(routes, recs) {
        if (recs && recs.available) {
            recsRow.innerHTML = `
                <div class="col-md-4">
                    <div class="p-2 rounded bg-info-subtle small h-100">
                        <strong class="text-info-emphasis">Fastest Predicted:</strong> ${recs.fastest_predicted.name}<br>
                        <span class="text-muted">${recs.fastest_predicted.reason}</span>
                    </div>
                </div>
                <div class="col-md-4">
                    <div class="p-2 rounded bg-success-subtle small h-100">
                        <strong class="text-success-emphasis">Lowest Traffic Risk:</strong> ${recs.lowest_risk.name}<br>
                        <span class="text-muted">${recs.lowest_risk.reason}</span>
                    </div>
                </div>
                <div class="col-md-4">
                    <div class="p-2 rounded bg-primary-subtle small h-100">
                        <strong class="text-primary-emphasis">Balanced Route:</strong> ${recs.balanced.name}<br>
                        <span class="text-muted">${recs.balanced.reason}</span>
                    </div>
                </div>
            `;
        } else {
            recsRow.innerHTML = `<div class="col-12 small text-muted">${recs?.reason || "Recommendations unavailable."}</div>`;
        }

        compBody.innerHTML = routes
            .map((r) => {
                const p30 = r.predicted_30m;
                return `
                    <tr>
                        <td class="fw-semibold">${r.name}</td>
                        <td>${r.distance_km} km</td>
                        <td>${r.baseline_duration_min} min</td>
                        <td>${r.current_condition}</td>
                        <td>${p30 ? `${p30.predicted_condition} (${p30.predicted_congestion}%)` : "Unavailable"}</td>
                        <td>${p30 ? `${p30.predicted_travel_time_min} min` : "N/A"}</td>
                        <td>${r.risk.available ? `<strong>${r.risk.score}/100</strong> (${r.risk.category})` : "Unavailable"}</td>
                    </tr>`;
            })
            .join("");
    }

    async function runPredictionAnalysis() {
        errorAlert.classList.add("d-none");
        const source = sourceInput.value.trim();
        const destination = destInput.value.trim();
        if (!source || !destination) {
            errorAlert.textContent = "Please enter both starting location and destination.";
            errorAlert.classList.remove("d-none");
            return;
        }

        predictBtn.disabled = true;
        predictSpinner.classList.remove("d-none");
        try {
            const resp = await fetch("/api/predictions/analyze-route", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ source, destination }),
            });
            const data = await resp.json();
            if (!resp.ok || !data.success) {
                errorAlert.textContent = data.error || "Unable to generate route predictions.";
                errorAlert.classList.remove("d-none");
                return;
            }

            resultsContainer.classList.remove("d-none");
            const primary = data.routes[0];
            renderOverview(primary);
            renderTimelineChart(primary);
            renderRisk(primary);
            renderRouteComparison(data.routes, data.recommendations);
        } catch (err) {
            errorAlert.textContent = "Network error while generating predictions.";
            errorAlert.classList.remove("d-none");
        } finally {
            predictBtn.disabled = false;
            predictSpinner.classList.add("d-none");
        }
    }

    form.addEventListener("submit", (e) => {
        e.preventDefault();
        runPredictionAnalysis();
    });

    trainBtn.addEventListener("click", async () => {
        trainBtn.disabled = true;
        trainSpinner.classList.remove("d-none");
        trainFeedback.classList.add("d-none");
        try {
            const resp = await fetch("/api/predictions/train-model", { method: "POST" });
            const data = await resp.json();
            trainFeedback.classList.remove("d-none", "alert-info", "alert-warning", "alert-success");
            trainFeedback.classList.add(data.trained ? "alert-success" : "alert-warning");
            trainFeedback.textContent = data.message;
            await loadModelPerformance();
        } catch (err) {
            trainFeedback.classList.remove("d-none");
            trainFeedback.classList.add("alert-warning");
            trainFeedback.textContent = "Failed to trigger model training.";
        } finally {
            trainBtn.disabled = false;
            trainSpinner.classList.add("d-none");
        }
    });

    loadModelPerformance();
    if (sourceInput.value.trim() && destInput.value.trim()) {
        runPredictionAnalysis();
    }
});
