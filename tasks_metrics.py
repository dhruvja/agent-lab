"""Experiment 4 repo: metrics (numeric code: descriptive statistics, unit tables, rolling windows, histograms)."""
from edit_types import Repo, Task


def _tabbed(text):
    """Build a tab-indented file with trailing whitespace (see task-authoring.md, `ws`)."""
    return text.replace("    ", "\t").replace("<TRAIL>", "   ")


METRICS_INIT = '''"""Small descriptive-statistics toolkit for service metrics."""
from .stats import (
    ExpiringWindow,
    RollingWindow,
    StatsError,
    Summary,
    format_histogram,
    format_summary,
    histogram,
    mean,
    median,
    percentile,
    summarize,
    weighted_histogram,
    weighted_mean,
    weighted_median,
    weighted_percentile,
    weighted_summarize,
)
from .units import UnitError, convert, format_bytes, parse_quantity

__version__ = "0.4.2"
'''

METRICS_STATS = r'''"""Descriptive statistics for metric series.

Conventions used throughout this module:

* Inputs are any iterable of ints or floats. Booleans, strings and NaN are rejected
  with StatsError; an empty series is an error, never a silent zero.
* Unweighted percentiles interpolate linearly between the two closest ranks (the
  "linear" method of numpy and of most spreadsheets).
* Weights are frequency weights: a weight of 3 counts the value three times. Weighted
  percentiles use the inverted-CDF rule and always return one of the input values.
  Observations with zero weight are ignored by the weighted order statistics.
"""
import math
from collections import deque
from dataclasses import asdict, dataclass, replace

from .units import UnitError, canonical, convert, factor, parse_quantity

__all__ = [
    "StatsError",
    "Summary",
    "mean",
    "weighted_mean",
    "median",
    "weighted_median",
    "percentile",
    "weighted_percentile",
    "quantiles",
    "weighted_quantiles",
    "mode",
    "trimmed_mean",
    "geometric_mean",
    "variance",
    "weighted_variance",
    "stddev",
    "weighted_stddev",
    "iqr",
    "mad",
    "zscores",
    "RollingWindow",
    "ExpiringWindow",
    "bin_edges",
    "histogram",
    "weighted_histogram",
    "format_histogram",
    "summarize",
    "weighted_summarize",
    "format_summary",
    "parse_series",
]

#: Quantiles reported by quantiles() and weighted_quantiles() when none are given.
DEFAULT_QUANTILES = (5, 25, 50, 75, 95)


class StatsError(ValueError):
    """Raised for invalid input to a statistics function."""


@dataclass(frozen=True)
class Summary:
    """Descriptive statistics of one series, as returned by summarize().

    ``stddev`` is the sample standard deviation, or None when the series holds a
    single observation. ``unit`` is a symbol from metrics.units, or "" if unitless.
    """

    count: int
    total: float
    mean: float
    stddev: float
    minimum: float
    p25: float
    median: float
    p75: float
    maximum: float
    unit: str = ""

    @property
    def spread(self):
        """Distance between the smallest and largest observation."""
        return self.maximum - self.minimum

    def as_dict(self):
        return asdict(self)

    def convert(self, to_unit):
        """Return a copy of this summary expressed in ``to_unit``.

        ``count`` is unchanged; every other statistic scales by the unit factor.
        """
        if not self.unit:
            raise StatsError("summary has no unit to convert from")
        try:
            f = factor(self.unit, to_unit)
        except UnitError as exc:
            raise StatsError(str(exc)) from None
        return replace(
            self,
            total=self.total * f,
            mean=self.mean * f,
            stddev=None if self.stddev is None else self.stddev * f,
            minimum=self.minimum * f,
            p25=self.p25 * f,
            median=self.median * f,
            p75=self.p75 * f,
            maximum=self.maximum * f,
            unit=canonical(to_unit),
        )


# ---------------------------------------------------------------------------
# Input validation


def _as_number(value, what="value"):
    """Return ``value`` as a float, rejecting bools, non-numbers and NaN."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise StatsError(f"{what} must be a number, got {value!r}")
    value = float(value)
    if math.isnan(value):
        raise StatsError(f"{what} must not be NaN")
    return value


def _check_values(values):
    """Return ``values`` as a list of floats; raise StatsError if it is empty."""
    data = [_as_number(v) for v in values]
    if not data:
        raise StatsError("values must not be empty")
    return data


def _check_weights(values, weights):
    """Validate a values/weights pair. Returns (values, weights, total weight)."""
    data = _check_values(values)
    w = [_as_number(x, "weight") for x in weights]
    if len(w) != len(data):
        raise StatsError(f"got {len(data)} values but {len(w)} weights")
    if any(x < 0 for x in w):
        raise StatsError("weights must not be negative")
    total = math.fsum(w)
    if total <= 0:
        raise StatsError("weights must not all be zero")
    return data, w, total


def _sorted_pairs(values, weights):
    """(value, weight) pairs with positive weight, sorted by value, and the total weight."""
    data, w, total = _check_weights(values, weights)
    pairs = sorted((v, x) for v, x in zip(data, w) if x > 0)
    return pairs, total


def _check_q(q):
    q = _as_number(q, "percentile")
    if not 0 <= q <= 100:
        raise StatsError(f"percentile must be between 0 and 100, got {q:g}")
    return q


def _check_bins(bins):
    if isinstance(bins, bool) or not isinstance(bins, int) or bins < 1:
        raise StatsError(f"bins must be a positive integer, got {bins!r}")
    return bins


# ---------------------------------------------------------------------------
# Central tendency and order statistics


def mean(values):
    """Arithmetic mean, computed with math.fsum to avoid accumulated rounding."""
    data = _check_values(values)
    return math.fsum(data) / len(data)


def weighted_mean(values, weights):
    """Mean of ``values`` where each value counts ``weight`` times."""
    data, w, total = _check_weights(values, weights)
    return math.fsum(v * x for v, x in zip(data, w)) / total


def median(values):
    """Middle value; the mean of the two middle values for an even count."""
    data = sorted(_check_values(values))
    n = len(data)
    mid = n // 2
    if n % 2:
        return data[mid]
    return (data[mid - 1] + data[mid]) / 2


def weighted_median(values, weights):
    """Weighted median: the first value whose cumulative weight reaches half the total.

    With equal weights this is the lower middle value for an even count.
    """
    pairs, total = _sorted_pairs(values, weights)
    half = total / 2
    cumulative = 0.0
    for value, weight in pairs:
        cumulative += weight
        if cumulative >= half:
            return value
    return pairs[-1][0]


def percentile(values, q):
    """The ``q``-th percentile (0-100), interpolating linearly between ranks."""
    q = _check_q(q)
    data = sorted(_check_values(values))
    if len(data) == 1:
        return data[0]
    pos = (len(data) - 1) * q / 100
    lo = math.floor(pos)
    hi = min(lo + 1, len(data) - 1)
    frac = pos - lo
    return data[lo] + (data[hi] - data[lo]) * frac


def weighted_percentile(values, q, weights):
    """The ``q``-th weighted percentile (0-100), using the inverted-CDF rule.

    Returns the first value whose cumulative weight reaches ``q`` percent of the
    total weight, so the result is always one of the input values.
    """
    q = _check_q(q)
    pairs, total = _sorted_pairs(values, weights)
    target = total * q / 100
    cumulative = 0.0
    for value, weight in pairs:
        cumulative += weight
        if cumulative >= target:
            return value
    return pairs[-1][0]


def quantiles(values, qs=DEFAULT_QUANTILES):
    """Several percentiles at once, as a dict keyed by percentile."""
    data = sorted(_check_values(values))
    return {q: percentile(data, q) for q in qs}


def weighted_quantiles(values, weights, qs=DEFAULT_QUANTILES):
    """Several weighted percentiles at once, as a dict keyed by percentile."""
    data, w, _ = _check_weights(values, weights)
    return {q: weighted_percentile(data, q, w) for q in qs}


def mode(values):
    """Most common value. Ties go to the smallest of the tied values."""
    data = _check_values(values)
    counts = {}
    for value in data:
        counts[value] = counts.get(value, 0) + 1
    best = max(counts.values())
    return min(v for v, c in counts.items() if c == best)


def trimmed_mean(values, proportion=0.1):
    """Mean after dropping ``proportion`` of the values from each end.

    ``proportion`` must be in [0, 0.5). The number dropped from each end is
    rounded down, so short series may not be trimmed at all.
    """
    proportion = _as_number(proportion, "proportion")
    if not 0 <= proportion < 0.5:
        raise StatsError(f"proportion must be in [0, 0.5), got {proportion:g}")
    data = sorted(_check_values(values))
    cut = int(len(data) * proportion)
    kept = data[cut:len(data) - cut]
    return math.fsum(kept) / len(kept)


def geometric_mean(values):
    """Geometric mean of strictly positive values."""
    data = _check_values(values)
    if any(v <= 0 for v in data):
        raise StatsError("geometric mean needs strictly positive values")
    return math.exp(math.fsum(math.log(v) for v in data) / len(data))


# ---------------------------------------------------------------------------
# Dispersion


def variance(values, ddof=0):
    """Variance with ``ddof`` delta degrees of freedom (0: population, 1: sample)."""
    data = _check_values(values)
    n = len(data)
    if n - ddof <= 0:
        raise StatsError(f"need more than {ddof} values for ddof={ddof}")
    m = math.fsum(data) / n
    return math.fsum((v - m) ** 2 for v in data) / (n - ddof)


def weighted_variance(values, weights, ddof=0):
    """Variance with frequency weights; ``ddof`` is subtracted from the total weight."""
    data, w, total = _check_weights(values, weights)
    if total - ddof <= 0:
        raise StatsError(f"total weight must exceed {ddof} for ddof={ddof}")
    m = math.fsum(v * x for v, x in zip(data, w)) / total
    return math.fsum(x * (v - m) ** 2 for v, x in zip(data, w)) / (total - ddof)


def stddev(values, ddof=0):
    """Standard deviation; see variance() for ``ddof``."""
    return math.sqrt(variance(values, ddof))


def weighted_stddev(values, weights, ddof=0):
    """Weighted standard deviation; see weighted_variance() for ``ddof``."""
    return math.sqrt(weighted_variance(values, weights, ddof))


def iqr(values):
    """Interquartile range: the 75th minus the 25th percentile."""
    data = sorted(_check_values(values))
    return percentile(data, 75) - percentile(data, 25)


def mad(values):
    """Median absolute deviation from the median (unscaled)."""
    data = _check_values(values)
    centre = median(data)
    return median([abs(v - centre) for v in data])


def zscores(values, ddof=0):
    """Standard scores of each value. A constant series has all scores 0."""
    data = _check_values(values)
    m = math.fsum(data) / len(data)
    sd = stddev(data, ddof)
    if sd == 0:
        return [0.0 for _ in data]
    return [(v - m) / sd for v in data]


# ---------------------------------------------------------------------------
# Streaming windows


class RollingWindow:
    """The last ``size`` values of a stream, with a running total for O(1) means."""

    def __init__(self, size):
        if isinstance(size, bool) or not isinstance(size, int) or size < 1:
            raise StatsError(f"window size must be a positive integer, got {size!r}")
        self.size = size
        self._values = deque()
        self._total = 0.0

    def __len__(self):
        return len(self._values)

    def __repr__(self):
        return f"RollingWindow(size={self.size}, values={list(self._values)!r})"

    def push(self, value):
        """Add ``value``, evicting the oldest value once the window is full.

        Returns the new mean.
        """
        value = _as_number(value, "window value")
        self._values.append(value)
        self._total += value
        if len(self._values) > self.size:
            self._total -= self._values.popleft()
        return self.mean()

    def extend(self, values):
        for value in values:
            self.push(value)

    def mean(self):
        if not self._values:
            raise StatsError("window is empty")
        return self._total / len(self._values)

    def describe(self):
        """Return count, mean, min and max of the window as a dict."""
        if not self._values:
            return {"count": 0, "mean": None, "min": None, "max": None}
        n = len(self._values)
        return {
            "count": n,
            "mean": self._total / n,
            "min": min(self._values),
            "max": max(self._values),
        }

    def is_full(self):
        return len(self._values) == self.size

    def clear(self):
        self._values.clear()
        self._total = 0.0


class ExpiringWindow:
    """Values pushed within the last ``max_age`` (in ``unit``, default seconds).

    The caller supplies timestamps in seconds, so the window never reads a clock.
    A value pushed at time t expires once a later timestamp reaches t + max_age.
    """

    def __init__(self, max_age, unit="s"):
        try:
            seconds = convert(_as_number(max_age, "max_age"), unit, "s")
        except UnitError as exc:
            raise StatsError(f"bad max_age unit: {exc}") from None
        if seconds <= 0:
            raise StatsError(f"max_age must be positive, got {max_age!r}")
        self.max_age = seconds
        self._times = deque()
        self._values = deque()
        self._total = 0.0

    def __len__(self):
        return len(self._values)

    def __repr__(self):
        return f"ExpiringWindow(max_age={self.max_age:g}s, values={list(self._values)!r})"

    def push(self, timestamp, value):
        """Add ``value`` observed at ``timestamp`` and expire old values. Returns the new mean."""
        timestamp = _as_number(timestamp, "timestamp")
        if self._times and timestamp < self._times[-1]:
            raise StatsError("timestamps must not go backwards")
        value = _as_number(value, "window value")
        self._times.append(timestamp)
        self._values.append(value)
        self._total += value
        self.expire(timestamp)
        return self.mean()

    def expire(self, now):
        """Drop values older than ``max_age`` relative to ``now``."""
        cutoff = _as_number(now, "now") - self.max_age
        while self._times and self._times[0] <= cutoff:
            self._times.popleft()
            self._total -= self._values.popleft()

    def mean(self):
        if not self._values:
            raise StatsError("window is empty")
        return self._total / len(self._values)

    def describe(self):
        """Return count, mean, min and max of the window as a dict."""
        if not self._values:
            return {"count": 0, "mean": None, "min": None, "max": None}
        n = len(self._values)
        return {
            "count": n,
            "mean": self._total / n,
            "min": min(self._values),
            "max": max(self._values),
        }

    def rate(self):
        """Values per second over the window's span (0.0 for fewer than two values)."""
        if len(self._times) < 2:
            return 0.0
        span = self._times[-1] - self._times[0]
        return (len(self._times) - 1) / span if span > 0 else 0.0


# ---------------------------------------------------------------------------
# Histograms


def bin_edges(lo, hi, bins):
    """``bins + 1`` equally spaced edges from ``lo`` to ``hi`` inclusive."""
    bins = _check_bins(bins)
    width = (hi - lo) / bins
    return [lo + i * width for i in range(bins)] + [hi]


def _histogram_range(data, lo, hi):
    """Resolve the histogram range, defaulting to the data's min and max."""
    lo = min(data) if lo is None else _as_number(lo, "lo")
    hi = max(data) if hi is None else _as_number(hi, "hi")
    if hi < lo:
        raise StatsError(f"empty histogram range [{lo:g}, {hi:g}]")
    if hi == lo:
        # A constant series still gets one non-degenerate bin.
        hi = lo + 1.0
    return lo, hi


def histogram(values, bins=10, lo=None, hi=None):
    """Count values into ``bins`` equal-width bins spanning [lo, hi].

    ``lo`` and ``hi`` default to the smallest and largest value. Values outside an
    explicit range are ignored. The last bin is closed, so ``hi`` itself is counted.
    Returns ``(counts, edges)`` with ``len(edges) == bins + 1``.
    """
    data = _check_values(values)
    bins = _check_bins(bins)
    lo, hi = _histogram_range(data, lo, hi)
    width = (hi - lo) / bins
    counts = [0] * bins
    for value in data:
        if value < lo or value > hi:
            continue
        index = int((value - lo) / width)
        if index == bins:
            index -= 1
        counts[index] += 1
    return counts, bin_edges(lo, hi, bins)


def weighted_histogram(values, weights, bins=10, lo=None, hi=None):
    """Sum ``weights`` into ``bins`` equal-width bins spanning [lo, hi].

    ``lo`` and ``hi`` default to the smallest and largest value. Values outside an
    explicit range are ignored. The last bin is closed, so ``hi`` itself is counted.
    Returns ``(totals, edges)`` with ``len(edges) == bins + 1``.
    """
    data, w, _ = _check_weights(values, weights)
    bins = _check_bins(bins)
    lo, hi = _histogram_range(data, lo, hi)
    width = (hi - lo) / bins
    counts = [0.0] * bins
    for value, weight in zip(data, w):
        if value < lo or value > hi:
            continue
        index = int((value - lo) / width)
        if index == bins:
            index -= 1
        counts[index] += weight
    return counts, bin_edges(lo, hi, bins)


def format_histogram(counts, edges, width=30, precision=2):
    """Render a histogram as text, one bar per bin: “  0.00 –  1.00 │█████ 12”.

    Bars are scaled so the largest count fills ``width`` characters.
    """
    if len(edges) != len(counts) + 1:
        raise StatsError(f"expected {len(counts) + 1} edges, got {len(edges)}")
    labels = [f"{a:.{precision}f}" for a in edges]
    pad = max(len(s) for s in labels)
    top = max(counts) if counts else 0
    lines = []
    for i, count in enumerate(counts):
        bar = "█" * (round(count / top * width) if top else 0)
        lines.append(f"{labels[i]:>{pad}} – {labels[i + 1]:>{pad}} │{bar} {count:g}")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Summaries


def summarize(values, unit=""):
    """Summarize a series: count, total, mean, sample stddev, extremes and quartiles."""
    data = sorted(_check_values(values))
    n = len(data)
    return Summary(
        count=n,
        total=math.fsum(data),
        mean=mean(data),
        stddev=stddev(data, ddof=1) if n > 1 else None,
        minimum=data[0],
        p25=percentile(data, 25),
        median=median(data),
        p75=percentile(data, 75),
        maximum=data[-1],
        unit=canonical(unit) if unit else "",
    )


def weighted_summarize(values, weights, unit=""):
    """Summarize a weighted series. Weights are frequencies, as everywhere else here.

    ``count`` is the number of observations, not the total weight.
    """
    data, w, total = _check_weights(values, weights)
    return Summary(
        count=len(data),
        total=math.fsum(v * x for v, x in zip(data, w)),
        mean=weighted_mean(data, w),
        stddev=weighted_stddev(data, w, ddof=1) if total > 1 else None,
        minimum=min(data),
        p25=weighted_percentile(data, 25, w),
        median=weighted_percentile(data, 50, w),
        p75=weighted_percentile(data, 75, w),
        maximum=max(data),
        unit=canonical(unit) if unit else "",
    )


def format_summary(summary, precision=2):
    """Render a Summary on one line, e.g. “n=4 mean=2.50 ±1.29 median=2.50 [1.00 – 4.00] ms”.

    Statistics that are undefined (the stddev of a single value) print as “—”.
    """

    def fmt(x):
        return "—" if x is None else f"{x:.{precision}f}"

    text = (f"n={summary.count} mean={fmt(summary.mean)} ±{fmt(summary.stddev)} "
            f"median={fmt(summary.median)} [{fmt(summary.minimum)} – {fmt(summary.maximum)}]")
    if summary.unit:
        text += f" {summary.unit}"
    return text


def parse_series(text, unit):
    """Parse a comma-separated list of quantities into floats expressed in ``unit``.

    Items may carry their own unit ("12ms, 1.5 s, 900us"); bare numbers are taken
    to be in ``unit`` already. Blank items are skipped.
    """
    out = []
    for item in text.split(","):
        item = item.strip()
        if not item:
            continue
        try:
            value, item_unit = parse_quantity(item)
            value = convert(value, item_unit or unit, unit)
        except UnitError as exc:
            raise StatsError(f"bad series item {item!r}: {exc}") from None
        # parse_quantity has no sign handling, so a negative here means a bad table.
        if value < 0:
            raise StatsError(f"series values must not be negative, got {item!r}")
        out.append(value)
    return out
'''

METRICS_UNITS = _tabbed('''"""Unit tables and conversions for metric values.

Every table maps a unit symbol to its size in the table's base unit (metres,
grams, seconds, bytes). Conversions only work within one table: converting
"ms" to "km" is an error.
"""

LENGTH = {<TRAIL>
    "mm": 0.001,
    "cm": 0.01,
    "m": 1.0,
    "km": 1000.0,
    "in": 0.0254,
    "ft": 0.3048,<TRAIL>
    "yd": 0.9144,
    "mi": 1609.344,
}

MASS = {
    "mg": 0.001,
    "g": 1.0,
    "kg": 1000.0,
    "t": 1000000.0,<TRAIL>
    "oz": 28.349523125,
    "lb": 453.59237,
}

DURATION = {
    "ns": 1e-9,
    "us": 1e-6,
    "ms": 0.001,<TRAIL>
    "s": 1.0,
    "min": 60.0,
    "h": 3600.0,
    "d": 86400.0,
}

DATA = {
    "B": 1,
    "kB": 1000,
    "MB": 1000 ** 2,
    "GB": 1000 ** 3,
    "TB": 1000 ** 4,
    "KiB": 1024,<TRAIL>
    "MiB": 1024 ** 2,
    "GiB": 1024 ** 3,
    "TiB": 1024 ** 4,
}

TABLES = {"length": LENGTH, "mass": MASS, "duration": DURATION, "data": DATA}

#: Spellings we accept on input and map to the canonical symbol.
ALIASES = {
    "sec": "s",
    "secs": "s",
    "seconds": "s",<TRAIL>
    "msec": "ms",
    "usec": "us",
    "hr": "h",
    "hours": "h",
    "bytes": "B",
    "KB": "kB",
    "metres": "m",
    "meters": "m",
}


class UnitError(ValueError):<TRAIL>
    """Raised for unknown units or conversions between different tables."""


def canonical(unit):
    """Map an accepted spelling of ``unit`` to its canonical symbol."""
    unit = unit.strip()
    return ALIASES.get(unit, unit)<TRAIL>


def table_of(unit):
    """Return (table name, table) for the table that holds ``unit``."""
    unit = canonical(unit)
    for name, table in TABLES.items():
        if unit in table:<TRAIL>
            return name, table
    raise UnitError(f"unknown unit ‘{unit}’")


def factor(from_unit, to_unit):
    """Multiplier that converts a value in ``from_unit`` to ``to_unit``."""
    src_name, src = table_of(from_unit)
    dst_name, dst = table_of(to_unit)
    if src_name != dst_name:<TRAIL>
        raise UnitError(f"can’t convert {src_name} ‘{from_unit}’ to {dst_name} ‘{to_unit}’")
    return src[canonical(from_unit)] / dst[canonical(to_unit)]


def convert(value, from_unit, to_unit):
    """Convert ``value`` from one unit to another in the same table."""
    if canonical(from_unit) == canonical(to_unit):
        return value<TRAIL>
    return value * factor(from_unit, to_unit)


def parse_quantity(text):
    """Parse "12.5 ms" or "12.5ms" into (12.5, "ms").

    A bare number parses with an empty unit. A unit, if present, must be known
    and is returned in canonical form.
    """
    text = text.strip()<TRAIL>
    end = 0
    while end < len(text) and (text[end].isdigit() or text[end] == "."):
        end += 1<TRAIL>
    number, unit = text[:end], text[end:].strip()
    if not number or number == ".":<TRAIL>
        raise UnitError(f"can’t parse quantity “{text}”: no number")
    try:
        value = float(number)
    except ValueError:<TRAIL>
        raise UnitError(f"can’t parse quantity “{text}”: bad number {number!r}") from None
    if unit:
        unit = canonical(unit)
        table_of(unit)
    return value, unit


def format_quantity(value, unit, precision=2):
    """Format ``value`` with its unit, e.g. format_quantity(1.5, "ms") -> "1.50 ms"."""
    if not unit:<TRAIL>
        return f"{value:.{precision}f}"
    return f"{value:.{precision}f} {canonical(unit)}"


def format_bytes(n, precision=1):
    """Format a byte count with binary prefixes: 1536 -> "1.5 KiB"."""
    if n < 0:
        raise UnitError(f"byte count must not be negative, got {n}")<TRAIL>
    value = float(n)
    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):<TRAIL>
        if value < 1024 or suffix == "TiB":
            break<TRAIL>
        value /= 1024
    if suffix == "B":
        return f"{int(value)} B"
    return f"{value:.{precision}f} {suffix}"


def format_si_bytes(n, precision=1):
    """Format a byte count with SI prefixes: 1500 -> "1.5 kB"."""
    if n < 0:
        raise UnitError(f"byte count must not be negative, got {n}")<TRAIL>
    value = float(n)
    for suffix in ("B", "kB", "MB", "GB", "TB"):<TRAIL>
        if value < 1000 or suffix == "TB":
            break<TRAIL>
        value /= 1000
    if suffix == "B":
        return f"{int(value)} B"
    return f"{value:.{precision}f} {suffix}"


def format_duration(seconds):
    """Human-readable duration: 0.00042 -> "420us", 2.5 -> "2.50s", 3725 -> "1h 02m 05s"."""
    if seconds < 0:<TRAIL>
        raise UnitError(f"duration must not be negative, got {seconds}")
    if seconds < 0.001:
        return f"{seconds * 1e6:.0f}us"
    if seconds < 1:
        return f"{seconds * 1e3:.0f}ms"
    if seconds < 60:<TRAIL>
        return f"{seconds:.2f}s"
    whole = int(round(seconds))
    hours, rest = divmod(whole, 3600)
    minutes, secs = divmod(rest, 60)
    if hours:
        return f"{hours}h {minutes:02d}m {secs:02d}s"
    return f"{minutes}m {secs:02d}s"
''')

METRICS_PUBLIC = '''from metrics.stats import (StatsError, mean, median, percentile, weighted_mean, weighted_percentile, summarize,
                           format_summary, histogram, RollingWindow, ExpiringWindow, parse_series)
from metrics.units import convert, format_bytes, parse_quantity, UnitError


def _raises(fn, *args, exc=StatsError):
    try:
        fn(*args)
    except exc:
        return True
    return False


def test_mean_and_median():
    assert mean([1, 2, 3, 4]) == 2.5
    assert median([5, 1, 3]) == 3
    assert median([4, 1, 3, 2]) == 2.5


def test_percentile_interpolates():
    assert percentile([10, 20, 30, 40], 50) == 25
    assert percentile([10, 20, 30, 40], 0) == 10
    assert _raises(percentile, [1, 2], 101)


def test_weighted():
    assert weighted_mean([1, 3], [3, 1]) == 1.5
    assert weighted_percentile([1, 2, 3], 50, [1, 1, 5]) == 3


def test_empty_rejected():
    assert _raises(mean, [])
    assert _raises(median, [])


def test_rolling_window():
    w = RollingWindow(3)
    for v in [1, 2, 3, 4]:
        w.push(v)
    assert w.mean() == 3
    assert w.describe()["min"] == 2


def test_expiring_window():
    w = ExpiringWindow(10)
    w.push(0, 5)
    w.push(5, 7)
    assert w.push(12, 9) == 8


def test_histogram():
    counts, edges = histogram([1, 2, 2, 3, 4], bins=3)
    assert counts == [1, 2, 2]
    assert edges[0] == 1 and edges[-1] == 4


def test_summary_line():
    line = format_summary(summarize([1, 2, 3, 4], "ms"))
    assert line.startswith("n=4 mean=2.50 ±1.29 median=2.50 ") and line.endswith("[1.00 – 4.00] ms")


def test_units():
    assert convert(1500, "ms", "s") == 1.5
    assert parse_quantity("12.5 ms") == (12.5, "ms")
    assert format_bytes(1536) == "1.5 KiB"
    assert parse_series("1s, 500ms", "ms") == [1000.0, 500.0]
'''

REPO = Repo("metrics", {"metrics/__init__.py": METRICS_INIT, "metrics/stats.py": METRICS_STATS,
                        "metrics/units.py": METRICS_UNITS}, METRICS_PUBLIC)

STATS_IMPORTS = '''import math
from metrics.stats import *
from metrics.stats import StatsError, Summary


def _raises(fn, *args, exc=StatsError, **kwargs):
    try:
        fn(*args, **kwargs)
    except exc:
        return True
    return False


def _close(a, b):
    return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
'''
UNITS_IMPORTS = '''from metrics.units import *
from metrics.units import UnitError


def _raises(fn, *args, exc=UnitError):
    try:
        fn(*args)
    except exc:
        return True
    return False
'''

TASKS = [
    Task(
        id="metrics-weighted-median-tie",
        repo="metrics",
        prompt=("`weighted_median` in `metrics/stats.py` disagrees with `median` on even-count data: "
                "`weighted_median([1, 2, 3, 4], [1, 1, 1, 1])` returns 2.0 while `median([1, 2, 3, 4])` is 2.5. "
                "When the cumulative weight lands exactly on half the total, `weighted_median` should return the "
                "mean of that value and the next (positive-weight) value. Also, `weighted_summarize` currently fills "
                "its `median` field from the 50th weighted percentile; make it use `weighted_median` so the two "
                "agree. `weighted_percentile` keeps its inverted-CDF behavior (it must always return an input value)."),
        stressors=["near", "far", "long"],
        reference=[
            ("metrics/stats.py",
             "    cumulative = 0.0\n    for value, weight in pairs:\n        cumulative += weight\n"
             "        if cumulative >= half:\n            return value\n",
             "    cumulative = 0.0\n    for i, (value, weight) in enumerate(pairs):\n        cumulative += weight\n"
             "        if math.isclose(cumulative, half) and i + 1 < len(pairs):\n"
             "            return (value + pairs[i + 1][0]) / 2\n"
             "        if cumulative >= half:\n            return value\n"),
            ("metrics/stats.py",
             "        median=weighted_percentile(data, 50, w),\n",
             "        median=weighted_median(data, w),\n"),
        ],
        near_pair=("    cumulative = 0.0\n    for value, weight in pairs:\n        cumulative += weight\n"
                   "        if cumulative >= half:\n            return value\n",
                   "    cumulative = 0.0\n    for value, weight in pairs:\n        cumulative += weight\n"
                   "        if cumulative >= target:\n            return value\n"),
        public=STATS_IMPORTS + '''
def test_weighted_median_even_equal_weights():
    assert weighted_median([1, 2, 3, 4], [1, 1, 1, 1]) == 2.5
''',
        hidden=STATS_IMPORTS + '''
def test_tie_averages_two_values():
    assert weighted_median([10, 20], [1, 1]) == 15
    assert weighted_median([4, 3, 2, 1], [1, 1, 1, 1]) == 2.5


def test_tie_with_unequal_weights():
    # total 4, half 2: cumulative weight reaches exactly 2 at value 2
    assert weighted_median([1, 2, 3], [1, 1, 2]) == 2.5


def test_tie_skips_zero_weight_neighbour():
    assert weighted_median([1, 2, 3], [1, 0, 1]) == 2


def test_weighted_summarize_median_matches():
    s = weighted_summarize([1, 2, 3, 4], [1, 1, 1, 1])
    assert s.median == 2.5
    s = weighted_summarize([5, 1, 9], [1, 3, 1])
    assert s.median == 1
''',
        regression=STATS_IMPORTS + '''
def test_weighted_median_no_tie_unchanged():
    assert weighted_median([1, 2, 3], [1, 1, 1]) == 2
    assert weighted_median([1, 2, 3], [1, 1, 5]) == 3
    assert weighted_median([7], [2]) == 7


def test_weighted_percentile_still_inverted_cdf():
    assert weighted_percentile([1, 2, 3, 4], 50, [1, 1, 1, 1]) == 2
    assert weighted_percentile([1, 2, 3, 4], 25, [1, 1, 1, 1]) == 1
    assert weighted_percentile([10, 20], 50, [1, 1]) == 10
    assert weighted_quantiles([1, 2, 3, 4], [1, 1, 1, 1], (50,)) == {50: 2}


def test_weighted_summarize_quartiles_unchanged():
    s = weighted_summarize([1, 2, 3, 4], [1, 1, 1, 1])
    assert (s.p25, s.p75, s.minimum, s.maximum, s.count) == (1, 3, 1, 4, 4)


def test_unweighted_median_and_summary():
    assert median([1, 2, 3, 4]) == 2.5
    s = summarize([1, 2, 3, 4])
    assert (s.median, s.p25, s.p75) == (2.5, 1.75, 3.25)
''',
    ),
    Task(
        id="metrics-rolling-spread",
        repo="metrics",
        prompt=("The rolling dashboard needs the range of the current window. In `metrics/stats.py`, add a "
                "`\"spread\"` key to `RollingWindow.describe()`: max minus min, or None when the window is empty. "
                "`ExpiringWindow.describe()` feeds an external API with a fixed schema and must keep its "
                "current keys."),
        stressors=["dup", "long"],
        reference=[("metrics/stats.py",
                    '''    def describe(self):
        """Return count, mean, min and max of the window as a dict."""
        if not self._values:
            return {"count": 0, "mean": None, "min": None, "max": None}
        n = len(self._values)
        return {
            "count": n,
            "mean": self._total / n,
            "min": min(self._values),
            "max": max(self._values),
        }

    def is_full(self):
''',
                    '''    def describe(self):
        """Return count, mean, min, max and spread of the window as a dict."""
        if not self._values:
            return {"count": 0, "mean": None, "min": None, "max": None, "spread": None}
        n = len(self._values)
        return {
            "count": n,
            "mean": self._total / n,
            "min": min(self._values),
            "max": max(self._values),
            "spread": max(self._values) - min(self._values),
        }

    def is_full(self):
''')],
        dup_snippet='''    def describe(self):
        """Return count, mean, min and max of the window as a dict."""
        if not self._values:
            return {"count": 0, "mean": None, "min": None, "max": None}
        n = len(self._values)
        return {
            "count": n,
            "mean": self._total / n,
            "min": min(self._values),
            "max": max(self._values),
        }
''',
        public=STATS_IMPORTS + '''
def test_rolling_describe_has_spread():
    w = RollingWindow(3)
    w.extend([4, 1, 7])
    assert w.describe()["spread"] == 6
''',
        hidden=STATS_IMPORTS + '''
def test_spread_after_eviction():
    w = RollingWindow(2)
    w.extend([100, 3, 5])
    assert w.describe() == {"count": 2, "mean": 4.0, "min": 3.0, "max": 5.0, "spread": 2.0}


def test_spread_empty_is_none():
    assert RollingWindow(4).describe() == {"count": 0, "mean": None, "min": None, "max": None, "spread": None}


def test_spread_single_value():
    w = RollingWindow(4)
    w.push(2.5)
    assert w.describe()["spread"] == 0


def test_spread_after_clear():
    w = RollingWindow(3)
    w.extend([1, 9])
    w.clear()
    assert w.describe()["spread"] is None
''',
        regression=STATS_IMPORTS + '''
def test_expiring_describe_schema_unchanged():
    w = ExpiringWindow(10)
    w.push(0, 4)
    w.push(1, 8)
    assert w.describe() == {"count": 2, "mean": 6.0, "min": 4.0, "max": 8.0}


def test_expiring_describe_empty_unchanged():
    assert ExpiringWindow(5).describe() == {"count": 0, "mean": None, "min": None, "max": None}


def test_rolling_mean_and_full():
    w = RollingWindow(2)
    assert w.push(1) == 1
    assert w.push(3) == 2
    assert w.push(5) == 4
    assert w.is_full() and len(w) == 2


def test_expiring_expires():
    w = ExpiringWindow(2, unit="min")
    w.push(0, 1)
    w.push(60, 3)
    assert w.push(130, 5) == 4
    assert w.rate() == 1 / 70
''',
    ),
    Task(
        id="metrics-histogram-clip",
        repo="metrics",
        prompt=("`histogram()` in `metrics/stats.py` silently drops values outside an explicit `lo`/`hi` range, so "
                "the counts don't add up to the number of samples. Add a keyword argument `clip=False`; with "
                "`clip=True`, values below `lo` are counted in the first bin and values above `hi` in the last bin. "
                "Default behavior stays the same. `weighted_histogram` doesn't need the option."),
        stressors=["dup", "near", "long"],
        reference=[
            ("metrics/stats.py",
             "def histogram(values, bins=10, lo=None, hi=None):\n",
             "def histogram(values, bins=10, lo=None, hi=None, clip=False):\n"),
            ("metrics/stats.py",
             "    for value in data:\n        if value < lo or value > hi:\n            continue\n",
             "    for value in data:\n        if value < lo or value > hi:\n            if not clip:\n"
             "                continue\n            value = lo if value < lo else hi\n"),
        ],
        dup_snippet=("        if value < lo or value > hi:\n            continue\n"
                     "        index = int((value - lo) / width)\n        if index == bins:\n            index -= 1\n"),
        near_pair=("    for value in data:\n        if value < lo or value > hi:\n            continue\n"
                   "        index = int((value - lo) / width)\n        if index == bins:\n            index -= 1\n"
                   "        counts[index] += 1\n",
                   "    for value, weight in zip(data, w):\n        if value < lo or value > hi:\n            continue\n"
                   "        index = int((value - lo) / width)\n        if index == bins:\n            index -= 1\n"
                   "        counts[index] += weight\n"),
        public=STATS_IMPORTS + '''
def test_histogram_clip():
    counts, _ = histogram([-5, 1, 6, 20], bins=2, lo=0, hi=10, clip=True)
    assert counts == [2, 2]
''',
        hidden=STATS_IMPORTS + '''
def test_clip_counts_everything():
    values = [0, 5, 10, 15, -3, 2.5]
    counts, edges = histogram(values, bins=2, lo=0, hi=10, clip=True)
    assert counts == [3, 3]
    assert sum(counts) == len(values)
    assert edges == [0, 5, 10]


def test_clip_above_goes_to_last_bin():
    counts, _ = histogram([99, 100, 101], bins=4, lo=0, hi=8, clip=True)
    assert counts == [0, 0, 0, 3]


def test_clip_below_goes_to_first_bin():
    counts, _ = histogram([-1, -2], bins=3, lo=0, hi=3, clip=True)
    assert counts == [2, 0, 0]


def test_clip_false_explicit_drops():
    counts, _ = histogram([-1, 1, 11], bins=2, lo=0, hi=10, clip=False)
    assert counts == [1, 0]
''',
        regression=STATS_IMPORTS + '''
def test_histogram_default_still_drops():
    counts, _ = histogram([0, 5, 10, 15, -3], bins=2, lo=0, hi=10)
    assert counts == [1, 2]


def test_weighted_histogram_still_drops():
    totals, edges = weighted_histogram([0, 5, 10, 15, -3], [1, 2, 3, 4, 5], bins=2, lo=0, hi=10)
    assert totals == [1.0, 5.0]
    assert edges == [0, 5, 10]


def test_histogram_default_range():
    counts, edges = histogram([1, 2, 2, 3, 4], bins=3)
    assert counts == [1, 2, 2]
    counts, edges = histogram([7, 7, 7], bins=2)
    assert counts == [3, 0] and edges == [7, 7.5, 8]
''',
    ),
    Task(
        id="metrics-format-bytes-pib",
        repo="metrics",
        prompt=("Our object-store buckets are past a pebibyte now, and `format_bytes(3 * 1024**5)` in "
                "`metrics/units.py` prints \"3072.0 TiB\". Add PiB as the largest binary prefix so it prints "
                "\"3.0 PiB\". `format_si_bytes` is used for disk quotas that never go past TB; leave it as is."),
        stressors=["ws", "near"],
        reference=[("metrics/units.py",
                    _tabbed('    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):<TRAIL>\n'
                            '        if value < 1024 or suffix == "TiB":\n'),
                    _tabbed('    for suffix in ("B", "KiB", "MiB", "GiB", "TiB", "PiB"):<TRAIL>\n'
                            '        if value < 1024 or suffix == "PiB":\n'))],
        near_pair=(_tabbed('    value = float(n)\n    for suffix in ("B", "KiB", "MiB", "GiB", "TiB"):<TRAIL>\n'
                           '        if value < 1024 or suffix == "TiB":\n            break<TRAIL>\n'
                           '        value /= 1024\n    if suffix == "B":\n        return f"{int(value)} B"\n'),
                   _tabbed('    value = float(n)\n    for suffix in ("B", "kB", "MB", "GB", "TB"):<TRAIL>\n'
                           '        if value < 1000 or suffix == "TB":\n            break<TRAIL>\n'
                           '        value /= 1000\n    if suffix == "B":\n        return f"{int(value)} B"\n')),
        public=UNITS_IMPORTS + '''
def test_pib():
    assert format_bytes(3 * 1024 ** 5) == "3.0 PiB"
''',
        hidden=UNITS_IMPORTS + '''
def test_pib_fraction():
    assert format_bytes(int(1.5 * 1024 ** 5)) == "1.5 PiB"


def test_pib_is_largest():
    assert format_bytes(2048 * 1024 ** 5) == "2048.0 PiB"


def test_tib_still_used_below_pib():
    assert format_bytes(1023 * 1024 ** 4) == "1023.0 TiB"
    assert format_bytes(5 * 1024 ** 4, precision=2) == "5.00 TiB"
''',
        regression=UNITS_IMPORTS + '''
def test_si_bytes_unchanged():
    assert format_si_bytes(1500) == "1.5 kB"
    assert format_si_bytes(3 * 1000 ** 5) == "3000.0 TB"
    assert format_si_bytes(999) == "999 B"


def test_binary_small_values():
    assert format_bytes(0) == "0 B"
    assert format_bytes(1023) == "1023 B"
    assert format_bytes(1536) == "1.5 KiB"
    assert format_bytes(3 * 1024 ** 3) == "3.0 GiB"


def test_negative_rejected():
    assert _raises(format_bytes, -1)
    assert _raises(format_si_bytes, -1)
''',
    ),
    Task(
        id="metrics-negative-quantities",
        repo="metrics",
        prompt=("We want to feed latency deltas through `parse_series`, and those can be negative. Make "
                "`parse_quantity` in `metrics/units.py` accept an optional leading sign (\"-5 ms\" -> (-5.0, \"ms\"), "
                "\"+2s\" -> (2.0, \"s\")), and drop the non-negative check in `parse_series` in `metrics/stats.py`. "
                "While you're there, make the error for text with no number explain the format: "
                "`can’t parse quantity “abc”: expected a number and a unit, e.g. “-12.5 ms”`. "
                "Other `parse_quantity` errors keep their wording."),
        stressors=["multifile", "ws", "uni"],
        reference=[
            ("metrics/units.py",
             _tabbed('    text = text.strip()<TRAIL>\n    end = 0\n'),
             _tabbed('    text = text.strip()<TRAIL>\n    end = 1 if text[:1] in ("-", "+") else 0\n')),
            ("metrics/units.py",
             _tabbed('    if not number or number == ".":<TRAIL>\n'
                     '        raise UnitError(f"can’t parse quantity “{text}”: no number")\n'),
             _tabbed('    if number.lstrip("+-") in ("", "."):<TRAIL>\n'
                     '        raise UnitError(f"can’t parse quantity “{text}”: expected a number and a unit, '
                     'e.g. “-12.5 ms”")\n')),
            ("metrics/stats.py",
             "        # parse_quantity has no sign handling, so a negative here means a bad table.\n"
             "        if value < 0:\n"
             "            raise StatsError(f\"series values must not be negative, got {item!r}\")\n",
             ""),
        ],
        public=STATS_IMPORTS + '''
from metrics.units import parse_quantity


def test_negative_quantity():
    assert parse_quantity("-5 ms") == (-5.0, "ms")
    assert parse_series("-1s, 500ms", "ms") == [-1000.0, 500.0]
''',
        hidden=STATS_IMPORTS + '''
from metrics.units import parse_quantity, UnitError


def test_signs():
    assert parse_quantity("+2s") == (2.0, "s")
    assert parse_quantity("-0.5") == (-0.5, "")
    assert parse_quantity("  -.25 km ") == (-0.25, "km")


def test_series_with_negatives():
    assert parse_series("-2, 3, -4.5", "s") == [-2.0, 3.0, -4.5]
    assert parse_series("-1 min, 30s", "s") == [-60.0, 30.0]


def _message(text):
    try:
        parse_quantity(text)
    except UnitError as exc:
        return str(exc)
    raise AssertionError("expected UnitError")


def test_no_number_message():
    assert _message("abc") == "can’t parse quantity “abc”: expected a number and a unit, e.g. “-12.5 ms”"
    assert _message("-ms") == "can’t parse quantity “-ms”: expected a number and a unit, e.g. “-12.5 ms”"
    assert _message("+") == "can’t parse quantity “+”: expected a number and a unit, e.g. “-12.5 ms”"
''',
        regression=STATS_IMPORTS + '''
from metrics.units import parse_quantity, UnitError, convert, format_duration


def _message(text):
    try:
        parse_quantity(text)
    except UnitError as exc:
        return str(exc)
    raise AssertionError("expected UnitError")


def test_other_errors_unchanged():
    assert _message("1.2.3 ms") == "can’t parse quantity “1.2.3 ms”: bad number '1.2.3'"
    assert _message("5 parsecs") == "unknown unit ‘parsecs’"


def test_positive_parsing_unchanged():
    assert parse_quantity("12.5ms") == (12.5, "ms")
    assert parse_quantity("3 secs") == (3.0, "s")
    assert parse_series("1s, , 250", "ms") == [1000.0, 250.0]


def test_series_errors_wrapped():
    assert _raises(parse_series, "1s, 2kg", "s")
    assert _raises(parse_series, "x", "s")


def test_units_misc():
    assert convert(2, "km", "m") == 2000
    assert format_duration(3725) == "1h 02m 05s"
    assert _raises(format_duration, -1, exc=UnitError)
''',
    ),
    Task(
        id="metrics-summary-p90",
        repo="metrics",
        prompt=("Add a 90th percentile to summaries in `metrics/stats.py`. `Summary` gets a `p90` field (between "
                "`p75` and `maximum`), filled by both `summarize` (unweighted `percentile`) and `weighted_summarize` "
                "(`weighted_percentile`), and scaled by `Summary.convert` like the other statistics. "
                "`format_summary` should print it after the median, e.g. "
                "`n=4 mean=2.50 ±1.29 median=2.50 p90=3.70 [1.00 – 4.00] ms`; update its docstring example too."),
        stressors=["far", "multi", "uni", "long"],
        reference=[
            ("metrics/stats.py",
             "    p75: float\n    maximum: float\n",
             "    p75: float\n    p90: float\n    maximum: float\n"),
            ("metrics/stats.py",
             "            p75=self.p75 * f,\n",
             "            p75=self.p75 * f,\n            p90=self.p90 * f,\n"),
            ("metrics/stats.py",
             "        p75=percentile(data, 75),\n",
             "        p75=percentile(data, 75),\n        p90=percentile(data, 90),\n"),
            ("metrics/stats.py",
             "        p75=weighted_percentile(data, 75, w),\n",
             "        p75=weighted_percentile(data, 75, w),\n        p90=weighted_percentile(data, 90, w),\n"),
            ("metrics/stats.py",
             '    """Render a Summary on one line, e.g. “n=4 mean=2.50 ±1.29 median=2.50 [1.00 – 4.00] ms”.\n',
             '    """Render a Summary on one line, e.g. “n=4 mean=2.50 ±1.29 median=2.50 p90=3.70 [1.00 – 4.00] ms”.\n'),
            ("metrics/stats.py",
             '            f"median={fmt(summary.median)} [{fmt(summary.minimum)} – {fmt(summary.maximum)}]")\n',
             '            f"median={fmt(summary.median)} p90={fmt(summary.p90)} '
             '[{fmt(summary.minimum)} – {fmt(summary.maximum)}]")\n'),
        ],
        public=STATS_IMPORTS + '''
def test_summary_p90_line():
    assert format_summary(summarize([1, 2, 3, 4], "ms")) == "n=4 mean=2.50 ±1.29 median=2.50 p90=3.70 [1.00 – 4.00] ms"
''',
        hidden=STATS_IMPORTS + '''
def test_summarize_p90():
    s = summarize(range(1, 12))
    assert s.p90 == 10
    assert s.as_dict()["p90"] == 10


def test_weighted_summarize_p90():
    s = weighted_summarize([1, 2, 3, 4], [1, 1, 1, 7])
    assert s.p90 == 4
    s = weighted_summarize([1, 2, 3, 4], [5, 3, 1, 1])
    assert s.p90 == 3


def test_convert_scales_p90():
    s = summarize([1000, 2000, 3000, 4000], "ms").convert("s")
    assert _close(s.p90, 3.7)
    assert s.unit == "s"


def test_format_single_value():
    assert format_summary(summarize([5])) == "n=1 mean=5.00 ±— median=5.00 p90=5.00 [5.00 – 5.00]"


def test_field_order():
    names = list(summarize([1, 2]).as_dict())
    assert names.index("p90") == names.index("p75") + 1
    assert names.index("maximum") == names.index("p90") + 1
''',
        regression=STATS_IMPORTS + '''
def test_quartiles_unchanged():
    s = summarize([1, 2, 3, 4])
    assert (s.count, s.p25, s.median, s.p75, s.minimum, s.maximum) == (4, 1.75, 2.5, 3.25, 1, 4)
    assert _close(s.stddev, 1.2909944487358056)


def test_weighted_summary_unchanged():
    s = weighted_summarize([1, 2, 3, 4], [1, 1, 1, 1])
    assert (s.count, s.total, s.mean, s.p25, s.median, s.p75) == (4, 10, 2.5, 1, 2, 3)


def test_convert_other_fields():
    s = summarize([1000, 3000], "ms").convert("s")
    assert (s.count, s.minimum, s.maximum, s.median) == (2, 1.0, 3.0, 2.0)
    assert _raises(summarize([1]).convert, "s")
    assert _raises(summarize([1], "ms").convert, "kg")


def test_format_histogram_unchanged():
    counts, edges = histogram([0, 1, 1, 2], bins=2)
    assert format_histogram(counts, edges, width=6) == "0.00 – 1.00 │██ 1\\n1.00 – 2.00 │██████ 3"
''',
    ),
]
