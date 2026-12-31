"""A tiny random generator that gives the same numbers in Python and JavaScript.

The web page and this package must build identical applicants from the same
seed, so both use mulberry32 and plain arithmetic only.
"""
M = 0xFFFFFFFF


def _imul(a, b):
    return (a * b) & M


class Rng:
    def __init__(self, seed):
        self.a = seed & M

    def next(self):
        self.a = (self.a + 0x6D2B79F5) & M
        t = self.a
        t = _imul(t ^ (t >> 15), t | 1)
        t ^= (t + _imul(t ^ (t >> 7), t | 61)) & M
        return ((t ^ (t >> 14)) & M) / 4294967296

    def int(self, lo, hi):
        """Whole number from lo to hi, both included."""
        return lo + int(self.next() * (hi - lo + 1))

    def pick(self, items):
        return items[int(self.next() * len(items))]

    def chance(self, p):
        return self.next() < p

    def mid(self):
        """0 to 1, bunched around the middle."""
        return (self.next() + self.next() + self.next()) / 3
