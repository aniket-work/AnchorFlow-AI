#!/usr/bin/env python3
"""
CLI tool for running the AnchorFlow-AI simulation.
Runs FCFS and Agentic scheduling models and compares performance.
"""

from __future__ import annotations
import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from rich.console import Console
from rich.table import Table
from src.config import PortConfig
from src.simulation import generate_vessel_schedule, PortSimulator
from src.plots import generate_comparison_plots


def main() -> int:
    parser = argparse.ArgumentParser(description="AnchorFlow-AI: Port Queue & Berth Scheduling Simulator")
    parser.add_argument("--seed", type=int, default=42, help="Random seed for arrival generation")
    parser.add_argument("--hours", type=float, default=72.0, help="Simulation duration in hours")
    args = parser.parse_args()

    console = Console()
    console.print("[bold blue]=======================================================[/bold blue]")
    console.print("[bold white]   AnchorFlow-AI — Port Congestion Optimizer PoC[/bold white]")
    console.print("[bold blue]=======================================================[/bold blue]")
    console.print(f"[*] Initializing simulation for seed={args.seed}, duration={args.hours} hours...")

    # Load config and override hours
    config = PortConfig()
    config.simulation_hours = args.hours

    # Generate schedules (identical sequence for fair comparison)
    vessel_schedule = generate_vessel_schedule(config, seed=args.seed)
    console.print(f"[*] Generated [green]{len(vessel_schedule)}[/green] vessel arrivals based on Poisson distribution.")

    # 1. Run FCFS baseline simulation
    console.print("[*] Running FCFS baseline dispatch simulator...")
    sim_fcfs = PortSimulator(config, mode="fcfs")
    fcfs_vessels = sim_fcfs.run(vessel_schedule, seed=args.seed)

    # 2. Run Agentic simulation
    console.print("[*] Running Agentic multi-agent dispatch optimizer...")
    sim_agentic = PortSimulator(config, mode="agentic")
    agentic_vessels = sim_agentic.run(vessel_schedule, seed=args.seed)

    # 3. Compile statistics
    # Let's count vessels that actually started transit inbound (served or in progress)
    fcfs_served = sum(1 for v in fcfs_vessels if v.transit_in_start is not None)
    agentic_served = sum(1 for v in agentic_vessels if v.transit_in_start is not None)

    fcfs_total_demurrage = sum(v.demurrage_cost_incurred for v in fcfs_vessels)
    agentic_total_demurrage = sum(v.demurrage_cost_incurred for v in agentic_vessels)
    demurrage_savings = fcfs_total_demurrage - agentic_total_demurrage
    savings_pct = (demurrage_savings / fcfs_total_demurrage * 100) if fcfs_total_demurrage > 0 else 0.0

    fcfs_wait_times = [v.waiting_time for v in fcfs_vessels if v.transit_in_start is not None]
    agentic_wait_times = [v.waiting_time for v in agentic_vessels if v.transit_in_start is not None]

    avg_fcfs_wait = sum(fcfs_wait_times) / len(fcfs_wait_times) if fcfs_wait_times else 0.0
    avg_agentic_wait = sum(agentic_wait_times) / len(agentic_wait_times) if agentic_wait_times else 0.0
    max_fcfs_wait = max(fcfs_wait_times) if fcfs_wait_times else 0.0
    max_agentic_wait = max(agentic_wait_times) if agentic_wait_times else 0.0

    # 4. Print results table
    table = Table(title="Simulation Run Summary Comparison", title_style="bold magenta")
    table.add_column("Metric", style="cyan", no_wrap=True)
    table.add_column("FCFS Baseline", style="red", justify="right")
    table.add_column("Agentic Optimizer", style="green", justify="right")
    table.add_column("Improvement", style="yellow", justify="right")

    table.add_row(
        "Vessels Serviced / Scheduled",
        f"{fcfs_served} / {len(vessel_schedule)}",
        f"{agentic_served} / {len(vessel_schedule)}",
        f"{agentic_served - fcfs_served:+} ships"
    )
    table.add_row(
        "Avg Waiting Time (hrs)",
        f"{avg_fcfs_wait:.2f}",
        f"{avg_agentic_wait:.2f}",
        f"{avg_fcfs_wait - avg_agentic_wait:.2f} hrs ({(avg_fcfs_wait - avg_agentic_wait)/avg_fcfs_wait*100 if avg_fcfs_wait > 0 else 0:.1f}%)"
    )
    table.add_row(
        "Max Waiting Time (hrs)",
        f"{max_fcfs_wait:.2f}",
        f"{max_agentic_wait:.2f}",
        f"{max_fcfs_wait - max_agentic_wait:.2f} hrs"
    )
    table.add_row(
        "Total Demurrage Incurred ($)",
        f"${fcfs_total_demurrage:,.2f}",
        f"${agentic_total_demurrage:,.2f}",
        f"${demurrage_savings:,.2f} ({savings_pct:.1f}%)"
    )

    console.print()
    console.print(table)
    console.print()

    # 5. Generate and save plots
    out_img = ROOT / "images" / "performance_comparison.png"
    console.print(f"[*] Generating performance comparison charts at [blue]{out_img}[/blue]...")
    generate_comparison_plots(fcfs_vessels, agentic_vessels, out_img)
    console.print("[SUCCESS] Charts generated successfully.")

    return 0


if __name__ == "__main__":
    sys.exit(main())
