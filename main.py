"""Exact minimum set cover, solved fast.

Each instance (universe of U <= 40 elements, M <= 64 subsets) is turned
into integer bitmasks.  The solver then combines:

* preprocessing -- duplicate, empty and dominated subsets are dropped,
  and subsets forced by an element that occurs in only one subset are
  taken immediately (repeatedly, since taking one can force another);
* an upper bound from several deterministic greedy covers;
* lower bounds from the largest subset sizes (the k largest subsets
  must together hold at least U elements) and from packings (elements
  no two of which share a subset each need their own subset);
* iterative-deepening depth-first search: try to cover with the lower
  bound, then one more, and so on up to one below the greedy bound.
  The search branches on the uncovered element contained in the fewest
  subsets, tries its subsets largest-gain first, and memoises uncovered
  masks that already failed with at least as many subsets remaining.

The search's pruning bound -- the `remaining` largest gains (how many
still-uncovered elements each subset would newly cover) must reach the
number of uncovered elements -- is evaluated with a SWAR trick: all
subsets' gains are packed into the byte fields of one big integer.
Precomputed integers B[e] hold a 1 in the field of every subset
containing element e, so subtracting B[e] for each newly covered
element updates every gain at once, and one to_bytes() call unpacks
them for the bound and for ordering the branch candidates.  Gains are
at most 40, so no field ever carries into its neighbour.

Input comes from the sole file in /input (answer written to the matching
file in /output), falling back to standard input/output when /input is
empty, which is how the sample in the brief is checked locally.
"""

import os
import sys


def drop_dominated(masks):
    """Remove duplicates/empties and any mask that is a subset of another.

    A dominated subset is never needed: swapping it for the subset that
    contains it covers at least as much for the same cost.
    """
    unique = sorted({m for m in masks if m}, key=int.bit_count, reverse=True)
    kept = []
    for mask in unique:
        for other in kept:  # kept masks are at least as large
            if mask | other == other:
                break
        else:
            kept.append(mask)
    return kept


def greedy_cover(masks, target, weights, first=None):
    """One greedy cover of `target`; ties broken by static rarity weight."""
    uncovered = target
    count = 0
    if first is not None:
        uncovered &= ~first
        count = 1
    while uncovered:
        best_mask = 0
        best_key = None
        for mask, weight in zip(masks, weights):
            gain = (mask & uncovered).bit_count()
            if gain:
                key = (gain, weight)
                if best_key is None or key > best_key:
                    best_key = key
                    best_mask = mask
        uncovered &= ~best_mask
        count += 1
    return count


def packing_bound(order, conflicts, uncovered):
    """Greedy packing: count elements pairwise sharing no subset.

    conflicts[e] is the union of the subsets containing e, so after
    packing e no element of conflicts[e] can be packed as well.  Every
    packed element needs a distinct subset in any cover.
    """
    available = uncovered
    count = 0
    for element in order:
        if (available >> element) & 1:
            count += 1
            available &= ~conflicts[element]
            if not available:
                break
    return count


def solve_instance(universe, masks):
    """Fewest subsets covering {0..universe-1}, or -1 if impossible."""
    full = (1 << universe) - 1
    covered_by_some = 0
    for mask in masks:
        covered_by_some |= mask
    if covered_by_some != full:
        return -1

    masks = drop_dominated(masks)
    uncovered = full
    forced = 0

    # Forced subsets: an element in exactly one subset forces that subset.
    while True:
        holders = [[] for _ in range(universe)]
        for index, mask in enumerate(masks):
            rest = mask & uncovered
            while rest:
                bit = rest & -rest
                holders[bit.bit_length() - 1].append(index)
                rest ^= bit
        take = {holders[e][0] for e in range(universe)
                if (uncovered >> e) & 1 and len(holders[e]) == 1}
        if not take:
            break
        for index in take:
            uncovered &= ~masks[index]
        forced += len(take)
        if not uncovered:
            return forced
        masks = drop_dominated([mask & uncovered for mask in masks])

    target = uncovered
    elements = [e for e in range(universe) if (target >> e) & 1]

    # Which subsets contain each element, and the union of those subsets
    # (its conflict mask, for the packing bound).
    elem_sets = {element: [] for element in elements}
    for index, mask in enumerate(masks):
        rest = mask
        while rest:
            bit = rest & -rest
            elem_sets[bit.bit_length() - 1].append(index)
            rest ^= bit
    conflicts = {}
    for element in elements:
        union = 0
        for i in elem_sets[element]:
            union |= masks[i]
        conflicts[element] = union

    # Static rarity weight per subset, for greedy tie-breaking.
    weights = []
    for mask in masks:
        weight = 0.0
        rest = mask
        while rest:
            bit = rest & -rest
            weight += 1.0 / len(elem_sets[bit.bit_length() - 1])
            rest ^= bit
        weights.append(weight)

    # Upper bound: plain greedy plus greedy seeded with a few large subsets.
    upper = greedy_cover(masks, target, weights)
    for seed in masks[:3]:  # masks are sorted largest first
        upper = min(upper, greedy_cover(masks, target, weights, first=seed))

    # Lower bounds at the root: subset sizes and packings.
    sizes = sorted((mask.bit_count() for mask in masks), reverse=True)
    total = target.bit_count()
    running = 0
    lower = 0
    for size in sizes:
        running += size
        lower += 1
        if running >= total:
            break
    by_degree = sorted(elements, key=lambda e: len(elem_sets[e]))
    by_conflict = sorted(elements, key=lambda e: conflicts[e].bit_count())
    lower = max(lower,
                packing_bound(by_conflict, conflicts, target),
                packing_bound(by_degree, conflicts, target))
    if lower >= upper:
        return forced + upper

    # SWAR packed gains: byte field j of `packed` is subset j's gain.
    packed_of = [0] * universe  # packed_of[e]: 1 in each field containing e
    for index, mask in enumerate(masks):
        rest = mask
        while rest:
            bit = rest & -rest
            packed_of[bit.bit_length() - 1] |= 1 << (8 * index)
            rest ^= bit
    root_packed = 0
    for element in elements:
        root_packed += packed_of[element]

    # Branch on the uncovered element in the fewest subsets.
    branch = [(1 << e, elem_sets[e]) for e in by_degree]
    nmask = len(masks)
    max_size = sizes[0]
    failed = {}  # uncovered mask -> largest remaining budget that failed

    def search(uncovered, remaining, packed, pop):
        if not uncovered:
            return True
        if remaining == 0:
            return False
        if remaining >= pop:
            return True  # one subset per uncovered element always works
        if failed.get(uncovered, -1) >= remaining:
            return False
        gains = packed.to_bytes(nmask, "little")
        if remaining == 1:
            if max(gains) == pop:
                return True
            failed[uncovered] = remaining
            return False
        # Size bound: the `remaining` largest gains must cover everything.
        need = remaining
        covered = 0
        gain = max_size if max_size < pop else pop
        while need and gain:
            count = gains.count(gain)
            if count >= need:
                covered += need * gain
                need = 0
                break
            covered += count * gain
            if covered >= pop:
                break  # bound already satisfied; stop counting gains
            need -= count
            gain -= 1
            if covered + need * gain < pop:
                break
        if covered < pop:
            failed[uncovered] = remaining
            return False

        for bit, candidates in branch:
            if uncovered & bit:
                break
        ordered = sorted(((gains[i], masks[i] & uncovered)
                          for i in candidates), reverse=True)
        largest_part = None
        for gain, part in ordered:
            # A candidate contained in the largest candidate's uncovered
            # part is dominated; checking against that one catches most
            # cases for a fraction of the cost of checking them all.
            if largest_part is not None and part | largest_part == largest_part:
                continue
            if largest_part is None:
                largest_part = part
            child_packed = packed
            rest = part
            while rest:
                bit = rest & -rest
                child_packed -= packed_of[bit.bit_length() - 1]
                rest ^= bit
            if search(uncovered & ~part, remaining - 1,
                      child_packed, pop - gain):
                return True
        failed[uncovered] = remaining
        return False

    for limit in range(lower, upper):
        if search(target, limit, root_packed, total):
            return forced + limit
    return forced + upper


def solve_batch(data):
    numbers = list(map(int, data.split()))
    if not numbers:
        return b""
    answers = []
    pos = 1
    for _ in range(numbers[0]):
        universe, count = numbers[pos], numbers[pos + 1]
        pos += 2
        masks = []
        for _ in range(count):
            size = numbers[pos]
            mask = 0
            for element in numbers[pos + 1:pos + 1 + size]:
                mask |= 1 << element
            masks.append(mask)
            pos += 1 + size
        answers.append(str(solve_instance(universe, masks)))
    return ("\n".join(answers) + "\n").encode()


def main():
    names = []
    try:
        names = sorted(os.listdir("/input"))
    except OSError:
        pass
    if names:
        name = names[0]
        with open(os.path.join("/input", name), "rb") as handle:
            result = solve_batch(handle.read())
        os.makedirs("/output", exist_ok=True)
        out_name = name[:-3] + ".out" if name.endswith(".in") else name + ".out"
        with open(os.path.join("/output", out_name), "wb") as handle:
            handle.write(result)
    else:
        sys.stdout.buffer.write(solve_batch(sys.stdin.buffer.read()))


if __name__ == "__main__":
    main()
