"""Experiment 4 repo: scheduler (a job scheduler: config, cron parsing, jobs with retries, a leasing queue)."""
from edit_types import Repo, Task

SCHED_INIT = r'''"""A small in-process job scheduler: cron schedules, retries with backoff and worker leases."""
from .config import ConfigError, SchedulerConfig, load_config
from .cron import CronError, CronExpr
from .jobs import Job, JobError, JobRegistry, RecurringJob, RetryPolicy
from .queue import JobQueue, LeaseError, QueueError

__all__ = [
    "ConfigError", "SchedulerConfig", "load_config",
    "CronError", "CronExpr",
    "Job", "JobError", "JobRegistry", "RecurringJob", "RetryPolicy",
    "JobQueue", "LeaseError", "QueueError",
]
'''

SCHED_CONFIG = r'''"""Scheduler settings: defaults, loading and validation.

Settings arrive as a plain dict, usually parsed from the deployment's TOML file. ``load_config``
merges them over ``DEFAULTS``, checks every value and returns a frozen ``SchedulerConfig``.
Validation errors quote the offending key (“‘lease_seconds’ must be at least 1.0 — got 0”) so an
operator can find it in their file without reading this module.
"""
from dataclasses import asdict, dataclass


class ConfigError(ValueError):
    """A setting is unknown, has the wrong type, or is out of range."""


DEFAULTS = {
    # Retries: see jobs.RetryPolicy.
    "max_attempts": 3,
    "base_delay": 5.0,
    "backoff_factor": 2.0,
    # Leasing: see queue.JobQueue.
    "lease_seconds": 30.0,
    "max_leases_per_worker": 4,
    # Queue
    "queue_capacity": 1000,
    "default_priority": 50,
    # Housekeeping
    "keep_finished_seconds": 86400.0,
    "utc_offset_minutes": 0,
}

# Priorities are integers from MIN_PRIORITY to MAX_PRIORITY; higher runs first.
MIN_PRIORITY = 0
MAX_PRIORITY = 100
PRIORITY_NAMES = {"low": 10, "normal": 50, "high": 90}

# Real-world UTC offsets run from UTC-12:00 to UTC+14:00.
MIN_UTC_OFFSET = -12 * 60
MAX_UTC_OFFSET = 14 * 60


@dataclass(frozen=True)
class SchedulerConfig:
    """Validated settings. Build one with ``load_config`` rather than directly."""

    max_attempts: int = 3
    base_delay: float = 5.0
    backoff_factor: float = 2.0
    lease_seconds: float = 30.0
    max_leases_per_worker: int = 4
    queue_capacity: int = 1000
    default_priority: int = 50
    keep_finished_seconds: float = 86400.0
    utc_offset_minutes: int = 0

    def to_dict(self):
        return asdict(self)

    def with_changes(self, **changes):
        """A copy with some settings changed, validated like a fresh load."""
        return load_config({**self.to_dict(), **changes})


def _require_int(raw, key, minimum):
    value = raw[key]
    if not isinstance(value, int) or isinstance(value, bool):
        raise ConfigError(f"‘{key}’ must be an integer — got {value!r}")
    if value < minimum:
        raise ConfigError(f"‘{key}’ must be at least {minimum} — got {value!r}")
    return value


def _require_number(raw, key, minimum):
    value = raw[key]
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        raise ConfigError(f"‘{key}’ must be a number — got {value!r}")
    if value < minimum:
        raise ConfigError(f"‘{key}’ must be at least {minimum} — got {value!r}")
    return float(value)


def _require_at_most(clean, key, maximum):
    if clean[key] > maximum:
        raise ConfigError(f"‘{key}’ must be at most {maximum} — got {clean[key]!r}")


def validate(raw):
    """Check a complete settings dict and return the cleaned values.

    ``raw`` must already contain every key in ``DEFAULTS``; ``load_config`` takes care of that.
    Integers are accepted wherever a number is expected and converted to float.
    """
    unknown = sorted(set(raw) - set(DEFAULTS))
    if unknown:
        raise ConfigError(f"unknown setting ‘{unknown[0]}’ — check the spelling")
    clean = {}
    clean["max_attempts"] = _require_int(raw, "max_attempts", 1)
    clean["base_delay"] = _require_number(raw, "base_delay", 0.0)
    clean["backoff_factor"] = _require_number(raw, "backoff_factor", 1.0)
    clean["lease_seconds"] = _require_number(raw, "lease_seconds", 1.0)
    clean["max_leases_per_worker"] = _require_int(raw, "max_leases_per_worker", 1)
    clean["queue_capacity"] = _require_int(raw, "queue_capacity", 1)
    clean["default_priority"] = _require_int(raw, "default_priority", MIN_PRIORITY)
    _require_at_most(clean, "default_priority", MAX_PRIORITY)
    clean["keep_finished_seconds"] = _require_number(raw, "keep_finished_seconds", 0.0)
    clean["utc_offset_minutes"] = _require_int(raw, "utc_offset_minutes", MIN_UTC_OFFSET)
    _require_at_most(clean, "utc_offset_minutes", MAX_UTC_OFFSET)
    return clean


def load_config(overrides=None):
    """Merge ``overrides`` over the defaults, validate, and return a ``SchedulerConfig``."""
    raw = dict(DEFAULTS)
    raw.update(overrides or {})
    return SchedulerConfig(**validate(raw))


def describe(config):
    """The settings as ``key = value`` lines, marking the ones that differ from the defaults."""
    lines = []
    for key, value in config.to_dict().items():
        marker = "" if value == DEFAULTS[key] else "  (changed)"
        lines.append(f"{key} = {value!r}{marker}")
    return "\n".join(lines)
'''

# Written with spaces and <TRAIL> markers so editors can't strip them; built into tabs + trailing spaces below.
SCHED_CRON = r'''"""Cron expressions for recurring jobs.

The classic five fields are supported: minute, hour, day of month, month and day of week.
Each field takes ``*``, a number, a range ``a-b``, a list ``a,b,c`` and a step ``*/n`` or
``a-b/n``. Month and weekday fields also take English names (``jan``, ``mon``), and a few
``@`` aliases stand for common schedules.

When both day of month and day of week are restricted, a time must match both. (Vixie cron
matches either one; nobody here has needed that yet.)
"""
from dataclasses import dataclass
from datetime import timedelta


class CronError(ValueError):
    """The expression is malformed, or a value is out of range."""


ALIASES = {
    "@hourly": "0 * * * *",
    "@daily": "0 0 * * *",
    "@weekly": "0 0 * * 0",
    "@monthly": "0 0 1 * *",
    "@yearly": "0 0 1 1 *",
}

MONTH_NAMES = {name: number for number, name in enumerate(
    ("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), start=1)}
WEEKDAY_NAMES = {name: number for number, name in enumerate(("sun", "mon", "tue", "wed", "thu", "fri", "sat"))}

# Stop looking for the next firing time after this long: "0 0 30 2 *" never fires.
MAX_LOOKAHEAD = timedelta(days=4 * 366)


def _to_int(text, field):
    if not text.isdigit():<TRAIL>
        raise CronError(f"{field} field: expected a number, got {text!r}")
    return int(text)


def _named_value(text, names, field):
    """A month or weekday given by name (``jan``) or by number."""
    if text in names:
        return names[text]
    return _to_int(text, field)


def _split_step(part, field):
    """Split ``a-b/n`` into (``a-b``, n). No step means a step of 1."""
    if "/" not in part:
        return part, 1
    base, step_text = part.split("/", 1)
    step = _to_int(step_text, field)
    if step < 1:<TRAIL>
        raise CronError(f"{field} field: step must be at least 1, got {step}")
    return base, step


def parse_minute(text):
    """Parse the minute field (0-59) into a sorted list of minutes."""
    values = set()
    for part in text.split(","):
        base, step = _split_step(part, "minute")
        if base == "*":
            lo, hi = 0, 59
        elif "-" in base:<TRAIL>
            a, b = base.split("-", 1)
            lo, hi = _to_int(a, "minute"), _to_int(b, "minute")
        else:
            lo = hi = _to_int(base, "minute")
        if lo < 0 or hi > 59 or lo > hi:<TRAIL>
            raise CronError(f"minute field: {part!r} is outside 0-59")
        values.update(range(lo, hi + 1, step))<TRAIL>
    return sorted(values)


def parse_hour(text):
    """Parse the hour field (0-23) into a sorted list of hours."""
    values = set()
    for part in text.split(","):
        base, step = _split_step(part, "hour")
        if base == "*":
            lo, hi = 0, 23
        elif "-" in base:<TRAIL>
            a, b = base.split("-", 1)
            lo, hi = _to_int(a, "hour"), _to_int(b, "hour")
        else:
            lo = hi = _to_int(base, "hour")
        if lo < 0 or hi > 23 or lo > hi:<TRAIL>
            raise CronError(f"hour field: {part!r} is outside 0-23")
        values.update(range(lo, hi + 1, step))<TRAIL>
    return sorted(values)


def parse_day(text):
    """Parse the day-of-month field (1-31) into a sorted list of days."""
    values = set()
    for part in text.split(","):
        base, step = _split_step(part, "day")
        if base == "*":
            lo, hi = 1, 31
        elif "-" in base:<TRAIL>
            a, b = base.split("-", 1)
            lo, hi = _to_int(a, "day"), _to_int(b, "day")
        else:
            lo = hi = _to_int(base, "day")
        if lo < 0 or hi > 31 or lo > hi:<TRAIL>
            raise CronError(f"day field: {part!r} is outside 1-31")
        values.update(range(lo, hi + 1, step))<TRAIL>
    return sorted(values)


def parse_month(text):
    """Parse the month field (1-12 or jan-dec) into a sorted list of months."""
    values = set()
    for part in text.lower().split(","):
        base, step = _split_step(part, "month")
        if base == "*":
            lo, hi = 1, 12
        elif "-" in base:<TRAIL>
            a, b = base.split("-", 1)
            lo, hi = _named_value(a, MONTH_NAMES, "month"), _named_value(b, MONTH_NAMES, "month")
        else:
            lo = hi = _named_value(base, MONTH_NAMES, "month")
        if lo < 1 or hi > 12 or lo > hi:<TRAIL>
            raise CronError(f"month field: {part!r} is outside 1-12")
        values.update(range(lo, hi + 1, step))
    return sorted(values)


def parse_weekday(text):
    """Parse the day-of-week field (0-6 or sun-sat, Sunday is 0) into a sorted list of weekdays."""
    values = set()
    for part in text.lower().split(","):
        base, step = _split_step(part, "weekday")
        if base == "*":
            lo, hi = 0, 6
        elif "-" in base:<TRAIL>
            a, b = base.split("-", 1)
            lo, hi = _named_value(a, WEEKDAY_NAMES, "weekday"), _named_value(b, WEEKDAY_NAMES, "weekday")
        else:
            lo = hi = _named_value(base, WEEKDAY_NAMES, "weekday")
        if lo < 0 or hi > 6 or lo > hi:<TRAIL>
            raise CronError(f"weekday field: {part!r} is outside 0-6")
        values.update(range(lo, hi + 1, step))
    return sorted(values)


@dataclass(frozen=True)
class CronExpr:
    """A parsed cron expression. Build one with ``CronExpr.parse``."""

    text: str
    minutes: tuple
    hours: tuple
    days: tuple
    months: tuple
    weekdays: tuple

    @classmethod
    def parse(cls, text):
        source = ALIASES.get(text.strip().lower(), text)
        fields = source.split()
        if len(fields) != 5:<TRAIL>
            raise CronError(f"expected 5 fields, got {len(fields)}: {text!r}")
        minute, hour, day, month, weekday = fields
        return cls(
            text=text.strip(),
            minutes=tuple(parse_minute(minute)),
            hours=tuple(parse_hour(hour)),
            days=tuple(parse_day(day)),
            months=tuple(parse_month(month)),
            weekdays=tuple(parse_weekday(weekday)),
        )

    def _day_matches(self, when):
        weekday = (when.weekday() + 1) % 7  # datetime counts from Monday, cron from Sunday
        return when.month in self.months and when.day in self.days and weekday in self.weekdays

    def matches(self, when):
        """True if ``when`` (a datetime; seconds are ignored) is a firing time."""
        return self._day_matches(when) and when.hour in self.hours and when.minute in self.minutes

    def next_after(self, when):
        """The first firing time strictly after ``when``, to the minute.

        ``when`` may be naive or timezone-aware; the result has the same tzinfo. Whole days and
        hours that can't match are skipped, so even yearly expressions are found quickly.
        """
        candidate = when.replace(second=0, microsecond=0) + timedelta(minutes=1)
        limit = when + MAX_LOOKAHEAD
        while candidate <= limit:<TRAIL>
            if not self._day_matches(candidate):
                candidate = (candidate + timedelta(days=1)).replace(hour=0, minute=0)
                continue
            if candidate.hour not in self.hours:
                candidate = (candidate + timedelta(hours=1)).replace(minute=0)
                continue
            if candidate.minute in self.minutes:
                return candidate
            candidate += timedelta(minutes=1)
        raise CronError(f"{self.text!r} does not fire within {MAX_LOOKAHEAD.days} days")

    def upcoming(self, when, count):
        """The next ``count`` firing times after ``when``."""
        times = []
        for _ in range(count):
            when = self.next_after(when)
            times.append(when)
        return times
'''.replace("    ", "\t").replace("<TRAIL>", "   ")

SCHED_JOBS = r'''"""Jobs, retry policy and the job registry.

A ``Job`` is one unit of work: a name the worker dispatches on, a JSON-able payload, a priority
and a small state machine:

    pending --start--> running
    running --succeed--> succeeded
    running --fail or expire--> pending (retries left) or dead (none left)
    pending or running --cancel--> cancelled
    pending or dead --reschedule--> pending

Times are float seconds since the epoch, always passed in by the caller. Nothing here reads
the clock, which keeps the scheduler deterministic under test.

``RecurringJob`` is a template driven by a cron expression (``scheduler.cron``) that spawns a
fresh ``Job`` each time it fires. ``JobRegistry`` owns every job and template the scheduler
knows about. The bottom of the module converts all of these to and from plain dicts for the
storage layer.
"""
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

from .config import MAX_PRIORITY, MIN_PRIORITY, load_config
from .cron import CronExpr

PENDING = "pending"
RUNNING = "running"
SUCCEEDED = "succeeded"
DEAD = "dead"
CANCELLED = "cancelled"

STATES = (PENDING, RUNNING, SUCCEEDED, DEAD, CANCELLED)
TERMINAL_STATES = frozenset({SUCCEEDED, DEAD, CANCELLED})

# The states each operation may start from. Anything else is a caller bug and raises JobError.
ALLOWED_FROM = {
    "start": {PENDING},
    "succeed": {RUNNING},
    "fail": {RUNNING},
    "expire": {RUNNING},
    "cancel": {PENDING, RUNNING},
    "reschedule": {PENDING, DEAD},
}

# Jobs keep their most recent history entries only; a job retried every few seconds for a day
# would otherwise grow without bound.
MAX_HISTORY = 50

SNAPSHOT_VERSION = 2


class JobError(Exception):
    """A job was built with bad values, or asked to make a transition it can't make."""


# ---------------------------------------------------------------------------
# Retry policy


@dataclass
class RetryPolicy:
    """How many times a failing job is attempted, and how long to wait between attempts.

    The wait grows geometrically: ``base_delay * backoff_factor ** (attempt - 1)``, so with the
    defaults (5 s, factor 2) the retries come 5, 10, 20, ... seconds after each failure.
    """

    max_attempts: int = 3
    base_delay: float = 5.0
    backoff_factor: float = 2.0

    def __post_init__(self):
        if self.max_attempts < 1:
            raise JobError(f"max_attempts must be at least 1, got {self.max_attempts}")
        if self.base_delay < 0:
            raise JobError(f"base_delay must not be negative, got {self.base_delay}")
        if self.backoff_factor < 1:
            raise JobError(f"backoff_factor must be at least 1, got {self.backoff_factor}")

    @classmethod
    def from_config(cls, config):
        """Build the policy from a ``SchedulerConfig``."""
        return cls(
            max_attempts=config.max_attempts,
            base_delay=config.base_delay,
            backoff_factor=config.backoff_factor,
        )

    def delay_for(self, attempt):
        """Seconds to wait before retrying after the given (1-based) failed attempt."""
        if attempt < 1:
            raise JobError(f"attempt numbers start at 1, got {attempt}")
        delay = self.base_delay * self.backoff_factor ** (attempt - 1)
        return round(delay, 3)

    def should_retry(self, attempts):
        """True if a job that has already made ``attempts`` attempts may try again."""
        return attempts < self.max_attempts

    def describe(self):
        """A one-line summary for the admin UI, e.g. ``3 attempts; retries after 5s, 10s``."""
        waits = [f"{self.delay_for(n):g}s" for n in range(1, self.max_attempts)]
        if not waits:
            return "1 attempt; no retries"
        return f"{self.max_attempts} attempts; retries after " + ", ".join(waits)


# ---------------------------------------------------------------------------
# Jobs


@dataclass
class HistoryEntry:
    at: float
    event: str
    detail: str = ""


def _urgency(job):
    """Sort key: highest priority first, then earliest run time, then id for a stable order."""
    return (-job.priority, job.run_at, job.id)


@dataclass
class Job:
    """One unit of work and its lifecycle.

    ``attempts`` counts starts, so a job that failed once and is waiting to retry has
    ``attempts == 1``. ``lease_owner`` is the worker currently running the job, if any.
    """

    id: str
    name: str
    payload: dict = field(default_factory=dict)
    priority: int = 50
    run_at: float = 0.0
    tags: set = field(default_factory=set)
    state: str = PENDING
    attempts: int = 0
    started_at: float | None = None
    finished_at: float | None = None
    lease_owner: str | None = None
    last_error: str | None = None
    result: object = None
    history: list = field(default_factory=list)

    def __post_init__(self):
        if not self.id:
            raise JobError("job id must not be empty")
        if not self.name:
            raise JobError(f"job {self.id}: name must not be empty")
        if not isinstance(self.priority, int) or isinstance(self.priority, bool):
            raise JobError(f"job {self.id}: priority must be an integer — got {self.priority!r}")
        if not MIN_PRIORITY <= self.priority <= MAX_PRIORITY:
            raise JobError(f"job {self.id}: priority must be {MIN_PRIORITY}–{MAX_PRIORITY}, got {self.priority}")
        if self.state not in STATES:
            raise JobError(f"job {self.id}: unknown state {self.state!r}")
        self.tags = set(self.tags)

    @property
    def is_terminal(self):
        return self.state in TERMINAL_STATES

    def is_ready(self, now):
        """True if the job is waiting and its run time has come."""
        return self.state == PENDING and self.run_at <= now

    def _require_state(self, operation):
        if self.state not in ALLOWED_FROM[operation]:
            raise JobError(f"job {self.id}: cannot {operation} a {self.state} job")

    def _record(self, now, event, detail=""):
        self.history.append(HistoryEntry(now, event, detail))
        if len(self.history) > MAX_HISTORY:
            del self.history[: len(self.history) - MAX_HISTORY]

    def _finish(self, now):
        self.finished_at = now
        self.lease_owner = None

    def note(self, now, event, detail=""):
        """Add a free-form entry (heartbeats, operator comments) to the job's history."""
        self._record(now, event, detail)

    def start(self, now, worker):
        """A worker picked the job up. Every start counts as an attempt."""
        self._require_state("start")
        if self.run_at > now:
            raise JobError(f"job {self.id}: not due until {self.run_at}")
        self.state = RUNNING
        self.attempts += 1
        self.started_at = now
        self.lease_owner = worker
        self._record(now, "started", f"attempt {self.attempts} on {worker}")

    def succeed(self, now, result=None):
        """The worker finished the job."""
        self._require_state("succeed")
        self.state = SUCCEEDED
        self.result = result
        self.last_error = None
        self._finish(now)
        self._record(now, "succeeded")

    def fail(self, now, error, policy):
        """The worker reported an error: schedule a retry, or give up if none are left."""
        self._require_state("fail")
        self.last_error = str(error)
        self.lease_owner = None
        if policy.should_retry(self.attempts):
            self.state = PENDING
            self.run_at = now + policy.delay_for(self.attempts)
            self._record(now, "retry", f"attempt {self.attempts} failed: {self.last_error}")
        else:
            self.state = DEAD
            self._finish(now)
            self._record(now, "dead", f"gave up after {self.attempts} attempts: {self.last_error}")
        return self.state

    def expire(self, now, policy):
        """The worker's lease ran out before it reported back; treat it as a failed attempt."""
        self._require_state("expire")
        self.last_error = "lease expired"
        self.lease_owner = None
        if policy.should_retry(self.attempts):
            self.state = PENDING
            self.run_at = now + policy.delay_for(self.attempts)
            self._record(now, "retry", f"attempt {self.attempts} failed: {self.last_error}")
        else:
            self.state = DEAD
            self._finish(now)
            self._record(now, "dead", f"gave up after {self.attempts} attempts: {self.last_error}")
        return self.state

    def cancel(self, now, reason=""):
        """Stop the job for good. A running job's worker finds out when it next reports back."""
        self._require_state("cancel")
        self.state = CANCELLED
        self._finish(now)
        self._record(now, "cancelled", reason)

    def reschedule(self, now, run_at=None):
        """Put a pending or dead job back in line. A dead job gets a fresh set of attempts."""
        self._require_state("reschedule")
        if self.state == DEAD:
            self.attempts = 0
            self.finished_at = None
            self.last_error = None
        self.state = PENDING
        self.run_at = now if run_at is None else run_at
        self._record(now, "rescheduled", f"run at {self.run_at:g}")

    def summary(self):
        """One line for logs and the admin UI."""
        bits = [f"{self.id} {self.name} [{self.state}] p{self.priority}"]
        if self.attempts:
            bits.append(f"attempts={self.attempts}")
        if self.last_error:
            bits.append(f"error={self.last_error!r}")
        if self.tags:
            bits.append("tags=" + ",".join(sorted(self.tags)))
        return " ".join(bits)


# ---------------------------------------------------------------------------
# Recurring jobs


@dataclass
class RecurringJob:
    """A template that spawns a fresh ``Job`` whenever its cron schedule fires.

    The schedule is evaluated in local time at ``utc_offset_minutes`` from UTC, so a deployment
    at UTC+5:30 can write ``0 9 * * mon-fri`` for 9am local time.
    """

    name: str
    schedule: str
    payload: dict = field(default_factory=dict)
    priority: int = 50
    tags: set = field(default_factory=set)
    utc_offset_minutes: int = 0
    enabled: bool = True
    last_run_at: float | None = None
    runs: int = 0

    def __post_init__(self):
        if not self.name:
            raise JobError("recurring job needs a name")
        if not isinstance(self.priority, int) or isinstance(self.priority, bool):
            raise JobError(f"recurring job {self.name}: priority must be an integer — got {self.priority!r}")
        if not MIN_PRIORITY <= self.priority <= MAX_PRIORITY:
            raise JobError(f"recurring job {self.name}: priority must be {MIN_PRIORITY}–{MAX_PRIORITY}, got {self.priority}")
        self.expr = CronExpr.parse(self.schedule)  # raises CronError for a bad schedule
        self.tags = set(self.tags)

    def _tz(self):
        return timezone(timedelta(minutes=self.utc_offset_minutes))

    def next_run_at(self, after):
        """The first firing time strictly after ``after``, as epoch seconds."""
        local = datetime.fromtimestamp(after, self._tz())
        return self.expr.next_after(local).timestamp()

    def is_due(self, now):
        """True if the schedule fired since the last run (or within the last minute, if never run)."""
        if not self.enabled:
            return False
        since = self.last_run_at if self.last_run_at is not None else now - 60
        return self.next_run_at(since) <= now

    def spawn(self, now, job_id):
        """Make the job for this firing and remember that it ran."""
        self.last_run_at = now
        self.runs += 1
        return Job(
            id=job_id,
            name=self.name,
            payload=dict(self.payload),
            priority=self.priority,
            run_at=now,
            tags=self.tags | {"recurring"},
        )


# ---------------------------------------------------------------------------
# Registry


class JobRegistry:
    """Every job and recurring template the scheduler knows about.

    The registry is the source of truth for job state; ``scheduler.queue.JobQueue`` keeps an
    ordering on top of it. Ids are handed out in sequence (``job-1``, ``job-2``, ...) unless the
    caller supplies one.
    """

    def __init__(self, config=None):
        self.config = config or load_config()
        self.policy = RetryPolicy.from_config(self.config)
        self._jobs = {}
        self._recurring = {}
        self._next_id = 1

    def __len__(self):
        return len(self._jobs)

    def __contains__(self, job_id):
        return job_id in self._jobs

    def _new_id(self):
        while f"job-{self._next_id}" in self._jobs:
            self._next_id += 1
        job_id = f"job-{self._next_id}"
        self._next_id += 1
        return job_id

    def add(self, job):
        if job.id in self._jobs:
            raise JobError(f"duplicate job id: {job.id}")
        self._jobs[job.id] = job
        return job

    def create(self, name, payload=None, priority=None, run_at=0.0, tags=(), job_id=None):
        """Build a pending job with the configured defaults and register it."""
        job = Job(
            id=job_id or self._new_id(),
            name=name,
            payload=dict(payload or {}),
            priority=self.config.default_priority if priority is None else priority,
            run_at=run_at,
            tags=set(tags),
        )
        return self.add(job)

    def get(self, job_id):
        try:
            return self._jobs[job_id]
        except KeyError:
            raise JobError(f"unknown job: {job_id}") from None

    def find(self, job_id):
        """Like ``get`` but returns None for an unknown id."""
        return self._jobs.get(job_id)

    def remove(self, job_id):
        job = self.get(job_id)
        if job.state == RUNNING:
            raise JobError(f"job {job_id}: cannot remove a running job")
        del self._jobs[job_id]
        return job

    def by_state(self, state):
        """Jobs in ``state``, most urgent first."""
        if state not in STATES:
            raise JobError(f"unknown state {state!r}")
        found = [job for job in self._jobs.values() if job.state == state]
        found.sort(key=_urgency)
        return found

    def by_tag(self, tag):
        """Jobs carrying ``tag``, most urgent first."""
        found = [job for job in self._jobs.values() if tag in job.tags]
        found.sort(key=_urgency)
        return found

    def due(self, now):
        """Pending jobs whose run time has come, most urgent first."""
        found = [job for job in self._jobs.values() if job.is_ready(now)]
        found.sort(key=_urgency)
        return found

    def schedule(self, name, schedule, payload=None, priority=None, tags=()):
        """Register a recurring job. ``schedule`` is a cron expression or an ``@`` alias."""
        if name in self._recurring:
            raise JobError(f"duplicate recurring job: {name}")
        template = RecurringJob(
            name=name,
            schedule=schedule,
            payload=dict(payload or {}),
            priority=self.config.default_priority if priority is None else priority,
            tags=set(tags),
            utc_offset_minutes=self.config.utc_offset_minutes,
        )
        self._recurring[name] = template
        return template

    def recurring(self):
        """Recurring templates, by name."""
        return [self._recurring[name] for name in sorted(self._recurring)]

    def spawn_due(self, now):
        """Spawn a job for every enabled template whose schedule has fired. Returns the new jobs."""
        spawned = []
        for template in self.recurring():
            if template.is_due(now):
                spawned.append(self.add(template.spawn(now, self._new_id())))
        return spawned

    def purge_finished(self, now):
        """Drop finished jobs older than ``keep_finished_seconds``. Returns the removed ids."""
        cutoff = now - self.config.keep_finished_seconds
        old = sorted(
            job.id for job in self._jobs.values()
            if job.is_terminal and job.finished_at is not None and job.finished_at <= cutoff
        )
        for job_id in old:
            del self._jobs[job_id]
        return old

    def counts(self):
        """Number of jobs in each state."""
        counts = {state: 0 for state in STATES}
        for job in self._jobs.values():
            counts[job.state] += 1
        return counts


# ---------------------------------------------------------------------------
# Serialization
#
# Snapshots are plain dicts that the storage layer writes as JSON. Keep these functions in step
# with the dataclasses above: a field missing here is silently lost on restart.


def policy_to_dict(policy):
    return {
        "max_attempts": policy.max_attempts,
        "base_delay": policy.base_delay,
        "backoff_factor": policy.backoff_factor,
    }


def policy_from_dict(data):
    return RetryPolicy(
        max_attempts=int(data["max_attempts"]),
        base_delay=float(data["base_delay"]),
        backoff_factor=float(data["backoff_factor"]),
    )


def job_to_dict(job):
    return {
        "id": job.id,
        "name": job.name,
        "payload": dict(job.payload),
        "priority": job.priority,
        "run_at": job.run_at,
        "tags": sorted(job.tags),
        "state": job.state,
        "attempts": job.attempts,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "lease_owner": job.lease_owner,
        "last_error": job.last_error,
        "result": job.result,
        "history": [[entry.at, entry.event, entry.detail] for entry in job.history],
    }


def job_from_dict(data):
    return Job(
        id=data["id"],
        name=data["name"],
        payload=dict(data.get("payload", {})),
        priority=data["priority"],
        run_at=data["run_at"],
        tags=set(data.get("tags", [])),
        state=data["state"],
        attempts=data.get("attempts", 0),
        started_at=data.get("started_at"),
        finished_at=data.get("finished_at"),
        lease_owner=data.get("lease_owner"),
        last_error=data.get("last_error"),
        result=data.get("result"),
        history=[HistoryEntry(at, event, detail) for at, event, detail in data.get("history", [])],
    )


def recurring_to_dict(template):
    return {
        "name": template.name,
        "schedule": template.schedule,
        "payload": dict(template.payload),
        "priority": template.priority,
        "tags": sorted(template.tags),
        "utc_offset_minutes": template.utc_offset_minutes,
        "enabled": template.enabled,
        "last_run_at": template.last_run_at,
        "runs": template.runs,
    }


def recurring_from_dict(data):
    return RecurringJob(
        name=data["name"],
        schedule=data["schedule"],
        payload=dict(data.get("payload", {})),
        priority=data["priority"],
        tags=set(data.get("tags", [])),
        utc_offset_minutes=data.get("utc_offset_minutes", 0),
        enabled=data.get("enabled", True),
        last_run_at=data.get("last_run_at"),
        runs=data.get("runs", 0),
    )


def dump_registry(registry):
    """Snapshot a registry. Jobs keep the retry policy they were scheduled under."""
    return {
        "version": SNAPSHOT_VERSION,
        "policy": policy_to_dict(registry.policy),
        "jobs": [job_to_dict(registry.get(job_id)) for job_id in sorted(registry._jobs)],
        "recurring": [recurring_to_dict(template) for template in registry.recurring()],
        "next_id": registry._next_id,
    }


def load_registry(data, config=None):
    """Rebuild a registry from ``dump_registry`` output."""
    if data.get("version") != SNAPSHOT_VERSION:
        raise JobError(f"unsupported snapshot version {data.get('version')!r}")
    registry = JobRegistry(config)
    registry.policy = policy_from_dict(data["policy"])
    for item in data["jobs"]:
        registry.add(job_from_dict(item))
    for item in data["recurring"]:
        template = recurring_from_dict(item)
        registry._recurring[template.name] = template
    registry._next_id = data.get("next_id", 1)
    return registry
'''

SCHED_QUEUE = r'''"""The job queue: priority ordering and worker leases.

Workers call ``lease`` to take the most urgent ready job. A lease lasts ``lease_seconds``; a
worker that is still busy calls ``renew`` before it runs out, then reports back with
``complete`` or ``fail``. ``expire_leases`` (run from ``tick``) takes back jobs whose worker
went quiet and hands them to the retry policy.

Ordering is by priority (highest first), then run time, then submission order. The heap may
hold stale entries for jobs that were cancelled, removed or already leased; ``lease`` skips
them.
"""
import heapq
from dataclasses import dataclass

from .config import load_config
from .jobs import PENDING, JobRegistry


class QueueError(Exception):
    """The queue can't accept a job, or can't find one."""


class LeaseError(QueueError):
    """A worker used a lease it doesn't hold, or one that has run out."""


@dataclass
class Lease:
    job_id: str
    worker: str
    expires_at: float
    renewals: int = 0


class JobQueue:
    """Hands pending jobs from a ``JobRegistry`` to workers, most urgent first."""

    def __init__(self, config=None, registry=None):
        self.config = config or load_config()
        self.registry = registry or JobRegistry(self.config)
        self._heap = []
        self._seq = 0
        self._leases = {}
        self.stats = {"submitted": 0, "leased": 0, "completed": 0, "failed": 0, "expired": 0}
        for job in self.registry.by_state(PENDING):
            self._push(job)

    def __len__(self):
        """Number of pending jobs, ready or not."""
        return len(self.registry.by_state(PENDING))

    def _push(self, job):
        heapq.heappush(self._heap, (-job.priority, job.run_at, self._seq, job.id))
        self._seq += 1

    def submit(self, name, payload=None, priority=None, run_at=0.0, tags=(), job_id=None):
        """Create a job and queue it. Returns the new ``Job``."""
        if len(self) >= self.config.queue_capacity:
            raise QueueError(f"queue is full ({self.config.queue_capacity} pending jobs)")
        job = self.registry.create(name, payload, priority=priority, run_at=run_at, tags=tags, job_id=job_id)
        self._push(job)
        self.stats["submitted"] += 1
        return job

    def requeue(self, job_id, now, run_at=None):
        """Put a pending or dead job back in line (an operator retry)."""
        job = self.registry.get(job_id)
        job.reschedule(now, run_at)
        self._push(job)
        return job

    def peek(self, now):
        """The job ``lease`` would hand out at ``now``, without leasing it."""
        for entry in sorted(self._heap):
            job = self.registry.find(entry[3])
            if job is not None and job.is_ready(now):
                return job
        return None

    def lease(self, worker, now):
        """Give ``worker`` the most urgent ready job, or None if there isn't one.

        A worker may hold at most ``max_leases_per_worker`` leases at once.
        """
        if len(self.leases_for(worker)) >= self.config.max_leases_per_worker:
            return None
        skipped, found = [], None
        while self._heap:
            entry = heapq.heappop(self._heap)
            job = self.registry.find(entry[3])
            if job is None or job.state != PENDING:
                continue  # stale entry
            if job.run_at > now:
                skipped.append(entry)
                continue
            found = job
            break
        for entry in skipped:
            heapq.heappush(self._heap, entry)
        if found is None:
            return None
        found.start(now, worker)
        self._leases[found.id] = Lease(found.id, worker, now + self.config.lease_seconds)
        self.stats["leased"] += 1
        return found

    def renew(self, job_id, worker, now):
        """Extend a lease the worker still holds. Returns the new expiry time."""
        lease = self._leases.get(job_id)
        if lease is None:
            raise LeaseError(f"job {job_id} is not leased")
        if lease.expires_at <= now:
            raise LeaseError(f"lease on job {job_id} expired at {lease.expires_at:g}")
        if lease.worker != worker:
            raise LeaseError(f"job {job_id} is leased by {lease.worker}, not {worker}")
        job = self.registry.get(job_id)
        lease.expires_at = now + self.config.lease_seconds
        lease.renewals += 1
        job.note(now, "renewed", f"{worker} until {lease.expires_at:g}")
        return lease.expires_at

    def complete(self, job_id, worker, now, result=None):
        """The worker finished the job."""
        lease = self._leases.get(job_id)
        if lease is None:
            raise LeaseError(f"job {job_id} is not leased")
        if lease.expires_at <= now:
            raise LeaseError(f"lease on job {job_id} expired at {lease.expires_at:g}")
        if lease.worker != worker:
            raise LeaseError(f"job {job_id} is leased by {lease.worker}, not {worker}")
        job = self.registry.get(job_id)
        del self._leases[job_id]
        job.succeed(now, result)
        self.stats["completed"] += 1
        return job

    def fail(self, job_id, worker, now, error):
        """The worker hit an error. The retry policy decides whether the job runs again."""
        lease = self._leases.get(job_id)
        if lease is None:
            raise LeaseError(f"job {job_id} is not leased")
        if lease.expires_at <= now:
            raise LeaseError(f"lease on job {job_id} expired at {lease.expires_at:g}")
        if lease.worker != worker:
            raise LeaseError(f"job {job_id} is leased by {lease.worker}, not {worker}")
        job = self.registry.get(job_id)
        del self._leases[job_id]
        if job.fail(now, error, self.registry.policy) == PENDING:
            self._push(job)
        self.stats["failed"] += 1
        return job

    def expire_leases(self, now):
        """Take back every lease that has run out. Returns the affected job ids, sorted."""
        expired = sorted(job_id for job_id, lease in self._leases.items() if lease.expires_at <= now)
        for job_id in expired:
            del self._leases[job_id]
            job = self.registry.get(job_id)
            if job.expire(now, self.registry.policy) == PENDING:
                self._push(job)
            self.stats["expired"] += 1
        return expired

    def cancel(self, job_id, now, reason=""):
        """Cancel a pending or running job and drop its lease, if any."""
        job = self.registry.get(job_id)
        job.cancel(now, reason)
        self._leases.pop(job_id, None)
        return job

    def leases_for(self, worker):
        """Ids of the jobs ``worker`` holds, sorted."""
        return sorted(job_id for job_id, lease in self._leases.items() if lease.worker == worker)

    def lease_of(self, job_id):
        return self._leases.get(job_id)

    def tick(self, now):
        """Housekeeping for the scheduler loop: expire leases, then spawn due recurring jobs."""
        expired = self.expire_leases(now)
        spawned = self.registry.spawn_due(now)
        for job in spawned:
            self._push(job)
        return expired, spawned
'''

SCHED_PUBLIC = r'''
from scheduler.config import ConfigError, load_config
from scheduler.cron import CronExpr, CronError, parse_minute
from scheduler.jobs import Job, JobRegistry, RetryPolicy, dump_registry, load_registry, PENDING, DEAD
from scheduler.queue import JobQueue, LeaseError
from datetime import datetime, timezone


def test_config_defaults_and_validation():
    assert load_config().lease_seconds == 30.0
    try:
        load_config({"lease_seconds": 0})
    except ConfigError:
        return
    raise AssertionError("lease_seconds 0 should be rejected")


def test_cron_next_after():
    expr = CronExpr.parse("30 9 * * mon-fri")
    sat = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
    assert expr.next_after(sat) == datetime(2026, 11, 16, 9, 30, tzinfo=timezone.utc)
    assert parse_minute("*/20") == [0, 20, 40]


def test_retry_backoff():
    policy = RetryPolicy()
    assert [policy.delay_for(n) for n in (1, 2, 3)] == [5.0, 10.0, 20.0]


def test_lease_complete():
    q = JobQueue()
    job = q.submit("email", {"to": "a@example.com"})
    assert q.lease("w1", 100.0) is job
    q.complete(job.id, "w1", 101.0, result="sent")
    assert job.state == "succeeded"


def test_fail_retries_then_dies():
    q = JobQueue(load_config({"max_attempts": 2}))
    job = q.submit("email")
    q.lease("w1", 0.0)
    q.fail(job.id, "w1", 1.0, "smtp down")
    assert job.state == PENDING and job.run_at == 6.0
    q.lease("w1", 6.0)
    q.fail(job.id, "w1", 7.0, "smtp down")
    assert job.state == DEAD


def test_snapshot_roundtrip():
    reg = JobRegistry()
    reg.create("a", {"x": 1}, priority=70)
    again = load_registry(dump_registry(reg))
    assert again.get("job-1").priority == 70
'''

REPO = Repo("scheduler", {
    "scheduler/__init__.py": SCHED_INIT,
    "scheduler/config.py": SCHED_CONFIG,
    "scheduler/cron.py": SCHED_CRON,
    "scheduler/jobs.py": SCHED_JOBS,
    "scheduler/queue.py": SCHED_QUEUE,
}, SCHED_PUBLIC)

IMPORTS = '''
from datetime import datetime, timezone
from scheduler.config import ConfigError, load_config, describe
from scheduler.cron import CronExpr, CronError, parse_minute, parse_hour, parse_day, parse_month, parse_weekday
from scheduler.jobs import (Job, JobError, JobRegistry, RecurringJob, RetryPolicy, dump_registry, load_registry,
                            policy_to_dict, policy_from_dict, job_to_dict, job_from_dict,
                            PENDING, RUNNING, DEAD, SUCCEEDED)
from scheduler.queue import JobQueue, LeaseError


def _raises(exc, fn, *args, **kwargs):
    """The error message if fn raises exc, else False."""
    try:
        fn(*args, **kwargs)
    except exc as e:
        return str(e) or "raised"
    return False


def _leased(config=None, **submit):
    q = JobQueue(load_config(config or {}))
    job = q.submit("email", **submit)
    assert q.lease("w1", 0.0) is job
    return q, job
'''

CONFIG_PY, CRON_PY, JOBS_PY, QUEUE_PY = (f"scheduler/{m}.py" for m in ("config", "cron", "jobs", "queue"))

# The renew/complete/fail lease check in queue.py: three identical copies.
LEASE_CHECK = '''        lease = self._leases.get(job_id)
        if lease is None:
            raise LeaseError(f"job {job_id} is not leased")
        if lease.expires_at <= now:
            raise LeaseError(f"lease on job {job_id} expired at {lease.expires_at:g}")
        if lease.worker != worker:
            raise LeaseError(f"job {job_id} is leased by {lease.worker}, not {worker}")
        job = self.registry.get(job_id)
'''

TASKS = [
    Task(
        id="sched-cron-day-zero",
        repo="scheduler",
        prompt=("`CronExpr.parse(\"0 0 0 * *\")` is accepted, but no month has a day 0: the schedule never fires and "
                "`next_after` only fails after searching four years. In `scheduler/cron.py`, make the day-of-month "
                "field reject 0 (alone, in a range or in a list) with a `CronError`, the same way it rejects 32."),
        stressors=["near", "ws"],
        reference=[(CRON_PY, "\t\tif lo < 0 or hi > 31 or lo > hi:   \n", "\t\tif lo < 1 or hi > 31 or lo > hi:   \n")],
        near_pair=('\t\t\tlo = hi = _to_int(base, "day")\n\t\tif lo < 0 or hi > 31 or lo > hi:   \n'
                   '\t\t\traise CronError(f"day field: {part!r} is outside 1-31")\n',
                   '\t\t\tlo = hi = _to_int(base, "hour")\n\t\tif lo < 0 or hi > 23 or lo > hi:   \n'
                   '\t\t\traise CronError(f"hour field: {part!r} is outside 0-23")\n'),
        public=IMPORTS + '''
def test_day_zero_rejected():
    assert _raises(CronError, parse_day, "0")
''',
        hidden=IMPORTS + '''
def test_expression_with_day_zero_rejected():
    assert _raises(CronError, CronExpr.parse, "0 0 0 * *")


def test_day_zero_in_range_rejected():
    assert "day field" in _raises(CronError, parse_day, "0-5")


def test_day_zero_in_list_rejected():
    assert _raises(CronError, parse_day, "15,0")


def test_day_zero_with_step_rejected():
    assert _raises(CronError, parse_day, "0-30/10")
''',
        regression=IMPORTS + '''
def test_hour_zero_still_allowed():
    assert parse_hour("0") == [0]
    assert parse_hour("0-2") == [0, 1, 2]
    assert parse_hour("*/8") == [0, 8, 16]


def test_minute_zero_still_allowed():
    assert parse_minute("0") == [0]
    assert parse_minute("0-2,58") == [0, 1, 2, 58]


def test_weekday_zero_still_allowed():
    assert parse_weekday("0") == [0]
    assert parse_weekday("sun-tue") == [0, 1, 2]


def test_valid_days():
    assert parse_day("1,31") == [1, 31]
    assert parse_day("*/10") == [1, 11, 21, 31]
    assert _raises(CronError, parse_day, "32")
    assert _raises(CronError, parse_hour, "24")


def test_midnight_on_the_first():
    expr = CronExpr.parse("0 0 1 * *")
    when = datetime(2026, 11, 14, 12, 0, tzinfo=timezone.utc)
    assert expr.next_after(when) == datetime(2026, 12, 1, 0, 0, tzinfo=timezone.utc)
''',
    ),
    Task(
        id="sched-max-delay",
        repo="scheduler",
        prompt=("Retry delays grow without bound: with the default policy, the 12th failed attempt waits almost three "
                "hours. Add a `max_delay` setting (seconds, default 300.0, must be >= 0) to `scheduler/config.py`, carry "
                "it on `RetryPolicy` in `scheduler/jobs.py` (filled in by `RetryPolicy.from_config`, default 300.0), "
                "and cap `RetryPolicy.delay_for` at it. Registry snapshots must keep it: update `policy_to_dict` and "
                "`policy_from_dict`, and load snapshots written before this change (no `max_delay` key) with 300.0."),
        stressors=["multifile", "far", "multi", "long"],
        reference=[
            (CONFIG_PY, '    "backoff_factor": 2.0,\n', '    "backoff_factor": 2.0,\n    "max_delay": 300.0,\n'),
            (CONFIG_PY, "    backoff_factor: float = 2.0\n", "    backoff_factor: float = 2.0\n    max_delay: float = 300.0\n"),
            (CONFIG_PY, '    clean["backoff_factor"] = _require_number(raw, "backoff_factor", 1.0)\n',
             '    clean["backoff_factor"] = _require_number(raw, "backoff_factor", 1.0)\n'
             '    clean["max_delay"] = _require_number(raw, "max_delay", 0.0)\n'),
            (JOBS_PY, "    backoff_factor: float = 2.0\n", "    backoff_factor: float = 2.0\n    max_delay: float = 300.0\n"),
            (JOBS_PY, "            backoff_factor=config.backoff_factor,\n",
             "            backoff_factor=config.backoff_factor,\n            max_delay=config.max_delay,\n"),
            (JOBS_PY, "        return round(delay, 3)\n", "        return round(min(delay, self.max_delay), 3)\n"),
            (JOBS_PY, '        "backoff_factor": policy.backoff_factor,\n',
             '        "backoff_factor": policy.backoff_factor,\n        "max_delay": policy.max_delay,\n'),
            (JOBS_PY, '        backoff_factor=float(data["backoff_factor"]),\n',
             '        backoff_factor=float(data["backoff_factor"]),\n'
             '        max_delay=float(data.get("max_delay", 300.0)),\n'),
        ],
        public=IMPORTS + '''
def test_delay_capped():
    assert RetryPolicy(max_delay=60.0).delay_for(10) == 60.0
''',
        hidden=IMPORTS + '''
def test_default_cap():
    assert load_config().max_delay == 300.0
    assert RetryPolicy().delay_for(12) == 300.0


def test_cap_from_config():
    policy = RetryPolicy.from_config(load_config({"max_delay": 30}))
    assert policy.max_delay == 30.0
    assert [policy.delay_for(n) for n in (1, 2, 3, 4, 5)] == [5.0, 10.0, 20.0, 30.0, 30.0]


def test_negative_cap_rejected():
    assert "max_delay" in _raises(ConfigError, load_config, {"max_delay": -1})


def test_snapshot_keeps_cap():
    reg = JobRegistry(load_config({"max_delay": 42.0}))
    again = load_registry(dump_registry(reg))
    assert again.policy.max_delay == 42.0
    assert again.policy.delay_for(6) == 42.0


def test_old_snapshot_gets_default_cap():
    policy = policy_from_dict({"max_attempts": 4, "base_delay": 1.0, "backoff_factor": 3.0})
    assert policy.max_delay == 300.0
    assert policy.delay_for(7) == 300.0
''',
        regression=IMPORTS + '''
def test_small_delays_unchanged():
    assert [RetryPolicy().delay_for(n) for n in (1, 2, 3)] == [5.0, 10.0, 20.0]
    assert RetryPolicy(base_delay=0.5, backoff_factor=1.5).delay_for(3) == 1.125


def test_describe_unchanged():
    assert RetryPolicy().describe() == "3 attempts; retries after 5s, 10s"
    assert RetryPolicy(max_attempts=1).describe() == "1 attempt; no retries"


def test_policy_dict_core_fields():
    d = policy_to_dict(RetryPolicy(max_attempts=4, base_delay=2.0, backoff_factor=3.0))
    assert (d["max_attempts"], d["base_delay"], d["backoff_factor"]) == (4, 2.0, 3.0)


def test_queue_backoff_unchanged():
    q, job = _leased()
    q.fail(job.id, "w1", 1.0, "boom")
    assert job.run_at == 6.0


def test_config_defaults_unchanged():
    cfg = load_config()
    assert (cfg.max_attempts, cfg.base_delay, cfg.backoff_factor, cfg.lease_seconds) == (3, 5.0, 2.0, 30.0)
    assert "(changed)" not in describe(cfg)
    assert _raises(ConfigError, load_config, {"backoff_factor": 0.5})
''',
    ),
    Task(
        id="sched-lease-grace",
        repo="scheduler",
        prompt=("Workers on busy hosts sometimes send their heartbeat a second or two late, and `JobQueue.renew` in "
                "`scheduler/queue.py` rejects it because the lease has just run out, so the job gets retried while "
                "the worker is still running it. Add a `lease_grace` setting (seconds, default 0.0, must be >= 0) to "
                "`scheduler/config.py`, and let `renew` accept a lease that expired less than `lease_grace` seconds "
                "ago, as long as `expire_leases` hasn't reclaimed it yet. `complete` and `fail` must keep rejecting "
                "expired leases."),
        stressors=["dup", "multifile", "multi"],
        reference=[
            (CONFIG_PY, '    "lease_seconds": 30.0,\n', '    "lease_seconds": 30.0,\n    "lease_grace": 0.0,\n'),
            (CONFIG_PY, "    lease_seconds: float = 30.0\n", "    lease_seconds: float = 30.0\n    lease_grace: float = 0.0\n"),
            (CONFIG_PY, '    clean["lease_seconds"] = _require_number(raw, "lease_seconds", 1.0)\n',
             '    clean["lease_seconds"] = _require_number(raw, "lease_seconds", 1.0)\n'
             '    clean["lease_grace"] = _require_number(raw, "lease_grace", 0.0)\n'),
            (QUEUE_PY,
             '        """Extend a lease the worker still holds. Returns the new expiry time."""\n' + LEASE_CHECK,
             '        """Extend a lease the worker still holds. Returns the new expiry time."""\n'
             + LEASE_CHECK.replace("if lease.expires_at <= now:", "if lease.expires_at + self.config.lease_grace <= now:")),
        ],
        dup_snippet=LEASE_CHECK,
        public=IMPORTS + '''
def test_late_renew_within_grace():
    q, job = _leased({"lease_grace": 5.0})
    assert q.renew(job.id, "w1", 33.0) == 63.0
''',
        hidden=IMPORTS + '''
def test_grace_default_and_validation():
    assert load_config().lease_grace == 0.0
    assert "lease_grace" in _raises(ConfigError, load_config, {"lease_grace": -1})
    assert load_config({"lease_grace": 2}).lease_grace == 2.0


def test_renew_within_grace_extends_lease():
    q, job = _leased({"lease_grace": 5.0})
    assert q.renew(job.id, "w1", 34.5) == 64.5
    assert q.lease_of(job.id).renewals == 1
    assert job.state == RUNNING


def test_renew_after_grace_rejected():
    q, job = _leased({"lease_grace": 5.0})
    assert "expired" in _raises(LeaseError, q.renew, job.id, "w1", 35.0)


def test_renew_after_reclaim_rejected():
    q, job = _leased({"lease_grace": 5.0})
    assert q.expire_leases(31.0) == [job.id]
    assert "not leased" in _raises(LeaseError, q.renew, job.id, "w1", 32.0)

def test_complete_and_fail_reject_expired_even_with_grace():
    q, job = _leased({"lease_grace": 5.0})
    assert "expired" in _raises(LeaseError, q.complete, job.id, "w1", 33.0)
    assert "expired" in _raises(LeaseError, q.fail, job.id, "w1", 33.0, "boom")
    assert job.state == RUNNING
''',
        regression=IMPORTS + '''
def test_complete_and_fail_reject_expired():
    q, job = _leased()
    assert "expired" in _raises(LeaseError, q.complete, job.id, "w1", 30.0)
    assert "expired" in _raises(LeaseError, q.fail, job.id, "w1", 31.0, "boom")
    assert job.state == RUNNING


def test_wrong_worker_rejected():
    q, job = _leased()
    assert "leased by w1" in _raises(LeaseError, q.renew, job.id, "w2", 10.0)
    assert "leased by w1" in _raises(LeaseError, q.complete, job.id, "w2", 10.0)
    assert "leased by w1" in _raises(LeaseError, q.fail, job.id, "w2", 10.0, "boom")


def test_no_grace_by_default():
    q, job = _leased()
    assert "expired" in _raises(LeaseError, q.renew, job.id, "w1", 30.0)
    assert q.renew(job.id, "w1", 29.0) == 59.0


def test_complete_and_fail_in_time():
    q, job = _leased()
    q.complete(job.id, "w1", 10.0, result=1)
    assert job.state == SUCCEEDED
    job2 = q.submit("other")
    q.lease("w1", 11.0)
    q.fail(job2.id, "w1", 12.0, "boom")
    assert job2.state == PENDING and job2.run_at == 17.0
''',
    ),
    Task(
        id="sched-priority-names",
        repo="scheduler",
        prompt=("Let people write priorities by name. `Job` and `RecurringJob` in `scheduler/jobs.py`, and the "
                "`default_priority` setting in `scheduler/config.py`, should accept \"low\", \"normal\" and \"high\" "
                "(the `PRIORITY_NAMES` table in `scheduler/config.py`) as well as integers, and store the number. "
                "Any other value that isn't an integer must still be rejected. For jobs and recurring jobs, the error "
                "message should mention the names too, e.g. "
                "`job j1: priority must be an integer or one of low, normal, high — got 'urgent'`."),
        stressors=["uni", "multifile", "multi", "far", "long"],
        reference=[
            (JOBS_PY, "from .config import MAX_PRIORITY, MIN_PRIORITY, load_config\n",
             "from .config import MAX_PRIORITY, MIN_PRIORITY, PRIORITY_NAMES, load_config\n"),
            (JOBS_PY,
             '        if not isinstance(self.priority, int) or isinstance(self.priority, bool):\n'
             '            raise JobError(f"job {self.id}: priority must be an integer — got {self.priority!r}")\n',
             '        if isinstance(self.priority, str) and self.priority in PRIORITY_NAMES:\n'
             '            self.priority = PRIORITY_NAMES[self.priority]\n'
             '        if not isinstance(self.priority, int) or isinstance(self.priority, bool):\n'
             '            names = ", ".join(PRIORITY_NAMES)\n'
             '            raise JobError(f"job {self.id}: priority must be an integer or one of {names} — got {self.priority!r}")\n'),
            (JOBS_PY,
             '        if not isinstance(self.priority, int) or isinstance(self.priority, bool):\n'
             '            raise JobError(f"recurring job {self.name}: priority must be an integer — got {self.priority!r}")\n',
             '        if isinstance(self.priority, str) and self.priority in PRIORITY_NAMES:\n'
             '            self.priority = PRIORITY_NAMES[self.priority]\n'
             '        if not isinstance(self.priority, int) or isinstance(self.priority, bool):\n'
             '            names = ", ".join(PRIORITY_NAMES)\n'
             '            raise JobError(f"recurring job {self.name}: priority must be an integer or one of {names} — got {self.priority!r}")\n'),
            (CONFIG_PY, '    clean["default_priority"] = _require_int(raw, "default_priority", MIN_PRIORITY)\n',
             '    if isinstance(raw["default_priority"], str) and raw["default_priority"] in PRIORITY_NAMES:\n'
             '        raw = {**raw, "default_priority": PRIORITY_NAMES[raw["default_priority"]]}\n'
             '    clean["default_priority"] = _require_int(raw, "default_priority", MIN_PRIORITY)\n'),
        ],
        public=IMPORTS + '''
def test_job_priority_by_name():
    assert Job("j1", "email", priority="high").priority == 90
''',
        hidden=IMPORTS + '''
def test_all_names():
    assert [Job("j", "x", priority=p).priority for p in ("low", "normal", "high")] == [10, 50, 90]


def test_unknown_name_message():
    msg = _raises(JobError, Job, "j1", "email", priority="urgent")
    assert "low, normal, high" in msg and "'urgent'" in msg


def test_recurring_priority_names():
    assert RecurringJob("nightly", "@daily", priority="low").priority == 10
    msg = _raises(JobError, RecurringJob, "nightly", "@daily", priority="asap")
    assert "low, normal, high" in msg and "'asap'" in msg


def test_config_default_priority_by_name():
    cfg = load_config({"default_priority": "high"})
    assert cfg.default_priority == 90
    assert JobQueue(cfg).submit("email").priority == 90
    assert _raises(ConfigError, load_config, {"default_priority": "urgent"})


def test_submit_and_schedule_by_name():
    q = JobQueue()
    assert q.submit("a", priority="low").priority == 10
    assert q.registry.schedule("r", "@hourly", priority="high").priority == 90
''',
        regression=IMPORTS + '''
def test_integer_priorities_unchanged():
    assert Job("j", "x", priority=7).priority == 7
    assert RecurringJob("r", "@daily", priority=0).priority == 0
    assert load_config({"default_priority": 80}).default_priority == 80


def test_bad_priorities_still_rejected():
    assert _raises(JobError, Job, "j", "x", priority=True)
    assert _raises(JobError, Job, "j", "x", priority=2.5)
    assert _raises(JobError, Job, "j", "x", priority=101)
    assert _raises(JobError, RecurringJob, "r", "@daily", priority=-1)


def test_config_priority_bounds():
    assert _raises(ConfigError, load_config, {"default_priority": 101})
    assert _raises(ConfigError, load_config, {"default_priority": "50"})
    assert _raises(ConfigError, load_config, {"default_priority": None})


def test_job_roundtrip():
    job = Job("j", "x", {"a": 1}, priority=60, tags={"t"})
    again = job_from_dict(job_to_dict(job))
    assert (again.id, again.priority, again.tags, again.payload) == ("j", 60, {"t"}, {"a": 1})
''',
    ),
    Task(
        id="sched-lease-retry-delay",
        repo="scheduler",
        prompt=("When a worker's lease runs out, `Job.expire` in `scheduler/jobs.py` retries the job after the normal "
                "exponential backoff. An expired lease almost always means a crashed worker, not a bad job, so retry "
                "those after a fixed delay instead: add a `lease_retry_delay` setting (seconds, default 1.0, must be "
                ">= 0) to `scheduler/config.py`, carry it on `RetryPolicy` (default 1.0, filled in by "
                "`RetryPolicy.from_config`), and use it in `Job.expire`. Errors reported through `Job.fail` keep the "
                "exponential backoff, and the number of attempts allowed doesn't change."),
        stressors=["near", "multifile", "multi", "long"],
        reference=[
            (CONFIG_PY, '    "max_leases_per_worker": 4,\n',
             '    "max_leases_per_worker": 4,\n    "lease_retry_delay": 1.0,\n'),
            (CONFIG_PY, "    max_leases_per_worker: int = 4\n",
             "    max_leases_per_worker: int = 4\n    lease_retry_delay: float = 1.0\n"),
            (CONFIG_PY, '    clean["max_leases_per_worker"] = _require_int(raw, "max_leases_per_worker", 1)\n',
             '    clean["max_leases_per_worker"] = _require_int(raw, "max_leases_per_worker", 1)\n'
             '    clean["lease_retry_delay"] = _require_number(raw, "lease_retry_delay", 0.0)\n'),
            (JOBS_PY, "    backoff_factor: float = 2.0\n",
             "    backoff_factor: float = 2.0\n    lease_retry_delay: float = 1.0\n"),
            (JOBS_PY, "            backoff_factor=config.backoff_factor,\n",
             "            backoff_factor=config.backoff_factor,\n            lease_retry_delay=config.lease_retry_delay,\n"),
            (JOBS_PY,
             '        self.last_error = "lease expired"\n'
             '        self.lease_owner = None\n'
             '        if policy.should_retry(self.attempts):\n'
             '            self.state = PENDING\n'
             '            self.run_at = now + policy.delay_for(self.attempts)\n',
             '        self.last_error = "lease expired"\n'
             '        self.lease_owner = None\n'
             '        if policy.should_retry(self.attempts):\n'
             '            self.state = PENDING\n'
             '            self.run_at = now + policy.lease_retry_delay\n'),
        ],
        near_pair=('        self._require_state("expire")\n'
                   '        self.last_error = "lease expired"\n'
                   '        self.lease_owner = None\n'
                   '        if policy.should_retry(self.attempts):\n'
                   '            self.state = PENDING\n'
                   '            self.run_at = now + policy.delay_for(self.attempts)\n',
                   '        self._require_state("fail")\n'
                   '        self.last_error = str(error)\n'
                   '        self.lease_owner = None\n'
                   '        if policy.should_retry(self.attempts):\n'
                   '            self.state = PENDING\n'
                   '            self.run_at = now + policy.delay_for(self.attempts)\n'),
        public=IMPORTS + '''
def test_expired_lease_retries_after_fixed_delay():
    q, job = _leased()
    q.expire_leases(30.0)
    assert job.state == PENDING and job.run_at == 31.0
''',
        hidden=IMPORTS + '''
def test_setting_default_and_validation():
    assert load_config().lease_retry_delay == 1.0
    assert RetryPolicy().lease_retry_delay == 1.0
    assert RetryPolicy.from_config(load_config({"lease_retry_delay": 7.5})).lease_retry_delay == 7.5
    assert "lease_retry_delay" in _raises(ConfigError, load_config, {"lease_retry_delay": -1})


def test_zero_delay_retries_immediately():
    q, job = _leased({"lease_retry_delay": 0})
    q.expire_leases(30.0)
    assert job.run_at == 30.0
    assert q.lease("w2", 30.0) is job


def test_second_expiry_uses_same_delay():
    q, job = _leased()
    q.expire_leases(30.0)
    assert q.lease("w1", 31.0) is job
    q.expire_leases(61.0)
    assert job.state == PENDING and job.run_at == 62.0


def test_job_expire_directly():
    job = Job("j", "x")
    job.start(100.0, "w1")
    job.expire(130.0, RetryPolicy(lease_retry_delay=2.5))
    assert job.run_at == 132.5
''',
        regression=IMPORTS + '''
def test_fail_keeps_backoff():
    job = Job("j", "x")
    policy = RetryPolicy()
    job.start(0.0, "w1")
    job.fail(1.0, "boom", policy)
    assert job.run_at == 6.0
    job.start(6.0, "w1")
    job.fail(7.0, "boom", policy)
    assert job.run_at == 17.0


def test_queue_fail_keeps_backoff():
    q, job = _leased()
    q.fail(job.id, "w1", 1.0, "boom")
    assert job.run_at == 6.0
    assert job.history[-1].event == "retry"


def test_expire_without_retries_left_dies():
    q, job = _leased({"max_attempts": 1})
    q.expire_leases(30.0)
    assert job.state == DEAD
    assert job.last_error == "lease expired"
    assert job.history[-1].event == "dead"


def test_expire_counts_attempts():
    q, job = _leased({"max_attempts": 2})
    q.expire_leases(30.0)
    assert job.attempts == 1 and job.state == PENDING
    q.lease("w1", job.run_at)
    q.expire_leases(job.run_at + 30.0)
    assert job.state == DEAD
''',
    ),
    Task(
        id="sched-job-max-attempts",
        repo="scheduler",
        prompt=("Some jobs need more retries than the global `max_attempts`, and some must never be retried. Add an "
                "optional per-job `max_attempts` to `Job` in `scheduler/jobs.py` (default `None`, meaning use the "
                "policy's limit). Give `RetryPolicy.should_retry` an optional `max_attempts` argument that overrides "
                "the policy's limit, and have `Job.fail` and `Job.expire` pass the job's value. `JobRegistry.create` "
                "and `JobQueue.submit` in `scheduler/queue.py` should accept `max_attempts=` and pass it through, and "
                "`job_to_dict` / `job_from_dict` should round-trip it (dicts without the key load as `None`)."),
        stressors=["multifile", "far", "multi", "long"],
        reference=[
            (JOBS_PY,
             '    def should_retry(self, attempts):\n'
             '        """True if a job that has already made ``attempts`` attempts may try again."""\n'
             '        return attempts < self.max_attempts\n',
             '    def should_retry(self, attempts, max_attempts=None):\n'
             '        """True if a job that has already made ``attempts`` attempts may try again.\n\n'
             '        ``max_attempts`` overrides the policy\'s limit for one job.\n'
             '        """\n'
             '        limit = self.max_attempts if max_attempts is None else max_attempts\n'
             '        return attempts < limit\n'),
            (JOBS_PY, "    history: list = field(default_factory=list)\n",
             "    history: list = field(default_factory=list)\n    max_attempts: int | None = None\n"),
            (JOBS_PY, '        self.last_error = str(error)\n        self.lease_owner = None\n'
                      '        if policy.should_retry(self.attempts):\n',
             '        self.last_error = str(error)\n        self.lease_owner = None\n'
             '        if policy.should_retry(self.attempts, self.max_attempts):\n'),
            (JOBS_PY, '        self.last_error = "lease expired"\n        self.lease_owner = None\n'
                      '        if policy.should_retry(self.attempts):\n',
             '        self.last_error = "lease expired"\n        self.lease_owner = None\n'
             '        if policy.should_retry(self.attempts, self.max_attempts):\n'),
            (JOBS_PY, "    def create(self, name, payload=None, priority=None, run_at=0.0, tags=(), job_id=None):\n",
             "    def create(self, name, payload=None, priority=None, run_at=0.0, tags=(), job_id=None,\n"
             "               max_attempts=None):\n"),
            (JOBS_PY, "            tags=set(tags),\n        )\n        return self.add(job)\n",
             "            tags=set(tags),\n            max_attempts=max_attempts,\n        )\n        return self.add(job)\n"),
            (JOBS_PY, '        "history": [[entry.at, entry.event, entry.detail] for entry in job.history],\n',
             '        "history": [[entry.at, entry.event, entry.detail] for entry in job.history],\n'
             '        "max_attempts": job.max_attempts,\n'),
            (JOBS_PY, '        history=[HistoryEntry(at, event, detail) for at, event, detail in data.get("history", [])],\n',
             '        history=[HistoryEntry(at, event, detail) for at, event, detail in data.get("history", [])],\n'
             '        max_attempts=data.get("max_attempts"),\n'),
            (QUEUE_PY, "    def submit(self, name, payload=None, priority=None, run_at=0.0, tags=(), job_id=None):\n",
             "    def submit(self, name, payload=None, priority=None, run_at=0.0, tags=(), job_id=None,\n"
             "               max_attempts=None):\n"),
            (QUEUE_PY,
             "        job = self.registry.create(name, payload, priority=priority, run_at=run_at, tags=tags, job_id=job_id)\n",
             "        job = self.registry.create(name, payload, priority=priority, run_at=run_at, tags=tags, job_id=job_id,\n"
             "                                   max_attempts=max_attempts)\n"),
        ],
        public=IMPORTS + '''
def test_submit_without_retries():
    q, job = _leased(max_attempts=1)
    q.fail(job.id, "w1", 1.0, "not idempotent")
    assert job.state == DEAD
''',
        hidden=IMPORTS + '''
def test_should_retry_override():
    policy = RetryPolicy(max_attempts=3)
    assert policy.should_retry(3, 5) is True
    assert policy.should_retry(1, 1) is False
    assert policy.should_retry(2, None) is True


def test_more_retries_than_policy():
    job = Job("j", "x", max_attempts=5)
    policy = RetryPolicy(max_attempts=2)
    for _ in range(4):
        job.start(job.run_at, "w1")
        assert job.fail(job.run_at, "boom", policy) == PENDING
    job.start(job.run_at, "w1")
    assert job.fail(job.run_at, "boom", policy) == DEAD
    assert job.attempts == 5


def test_expire_honours_override():
    q, job = _leased(max_attempts=1)
    q.expire_leases(30.0)
    assert job.state == DEAD


def test_roundtrip_and_old_dicts():
    reg = JobRegistry()
    job = reg.create("a", max_attempts=4)
    assert job.max_attempts == 4
    again = load_registry(dump_registry(reg))
    assert again.get(job.id).max_attempts == 4
    d = job_to_dict(Job("j", "x"))
    d.pop("max_attempts", None)
    assert job_from_dict(d).max_attempts is None
''',
        regression=IMPORTS + '''
def test_policy_limit_without_override():
    q, job = _leased()
    for t in (1.0, 2.0):
        q.fail(job.id, "w1", t, "boom")
        assert job.state == PENDING
        q.lease("w1", job.run_at)
    q.fail(job.id, "w1", job.run_at + 1, "boom")
    assert job.state == DEAD and job.attempts == 3


def test_should_retry_default():
    policy = RetryPolicy(max_attempts=3)
    assert policy.should_retry(2) and not policy.should_retry(3)


def test_job_dict_fields_unchanged():
    job = Job("j", "x", {"a": 1}, priority=60, run_at=5.0, tags={"t"})
    job.start(5.0, "w1")
    again = job_from_dict(job_to_dict(job))
    assert (again.state, again.attempts, again.lease_owner, again.run_at) == (RUNNING, 1, "w1", 5.0)
    assert again.history[-1].event == "started"


def test_submit_positional_and_keywords():
    q = JobQueue()
    job = q.submit("a", {"k": 1}, 70, 3.0, ("t",), "custom-id")
    assert (job.id, job.priority, job.run_at, job.tags) == ("custom-id", 70, 3.0, {"t"})
''',
    ),
]
