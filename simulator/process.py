"""Water tank process model with first-order actuator dynamics and alarm logic."""

import random
from dataclasses import dataclass, field


@dataclass
class AlarmState:
    lah: bool = False       # Level high (80%)
    lahh: bool = False      # Level high-high (95%)
    lal: bool = False       # Level low (20%)
    lall: bool = False      # Level low-low (5%)
    lahh_trip: bool = False  # HH trip active (98%)
    lall_trip: bool = False  # LL trip active (2%)


class WaterTankProcess:

    def __init__(
        self,
        tank_capacity=1000.0,
        max_inlet_flow=50.0,
        max_outlet_flow=50.0,
        time_constant=30.0,
        noise_stddev=0.5,
        initial_level=50.0,
        initial_valve_pos=30.0,
    ):
        self.tank_capacity = tank_capacity    # litres
        self.max_inlet_flow = max_inlet_flow  # m3/h
        self.max_outlet_flow = max_outlet_flow  # m3/h
        self.time_constant = time_constant    # seconds (actuator lag)
        self.noise_stddev = noise_stddev      # % gaussian noise on level

        # State
        self.volume = tank_capacity * (initial_level / 100.0)
        self.actual_pump_speed = initial_valve_pos  # start at steady state
        self.actual_valve_pos = initial_valve_pos
        self.inlet_flow = 0.0   # m3/h
        self.outlet_flow = 0.0  # m3/h

        self.level_true = initial_level
        self.level_measured = initial_level

        self.alarms = AlarmState()

        # Alarm setpoints
        self._alarm_sp = {
            "lah": 80.0, "lahh": 95.0, "lal": 20.0, "lall": 5.0,
            "lahh_trip": 98.0, "lall_trip": 2.0,
        }
        # Deadband to prevent alarm chatter (1%)
        self._alarm_db = 1.0

    def step(self, commanded_pump_speed, commanded_valve_pos, dt):
        """Advance process by dt seconds."""
        # First-order lag on actuators
        alpha = dt / (self.time_constant + dt)
        self.actual_pump_speed += alpha * (commanded_pump_speed - self.actual_pump_speed)
        self.actual_valve_pos += alpha * (commanded_valve_pos - self.actual_valve_pos)

        # Compute flows
        self.inlet_flow = (self.actual_pump_speed / 100.0) * self.max_inlet_flow
        self.outlet_flow = (self.actual_valve_pos / 100.0) * self.max_outlet_flow

        # Mass balance (m3/h → litres/s → litres/dt)
        net_flow_lps = (self.inlet_flow - self.outlet_flow) * 1000.0 / 3600.0
        self.volume += net_flow_lps * dt
        self.volume = max(0.0, min(self.tank_capacity, self.volume))

        # Level
        self.level_true = (self.volume / self.tank_capacity) * 100.0
        noise = random.gauss(0, self.noise_stddev)
        self.level_measured = max(0.0, min(100.0, self.level_true + noise))

        # Alarms (with deadband)
        self._update_alarms()

    def _update_alarms(self):
        level = self.level_true
        sp = self._alarm_sp
        db = self._alarm_db

        self.alarms.lah = level >= sp["lah"] if not self.alarms.lah else level >= (sp["lah"] - db)
        self.alarms.lahh = level >= sp["lahh"] if not self.alarms.lahh else level >= (sp["lahh"] - db)
        self.alarms.lal = level <= sp["lal"] if not self.alarms.lal else level <= (sp["lal"] + db)
        self.alarms.lall = level <= sp["lall"] if not self.alarms.lall else level <= (sp["lall"] + db)

        # Trips latch — only set, never auto-clear
        if level >= sp["lahh_trip"]:
            self.alarms.lahh_trip = True
        if level <= sp["lall_trip"]:
            self.alarms.lall_trip = True

    def reset_trips(self):
        """Manual trip reset. Only clears if level is within safe band."""
        level = self.level_true
        sp = self._alarm_sp
        if self.alarms.lahh_trip and level < sp["lahh"]:
            self.alarms.lahh_trip = False
        if self.alarms.lall_trip and level > sp["lall"]:
            self.alarms.lall_trip = False

    @property
    def is_tripped(self):
        return self.alarms.lahh_trip or self.alarms.lall_trip
