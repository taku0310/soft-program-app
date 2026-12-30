# SPDX-License-Identifier: Apache-2.0
"""Which time of day belongs to a time of the PLC's own clock, which stands still while the computer sleeps."""

from collections import deque

from .timeline import BadLine, whole

# So much, and no jump: less can be slow drift. model.js has the same limit.
JUMP_US = 1_000_000
_POINTS = 1000

Point = tuple[int, int]  # a time of the PLC's own clock and the time of day


class Clock:
    """Keeps the lines at which the two clocks move against each other: the last before it and the first after it.

    Between two kept points that are more than JUMP_US apart, nobody knows when the jump was.
    """

    def __init__(self, hello: dict) -> None:
        self._points: deque[Point] = deque(maxlen=_POINTS)
        self._last: Point | None = None
        self._dropped = False
        try:
            self.note(hello["start_mono_us"], whole(hello.get("start_wall_us"), "start_wall_us"))
        except BadLine:
            pass  # then it begins with the first line

    def note(self, mono_us: int, wall_us: int) -> None:
        """Both clocks as a line shows them. A line can come after a newer one, and then tells nothing new."""
        point = (mono_us, wall_us)
        if self._last is None:
            self._points.append(point)
        elif mono_us <= self._last[0]:
            return
        elif abs(_apart(point) - _apart(self._points[-1])) > JUMP_US:
            if self._last != self._points[-1]:
                self._keep(self._last)
            self._keep(point)
        self._last = point

    def between(self, from_us: int, to_us: int) -> list[list[int]] | None:
        """The points that matter for a part of the record, or None if the clocks went alike in it.

        Before the first point the time of day is unknown, after the last it goes on alike.
        """
        points = list(self._points)
        first = max((at for at, (mono_us, _) in enumerate(points) if mono_us <= from_us), default=0)
        end = next((at + 1 for at, (mono_us, _) in enumerate(points) if mono_us >= to_us), len(points))
        found = points[first:end]
        if not found:
            return None
        forgotten = self._dropped and found[0][0] > from_us
        apart = [_apart(point) for point in found]
        if not forgotten and max(apart) - min(apart) <= JUMP_US:
            return None
        return [list(point) for point in found]

    def _keep(self, point: Point) -> None:
        self._dropped = self._dropped or len(self._points) == _POINTS
        self._points.append(point)


def _apart(point: Point) -> int:
    return point[1] - point[0]
