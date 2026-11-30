"""B1 — aggregate a child's progress over a date range.

Definitions (the contract names the fields, not how they are computed — these
are the choices made here, mirrored in docs/contract/progress.md):

* a *scored round* is any stored answer;
* ``exercises_completed`` — sessions with ``finished_at`` (an abandoned
  session is not a completed exercise);
* ``days_practised`` — distinct local (``LOCAL_TIME_ZONE``) days with any session
  started, finished or not: the child showed up;
* ``active_seconds`` — summed ``finished_at - started_at`` of finished sessions;
* ``first_try_rate`` — correct rounds whose ``response.attempts`` is 1 (or
  absent) / scored rounds;
* ``median_response_ms`` — median of numeric, non-negative ``response.response_ms``;
* ``by_module`` — grouped by the exercise's ``module_code``; a module needs
  :data:`MIN_MODULE_ROUNDS` scored rounds to earn a row (one lucky guess must
  not mark a section a weakness). Sessions whose exercise is not in the
  catalogue count towards the totals but have no module row.

``trend`` compares with the equal-length period right before ``from..to``; a
measure is reported as moved only when it changed by more than
:data:`MOVE_THRESHOLD` (small children's response times swing with mood).
"""

from collections import defaultdict
from statistics import median
from zoneinfo import ZoneInfo

from django.conf import settings

from apps.content.models import Exercise

from .models import Answer, Session

MIN_MODULE_ROUNDS = 5
MOVE_THRESHOLD = 0.10


def _response_ms(answer):
    value = (answer["response"] or {}).get("response_ms")
    if isinstance(value, bool) or not isinstance(value, int | float) or value < 0:
        return None
    return value


def _first_try(answer):
    if not answer["is_correct"]:
        return False
    attempts = (answer["response"] or {}).get("attempts", 1)
    return attempts == 1 and not isinstance(attempts, bool)


def _measures(answers):
    """``(rounds, first_try_rate | None, median_response_ms | None)``."""
    rounds = len(answers)
    if not rounds:
        return 0, None, None
    rate = round(sum(_first_try(a) for a in answers) / rounds, 2)
    times = [t for t in map(_response_ms, answers) if t is not None]
    return rounds, rate, (round(median(times)) if times else None)


def _compute(child, start, end):
    sessions = Session.objects.filter(child=child)
    if start:
        sessions = sessions.filter(started_at__gte=start)
    if end:
        sessions = sessions.filter(started_at__lt=end)
    sessions = list(sessions.values("id", "exercise_slug", "started_at", "finished_at"))
    answers = list(
        Answer.objects.filter(session_id__in=[s["id"] for s in sessions]).values(
            "session_id", "is_correct", "response"
        )
    )
    modules = dict(
        Exercise.objects.filter(slug__in={s["exercise_slug"] for s in sessions}).values_list(
            "slug", "module_code"
        )
    )
    return sessions, answers, modules


def summarise(child, start=None, end=None, *, with_trend=False, prior=None):
    sessions, answers, modules = _compute(child, start, end)
    finished = [s for s in sessions if s["finished_at"]]
    rounds, rate, median_ms = _measures(answers)

    module_of = {s["id"]: modules.get(s["exercise_slug"], "") for s in sessions}
    answers_by_module = defaultdict(list)
    for a in answers:
        answers_by_module[module_of[a["session_id"]]].append(a)
    exercises_by_module = defaultdict(int)
    for s in finished:
        exercises_by_module[module_of[s["id"]]] += 1

    by_module = []
    for code in sorted(c for c in answers_by_module if c):
        m_rounds, m_rate, m_median = _measures(answers_by_module[code])
        if m_rounds >= MIN_MODULE_ROUNDS:
            by_module.append(
                {
                    "module_code": code,
                    "exercises": exercises_by_module[code],
                    "rounds": m_rounds,
                    "first_try_rate": m_rate,
                    "median_response_ms": m_median,
                }
            )

    local_tz = ZoneInfo(settings.LOCAL_TIME_ZONE)
    result = {
        "exercises_completed": len(finished),
        "days_practised": len({s["started_at"].astimezone(local_tz).date() for s in sessions}),
        "active_seconds": int(
            sum((s["finished_at"] - s["started_at"]).total_seconds() for s in finished)
        ),
        "first_try_rate": rate,
        "median_response_ms": median_ms,
        "by_module": by_module,
    }
    if with_trend:
        result["trend"] = _trend(rounds, rate, median_ms, prior)
    return result


def _direction(current, previous):
    if current is None or previous is None:
        return None
    if previous == 0:
        return "flat" if current == 0 else "up"
    change = (current - previous) / previous
    if abs(change) <= MOVE_THRESHOLD:
        return "flat"
    return "up" if change > 0 else "down"


def _trend(rounds, rate, median_ms, prior):
    """``prior`` is ``(start, end, child)`` of the comparison period."""
    child, start, end = prior
    p_sessions, p_answers, _ = _compute(child, start, end)
    p_rounds, p_rate, p_median = _measures(p_answers)
    enough = rounds >= MIN_MODULE_ROUNDS and p_rounds >= MIN_MODULE_ROUNDS
    return {
        "first_try_rate": _direction(rate, p_rate) if enough else None,
        "median_response_ms": _direction(median_ms, p_median) if enough else None,
    }


def previous_period(start, end):
    """The equal-length window ending where ``start`` begins."""
    length = end - start
    return start - length, start
