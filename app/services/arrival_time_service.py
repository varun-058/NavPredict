from datetime import datetime, timedelta


def parse_departure_datetime(departure_time_str=None, offset_minutes=0):
    """Parse a HH:MM departure time string (or use current local time) plus offset."""
    now = datetime.now()
    if departure_time_str and isinstance(departure_time_str, str) and departure_time_str.strip():
        try:
            parsed = datetime.strptime(departure_time_str.strip(), "%H:%M")
            base_dt = now.replace(hour=parsed.hour, minute=parsed.minute, second=0, microsecond=0)
        except ValueError:
            base_dt = now
    else:
        base_dt = now

    return base_dt + timedelta(minutes=int(offset_minutes))


def estimate_section_duration_minutes(section_distance_km, speed_kmph, fallback_total_min, total_distance_km):
    """Estimate travel duration in minutes for one corridor section.

    Uses section speed when available; otherwise falls back proportionally
    to the OSRM baseline duration.
    """
    if speed_kmph and speed_kmph > 0 and section_distance_km > 0:
        return max(0.5, round((section_distance_km / float(speed_kmph)) * 60.0, 1))

    if total_distance_km > 0 and fallback_total_min > 0:
        proportion = section_distance_km / total_distance_km
        return max(0.5, round(fallback_total_min * proportion, 1))

    return 1.0


def compute_cumulative_arrival(current_dt, section_duration_min, departure_dt):
    """Advance arrival timestamp sequentially and return arrival metadata."""
    arrival_dt = current_dt + timedelta(minutes=float(section_duration_min))
    horizon_min = max(1.0, round((arrival_dt - departure_dt).total_seconds() / 60.0, 1))
    return {
        "arrival_dt": arrival_dt,
        "expected_arrival_time": arrival_dt.strftime("%I:%M %p"),
        "horizon_minutes": horizon_min,
    }
