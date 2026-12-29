"""Single-reply coding: write or fix a function, graded by hidden tests."""
from .common import extract_code, run_tests

ASK = "\n\nReply with the complete code in one ```python block."


def graded(tests):
    return lambda ctx: run_tests(extract_code(ctx["final"]), tests)


DURATION_TESTS = '''
assert parse_duration("45s") == 45
assert parse_duration("2h") == 7200
assert parse_duration("1h30m") == 5400
assert parse_duration("1d2h3m4s") == 93784
assert parse_duration("90m") == 5400
for bad in ["", "abc", "5x", "h"]:
    try:
        parse_duration(bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"no ValueError for {bad!r}")
print("ALL TESTS PASSED")
'''

LRU_TESTS = '''
c = LRUCache(2)
c.put(1, 1)
c.put(2, 2)
assert c.get(1) == 1
c.put(3, 3)
assert c.get(2) == -1
c.put(4, 4)
assert c.get(1) == -1
assert c.get(3) == 3 and c.get(4) == 4
c.put(4, 40)
assert c.get(4) == 40
one = LRUCache(1)
one.put("a", 1)
one.put("b", 2)
assert one.get("a") == -1 and one.get("b") == 2
print("ALL TESTS PASSED")
'''

BUGGY_WINDOW = '''def max_window_sum(nums, k):
    """Return the largest sum of any k consecutive numbers.
    Raise ValueError if k < 1 or k > len(nums)."""
    if k < 1 or k > len(nums):
        raise ValueError("bad k")
    window = sum(nums[:k])
    best = window
    for i in range(k, len(nums) - 1):
        window += nums[i] - nums[i - k]
        best = max(best, window)
    return best
'''

WINDOW_TESTS = '''
assert max_window_sum([1, 2, 3, 4, 5], 2) == 9
assert max_window_sum([5, 1, 1, 1], 1) == 5
assert max_window_sum([-3, -1, -2], 2) == -3
assert max_window_sum([2, 2, 2], 3) == 6
assert max_window_sum([1, 9], 1) == 9
for bad in (0, 4):
    try:
        max_window_sum([1, 2, 3], bad)
    except ValueError:
        pass
    else:
        raise AssertionError(f"no ValueError for k={bad}")
print("ALL TESTS PASSED")
'''

INTERVAL_TESTS = '''
def m(x):
    return [list(i) for i in merge_intervals(x)]

assert m([]) == []
assert m([[1, 3], [2, 6], [8, 10], [15, 18]]) == [[1, 6], [8, 10], [15, 18]]
assert m([[1, 4], [4, 5]]) == [[1, 5]]
assert m([[5, 6], [1, 2]]) == [[1, 2], [5, 6]]
assert m([[1, 10], [2, 3]]) == [[1, 10]]
print("ALL TESTS PASSED")
'''

TASKS = [
    {"id": "code_duration", "category": "code",
     "prompt": "Write a Python function parse_duration(text) that turns strings like \"45s\", \"2h\", \"1h30m\" "
               "or \"1d2h3m4s\" into a number of seconds (units d, h, m, s, each used at most once, in that "
               "order). Raise ValueError for anything else, including an empty string." + ASK,
     "check": graded(DURATION_TESTS)},
    {"id": "code_lru", "category": "code",
     "prompt": "Write a Python class LRUCache(capacity) with get(key) returning the value or -1 if missing, and "
               "put(key, value) which evicts the least recently used key when over capacity. Both reads and "
               "writes count as use." + ASK,
     "check": graded(LRU_TESTS)},
    {"id": "code_fix", "category": "code",
     "prompt": "This function has a bug. Find it and return the corrected function.\n\n```python\n"
               + BUGGY_WINDOW + "```" + ASK,
     "check": graded(WINDOW_TESTS)},
    {"id": "code_intervals", "category": "code",
     "prompt": "Write a Python function merge_intervals(intervals) that takes a list of [start, end] pairs in "
               "any order and returns a sorted list of merged [start, end] lists. Intervals that touch, like "
               "[1, 4] and [4, 5], should merge." + ASK,
     "check": graded(INTERVAL_TESTS)},
]
