"""MinHeap – binary-heap priority queue used by Dijkstra's algorithm.

push / pop are O(log n); peek and len are O(1). Items are compared with `<`,
so tuples such as (cost, transfers, seq, node) order lexicographically.
"""


class MinHeap:
    def __init__(self):
        self._items = []

    def __len__(self):
        return len(self._items)

    def is_empty(self):
        return not self._items

    def peek(self):
        return self._items[0] if self._items else None

    def push(self, item):
        a = self._items
        a.append(item)
        i = len(a) - 1
        while i > 0:
            parent = (i - 1) // 2
            if not a[i] < a[parent]:
                break
            a[i], a[parent] = a[parent], a[i]
            i = parent

    def pop(self):
        a = self._items
        if not a:
            return None
        top = a[0]
        last = a.pop()
        if a:
            a[0] = last
            i, n = 0, len(a)
            while True:
                left, right, smallest = 2 * i + 1, 2 * i + 2, i
                if left < n and a[left] < a[smallest]:
                    smallest = left
                if right < n and a[right] < a[smallest]:
                    smallest = right
                if smallest == i:
                    break
                a[i], a[smallest] = a[smallest], a[i]
                i = smallest
        return top
