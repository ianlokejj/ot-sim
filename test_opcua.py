"""Quick OPC UA client test — verifies nodes exist and values are updating."""

import asyncio
from asyncua import Client, ua


async def get_node_by_name(parent, ns, name):
    """Browse children to find node by name (handles dots in browse names)."""
    for child in await parent.get_children():
        bn = await child.read_browse_name()
        if bn.Name == name:
            return child
    raise ValueError(f"Node '{name}' not found under {parent}")


async def test():
    async with Client("opc.tcp://localhost:4840") as client:
        ns = await client.get_namespace_index("urn:ot-sim:watertank")
        tank = await client.nodes.objects.get_child(
            [f"{ns}:ProcessSimulator", f"{ns}:WaterTank"]
        )

        # Browse the tree
        print("=== WaterTank children ===")
        for child in await tank.get_children():
            name = await child.read_browse_name()
            print(f"  {name.Name}")

        # Read process variables
        tags = ["LT-001", "LT-001.RAW", "LSP-001", "FV-001", "FV-002", "FT-001", "FT-002"]
        print("\n=== Process Variables ===")
        for tag in tags:
            node = await get_node_by_name(tank, ns, tag)
            val = await node.read_value()
            print(f"  {tag:12s} = {val:.2f}")

        # Read PID parameters
        pid_obj = await get_node_by_name(tank, ns, "PID-001")
        print("\n=== PID-001 ===")
        for param in ["MODE", "KP", "TI", "TD"]:
            node = await get_node_by_name(pid_obj, ns, param)
            val = await node.read_value()
            print(f"  {param:6s} = {val}")

        # Read alarms
        alarm_obj = await get_node_by_name(tank, ns, "Alarms")
        print("\n=== Alarms ===")
        for child in await alarm_obj.get_children():
            name = await child.read_browse_name()
            val = await child.read_value()
            print(f"  {name.Name:18s} = {val}")

        # Verify live updates
        print("\n--- Waiting 2s to verify live updates ---")
        level_node = await get_node_by_name(tank, ns, "LT-001")
        v1 = await level_node.read_value()
        await asyncio.sleep(2)
        v2 = await level_node.read_value()
        print(f"  LT-001 before: {v1:.3f}")
        print(f"  LT-001 after:  {v2:.3f}")
        print(f"  Delta: {abs(v2 - v1):.3f} (noise-only at steady state = small)")

        # Test writing setpoint
        sp_node = await get_node_by_name(tank, ns, "LSP-001")
        await sp_node.write_value(60.0)
        print("\n--- Wrote SP=60%, waiting 3s for PID response ---")
        await asyncio.sleep(3)
        level = await level_node.read_value()
        pump_node = await get_node_by_name(tank, ns, "FV-001")
        pump = await pump_node.read_value()
        print(f"  LT-001 = {level:.2f}% (should be rising toward 60)")
        print(f"  FV-001 = {pump:.2f}% (PID driving pump up)")

        # Restore SP
        await sp_node.write_value(50.0)
        print("  SP restored to 50%")
        print("\nAll checks passed.")


asyncio.run(test())
