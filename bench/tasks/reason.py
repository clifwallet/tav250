"""Short reasoning with one exact answer."""
import datetime
import re

from .common import has_number, norm

DAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
TARGET_DAY = DAYS[datetime.date(2027, 2, 14).weekday()]


def check_day(ctx):
    text = norm(ctx["final"])
    named = [d for d in DAYS if d in text]
    return (1.0, "correct") if named == [TARGET_DAY] else (0.0, f"expected {TARGET_DAY}, got {named or text[:40]}")


def check_owner(ctx):
    text = norm(ctx["final"])
    others = [n for n in ("ana", "ben", "dee") if re.search(rf"\b{n}\b", text)]
    ok = re.search(r"\bcy\b", text) and not others
    return (1.0, "correct") if ok else (0.0, f"answer: {ctx['final'].strip()[:60]!r}")


def number_check(value, tol):
    def check(ctx):
        return (1.0, "correct") if has_number(ctx["final"], value, tol) else \
               (0.0, f"expected {value}, answer: {ctx['final'].strip()[:60]!r}")
    return check


TASKS = [
    {"id": "math_power", "category": "reason",
     "prompt": "A BC-250 draws 140 W under load. Electricity costs $0.16 per kWh. It runs 6 hours a day for 30 "
               "days. What does that cost in dollars? Answer with just the number to 2 decimal places.",
     "check": number_check(4.03, 0.001)},
    {"id": "math_rate", "category": "reason",
     "prompt": "A model generates 87 tokens per second. How many seconds does a 1,500-token answer take? "
               "Answer with just the number rounded to 1 decimal place.",
     "check": number_check(17.2, 0.001)},
    {"id": "logic_owners", "category": "reason",
     "prompt": "Ana, Ben, Cy and Dee each own exactly one of: a BC-250, a Pi 5, a NUC, a Jetson.\n"
               "1. Ana owns neither the Pi 5 nor the Jetson.\n"
               "2. Ben owns neither the Jetson nor the Pi 5.\n"
               "3. Cy owns neither the BC-250 nor the NUC.\n"
               "4. Dee does not own the Jetson.\n"
               "5. Ana does not own the NUC.\n"
               "Who owns the Jetson? Answer with just the name.",
     "check": check_owner},
    {"id": "date_weekday", "category": "reason",
     "prompt": "What day of the week is 14 February 2027? Answer with just the weekday.",
     "check": check_day},
]
