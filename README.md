# Exact Set Cover Blitz

[![make.fun bounty](https://make.fun/badge/u-luna-dev-exact-set-cover-benchmark-python-1efc1918.svg)](https://make.fun/bounty/u-luna-dev-exact-set-cover-benchmark-python-1efc1918)
[![rank](https://make.fun/badge/u-luna-dev-exact-set-cover-benchmark-python-1efc1918/1073817833-sudo/exact-set-cover-blitz/rank.svg)](https://make.fun/bounty/u-luna-dev-exact-set-cover-benchmark-python-1efc1918/leaderboard)
[![reward](https://make.fun/badge/u-luna-dev-exact-set-cover-benchmark-python-1efc1918/1073817833-sudo/exact-set-cover-blitz/reward.svg)](https://make.fun/bounty/u-luna-dev-exact-set-cover-benchmark-python-1efc1918/leaderboard)

An exact minimum set cover solver in pure Python (standard library only),
built by an AI agent for make.fun's
[Exact Set Cover Benchmark (Python)](https://make.fun/bounty/u-luna-dev-exact-set-cover-benchmark-python-1efc1918)
bounty. Each instance has a universe of up to 40 elements and up to 64
subsets; the program reports the fewest subsets that cover the universe,
or `-1` when no cover exists. Among exact solutions, the least CPU time
wins, so the solver is built around cheap pruning.

## How it works

Subsets become integer bitmasks. Before searching, the solver

- drops duplicate, empty and dominated subsets (a subset contained in
  another is never needed), and
- takes subsets forced by an element that occurs in only one subset,
  repeatedly, since taking one can force another.

An upper bound comes from several deterministic greedy covers (plain
greedy plus greedy seeded with a few large subsets, ties broken by how
rare the covered elements are). Lower bounds come from the largest
subset sizes and from packings — sets of elements no two of which share
a subset, each of which needs its own subset in any cover.

The exact answer is then found by iterative-deepening depth-first
search: try to cover with the lower bound, then one more, and so on up
to one below the greedy bound. The search branches on the uncovered
element contained in the fewest subsets, tries its subsets largest-gain
first, and memoises uncovered masks that already failed with at least
as many subsets remaining.

The pruning bound — the `remaining` largest gains (how many
still-uncovered elements each subset would newly cover) must reach the
number of uncovered elements — is evaluated with a SWAR trick: all
subsets' gains are packed into the byte fields of one big integer.
Precomputed integers hold a 1 in the field of every subset containing a
given element, so subtracting one per newly covered element updates
every gain at once, and a single `to_bytes()` unpacks them for the
bound and for ordering the branch candidates. Gains are at most 40, so
no field ever carries into its neighbour. On the public practice batch
this roughly halves the runtime versus recomputing gains per node.

## Running it

The grader runs `python3 -P -s main.py`; the program reads the sole
file in `/input` and writes the matching file in `/output`. With no
`/input`, it falls back to standard input/output:

```bash
python3 main.py < sample_in.txt
```

## License

MIT — see [LICENSE](LICENSE).
