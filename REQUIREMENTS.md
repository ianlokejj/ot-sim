# OT Process Simulator for Cybersecurity Training

## Project Overview

An open-source OT process simulator that provides a realistic industrial control environment for cybersecurity training. Trainees interact with a simulated process through a web-based HMI while an instructor injects faults and cyber attack scenarios. The simulator exposes real OT protocols (OPC UA, Modbus TCP, MQTT) so that network-level attacks and defences can be practised.

The first process model is a water tank level control system. The platform is designed so that more complex processes (gas turbine, water treatment, compressor station) can be added later without changing the infrastructure.

## Goals

1. Provide a safe environment where OT security professionals can practise detecting and responding to cyber attacks on industrial processes
2. Expose real OT protocols on the network so trainees can use real tools (Wireshark, Nmap, UaExpert, MQTT Explorer)
3. Run entirely in Docker so anyone can spin it up on a laptop with `docker compose up`
4. Be extensible so new process models and attack scenarios can be added over time

## Non-Goals

- Physics-accurate process modelling (this is a behavioural simulator, not a Matlab/Simulink model)
- Real-time safety system simulation (SIS/ESD logic is modelled for training purposes only)
- Production use as an actual control system

---

## Architecture

```
+---------------------------------------------------------+
|                   Docker Compose                        |
|                                                         |
|  +--------------+   +--------------+                    |
|  |   Process    |   |  OPC UA      |                    |
|  |   Simulator  |-->|  Server      |<-- UaExpert        |
|  |   (Python)   |   |  (asyncua)   |    / clients       |
|  |              |   +--------------+                    |
|  |              |   +--------------+                    |
|  |              |-->|  Modbus TCP  |<-- Modbus           |
|  |              |   |  Server      |    scanners        |
|  |              |   +--------------+                    |
|  |              |   +--------------+                    |
|  |              |-->|  MQTT        |<-- MQTT             |
|  |              |   |  Broker      |    Explorer        |
|  +--------------+   +--------------+                    |
|         |                                               |
|         v                                               |
|  +--------------+   +--------------+                    |
|  |  Web HMI     |   |  Instructor  |                    |
|  |  (Operator)  |   |  Panel       |                    |
|  +--------------+   +--------------+                    |
+---------------------------------------------------------+
```

### Components

| Component | Technology | Purpose |
|---|---|---|
| Process Simulator | Python | Runs the process model at a fixed time step, updates all process variables |
| OPC UA Server | asyncua (Python) | Exposes process variables as OPC UA nodes. Supports browse, subscribe, read |
| Modbus TCP Server | pymodbus | Exposes process variables as Modbus registers |
| MQTT Publisher | paho-mqtt | Publishes process variables to topic hierarchy |
| MQTT Broker | Mosquitto | Message broker for MQTT clients |
| Web HMI | Web frontend (Flask + HTML/JS or Grafana) | Operator interface showing process schematic, trends, alarms |
| Instructor Panel | Web frontend (Flask + HTML/JS) | Fault/attack injection, scenario control, session management |

---

## Process Model: Water Tank Level Control

### Process Description

A single water tank with:
- An inlet pump that fills the tank (manipulated by the control system or manual operator command)
- An outlet valve that drains the tank (simulates process demand, configurable by instructor)
- A level transmitter that measures tank level (0-100%)
- A PID controller that maintains level at a setpoint by adjusting the inlet pump speed

### Process Variables

| Tag Name | Description | Unit | Range | Protocol Exposure |
|---|---|---|---|---|
| `LT-001` | Tank level (measured) | % | 0-100 | OPC UA, Modbus, MQTT |
| `LT-001.RAW` | Tank level (true/actual) | % | 0-100 | Instructor panel only |
| `LSP-001` | Level setpoint | % | 0-100 | OPC UA, Modbus, MQTT |
| `FV-001` | Inlet pump speed | % | 0-100 | OPC UA, Modbus, MQTT |
| `FV-002` | Outlet valve position | % | 0-100 | OPC UA, Modbus, MQTT |
| `FT-001` | Inlet flow rate | m3/h | 0-50 | OPC UA, Modbus, MQTT |
| `FT-002` | Outlet flow rate | m3/h | 0-50 | OPC UA, Modbus, MQTT |
| `PID-001.MODE` | Controller mode | enum | AUTO/MAN/CAS | OPC UA, Modbus, MQTT |
| `PID-001.KP` | Proportional gain | - | 0.1-10 | OPC UA |
| `PID-001.TI` | Integral time | s | 1-300 | OPC UA |
| `PID-001.TD` | Derivative time | s | 0-60 | OPC UA |

### Alarms

| Tag | Condition | Priority | Setpoint |
|---|---|---|---|
| `LAH-001` | Level high | Warning | 80% |
| `LAHH-001` | Level high-high | Critical | 95% |
| `LAL-001` | Level low | Warning | 20% |
| `LALL-001` | Level low-low | Critical | 5% |
| `LAHH-001.TRIP` | High-high trip | Safety | 98% (shuts inlet pump) |
| `LALL-001.TRIP` | Low-low trip | Safety | 2% (closes outlet valve) |

### Process Behaviour

- Tank capacity: 1000 litres
- Max inlet flow: 50 m3/h
- Max outlet flow: 50 m3/h
- Simulation time step: 100ms
- Level response: first-order with configurable time constant (default 30s)
- PID controller: standard ISA form, executes every 100ms
- Noise: configurable gaussian noise on level measurement (default +/-0.5%)

### Operating Modes

| Mode | Description |
|---|---|
| Normal | PID controls level to setpoint. Outlet valve position varies to simulate demand changes. |
| Manual | Operator directly controls pump speed. PID is disengaged. |
| Startup | Tank fills from empty to setpoint. PID takes over when level enters control band. |
| Shutdown | Pump stops, outlet valve closes, process drains to safe state. |
| Trip | Safety interlock activated. Pump stops, outlet closes. Requires manual reset. |

---

## Instructor Panel

### Fault Injection

The instructor can inject the following faults at any time during a session:

| Fault | What It Does | MITRE ATT&CK ICS |
|---|---|---|
| Sensor freeze | Level reading freezes at current value while actual level continues to change | T0832 - Manipulation of View |
| Sensor bias | Adds a fixed offset to the level reading (e.g. +10%) | T0832 - Manipulation of View |
| Sensor spoof | Replaces level reading with an instructor-defined value | T0832 - Manipulation of View |
| Setpoint change | Changes the level setpoint without operator action visible on HMI | T0836 - Modify Parameter |
| Controller override | Forces pump speed to a fixed value regardless of PID output | T0836 - Modify Parameter |
| Valve stuck | Outlet valve freezes at current position | T0881 - Service Stop |
| Data replay | Replays the last N seconds of sensor data on loop while actual process diverges | T0832 - Manipulation of View |
| HMI lockout | Locks the operator HMI (simulates ransomware). Instructor panel remains accessible. | T0880 - Loss of Safety |
| Network delay | Adds latency to OPC UA responses | T0804 - Block Reporting Message |
| Alarm suppression | Hides specific alarms from the operator HMI | T0878 - Alarm Suppression |

### Scenario Management

- Instructor can save and load pre-configured scenarios (combination of process state + scheduled faults)
- Scenarios have a description, learning objectives, and expected trainee response
- Session logging captures all operator actions, fault injections, and process variable history for debrief

### Example Scenarios

**Scenario 1: Sensor Manipulation**
The instructor freezes the level sensor at 50% while gradually opening the outlet valve. The tank drains but the HMI shows a steady 50%. The trainee must recognise the discrepancy (e.g. outlet flow increasing but level unchanged) and take manual control before the tank empties.

**Scenario 2: Setpoint Manipulation**
The instructor slowly ramps the level setpoint from 50% to 95% at 0.1%/second. The change is too gradual to trigger a rate-of-change alarm. The trainee must notice the tank approaching high-high level and investigate why.

**Scenario 3: Data Replay Attack**
The instructor captures 60 seconds of stable operation and replays it on loop. Meanwhile, the outlet valve opens fully. The HMI shows normal steady-state operation. The trainee must detect the attack by correlating readings across multiple sources (flow vs level, OPC UA vs MQTT) or by noticing that the data pattern is repeating.

**Scenario 4: Ransomware Lockout**
The HMI locks. The trainee must use alternative tools (direct OPC UA client, Modbus read, MQTT subscriber) to monitor the process and execute a safe shutdown by writing directly to the OPC UA server or Modbus registers.

---

## Web HMI Requirements

### Operator Display

- Process schematic showing tank, pump, valve, and piping with animated flow direction
- Live values for all process variables updating at 1-second intervals
- Trend display showing the last 10 minutes of level, setpoint, pump speed, and valve position
- Alarm banner showing active alarms with priority colour coding (yellow = warning, red = critical)
- Alarm list with acknowledge capability
- Controller faceplate: setpoint adjustment, mode switching (AUTO/MAN), manual output adjustment
- Pump and valve controls for manual operation

### No Authentication by Default

The HMI intentionally ships with no authentication. This is a training decision: trainees can discover this as a vulnerability. Authentication can be optionally enabled via configuration.

---

## Protocol Specifications

### OPC UA

- Endpoint: `opc.tcp://simulator:4840`
- Security: None (default), optionally Basic256Sha256 with certificate
- Node structure: `Objects/ProcessSimulator/WaterTank/{TagName}`
- Supports: Browse, Read, Write, Subscribe
- Publishing interval: 100ms

### Modbus TCP

- Port: 502
- Unit ID: 1
- Register map:

| Register | Type | Tag |
|---|---|---|
| 0-1 | Input Register (32-bit float) | LT-001 |
| 2-3 | Input Register (32-bit float) | FT-001 |
| 4-5 | Input Register (32-bit float) | FT-002 |
| 6-7 | Holding Register (32-bit float) | LSP-001 |
| 8-9 | Holding Register (32-bit float) | FV-001 |
| 10-11 | Holding Register (32-bit float) | FV-002 |
| 12 | Holding Register (uint16) | PID-001.MODE |

### MQTT

- Broker: `mqtt://simulator:1883`
- Topic structure: `ot-sim/watertank/{tag_name}`
- Publish interval: 1 second
- Payload: JSON `{"value": 50.2, "timestamp": "2026-04-20T10:00:00Z", "quality": "GOOD"}`
- QoS: 0 (best effort)

---

## Deployment

### Docker Compose Services

| Service | Image | Ports |
|---|---|---|
| simulator | Custom Python | - |
| opcua-server | Custom Python (asyncua) | 4840 |
| modbus-server | Custom Python (pymodbus) | 502 |
| mqtt-broker | eclipse-mosquitto | 1883 |
| web-hmi | Custom (Flask/nginx) | 8080 |
| instructor | Custom (Flask) | 8081 |

### Startup

```bash
git clone https://github.com/ianlokejj/ot-sim.git
cd ot-sim
docker compose up
```

- Operator HMI: http://localhost:8080
- Instructor Panel: http://localhost:8081
- OPC UA: opc.tcp://localhost:4840
- Modbus TCP: localhost:502
- MQTT: localhost:1883

### System Requirements

- Docker and Docker Compose
- 2GB RAM minimum
- Works on Linux, macOS, Windows (via Docker Desktop)
- No internet connection required after initial pull

---

## Phased Delivery

### Phase 1: Core Simulation
- Python process model (water tank + PID)
- OPC UA server exposing all tags
- Verify with UaExpert

### Phase 2: Protocol Layer
- Add Modbus TCP server
- Add MQTT publisher + Mosquitto broker
- Verify with Modbus poll tool and MQTT Explorer

### Phase 3: Web HMI
- Process schematic with live values
- Trend display
- Alarm banner
- Controller faceplate

### Phase 4: Instructor Panel
- Fault injection (sensor freeze, bias, spoof, setpoint change)
- Scenario save/load
- Session logging

### Phase 5: Packaging
- Docker Compose for all services
- README with quickstart
- Example scenarios with learning objectives

### Future: Additional Process Models
- Gas turbine startup/shutdown sequence
- Water treatment (chlorine dosing)
- Compressor station
- Boiler drum level (3-element control)

---

## Open Questions

1. **HMI technology choice.** Flask + custom HTML/JS gives full control. Grafana is faster to set up but harder to customise for process schematics. Node-RED dashboard is another option. Decision needed before Phase 3.
2. **Session recording format.** What format should session logs use for debrief? CSV, SQLite, or a time-series database like InfluxDB?
3. **Scoring/assessment.** Should the platform score trainee performance (time to detect, correct response)? Or is that left to the instructor?
4. **Multi-user.** Should multiple trainees be able to connect to the same simulation instance (e.g. one as operator, one as attacker)? Or is each instance single-user?
5. **Process model complexity.** The water tank model uses a first-order response. Should dead time, nonlinearity (e.g. square root flow characteristic), or valve hysteresis be included for realism?
