"""ISA standard form PID controller with anti-windup and bumpless transfer."""


class PIDController:

    def __init__(self, kp=2.0, ti=30.0, td=0.0, output_min=0.0, output_max=100.0):
        self.kp = kp
        self.ti = ti
        self.td = td
        self.output_min = output_min
        self.output_max = output_max

        self._integral = 0.0
        self._prev_pv = None
        self._output = 0.0

    def compute(self, sp, pv, dt):
        """Compute PID output. Derivative acts on PV to avoid setpoint kick."""
        error = sp - pv

        # Proportional
        p = self.kp * error

        # Integral
        self._integral += error * dt
        i = (self.kp / self.ti) * self._integral if self.ti > 0 else 0.0

        # Derivative on PV
        if self._prev_pv is None:
            d = 0.0
        else:
            d = -self.kp * self.td * (pv - self._prev_pv) / dt if dt > 0 else 0.0
        self._prev_pv = pv

        output = p + i + d

        # Clamp with back-calculation anti-windup
        if output > self.output_max:
            output = self.output_max
            self._back_calculate_integral(output, p, d)
        elif output < self.output_min:
            output = self.output_min
            self._back_calculate_integral(output, p, d)

        self._output = output
        return output

    def initialize(self, output, pv):
        """Set up for bumpless transfer into AUTO mode."""
        self._output = max(self.output_min, min(self.output_max, output))
        self._prev_pv = pv
        if self.kp > 0 and self.ti > 0:
            self._integral = self._output * self.ti / self.kp
        else:
            self._integral = 0.0

    def _back_calculate_integral(self, clamped_output, p_term, d_term):
        if self.kp > 0 and self.ti > 0:
            self._integral = (clamped_output - p_term - d_term) * self.ti / self.kp

    @property
    def output(self):
        return self._output
