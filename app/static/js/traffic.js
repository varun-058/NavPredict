// NavPredict — Phase 2 & Phase 3 Interactive Map, Routing & Live Traffic Monitoring

document.addEventListener("DOMContentLoaded", () => {
    const mapElement = document.getElementById("trafficMap");
    if (!mapElement) return;

    // 1. Initialize Leaflet Map with OpenStreetMap tiles
    const map = L.map("trafficMap", {
        zoomControl: true,
        scrollWheelZoom: true,
    }).setView([20.5937, 78.9629], 5);

    const tileLayer = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors',
    });

    const tileErrorAlert = document.getElementById("mapTileError");
    let tileErrorShown = false;
    tileLayer.on("tileerror", () => {
        if (!tileErrorShown && tileErrorAlert) {
            tileErrorShown = true;
            tileErrorAlert.classList.remove("d-none");
        }
    });
    tileLayer.addTo(map);

    // State
    let routeLayers = [];
    let trafficSectionLayers = [];
    let predictedSectionLayers = [];
    let incidentLayerGroup = L.layerGroup().addTo(map);
    let markerLayerGroup = L.layerGroup().addTo(map);
    let currentData = null;
    let trafficAnalysisData = null;
    let predictedAnalysisData = null;
    let selectedRouteIndex = 0;
    let isRefreshingTraffic = false;
    let autoRefreshTimer = null;

    // DOM Elements
    const form = document.getElementById("routeAnalysisForm");
    const startInput = document.getElementById("startLocation");
    const endInput = document.getElementById("endLocation");
    const departureInput = document.getElementById("departureTime");
    const analyzeBtn = document.getElementById("analyzeRouteBtn");
    const spinner = document.getElementById("analyzeBtnSpinner");
    const btnIcon = document.getElementById("analyzeBtnIcon");
    const errorAlert = document.getElementById("analysisErrorAlert");

    const topStatusBadge = document.getElementById("topTrafficStatusBadge");
    const lastUpdatedBadge = document.getElementById("lastUpdatedBadge");
    const refreshBtn = document.getElementById("refreshTrafficBtn");
    const refreshSpinner = document.getElementById("refreshSpinner");
    const refreshIcon = document.getElementById("refreshIcon");
    const toggleTrafficLayer = document.getElementById("toggleTrafficLayer");
    const togglePredictedLayer = document.getElementById("togglePredictedLayer");
    const toggleIncidentsLayer = document.getElementById("toggleIncidentsLayer");
    const autoRefreshToggle = document.getElementById("autoRefreshToggle");
    const trafficApiNotice = document.getElementById("trafficApiNotice");
    const trafficApiNoticeText = document.getElementById("trafficApiNoticeText");

    const trafficSummaryPanel = document.getElementById("trafficSummaryPanel");
    const summaryConditionBadge = document.getElementById("summaryConditionBadge");
    const trafficSummaryContent = document.getElementById("trafficSummaryContent");

    const trafficIncidentsPanel = document.getElementById("trafficIncidentsPanel");
    const incidentCountBadge = document.getElementById("incidentCountBadge");
    const trafficIncidentsList = document.getElementById("trafficIncidentsList");

    const comparisonSection = document.getElementById("routeComparisonSection");
    const routeCountBadge = document.getElementById("routeCountBadge");
    const routeEstimateNote = document.getElementById("routeEstimateNote");
    const routeCardsContainer = document.getElementById("routeCardsContainer");

    const selectedRouteSection = document.getElementById("selectedRouteSection");
    const selectedRouteSummary = document.getElementById("selectedRouteSummary");
    const instructionsList = document.getElementById("routeInstructionsList");

    const bottomAnalysisPanel = document.getElementById("bottomAnalysisPanel");
    const sectionAnalysisTableBody = document.getElementById("sectionAnalysisTableBody");

    function setLoading(isLoading) {
        analyzeBtn.disabled = isLoading;
        spinner.classList.toggle("d-none", !isLoading);
        btnIcon.classList.toggle("d-none", isLoading);
    }

    function setRefreshLoading(isLoading) {
        isRefreshingTraffic = isLoading;
        refreshBtn.disabled = isLoading || !currentData;
        refreshSpinner.classList.toggle("d-none", !isLoading);
        refreshIcon.classList.toggle("d-none", isLoading);
    }

    function showError(message) {
        errorAlert.textContent = message;
        errorAlert.classList.remove("d-none");
    }

    function clearError() {
        errorAlert.textContent = "";
        errorAlert.classList.add("d-none");
    }

    function showTrafficNotice(message) {
        if (!message) {
            trafficApiNotice.classList.add("d-none");
            return;
        }
        trafficApiNoticeText.textContent = message;
        trafficApiNotice.classList.remove("d-none");
    }

    function getAlternativeColor(routeIndex, selectedIdx) {
        if (routeIndex === selectedIdx) return "#2563eb";
        const altColors = ["#16a34a", "#9333ea", "#0891b2"];
        let altOrder = 0;
        for (let i = 0; i < routeIndex; i++) {
            if (i !== selectedIdx) altOrder++;
        }
        return altColors[altOrder % altColors.length];
    }

    function clearMapLayers() {
        routeLayers.forEach((l) => map.removeLayer(l));
        routeLayers = [];
        trafficSectionLayers.forEach((l) => map.removeLayer(l));
        trafficSectionLayers = [];
        predictedSectionLayers.forEach((l) => map.removeLayer(l));
        predictedSectionLayers = [];
        incidentLayerGroup.clearLayers();
        markerLayerGroup.clearLayers();
    }

    function getRouteTraffic(routeIndex) {
        if (!trafficAnalysisData || !trafficAnalysisData.routes) return null;
        return trafficAnalysisData.routes.find((r) => r.index === routeIndex)?.traffic || null;
    }

    function renderMapRoutes(fitToBounds = true) {
        if (!currentData) return;
        clearMapLayers();

        const { origin, destination, routes } = currentData;

        const startMarker = L.circleMarker([origin.latitude, origin.longitude], {
            radius: 9,
            fillColor: "#2563eb",
            color: "#ffffff",
            weight: 3,
            fillOpacity: 1,
        }).bindPopup(`<strong>Start:</strong><br>${origin.display_name}`);

        const endMarker = L.circleMarker([destination.latitude, destination.longitude], {
            radius: 9,
            fillColor: "#dc2626",
            color: "#ffffff",
            weight: 3,
            fillOpacity: 1,
        }).bindPopup(`<strong>Destination:</strong><br>${destination.display_name}`);

        markerLayerGroup.addLayer(startMarker);
        markerLayerGroup.addLayer(endMarker);

        const allBounds = L.latLngBounds([
            [origin.latitude, origin.longitude],
            [destination.latitude, destination.longitude],
        ]);

        // Draw base OSRM routes
        const drawOrder = routes
            .map((_, idx) => idx)
            .sort((a, b) => (a === selectedRouteIndex ? 1 : b === selectedRouteIndex ? -1 : 0));

        drawOrder.forEach((idx) => {
            const route = routes[idx];
            const isSelected = idx === selectedRouteIndex;
            const color = getAlternativeColor(idx, selectedRouteIndex);

            const geoLayer = L.geoJSON(route.geometry, {
                style: {
                    color: color,
                    weight: isSelected ? 6 : 4,
                    opacity: isSelected ? 0.8 : 0.55,
                    dashArray: isSelected ? null : "6, 4",
                },
            });

            geoLayer.bindTooltip(`${route.name}: ${route.distance_km} km (${route.duration_text})`, {
                sticky: true,
            });
            geoLayer.on("click", () => selectRoute(idx));
            geoLayer.addTo(map);
            routeLayers.push(geoLayer);

            if (geoLayer.getBounds && geoLayer.getBounds().isValid()) {
                allBounds.extend(geoLayer.getBounds());
            }
        });

        // Draw live traffic-colored overlays for selected route if enabled
        const selectedTraffic = getRouteTraffic(selectedRouteIndex);
        if (toggleTrafficLayer.checked && selectedTraffic && selectedTraffic.sections) {
            selectedTraffic.sections.forEach((sec) => {
                if (!sec.segment_geometry) return;
                const overlay = L.geoJSON(sec.segment_geometry, {
                    style: {
                        color: sec.color || "#64748b",
                        weight: 8,
                        opacity: sec.available ? 0.95 : 0.65,
                        dashArray: sec.available ? null : "4, 6",
                    },
                });

                const speedInfo = sec.available
                    ? `Current Speed: <strong>${sec.current_speed} km/h</strong><br>` +
                    `Free-Flow Speed: <strong>${sec.free_flow_speed} km/h</strong><br>` +
                    `Congestion: <strong>${sec.congestion_percentage}% (${sec.congestion_level})</strong><br>` +
                    `Section Delay: <strong>${sec.delay_sec}s</strong>`
                    : `Traffic data unavailable for this sampled point.`;

                overlay.bindPopup(
                    `<strong>Sampled Section ${sec.section_number}</strong><br>${speedInfo}`
                );
                overlay.addTo(map);
                trafficSectionLayers.push(overlay);
            });
        }

        // Draw predicted traffic overlays (separate layer, clearly labeled ML/Fallback)
        const selectedPred = predictedAnalysisData?.routes?.find((r) => r.index === selectedRouteIndex);
        if (togglePredictedLayer && togglePredictedLayer.checked && selectedPred && selectedPred.predicted_sections) {
            selectedPred.predicted_sections.forEach((sec) => {
                if (!sec.segment_geometry) return;
                const predOverlay = L.geoJSON(sec.segment_geometry, {
                    style: {
                        color: sec.color || "#64748b",
                        weight: 6,
                        opacity: 0.9,
                        dashArray: "8, 6",
                    },
                });
                predOverlay.bindPopup(
                    `<strong>[PREDICTED +${sec.horizon_minutes}m] Section ${sec.section_number}</strong><br>` +
                    `Expected Speed: <strong>${sec.predicted_speed} km/h</strong><br>` +
                    `Predicted Congestion: <strong>${sec.predicted_congestion}% (${sec.predicted_condition})</strong>`
                );
                predOverlay.addTo(map);
                predictedSectionLayers.push(predOverlay);
            });
        }

        // Draw traffic incident markers for selected route
            if ((!toggleIncidentsLayer || toggleIncidentsLayer.checked) && selectedTraffic && selectedTraffic.incidents) {
                selectedTraffic.incidents.forEach((inc) => {
                    const marker = L.circleMarker([inc.latitude, inc.longitude], {
                        radius: 8,
                        fillColor: "#dc2626",
                        color: "#fef08a",
                        weight: 2.5,
                        fillOpacity: 0.95,
                    }).bindPopup(
                        `<strong><i class="bi bi-exclamation-triangle"></i> ${inc.category} (${inc.severity})</strong><br>` +
                        `${inc.description}<br>` +
                        (inc.road_name ? `<small>Road: ${inc.road_name}</small><br>` : "") +
                        `<small>Approx. ${inc.distance_from_start_km} km from start</small>`
                    );
                    incidentLayerGroup.addLayer(marker);
                });
            }

            if (fitToBounds && allBounds.isValid()) {
                map.fitBounds(allBounds, { padding: [36, 36] });
            }
        }

        function renderComparisonCards() {
            if (!currentData) return;
            const { routes, note } = currentData;
            const recs = trafficAnalysisData?.recommendations || {};

            comparisonSection.classList.remove("d-none");
            routeCountBadge.textContent = `${routes.length} Route${routes.length > 1 ? "s" : ""}`;
            routeEstimateNote.textContent =
                recs.partial_coverage_note || note || "";
            routeCardsContainer.innerHTML = "";

            routes.forEach((route, idx) => {
                const isSelected = idx === selectedRouteIndex;
                const color = getAlternativeColor(idx, selectedRouteIndex);
                const rTraffic = getRouteTraffic(idx);
                const summary = rTraffic?.summary;

                const badges = [];
                if (recs.fastest_baseline_index === idx || (!recs.fastest_baseline_index && route.is_lowest_duration)) {
                    badges.push('<span class="badge bg-info-subtle text-info-emphasis">Fastest Baseline Route</span>');
                }
                if (recs.least_congested_index === idx) {
                    badges.push('<span class="badge bg-success-subtle text-success-emphasis">Least Congested Route</span>');
                }
                if (recs.balanced_index === idx) {
                    badges.push('<span class="badge bg-primary-subtle text-primary-emphasis">Balanced Route</span>');
                }

                const trafficRow = summary && rTraffic.available
                    ? `<div class="mt-2 pt-2 border-top small">
                       <div>Traffic: <strong style="color:${summary.overall_color};">${summary.overall_condition}</strong>
                           (${summary.congested_sections}/${summary.monitored_sections} congested sections)</div>
                       <div>Incidents: <strong>${summary.incident_count}</strong> &bull;
                           Est. Delay: <strong>+${summary.estimated_delay_min} min</strong></div>
                   </div>`
                    : `<div class="mt-2 pt-2 border-top small text-muted">Live traffic: Unavailable</div>`;

                const card = document.createElement("div");
                card.className = `card np-route-card p-3 ${isSelected ? "np-route-card-active" : ""}`;
                card.style.borderLeft = `5px solid ${color}`;
                card.innerHTML = `
                <div class="d-flex justify-content-between align-items-start gap-2 mb-1">
                    <div>
                        <span class="fw-bold font-heading">${route.name}</span>
                        ${isSelected ? '<span class="badge bg-primary ms-1">Selected</span>' : ""}
                    </div>
                    <button type="button" class="btn btn-sm ${isSelected ? "btn-primary" : "btn-outline-primary"} select-route-btn" data-index="${idx}">
                        ${isSelected ? "Selected" : "Select Route"}
                    </button>
                </div>
                <div class="d-flex flex-wrap gap-1 mb-2">${badges.join("")}</div>
                <div class="row g-2 small">
                    <div class="col-6">
                        <span class="text-muted">Distance:</span><br>
                        <strong>${route.distance_km} km</strong>
                    </div>
                    <div class="col-6">
                        <span class="text-muted">OSRM Baseline:</span><br>
                        <strong>${route.duration_text}</strong>
                    </div>
                </div>
                ${route.estimated_arrival ? `<div class="small text-muted mt-1">Baseline Arrival: <strong>${route.estimated_arrival}</strong></div>` : ""}
                ${trafficRow}
            `;

                card.querySelector(".select-route-btn").addEventListener("click", () => selectRoute(idx));
                routeCardsContainer.appendChild(card);
            });
        }

        function renderTrafficPanels() {
            const selectedTraffic = getRouteTraffic(selectedRouteIndex);
            const route = currentData?.routes?.[selectedRouteIndex];

            if (!selectedTraffic || !selectedTraffic.summary) {
                trafficSummaryPanel.classList.add("d-none");
                trafficIncidentsPanel.classList.add("d-none");
                bottomAnalysisPanel.classList.add("d-none");
                return;
            }

            const s = selectedTraffic.summary;
            trafficSummaryPanel.classList.remove("d-none");
            summaryConditionBadge.textContent = s.overall_condition;
            summaryConditionBadge.style.backgroundColor = s.overall_color;
            summaryConditionBadge.style.color = "#ffffff";

            topStatusBadge.textContent = `Traffic: ${s.overall_condition}`;
            topStatusBadge.style.backgroundColor = s.overall_color;
            lastUpdatedBadge.textContent = `Last updated: ${s.last_updated}`;

            trafficSummaryContent.innerHTML = `
            <div class="row g-2">
                <div class="col-6">
                    <div class="p-2 rounded bg-light">
                        <div class="text-muted">Current Speed</div>
                        <strong>${s.avg_current_speed !== null ? s.avg_current_speed + " km/h" : "N/A"}</strong>
                    </div>
                </div>
                <div class="col-6">
                    <div class="p-2 rounded bg-light">
                        <div class="text-muted">Free-Flow Speed</div>
                        <strong>${s.avg_free_flow_speed !== null ? s.avg_free_flow_speed + " km/h" : "N/A"}</strong>
                    </div>
                </div>
                <div class="col-6">
                    <div class="p-2 rounded bg-light">
                        <div class="text-muted">Speed Reduction</div>
                        <strong>${s.avg_congestion_percentage !== null ? s.avg_congestion_percentage + "%" : "N/A"}</strong>
                    </div>
                </div>
                <div class="col-6">
                    <div class="p-2 rounded bg-light">
                        <div class="text-muted">Est. Traffic Delay</div>
                        <strong>${s.estimated_delay_min !== null ? "+" + s.estimated_delay_min + " min" : "N/A"}</strong>
                    </div>
                </div>
            </div>
            <div class="mt-2 text-muted">
                Monitored sections: <strong>${s.monitored_sections}/${s.total_sampled_sections}</strong> &bull;
                Congested: <strong>${s.congested_sections}</strong>
                ${route ? `<br>OSRM Baseline Duration: <strong>${route.duration_text}</strong>` : ""}
            </div>
        `;

            // Incidents Panel
            const incidents = selectedTraffic.incidents || [];
            trafficIncidentsPanel.classList.remove("d-none");
            incidentCountBadge.textContent = incidents.length;
            if (incidents.length === 0) {
                trafficIncidentsList.innerHTML = `<p class="text-muted mb-0">No active incidents detected along ${route?.name || "this route"}.</p>`;
            } else {
                trafficIncidentsList.innerHTML = incidents
                    .map(
                        (inc) => `
                    <div class="p-2 rounded bg-light mb-2">
                        <div class="fw-semibold text-danger">${inc.category} &bull; ${inc.severity}</div>
                        <div>${inc.description}</div>
                        <div class="text-muted" style="font-size: 0.78rem;">
                            ~${inc.distance_from_start_km} km from start
                            ${inc.road_name ? `(${inc.road_name})` : ""}
                        </div>
                    </div>`
                    )
                    .join("");
            }

            // Bottom Section Table
            bottomAnalysisPanel.classList.remove("d-none");
            sectionAnalysisTableBody.innerHTML = selectedTraffic.sections
                .map((sec) => {
                    const badge = `<span class="badge" style="background-color:${sec.color};color:#fff;">${sec.congestion_level}</span>`;
                    return `
                    <tr>
                        <td class="fw-semibold">Section ${sec.section_number}</td>
                        <td class="text-muted">${sec.latitude.toFixed(4)}, ${sec.longitude.toFixed(4)}</td>
                        <td>${sec.current_speed !== null ? sec.current_speed + " km/h" : "Unavailable"}</td>
                        <td>${sec.free_flow_speed !== null ? sec.free_flow_speed + " km/h" : "Unavailable"}</td>
                        <td>${sec.congestion_percentage !== null ? sec.congestion_percentage + "%" : "N/A"}</td>
                        <td>${badge}</td>
                        <td>${sec.available ? sec.delay_sec + " sec" : "--"}</td>
                    </tr>`;
                })
                .join("");
        }

        function renderSelectedRouteDetails() {
            if (!currentData) return;
            const { origin, destination, routes } = currentData;
            const route = routes[selectedRouteIndex];

            selectedRouteSection.classList.remove("d-none");
            selectedRouteSummary.innerHTML = `
            <div class="p-2 rounded bg-light">
                <div class="mb-1"><strong>Route:</strong> ${route.name}</div>
                <div class="mb-1"><strong>Distance:</strong> ${route.distance_km} km</div>
                <div class="mb-1"><strong>Normal Routing Duration (OSRM):</strong> ${route.duration_text}</div>
                ${route.estimated_arrival ? `<div class="mb-1"><strong>Baseline Arrival:</strong> ${route.estimated_arrival}</div>` : ""}
                <div class="mb-1 text-truncate" title="${origin.display_name}"><strong>Start:</strong> ${origin.display_name}</div>
                <div class="text-truncate" title="${destination.display_name}"><strong>Destination:</strong> ${destination.display_name}</div>
            </div>
        `;

            instructionsList.innerHTML = "";
            if (!route.steps || route.steps.length === 0) {
                const li = document.createElement("li");
                li.className = "list-group-item text-muted";
                li.textContent = "No step-by-step instructions were provided by OSRM.";
                instructionsList.appendChild(li);
            } else {
                route.steps.forEach((step) => {
                    const li = document.createElement("li");
                    li.className = "list-group-item d-flex justify-content-between align-items-start gap-2";
                    li.innerHTML = `
                    <span>${step.instruction}</span>
                    <span class="badge bg-light text-dark border text-nowrap">${step.distance_text}</span>
                `;
                    instructionsList.appendChild(li);
                });
            }
        }

        function selectRoute(idx) {
            selectedRouteIndex = idx;
            renderMapRoutes(false);
            renderComparisonCards();
            renderTrafficPanels();
            renderSelectedRouteDetails();
        }

        async function fetchTrafficAnalysis(forceRefresh = false) {
            if (!currentData || !currentData.routes || isRefreshingTraffic) return;

            setRefreshLoading(true);
            const endpoint = forceRefresh ? "/api/traffic/refresh" : "/api/traffic/analyze-route";

            try {
                const response = await fetch(endpoint, {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({ routes: currentData.routes }),
                });

                const data = await response.json();
                if (!response.ok || !data.success) {
                    showTrafficNotice(data.error || "Unable to retrieve live traffic data.");
                    return;
                }

                if (data.error) {
                    // Keep previously valid observations if a refresh failed
                    if (!forceRefresh || !trafficAnalysisData) {
                        trafficAnalysisData = data;
                    }
                    showTrafficNotice(data.error);
                    topStatusBadge.textContent = "Traffic: Unavailable";
                    topStatusBadge.style.backgroundColor = "#64748b";
                } else {
                    trafficAnalysisData = data;
                    showTrafficNotice(null);
                }

                renderMapRoutes(false);
                renderComparisonCards();
                renderTrafficPanels();

                // Fetch predicted traffic layer for the separate map toggle
                if (trafficAnalysisData && trafficAnalysisData.routes) {
                    const mergedRoutes = currentData.routes.map((r) => {
                        const tMatch = trafficAnalysisData.routes.find((tr) => tr.index === r.index)?.traffic || {};
                        return { ...r, traffic: tMatch };
                    });
                    try {
                        const pResp = await fetch("/api/predictions/analyze-route", {
                            method: "POST",
                            headers: { "Content-Type": "application/json" },
                            body: JSON.stringify({ routes: mergedRoutes }),
                        });
                        const pData = await pResp.json();
                        if (pResp.ok && pData.success) {
                            predictedAnalysisData = pData;
                            renderMapRoutes(false);
                        }
                    } catch (_) {
                        // Predicted layer is optional on the live traffic page
                    }
                }
            } catch (err) {
                showTrafficNotice("Network error while fetching live traffic. Existing route data preserved.");
            } finally {
                setRefreshLoading(false);
            }
        }

        async function runRouteAnalysis() {
            clearError();
            showTrafficNotice(null);

            const source = startInput.value.trim();
            const destination = endInput.value.trim();
            const departureTime = departureInput.value;

            if (!source) {
                showError("Please enter a starting location.");
                startInput.focus();
                return;
            }
            if (!destination) {
                showError("Please enter a destination.");
                endInput.focus();
                return;
            }

            setLoading(true);
            try {
                const response = await fetch("/api/routes", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        source,
                        destination,
                        departure_time: departureTime,
                    }),
                });

                const data = await response.json();
                if (!response.ok || !data.success) {
                    showError(data.error || "Unable to calculate routes for the given locations.");
                    return;
                }

                currentData = data;
                trafficAnalysisData = null;
                selectedRouteIndex = 0;
                refreshBtn.disabled = false;

                const workflowBox = document.getElementById("workflowLinksBox");
                const predLink = document.getElementById("openInPredictionsLink");
                const corrLink = document.getElementById("openInCorridorLink");
                if (workflowBox && predLink && corrLink) {
                    const qs = new URLSearchParams({ source, destination }).toString();
                    predLink.href = `/predictions?${qs}`;
                    corrLink.href = `/corridor-analysis/?${qs}`;
                    workflowBox.classList.remove("d-none");
                }

                renderMapRoutes(true);
                renderComparisonCards();
                renderSelectedRouteDetails();

                // Fetch live TomTom traffic for the calculated routes
                await fetchTrafficAnalysis(false);
            } catch (err) {
                showError("Network error while contacting the NavPredict server. Please try again.");
            } finally {
                setLoading(false);
            }
        }

        form.addEventListener("submit", (event) => {
            event.preventDefault();
            runRouteAnalysis();
        });

        refreshBtn.addEventListener("click", () => {
            fetchTrafficAnalysis(true);
        });

        toggleTrafficLayer.addEventListener("change", () => {
            renderMapRoutes(false);
        });

        if (togglePredictedLayer) {
            togglePredictedLayer.addEventListener("change", () => {
                renderMapRoutes(false);
            });
        }

        if (toggleIncidentsLayer) {
            toggleIncidentsLayer.addEventListener("change", () => {
                renderMapRoutes(false);
            });
        }

        autoRefreshToggle.addEventListener("change", () => {
            if (autoRefreshToggle.checked) {
                if (autoRefreshTimer) clearInterval(autoRefreshTimer);
                autoRefreshTimer = setInterval(() => {
                    if (currentData && !isRefreshingTraffic) {
                        fetchTrafficAnalysis(true);
                    }
                }, 60000);
            } else if (autoRefreshTimer) {
                clearInterval(autoRefreshTimer);
                autoRefreshTimer = null;
            }
        });

        if (startInput.value.trim() && endInput.value.trim()) {
            runRouteAnalysis();
        }
    });
