"""OPC UA server and simulation loop for the water tank process."""

import asyncio
import logging

from asyncua import Server, ua

from .process import WaterTankProcess
from .pid import PIDController

log = logging.getLogger("ot-sim")

MODE_AUTO = 0
MODE_MAN = 1
MODE_CAS = 2

DT = 0.1  # 100ms simulation timestep


async def create_opcua_nodes(server):
    """Create the OPC UA address space: Objects/ProcessSimulator/WaterTank/..."""
    idx = await server.register_namespace("urn:ot-sim:watertank")
    objects = server.nodes.objects

    sim_obj = await objects.add_object(idx, "ProcessSimulator")
    tank = await sim_obj.add_object(idx, "WaterTank")

    nodes = {}

    # Process variables
    pv_defs = [
        ("LT-001",     50.0,  False),
        ("LT-001.RAW", 50.0,  False),
        ("LSP-001",    50.0,  True),
        ("FV-001",     30.0,  True),
        ("FV-002",     30.0,  True),
        ("FT-001",      0.0,  False),
        ("FT-002",      0.0,  False),
    ]
    for tag, init_val, writable in pv_defs:
        node = await tank.add_variable(idx, tag, float(init_val), ua.VariantType.Double)
        if writable:
            await node.set_writable()
        nodes[tag] = node

    # PID block
    pid_obj = await tank.add_object(idx, "PID-001")
    pid_defs = [
        ("MODE", 0,    ua.VariantType.UInt16, True),
        ("KP",   2.0,  ua.VariantType.Double, True),
        ("TI",   30.0, ua.VariantType.Double, True),
        ("TD",   0.0,  ua.VariantType.Double, True),
    ]
    for tag, init_val, vtype, writable in pid_defs:
        key = f"PID-001.{tag}"
        node = await pid_obj.add_variable(idx, tag, init_val, vtype)
        if writable:
            await node.set_writable()
        nodes[key] = node

    # Alarms
    alarm_obj = await tank.add_object(idx, "Alarms")
    alarm_tags = [
        "LAH-001", "LAHH-001", "LAL-001", "LALL-001",
        "LAHH-001.TRIP", "LALL-001.TRIP",
    ]
    for tag in alarm_tags:
        node = await alarm_obj.add_variable(idx, tag, False, ua.VariantType.Boolean)
        nodes[tag] = node

    # Trip reset (writable boolean)
    trip_reset = await alarm_obj.add_variable(idx, "TRIP.RESET", False, ua.VariantType.Boolean)
    await trip_reset.set_writable()
    nodes["TRIP.RESET"] = trip_reset

    return nodes


async def run():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

    # Initialise process and PID
    process = WaterTankProcess(initial_level=50.0, initial_valve_pos=30.0)
    pid = PIDController(kp=2.0, ti=30.0, td=0.0)
    pid.initialize(output=30.0, pv=50.0)  # bumpless start matching valve pos

    # Initialise OPC UA server
    server = Server()
    await server.init()
    server.set_endpoint("opc.tcp://0.0.0.0:4840")
    server.set_server_name("OT Process Simulator")

    nodes = await create_opcua_nodes(server)

    log.info("Starting OPC UA server on opc.tcp://0.0.0.0:4840")
    prev_mode = MODE_AUTO

    async with server:
        log.info("Server running. Connect with UaExpert at opc.tcp://localhost:4840")
        log.info("Process: tank at 50%%, SP=50%%, valve=30%%, PID AUTO")

        while True:
            cycle_start = asyncio.get_event_loop().time()

            # --- Read writable nodes ---
            setpoint = await nodes["LSP-001"].read_value()
            mode = await nodes["PID-001.MODE"].read_value()
            valve_pos = await nodes["FV-002"].read_value()
            manual_pump = await nodes["FV-001"].read_value()
            trip_reset = await nodes["TRIP.RESET"].read_value()

            # Sync PID tuning parameters
            pid.kp = await nodes["PID-001.KP"].read_value()
            pid.ti = await nodes["PID-001.TI"].read_value()
            pid.td = await nodes["PID-001.TD"].read_value()

            # Clamp inputs
            setpoint = max(0.0, min(100.0, float(setpoint)))
            valve_pos = max(0.0, min(100.0, float(valve_pos)))
            manual_pump = max(0.0, min(100.0, float(manual_pump)))
            mode = int(mode)

            # --- Trip reset ---
            if trip_reset:
                process.reset_trips()
                await nodes["TRIP.RESET"].write_value(False, ua.VariantType.Boolean)
                if not process.is_tripped:
                    log.info("Trips reset successfully")
                else:
                    log.warning("Trip reset denied — level still in trip zone")

            # --- Mode transition (bumpless transfer) ---
            if mode != prev_mode:
                if mode == MODE_AUTO:
                    pid.initialize(output=process.actual_pump_speed, pv=process.level_measured)
                    log.info("Mode → AUTO (bumpless transfer at %.1f%%)", process.actual_pump_speed)
                elif mode == MODE_MAN:
                    log.info("Mode → MANUAL")
                prev_mode = mode

            # --- Determine pump speed ---
            if process.is_tripped:
                pump_speed = 0.0 if process.alarms.lahh_trip else process.actual_pump_speed
                if process.alarms.lall_trip:
                    valve_pos = 0.0
            else:
                if mode == MODE_AUTO or mode == MODE_CAS:
                    pump_speed = pid.compute(setpoint, process.level_measured, DT)
                else:
                    pump_speed = manual_pump

            # --- Step process ---
            process.step(pump_speed, valve_pos, DT)

            # --- Write outputs to OPC UA ---
            await nodes["LT-001"].write_value(process.level_measured, ua.VariantType.Double)
            await nodes["LT-001.RAW"].write_value(process.level_true, ua.VariantType.Double)
            await nodes["FT-001"].write_value(process.inlet_flow, ua.VariantType.Double)
            await nodes["FT-002"].write_value(process.outlet_flow, ua.VariantType.Double)

            # Write PID output / actual pump speed back so clients see current value
            if mode == MODE_AUTO or mode == MODE_CAS:
                await nodes["FV-001"].write_value(pump_speed, ua.VariantType.Double)

            # Alarms
            await nodes["LAH-001"].write_value(process.alarms.lah, ua.VariantType.Boolean)
            await nodes["LAHH-001"].write_value(process.alarms.lahh, ua.VariantType.Boolean)
            await nodes["LAL-001"].write_value(process.alarms.lal, ua.VariantType.Boolean)
            await nodes["LALL-001"].write_value(process.alarms.lall, ua.VariantType.Boolean)
            await nodes["LAHH-001.TRIP"].write_value(process.alarms.lahh_trip, ua.VariantType.Boolean)
            await nodes["LALL-001.TRIP"].write_value(process.alarms.lall_trip, ua.VariantType.Boolean)

            # --- Maintain cycle time ---
            elapsed = asyncio.get_event_loop().time() - cycle_start
            sleep_time = max(0, DT - elapsed)
            await asyncio.sleep(sleep_time)
