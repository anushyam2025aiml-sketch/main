from flask import Flask, render_template_string, request, jsonify, send_from_directory
import statistics
import os
from datetime import datetime

app = Flask(__name__)

# ── Serve the index.html from the same directory ──────────────
HTML_PATH = os.path.join(os.path.dirname(__file__), "index.html")

@app.route("/")
def index():
    with open(HTML_PATH, encoding="utf-8") as f:
        return f.read()


# ── Analysis endpoint ─────────────────────────────────────────
@app.route("/api/analyze", methods=["POST"])
def analyze():
    data = request.get_json(force=True)
    text   = data.get("text", "")
    events = data.get("events", [])

    if not events:
        return jsonify({"error": "No events provided"}), 400

    result = _analyze(text, events)
    result["session_id"] = data.get("session_id", "unknown")
    result["timestamp"]  = datetime.now().isoformat()
    return jsonify(result)


# ── Core analysis logic ───────────────────────────────────────
def _analyze(text: str, events: list) -> dict:
    keydown_times: dict  = {}
    hold_durations: list = []
    flight_times: list   = []
    pause_durations: list= []
    burst_sizes: list    = []
    backspace_count      = 0
    paste_count          = 0
    special_key_count    = 0

    SPECIAL = {"Control", "Alt", "Shift", "Meta", "Tab", "Enter"}

    # Separate event types
    keydown_evts = [e for e in events if e.get("type") == "keydown"]
    keyup_evts   = [e for e in events if e.get("type") == "keyup"]
    paste_evts   = [e for e in events if e.get("type") == "paste"]
    paste_count  = len(paste_evts)

    # Hold durations (key-down → key-up per key)
    for kd in keydown_evts:
        key = kd.get("key", "")
        t   = kd.get("timestamp", 0)
        keydown_times[key] = t
        if key == "Backspace":
            backspace_count += 1
        if key in SPECIAL:
            special_key_count += 1

    for ku in keyup_evts:
        key = ku.get("key", "")
        t   = ku.get("timestamp", 0)
        if key in keydown_times:
            hold = t - keydown_times[key]
            if 0 < hold < 2000:
                hold_durations.append(hold)

    # Flight times between consecutive keydowns
    sorted_kd = sorted(keydown_evts, key=lambda e: e["timestamp"])
    for i in range(1, len(sorted_kd)):
        gap = sorted_kd[i]["timestamp"] - sorted_kd[i - 1]["timestamp"]
        if 0 < gap < 10000:
            flight_times.append(gap)
        if gap > 1500:
            pause_durations.append(gap)

    # Burst detection: runs of keystrokes < 300 ms apart
    if sorted_kd:
        run = 1
        for i in range(1, len(sorted_kd)):
            if sorted_kd[i]["timestamp"] - sorted_kd[i-1]["timestamp"] < 300:
                run += 1
            else:
                if run > 2:
                    burst_sizes.append(run)
                run = 1
        if run > 2:
            burst_sizes.append(run)

    # Scalar metrics
    total_chars  = len(text)
    total_keys   = len(sorted_kd)
    avg_hold     = statistics.mean(hold_durations)   if hold_durations   else 0
    avg_flight   = statistics.mean(flight_times)     if flight_times     else 0
    std_flight   = statistics.stdev(flight_times)    if len(flight_times) > 1 else 0
    avg_pause    = statistics.mean(pause_durations)   if pause_durations  else 0
    avg_burst    = statistics.mean(burst_sizes)       if burst_sizes      else 0

    duration_ms  = (sorted_kd[-1]["timestamp"] - sorted_kd[0]["timestamp"]) if len(sorted_kd) > 1 else 1
    duration_min = duration_ms / 60_000
    wpm          = (total_chars / 5) / duration_min if duration_min > 0 else 0

    # ── Confusion scoring ─────────────────────────────────────
    score = 0
    flags = []

    if total_chars > 0 and backspace_count > total_chars * 0.3:
        score += 25
        flags.append(f"High backspace rate ({backspace_count} backspaces for {total_chars} chars)")

    if paste_count > 0:
        score += 30
        flags.append(f"Paste detected ({paste_count} paste event{'s' if paste_count>1 else ''})")

    if std_flight > 500:
        score += 20
        flags.append(f"Irregular typing rhythm (σ = {std_flight:.0f} ms)")

    if len(pause_durations) > 3:
        score += 15
        flags.append(f"Multiple long pauses ({len(pause_durations)} pauses > 1.5 s)")

    if wpm > 120:
        score += 10
        flags.append(f"Unusually fast typing ({wpm:.0f} WPM)")

    score = min(100, score)

    if score >= 60:
        classification = "Confused / AI-Assisted"
        risk_level     = "high"
    elif score >= 30:
        classification = "Possibly Confused"
        risk_level     = "medium"
    else:
        classification = "Normal"
        risk_level     = "low"

    return {
        "classification":  classification,
        "risk_level":      risk_level,
        "confusion_score": score,
        "flags":           flags,
        "metrics": {
            "total_chars":    total_chars,
            "total_keystrokes": total_keys,
            "wpm":            round(wpm, 1),
            "backspace_count": backspace_count,
            "paste_count":    paste_count,
            "avg_hold_ms":    round(avg_hold,   1),
            "avg_flight_ms":  round(avg_flight, 1),
            "std_flight_ms":  round(std_flight, 1),
            "avg_pause_ms":   round(avg_pause,  1),
            "long_pauses":    len(pause_durations),
            "burst_count":    len(burst_sizes),
            "avg_burst_size": round(avg_burst,  1),
            "special_keys":   special_key_count,
            "duration_sec":   round(duration_ms / 1000, 1),
        },
    }


if __name__ == "__main__":
    print("─" * 50)
    print("  KeySense server starting…")
    print("  Open:  http://localhost:5000")
    print("─" * 50)
    app.run(debug=True, port=5000)
