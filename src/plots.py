"""
Plotting module for AnchorFlow-AI.
Generates metrics charts comparing FCFS vs Agentic policies.
"""

from __future__ import annotations
import os
from pathlib import Path
from typing import List
import matplotlib.pyplot as plt
import numpy as np
from src.vessel import Vessel


def generate_comparison_plots(
    fcfs_vessels: List[Vessel],
    agentic_vessels: List[Vessel],
    output_path: Path
) -> None:
    """Creates a high-fidelity visual analysis comparing demurrage and delays."""
    # Ensure output directory exists
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # 1. Extract metrics
    fcfs_demurrage = sum(v.demurrage_cost_incurred for v in fcfs_vessels)
    agentic_demurrage = sum(v.demurrage_cost_incurred for v in agentic_vessels)
    
    # Filter for vessels that actually completed transit and got berthed
    fcfs_wait_times = [v.waiting_time for v in fcfs_vessels if v.transit_in_start is not None]
    agentic_wait_times = [v.waiting_time for v in agentic_vessels if v.transit_in_start is not None]
    
    avg_fcfs_wait = np.mean(fcfs_wait_times) if fcfs_wait_times else 0.0
    avg_agentic_wait = np.mean(agentic_wait_times) if agentic_wait_times else 0.0
    
    # 2. Setup figure style
    plt.style.use('seaborn-v0_8-darkgrid' if 'seaborn-v0_8-darkgrid' in plt.style.available else 'default')
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5.5))
    fig.suptitle("AnchorFlow-AI: Port Dispatch Policy Analysis", fontsize=15, fontweight='bold', color='#152535')
    
    # Colors
    color_fcfs = "#d95f02"  # Rust red/orange
    color_agentic = "#1b9e77"  # Professional forest green
    
    # Plot 1: Total Demurrage Costs
    categories = ['FCFS Baseline', 'Agentic Optimization']
    costs = [fcfs_demurrage, agentic_demurrage]
    
    bars1 = ax1.bar(categories, costs, color=[color_fcfs, color_agentic], width=0.5, edgecolor="#ffffff", linewidth=1.2)
    ax1.set_title("Total Demurrage Cost Incurred", fontsize=12, fontweight='semibold', pad=10)
    ax1.set_ylabel("Demurrage Cost ($ USD)", fontsize=11)
    
    # Add labels on top of bars
    for bar in bars1:
        height = bar.get_height()
        ax1.annotate(f"${height:,.2f}",
                    xy=(bar.get_x() + bar.get_width() / 2, height),
                    xytext=(0, 3),  # 3 points vertical offset
                    textcoords="offset points",
                    ha='center', va='bottom', fontsize=10, fontweight='bold')
                    
    # Plot 2: Average Waiting Times
    times = [avg_fcfs_wait, avg_agentic_wait]
    bars2 = ax2.bar(categories, times, color=[color_fcfs, color_agentic], width=0.5, edgecolor="#ffffff", linewidth=1.2)
    ax2.set_title("Average Anchorage Waiting Time", fontsize=12, fontweight='semibold', pad=10)
    ax2.set_ylabel("Hours", fontsize=11)
    
    # Add labels on top of bars
    for bar in bars2:
        height = bar.get_height()
        ax2.annotate(f"{height:.2f} hrs",
                    xy=(bar.get_x() + bar.get_width() / 2, height),
                    xytext=(0, 3),
                    textcoords="offset points",
                    ha='center', va='bottom', fontsize=10, fontweight='bold')

    plt.tight_layout()
    
    # Save the file
    if os.path.exists(output_path):
        os.remove(output_path)
    plt.savefig(output_path, dpi=150)
    plt.close()
