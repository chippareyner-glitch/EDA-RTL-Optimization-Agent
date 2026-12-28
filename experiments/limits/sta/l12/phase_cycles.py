"""Enumerate binary de Bruijn cycles for small fixed-length iterative datapaths."""


def cycles(width):
    """Yield every anchored sequence of 2**width shift-register states.

    Zero anchors rotations. Every edge shifts left by one and inserts a bit.
    The return edge must land on zero without reusing an intermediate state.
    Enumeration grows quickly, so callers should limit widths and use islice
    when testing this transformation on larger controllers.
    """
    if width < 1:
        raise ValueError("The phase register needs at least one bit")
    size = 1 << width
    path = [0]
    seen = {0}

    def visit():
        head = (path[-1] << 1) & (size - 1)
        if len(path) == size:
            if head == 0:
                yield tuple(path)
            return
        for state in (head | 1, head):
            if state in seen:
                continue
            seen.add(state)
            path.append(state)
            yield from visit()
            path.pop()
            seen.remove(state)

    yield from visit()
