from typing import List, Optional, Tuple
import math
import random
import time
import platform

import pyautogui

from .utils import create_delay, PerlinNoise1D

Point = Tuple[float, float]


class MouseController:
    """Simulates organic cursor movements grounded in human arm biomechanics.

    Trajectories are built from a biomechanical model rather than generic
    spline interpolation:

    * **Minimum jerk** time profile gives the characteristic bell-shaped
      velocity curve of human reaching movements.
    * **Fitts's Law** sets the movement duration from the distance and target
      width, and coordinates are sampled at a fixed hardware **polling rate**
      (e.g. one event every 8 ms at 125 Hz).
    * A **Bezier arc** whose control point is offset perpendicular to the line
      of sight models the radial pivot of the shoulder/elbow/wrist, so motion
      bows naturally instead of travelling in a straight diagonal.
    * **Perlin (pink-ish) noise** adds correlated tremor along the perpendicular
      axis, mimicking a shaking hand rather than a vibrating sensor.
    * Movement is split into a fast **ballistic** phase that slightly
      overshoots, followed by a slower **visually guided** micro-correction
      onto the exact target.
    """

    # Fitts's Law constants T = a + b * log2(D / W + 1).
    # Empirically-derived approximations for pointing devices (seconds).
    FITTS_A = 0.10
    FITTS_B = 0.15

    # Visual-processing latency between the ballistic and corrective phases (s).
    VISUAL_LATENCY_MIN = 0.05
    VISUAL_LATENCY_MAX = 0.15

    # Corrective sub-movement is a fraction of the Fitts duration, with a floor.
    CORRECTION_DURATION_FACTOR = 0.6
    MIN_CORRECTION_DURATION = 0.08

    def __init__(
        self,
        is_virtual: bool = False,
        always_zigzag: bool = False,
        polling_rate: int = 125,
        target_width: float = 40.0,
        handedness: str = "right",
    ):
        self.is_virtual = is_virtual
        # ``always_zigzag`` is retained for API compatibility; it now amplifies
        # the tremor/arc so movements look shakier and more exaggerated.
        self.always_zigzag = always_zigzag
        self.polling_rate = max(1, int(polling_rate))
        self.target_width = max(1.0, float(target_width))
        self.handedness = handedness if handedness in ("right", "left") else "right"
        if self.is_virtual:
            self._enable_virtual_display()

    def _enable_virtual_display(self) -> None:
        """Enable virtual display support for Linux systems."""
        if platform.system() != 'Linux':
            return

        try:
            import os
            import Xlib.display
            pyautogui._pyautogui_x11._display = Xlib.display.Display(os.environ.get('DISPLAY', ':0'))
        except ImportError:
            print("Warning: Virtual display support requires python-xlib package")
        except Exception as e:
            print(f"Warning: Failed to initialize virtual display: {e}")

    def move(self, target_x: int, target_y: int, speed_factor: float = 1.0) -> None:
        """Navigate cursor to target coordinates with human-like kinematics.

        ``speed_factor`` scales the movement duration: values greater than 1
        slow the movement down, values below 1 speed it up.
        """
        start_x, start_y = pyautogui.position()

        # --- Ballistic phase: aim for the general vicinity, intentionally
        # missing the exact pixel by 5-15px (open-loop overshoot/undershoot).
        miss = random.uniform(5.0, 15.0)
        miss_angle = random.uniform(0.0, 2.0 * math.pi)
        ballistic_x = target_x + miss * math.cos(miss_angle)
        ballistic_y = target_y + miss * math.sin(miss_angle)

        last = self._execute_phase(start_x, start_y, ballistic_x, ballistic_y,
                                   speed_factor, ballistic=True)

        # --- Visual processing latency before the correction kicks in.
        time.sleep(random.uniform(self.VISUAL_LATENCY_MIN, self.VISUAL_LATENCY_MAX))

        # --- Visually guided phase: a slower micro-correction onto the exact
        # target coordinate.
        self._execute_phase(last[0], last[1], float(target_x), float(target_y),
                            speed_factor, ballistic=False)

    def move_random(self, speed_factor: float = 1.0) -> None:
        """Navigate cursor to random coordinates with human-like kinematics."""
        target_x = random.randint(0, pyautogui.size()[0])
        target_y = random.randint(0, pyautogui.size()[1])
        self.move(target_x, target_y, speed_factor)

    # ------------------------------------------------------------------
    # Trajectory construction
    # ------------------------------------------------------------------
    def _execute_phase(self, start_x: float, start_y: float, target_x: float,
                       target_y: float, speed_factor: float,
                       ballistic: bool) -> Point:
        """Build and play a single movement phase, returning its end point."""
        trajectory, dt_ms = self._build_trajectory(
            start_x, start_y, target_x, target_y, speed_factor, ballistic
        )
        self._perform_movement(trajectory, dt_ms)
        return trajectory[-1]

    def _fitts_law_duration(self, distance: float) -> float:
        """Movement duration (seconds) from Fitts's Law."""
        index_of_difficulty = math.log2(distance / self.target_width + 1.0)
        return self.FITTS_A + self.FITTS_B * index_of_difficulty

    @staticmethod
    def _minimum_jerk(tau: float) -> float:
        """Minimum-jerk progress along the path for normalized time ``tau``.

        Returns the fraction of the path covered: 10t^3 - 15t^4 + 6t^5, which
        yields the bell-shaped velocity profile of human reaching movements.
        """
        return tau * tau * tau * (10.0 + tau * (-15.0 + 6.0 * tau))

    def _arc_offset(self, distance: float, ballistic: bool) -> float:
        """Signed perpendicular offset for the Bezier control point.

        The arm pivots radially, so motion bows to one side. A right-handed
        user sweeping left-to-right tends to arc upward; the sign is chosen
        accordingly and given a small random spread.
        """
        if distance == 0:
            return 0.0
        fraction = random.uniform(0.05, 0.12)
        if not ballistic:
            # Micro-corrections are nearly straight.
            fraction *= 0.3
        if self.always_zigzag:
            fraction *= 2.5
        sign = -1.0 if self.handedness == "right" else 1.0
        # Occasionally bow the other way to avoid a perfectly repeatable curve.
        if random.random() < 0.2:
            sign = -sign
        return distance * fraction * sign

    def _build_trajectory(self, start_x: float, start_y: float, target_x: float,
                          target_y: float, speed_factor: float,
                          ballistic: bool) -> Tuple[List[Point], float]:
        """Construct the sampled coordinate list and per-event delay (ms)."""
        dt_ms = 1000.0 / self.polling_rate
        distance = math.hypot(target_x - start_x, target_y - start_y)

        if distance == 0:
            return [(target_x, target_y)], dt_ms

        # 1. Total duration from Fitts's Law, scaled by the speed factor.
        duration = self._fitts_law_duration(distance) * max(0.001, speed_factor)
        if not ballistic:
            # The corrective sub-movement is short but deliberately slow.
            duration = max(duration * self.CORRECTION_DURATION_FACTOR,
                           self.MIN_CORRECTION_DURATION)

        # 2/3. Number of events from the polling rate: (T * 1000) / interval.
        num_events = max(2, int(round(duration * 1000.0 / dt_ms)))

        # Unit direction and its perpendicular (line of sight geometry).
        ux = (target_x - start_x) / distance
        uy = (target_y - start_y) / distance
        perp_x, perp_y = -uy, ux

        # Quadratic Bezier control point, offset perpendicular to travel.
        arc = self._arc_offset(distance, ballistic)
        mid_x = (start_x + target_x) / 2.0
        mid_y = (start_y + target_y) / 2.0
        ctrl_x = mid_x + perp_x * arc
        ctrl_y = mid_y + perp_y * arc

        # Perlin tremor along the perpendicular axis.
        noise = PerlinNoise1D()
        noise_phase = random.uniform(0.0, 1000.0)
        noise_freq = random.uniform(2.0, 5.0)
        amplitude = random.uniform(1.0, 3.0)
        if self.always_zigzag:
            amplitude *= 2.5
        if not ballistic:
            amplitude *= 0.4

        points: List[Point] = []
        for i in range(num_events + 1):
            tau = i / num_events
            # Minimum-jerk easing maps wall-clock time to path position.
            s = self._minimum_jerk(tau)
            one_minus = 1.0 - s
            bx = one_minus * one_minus * start_x + 2 * one_minus * s * ctrl_x + s * s * target_x
            by = one_minus * one_minus * start_y + 2 * one_minus * s * ctrl_y + s * s * target_y

            # Correlated tremor, tapered to zero at both endpoints so the
            # trajectory still begins and ends exactly on its anchors.
            taper = math.sin(math.pi * tau)
            offset = noise.noise(noise_phase + tau * noise_freq) * amplitude * taper
            bx += perp_x * offset
            by += perp_y * offset
            points.append((bx, by))

        # Guarantee exact start/end coordinates.
        points[0] = (start_x, start_y)
        points[-1] = (target_x, target_y)
        return points, dt_ms

    def _perform_movement(self, trajectory: List[Point], dt_ms: float) -> None:
        for pos_x, pos_y in trajectory:
            pyautogui.platformModule._moveTo(int(round(pos_x)), int(round(pos_y)))
            create_delay(dt_ms)

    # ------------------------------------------------------------------
    # Clicking
    # ------------------------------------------------------------------
    def perform_click(self, x: Optional[int] = None, y: Optional[int] = None) -> None:
        """Execute single click at specified or current position."""
        self._prepare_click_position(x, y)
        pyautogui.click()

    def perform_double_click(self, x: Optional[int] = None, y: Optional[int] = None) -> None:
        """Execute double click with randomized interval."""
        self._prepare_click_position(x, y)
        delay = random.randint(1, 499)/1000
        pyautogui.click(clicks=2, interval=delay)

    def perform_context_click(self, x: Optional[int] = None, y: Optional[int] = None) -> None:
        """Execute right-click at specified or current position."""
        self._prepare_click_position(x, y)
        pyautogui.click(button='right')

    def _prepare_click_position(self, x: Optional[int], y: Optional[int]) -> None:
        current_x, current_y = pyautogui.position()
        if x is None and y is None:
            self.move(current_x, current_y)
        elif x is None:
            self.move(current_x, y)
        elif y is None:
            self.move(x, current_y)
        else:
            self.move(x, y)
