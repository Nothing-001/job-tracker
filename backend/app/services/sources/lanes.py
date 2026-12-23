"""Reading many things side by side, politely. Requests to one server wait for each other (polite._pace), so workers that
all drew the same server would stand in line while other servers go unasked. So each server gets a few lanes of its own:
its queue moves at its own pace, beside the others'."""

import re
import threading
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor

from .base import kind_of

LANES = 3  # a server's: enough to keep asking at its pace while earlier answers are still on their way


def server_of(source: str) -> str:
    """Whose servers a source is read from: its platform's or, for Workday, its data centre's (wd5)."""
    centre = re.search(r"\bwd\d+\b", source) if kind_of(source) == "workday" else None
    return centre.group() if centre else kind_of(source)


def in_lanes[T, R](items: Sequence[T], source: Callable[[T], str], work: Callable[[T], R], workers: int,
                   done: Callable[[int], object] = lambda n: None) -> list[R]:
    """work(item) for each, with the answers in the items' order. source(item) says where it's read; `done` hears how
    many are finished."""
    waiting: dict[str, list[int]] = defaultdict(list)
    for i, item in enumerate(items):
        waiting[server_of(source(item))].append(i)
    answers: dict[int, R] = {}
    counting = threading.Lock()

    def lane(line: Iterator[int]) -> None:
        for i in line:  # shared with the server's other lanes: each takes the next one
            answers[i] = work(items[i])
            with counting:
                done(len(answers))

    longest_first = sorted(waiting.values(), key=len, reverse=True)
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        lanes = [pool.submit(lane, line) for ids in longest_first for line in [iter(ids)] * min(LANES, len(ids))]
    for each in lanes:
        each.result()  # raises what went wrong in it, if anything did
    return [answers[i] for i in range(len(items))]
