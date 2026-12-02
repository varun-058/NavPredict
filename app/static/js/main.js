// NavPredict — Home Page Route Search Integration

document.addEventListener("DOMContentLoaded", () => {
    const routeForm = document.getElementById("phase1RouteForm");
    const feedbackBox = document.getElementById("routeFormFeedback");
    const feedbackText = document.getElementById("routeFeedbackText");

    if (routeForm && feedbackBox && feedbackText) {
        routeForm.addEventListener("submit", (event) => {
            event.preventDefault();

            const source = document.getElementById("sourceInput").value.trim();
            const destination = document.getElementById("destinationInput").value.trim();

            if (!source || !destination) {
                feedbackBox.classList.remove("d-none", "alert-info");
                feedbackBox.classList.add("alert-warning");
                feedbackText.textContent = "Please enter both a starting location and a destination.";
                return;
            }

            const params = new URLSearchParams({ source, destination });
            window.location.href = `/traffic-analysis/?${params.toString()}`;
        });
    }
});
