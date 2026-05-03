import json

# mock payload from google
models = {
    "claude-3.5-sonnet": {"quotaInfo": {"remainingFraction": 1.0, "resetTime": "2026-05-02T21:46:01Z"}},
    "gemini-1.5-pro": {"quotaInfo": {"remainingFraction": 1.0, "resetTime": "2026-05-02T21:46:01Z"}},
    "gemini-2.0-flash": {"quotaInfo": {"remainingFraction": 1.0, "resetTime": "2026-05-02T21:46:01Z"}},
}

def _antigravity_group_name(model_name: str) -> str | None:
    lowered = str(model_name or "").lower()
    if "claude" in lowered:
        return "Claude"
    if "gemini" in lowered:
        if "flash" in lowered:
            return "Gemini Flash"
        if "pro" in lowered:
            return "Gemini Pro"
        return "Gemini"
    return None

groups = {}
for model_name, info in models.items():
    label = _antigravity_group_name(model_name)
    if label:
        groups[label] = {"label": label, "left_percent": info["quotaInfo"]["remainingFraction"] * 100}

limits = []
for label in ("Claude", "Gemini Pro", "Gemini Flash", "Gemini"):
    item = groups.get(label)
    if not item:
        continue
    limits.append(item)

print(limits)
