// NavPredict — Phase 5 Time-Shifted Corridor Checking & Congestion Forecasting

document.addEventListener("DOMContentLoaded", () => {
    const mapEl = document.getElementById("corridorMap");
    if (!mapEl) return;

    const map = L.map("corridorMap", { zoomControl: true }).setView([20.5937, 78.9629], 5);
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    }).addTo(map);

    // 5 Separate Map Layers
    const liveLayer = L.layerGroup().addTo(map);
    const predictedLayer = L.layerGroup().addTo(map);
    const sectionsLayer = L.layerGroup().addTo(map);
    const hotspotsLayer = L.layerGroup().addTo(map);
    const incidentsLayer = L.layerGroup().addTo(map);
    const endpointsLayer = L.layerGroup().addTo(map);

    const layerLiveCheck = document.getElementById("layerLiveTraffic");
    const layerPredCheck = document.getElementById("layerPredictedTraffic");
    const layerSecCheck = document.getElementById("layerCorridorSections");
    const layerHotCheck = document.getElementById("layerHotspots");
    const layerIncCheck = document.getElementById("layerIncidents");

    function bindLayerToggle(checkbox, layer) {
        checkbox.addEventListener("change", () => {
            if (checkbox.checked) map.addLayer(layer);
            else map.removeLayer(layer);
        });
    }
    bindLayerToggle(layerLiveCheck, liveLayer);
    bindLayerToggle(layerPredCheck, predictedLayer);
    bindLayerToggle(layerSecCheck, sectionsLayer);
    bindLayerToggle(layerHotCheck, hotspotsLayer);
    bindLayerToggle(layerIncCheck, incidentsLayer);

    // DOM Elements
    const form = document.getElementById("corridorForm");
    const sourceInput = document.getElementById("corrSource");
    const destInput = document.getElementById("corrDestination");
    const depInput = document.getElementById("corrDeparture");
    const analyzeBtn = document.getElementById("analyzeCorridorBtn");
    const spinner = document.getElementById("corrSpinner");
    const errorAlert = document.getElementById("corridorErrorAlert");
    const warningAlert = document.getElementById("corridorWarningAlert");

    const summaryCard = document.getElementById("corrSummaryCard");
    const summaryBody = document.getElementById("corrSummaryBody");
    const healthCard = document.getElementById("corrHealthCard");
    const healthBadge = document.getElementById("corrHealthBadge");
    const healthBody = document.getElementById("corrHealthBody");
    const riskCard = document.getElementById("corrRiskCard");
    const riskBadge = document.getElementById("corrRiskBadge");
    const riskBody = document.getElementById("corrRiskBody");
    const hotspotsCard = document.getElementById("corrHotspotsCard");
    const hotspotCount = document.getElementById("corrHotspotCount");
    const hotspotsBody = document.getElementById("corrHotspotsBody");
    const bottomPanels = document.getElementById("corridorBottomPanels");

    let congestionChart = null;
    let speedChart = null;
    let departureChart = null;
    let altHealthChart = null;

    function clearLayers() {
        liveLayer.clearLayers();
        predictedLayer.clearLayers();
        sectionsLayer.clearLayers();
        hotspotsLayer.clearLayers();
        incidentsLayer.clearLayers();
        endpointsLayer.clearLayers();
    }

    function renderCorridorMap(data) {
        clearLayers();
        const bounds = L.latLngBounds();

        if (data.origin && data.destination_info) {
            const sM = L.circleMarker([data.origin.latitude, data.origin.longitude], {
                radius: 9, fillColor: "#2563eb", color: "#fff", weight: 3, fillOpacity: 1,
            }).bindPopup(`<strong>Start:</strong> ${data.origin.display_name}`);
            const eM = L.circleMarker([data.destination_info.latitude, data.destination_info.longitude], {
                radius: 9, fillColor: "#dc2626", color: "#fff", weight: 3, fillOpacity: 1,
            }).bindPopup(`<strong>Destination:</strong> ${data.destination_info.display_name}`);
            endpointsLayer.addLayer(sM);
            endpointsLayer.addLayer(eM);
        }

        data.sections.forEach((sec) => {
            if (!sec.segment_geometry) return;

            // 1. Live Traffic Layer
            const livePoly = L.geoJSON(sec.segment_geometry, {
                style: { color: sec.current_color || "#64748b", weight: 7, opacity: 0.55 },
            }).bindPopup(
                `<strong>[LIVE] ${sec.section_name}</strong><br>` +
                `Condition: ${sec.current_condition}<br>` +
                `Speed: ${sec.current_speed !== null ? sec.current_speed + " km/h" : "Unavailable"}`
            );
            liveLayer.addLayer(livePoly);

            // 2. Predicted Traffic Layer
            const predPoly = L.geoJSON(sec.segment_geometry, {
                style: { color: sec.predicted_color || "#64748b", weight: 5, opacity: 0.9, dashArray: "7, 5" },
            }).bindPopup(
                `<strong>[PREDICTED at ${sec.expected_arrival_time}] ${sec.section_name}</strong><br>` +
                `Predicted: ${sec.predicted_condition} (${sec.predicted_congestion ?? "N/A"}%)<br>` +
                `Expected Speed: ${sec.predicted_speed !== null ? sec.predicted_speed + " km/h" : "Unavailable"}<br>` +
                `Method: ${sec.prediction_method}`
            );
            predictedLayer.addLayer(predPoly);

            // 3. Corridor Section Markers
            const secMarker = L.circleMarker([sec.rep_latitude, sec.rep_longitude], {
                radius: 7, fillColor: sec.predicted_color || "#2563eb", color: "#0f172a", weight: 2, fillOpacity: 0.95,
            }).bindPopup(
                `<strong>${sec.section_name}</strong> (${sec.section_distance_km} km)<br>` +
                `Expected Arrival: <strong>${sec.expected_arrival_time}</strong><br>` +
                `Current: ${sec.current_condition}<br>` +
                `Predicted: ${sec.predicted_condition}<br>` +
                `Expected Delay: ${sec.expected_delay !== null ? sec.expected_delay + " min" : "N/A"}<br>` +
                `Corridor Risk: ${data.traffic_risk?.score ?? "N/A"}/100`
            );
            sectionsLayer.addLayer(secMarker);

            if (livePoly.getBounds().isValid()) bounds.extend(livePoly.getBounds());
        });

        // 4. Hotspots Layer
        (data.hotspots || []).forEach((hs) => {
            const hsMarker = L.circleMarker([hs.latitude, hs.longitude], {
                radius: 11, fillColor: "#f97316", color: "#dc2626", weight: 3, fillOpacity: 0.85,
            }).bindPopup(
                `<strong>Hotspot: ${hs.section_name}</strong><br>` +
                `Expected Arrival: ${hs.expected_arrival_time}<br>` +
                `Predicted: ${hs.predicted_condition} (${hs.predicted_congestion}%)<br>` +
                `Delay: ${hs.expected_delay ?? 0} min`
            );
            hotspotsLayer.addLayer(hsMarker);
        });

        // 5. Incidents Layer
        (data.incidents || []).forEach((inc) => {
            const incMarker = L.circleMarker([inc.latitude, inc.longitude], {
                radius: 8, fillColor: "#dc2626", color: "#fef08a", weight: 2.5, fillOpacity: 0.95,
            }).bindPopup(`<strong>${inc.category} (${inc.severity})</strong><br>${inc.description}`);
            incidentsLayer.addLayer(incMarker);
        });

        if (bounds.isValid()) map.fitBounds(bounds, { padding: [36, 36] });
    }

    function renderLeftPanels(data) {
        summaryCard.classList.remove("d-none");
        summaryBody.innerHTML = `
            <div><strong>Route:</strong> ${data.route_identifier}</div>
            <div><strong>Departure:</strong> ${data.departure_time}</div>
            <div><strong>Total Distance:</strong> ${data.total_distance_km} km</div>
            <div><strong>OSRM Baseline:</strong> ${data.baseline_duration_min} min</div>
            <div><strong>Time-Shifted Est. Duration:</strong> ${data.estimated_duration_min} min</div>
            <div><strong>Sections Analyzed:</strong> ${data.sections.length}</div>
        `;

        const h = data.corridor_health;
        healthCard.classList.remove("d-none");
        healthBadge.textContent = h.available ? `${h.score}/100` : "Unavailable";
        healthBadge.style.backgroundColor = h.color;
        healthBadge.style.color = "#fff";
        healthBody.innerHTML = `
            <div class="fw-semibold mb-1" style="color:${h.color};">${h.category}</div>
            <p class="text-muted mb-0">${h.explanation}</p>
        `;

        const r = data.traffic_risk;
        riskCard.classList.remove("d-none");
        riskBadge.textContent = r.available ? `${r.score}/100` : "Unavailable";
        riskBadge.style.backgroundColor = r.color;
        riskBadge.style.color = "#fff";
        riskBody.innerHTML = `
            <div class="fw-semibold mb-1" style="color:${r.color};">${r.category}</div>
            <p class="text-muted mb-0">${r.explanation}</p>
        `;

        hotspotsCard.classList.remove("d-none");
        hotspotCount.textContent = data.hotspots.length;
        if (data.hotspots.length === 0) {
            hotspotsBody.innerHTML = `<p class="text-muted mb-0">No severe congestion hotspots predicted along this corridor.</p>`;
        } else {
            hotspotsBody.innerHTML = data.hotspots
                .map(
                    (hs) => `
                    <div class="p-2 rounded bg-light mb-2">
                        <div class="fw-semibold" style="color:${hs.predicted_color};">${hs.section_name} &bull; ${hs.expected_arrival_time}</div>
                        <div>${hs.predicted_condition} (${hs.predicted_congestion}%) &bull; Delay: +${hs.expected_delay ?? 0} min</div>
                    </div>`
                )
                .join("");
        }
    }

    function renderTimelineAndCharts(data) {
        bottomPanels.classList.remove("d-none");
        const container = document.getElementById("corrTimelineContainer");
        container.innerHTML = data.sections
            .map(
                (sec) => `
                <div class="col-sm-6 col-md-4 col-xl-2">
                    <div class="p-3 rounded border h-100 small" style="border-top: 4px solid ${sec.predicted_color};">
                        <div class="fw-bold">${sec.expected_arrival_time}</div>
                        <div class="text-muted mb-1">${sec.section_name} (${sec.cumulative_distance_km} km)</div>
                        <span class="badge mb-1" style="background-color:${sec.predicted_color};color:#fff;">${sec.predicted_condition}</span>
                        <div class="text-muted">Live: ${sec.current_condition}</div>
                        <div class="text-muted">Delay: ${sec.expected_delay !== null ? "+" + sec.expected_delay + " min" : "N/A"}</div>
                    </div>
                </div>`
            )
            .join("");

        const labels = data.sections.map((s) => `${s.section_name} (${s.expected_arrival_time})`);

        if (congestionChart) congestionChart.destroy();
        congestionChart = new Chart(document.getElementById("corrCongestionChart").getContext("2d"), {
            type: "line",
            data: {
                labels,
                datasets: [
                    {
                        label: "Predicted Congestion (%)",
                        data: data.sections.map((s) => s.predicted_congestion),
                        borderColor: "#dc2626",
                        backgroundColor: "rgba(220, 38, 38, 0.12)",
                        fill: true,
                        tension: 0.3,
                    },
                    {
                        label: "Current Observed (%)",
                        data: data.sections.map((s) => s.current_congestion),
                        borderColor: "#2563eb",
                        borderDash: [5, 5],
                        tension: 0.3,
                    },
                ],
            },
            options: { responsive: true, scales: { y: { beginAtZero: true, max: 100 } } },
        });

        if (speedChart) speedChart.destroy();
        speedChart = new Chart(document.getElementById("corrSpeedChart").getContext("2d"), {
            type: "line",
            data: {
                labels,
                datasets: [
                    {
                        label: "Current Observed Speed (km/h)",
                        data: data.sections.map((s) => s.current_speed),
                        borderColor: "#16a34a",
                        tension: 0.3,
                    },
                    {
                        label: "Predicted Speed (km/h)",
                        data: data.sections.map((s) => s.predicted_speed),
                        borderColor: "#f97316",
                        tension: 0.3,
                    },
                ],
            },
            options: { responsive: true, scales: { y: { beginAtZero: true } } },
        });
    }

    function renderDepartureComparison(depData) {
        const tbody = document.getElementById("departureTableBody");
        const recBadge = document.getElementById("recommendedDepartureBadge");
        document.getElementById("departureNote").textContent = depData.note || "";

        if (depData.recommended_departure) {
            recBadge.textContent = `Recommended: ${depData.recommended_departure.label} (${depData.recommended_departure.departure_time})`;
        } else {
            recBadge.textContent = "Recommendation unavailable";
        }

        tbody.innerHTML = depData.comparisons
            .map(
                (c) => `
                <tr>
                    <td class="fw-semibold">${c.label}</td>
                    <td>${c.departure_time}</td>
                    <td>${c.estimated_duration_min} min</td>
                    <td>${c.corridor_health_score !== null ? `${c.corridor_health_score}/100` : "Unavailable"}</td>
                    <td>${c.traffic_risk_score !== null ? `${c.traffic_risk_score}/100` : "Unavailable"}</td>
                    <td>${c.hotspot_count}</td>
                </tr>`
            )
            .join("");

        if (departureChart) departureChart.destroy();
        departureChart = new Chart(document.getElementById("departureDurationChart").getContext("2d"), {
            type: "bar",
            data: {
                labels: depData.comparisons.map((c) => c.departure_time),
                datasets: [
                    {
                        label: "Estimated Duration (min)",
                        data: depData.comparisons.map((c) => c.estimated_duration_min),
                        backgroundColor: "#2563eb",
                    },
                ],
            },
            options: { responsive: true, scales: { y: { beginAtZero: true } } },
        });
    }

    function renderAltCorridors(altData) {
        const recsRow = document.getElementById("altCorridorRecsRow");
        const tbody = document.getElementById("altCorridorTableBody");
        const recs = altData.recommendations;

        if (recs && recs.available) {
            recsRow.innerHTML = `
                <div class="col-md-4"><div class="p-2 rounded bg-success-subtle small"><strong>Healthiest Corridor:</strong> ${recs.healthiest_corridor.name}<br><span class="text-muted">${recs.healthiest_corridor.reason}</span></div></div>
                <div class="col-md-4"><div class="p-2 rounded bg-info-subtle small"><strong>Lowest Traffic Risk:</strong> ${recs.lowest_risk.name}<br><span class="text-muted">${recs.lowest_risk.reason}</span></div></div>
                <div class="col-md-4"><div class="p-2 rounded bg-primary-subtle small"><strong>Best Travel Time:</strong> ${recs.best_travel_time.name}<br><span class="text-muted">${recs.best_travel_time.reason}</span></div></div>
            `;
        } else {
            recsRow.innerHTML = `<div class="col-12 small text-muted">${recs?.reason || "Unavailable"}</div>`;
        }

        tbody.innerHTML = altData.routes
            .map(
                (r) => `
                <tr>
                    <td class="fw-semibold">${r.name}</td>
                    <td>${r.total_distance_km} km</td>
                    <td>${r.estimated_duration_min} min</td>
                    <td>${r.avg_predicted_congestion !== null ? r.avg_predicted_congestion + "%" : "Unavailable"}</td>
                    <td>${r.hotspots.length}</td>
                    <td>${r.corridor_health.available ? `${r.corridor_health.score}/100` : "Unavailable"}</td>
                    <td>${r.traffic_risk.available ? `${r.traffic_risk.score}/100` : "Unavailable"}</td>
                </tr>`
            )
            .join("");

        if (altHealthChart) altHealthChart.destroy();
        altHealthChart = new Chart(document.getElementById("altCorridorHealthChart").getContext("2d"), {
            type: "bar",
            data: {
                labels: altData.routes.map((r) => r.name),
                datasets: [
                    {
                        label: "Corridor Health Score",
                        data: altData.routes.map((r) => r.corridor_health.score || 0),
                        backgroundColor: "#16a34a",
                    },
                ],
            },
            options: { responsive: true, scales: { y: { beginAtZero: true, max: 100 } } },
        });
    }

    form.addEventListener("submit", async (e) => {
        e.preventDefault();
        await runCorridorWorkflow();
    });

    async function runCorridorWorkflow() {
        errorAlert.classList.add("d-none");
        warningAlert.classList.add("d-none");

        const source = sourceInput.value.trim();
        const destination = destInput.value.trim();
        const departureTime = depInput.value;

        if (!source || !destination) {
            errorAlert.textContent = "Please enter both starting location and destination.";
            errorAlert.classList.remove("d-none");
            return;
        }

        analyzeBtn.disabled = true;
        spinner.classList.remove("d-none");
        try {
            // 1. Analyze primary corridor
            const resp = await fetch("/api/corridor/analyze", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ source, destination, departure_time: departureTime }),
            });
            const data = await resp.json();
            if (!resp.ok || !data.success) {
                errorAlert.textContent = data.error || "Unable to analyze corridor.";
                errorAlert.classList.remove("d-none");
                return;
            }

            if (data.warning) {
                warningAlert.textContent = data.warning;
                warningAlert.classList.remove("d-none");
            }

            renderCorridorMap(data);
            renderLeftPanels(data);
            renderTimelineAndCharts(data);

            // Reconstruct geometry from sections for departure comparison
            const fullCoords = data.sections.flatMap((s) => s.segment_geometry.coordinates);
            const fullGeom = { type: "LineString", coordinates: fullCoords };

            const [depResp, altResp] = await Promise.all([
                fetch("/api/corridor/compare-departures", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        geometry: fullGeom,
                        duration_sec: data.baseline_duration_min * 60,
                        custom_departure_time: departureTime,
                    }),
                }),
                fetch("/api/corridor/compare-routes", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ source, destination, departure_time: departureTime }),
                }),
            ]);

            const depData = await depResp.json();
            if (depResp.ok && depData.success) renderDepartureComparison(depData);

            const altData = await altResp.json();
            if (altResp.ok && altData.success) renderAltCorridors(altData);
        } catch (err) {
            errorAlert.textContent = "Network error while running corridor analysis.";
            errorAlert.classList.remove("d-none");
        } finally {
            analyzeBtn.disabled = false;
            spinner.classList.add("d-none");
        }
    }

    if (sourceInput.value.trim() && destInput.value.trim()) {
        runCorridorWorkflow();
    }
});
