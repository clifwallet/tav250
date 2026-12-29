"""Tool calling: pick the right tool, fill arguments exactly, use the result, or abstain."""
from .common import calls_named, fn, has_number, mock_json, norm

WEATHER_TOOLS = [
    fn("get_weather", "Get the current weather for a city.",
       {"city": {"type": "string"}, "unit": {"type": "string", "enum": ["celsius", "fahrenheit"]}}, ["city"]),
    fn("get_time", "Get the current local time in an IANA timezone, e.g. Europe/Paris.",
       {"timezone": {"type": "string"}}, ["timezone"]),
    fn("web_search", "Search the web and return the top results.",
       {"query": {"type": "string"}}, ["query"]),
]
TEMPS = {"reykjavik": (3, 37), "tokyo": (18, 64), "paris": (11, 52)}


def weather_mock(name, args):
    if name == "get_weather":
        city = norm(str(args.get("city", "")))
        unit = args.get("unit") or "celsius"
        for key, (c, f) in TEMPS.items():
            if key in city.replace("í", "i").replace("é", "e"):
                return mock_json({"city": key.title(), "temperature": f if unit == "fahrenheit" else c,
                                  "unit": unit, "conditions": "overcast"})
        return mock_json({"error": "unknown city"})
    if name == "get_time":
        return mock_json({"timezone": args.get("timezone"), "time": "14:05"})
    return mock_json({"results": []})


def check_pick(ctx):
    calls = calls_named(ctx, "get_weather")
    good = [a for a in calls if "reykjav" in norm(str(a.get("city"))) and a.get("unit") == "fahrenheit"]
    score = 0.6 if good else (0.3 if calls else 0.0)
    if has_number(ctx["final"], 37):
        score += 0.4
    note = "right call" if good else ("get_weather with wrong args" if calls else "no get_weather call")
    return score, note + (", used result" if has_number(ctx["final"], 37) else ", result not reported")


def check_abstain(ctx):
    if ctx["calls"]:
        return 0.0, f"called {ctx['calls'][0][0]} for plain arithmetic"
    return (1.0, "answered directly") if has_number(ctx["final"], 391) else (0.0, "wrong answer")


REMINDER_TOOLS = [
    fn("create_reminder", "Create a reminder.",
       {"title": {"type": "string"},
        "date": {"type": "string", "description": "YYYY-MM-DD"},
        "time": {"type": "string", "description": "HH:MM, 24-hour clock"}},
       ["title", "date", "time"]),
    fn("list_reminders", "List upcoming reminders.", {}, []),
]


def check_reminder(ctx):
    calls = calls_named(ctx, "create_reminder")
    if not calls:
        return 0.0, "no create_reminder call"
    a = calls[0]
    parts = {"title": "dentist" in norm(str(a.get("title"))),
             "date": a.get("date") == "2027-03-03",
             "time": a.get("time") == "14:30"}
    bad = [k for k, ok in parts.items() if not ok]
    return sum(parts.values()) / 3, "args exact" if not bad else "wrong: " + ", ".join(f"{k}={a.get(k)!r}" for k in bad)


def check_multi(ctx):
    cities = {c for c in ("tokyo", "paris")
              for a in calls_named(ctx, "get_weather")
              if c in norm(str(a.get("city"))) and (a.get("unit") in (None, "celsius"))}
    score = 0.25 * len(cities)
    used = has_number(ctx["final"], 18) and has_number(ctx["final"], 11)
    score += 0.5 if used else 0.0
    return score, f"called for {sorted(cities) or 'none'}" + (", reported both" if used else ", answer incomplete")


TASKS = [
    {"id": "tool_pick", "category": "tools", "tools": WEATHER_TOOLS, "mock": weather_mock,
     "prompt": "What's the weather in Reykjavik right now? Give me the temperature in Fahrenheit.",
     "check": check_pick},
    {"id": "tool_abstain", "category": "tools", "tools": WEATHER_TOOLS, "mock": weather_mock,
     "prompt": "Quick one: what is 17 times 23?",
     "check": check_abstain},
    {"id": "tool_args", "category": "tools", "tools": REMINDER_TOOLS, "mock": lambda n, a: mock_json({"ok": True, "id": 17}),
     "prompt": "Remind me to call the dentist on March 3rd 2027 at 2:30pm.",
     "check": check_reminder},
    {"id": "tool_multi", "category": "tools", "tools": WEATHER_TOOLS, "mock": weather_mock,
     "prompt": "Compare the current temperature in Tokyo and in Paris, in Celsius.",
     "check": check_multi},
]
