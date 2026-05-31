import time
import math
import random
from typing import Optional


def create_delay(interval: float) -> None:
    """Create a timing delay.

    ``interval`` is expressed in milliseconds; it is converted to seconds
    before sleeping so callers can reason in terms of hardware polling
    intervals (e.g. 8 ms for a 125 Hz device).
    """
    time.sleep(interval * 0.001)


class PerlinNoise1D:
    """Lightweight 1D Perlin (gradient) noise generator.

    Unlike ``numpy.random.normal`` (white noise), successive samples are
    correlated, producing the smooth, organic 1/f-like drift that mimics
    human muscle tremor rather than the independent jitter of a vibrating
    sensor. Output is approximately in the range ``[-1, 1]``.
    """

    def __init__(self, seed: Optional[int] = None):
        rng = random.Random(seed)
        # Random scalar gradients in [-1, 1], indexed through a permutation.
        self._gradients = [rng.uniform(-1.0, 1.0) for _ in range(256)]
        permutation = list(range(256))
        rng.shuffle(permutation)
        # Duplicate to avoid index wrap-around bookkeeping.
        self._perm = permutation + permutation

    @staticmethod
    def _fade(t: float) -> float:
        """Quintic smoothstep easing used by Perlin noise."""
        return t * t * t * (t * (t * 6 - 15) + 10)

    def noise(self, x: float) -> float:
        """Sample the noise field at coordinate ``x``."""
        x0 = math.floor(x)
        xi = int(x0) & 255
        xf = x - x0

        g0 = self._gradients[self._perm[xi]]
        g1 = self._gradients[self._perm[xi + 1]]

        # Dot product of gradient and distance vector (1D).
        n0 = g0 * xf
        n1 = g1 * (xf - 1.0)

        u = self._fade(xf)
        return n0 + u * (n1 - n0)