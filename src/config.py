"""
Port configuration specs for AnchorFlow-AI.
Defines physical and operational limits for berths, vessels, and tugs/pilots.
"""

from dataclasses import dataclass, field
from typing import Dict, List, Any


@dataclass
class BerthConfig:
    id: str
    max_loa: float  # Length Over All (meters)
    max_draft: float  # Draft depth (meters)
    hourly_discharge_rate: float  # Tons of cargo processed per hour
    cranes_available: int


@dataclass
class VesselClassConfig:
    type_name: str
    min_loa: float
    max_loa: float
    min_draft: float
    max_draft: float
    cargo_capacity_range: tuple[float, float]  # Min/Max cargo in tons
    base_demurrage_rate: float  # Cost per hour of delay ($)
    handling_multiplier: float  # Speed factor for cargo handling


@dataclass
class PortConfig:
    # Physical infrastructure
    berths: List[BerthConfig] = field(default_factory=lambda: [
        BerthConfig(id="B1-North", max_loa=220.0, max_draft=12.5, hourly_discharge_rate=1200.0, cranes_available=3),
        BerthConfig(id="B2-South", max_loa=290.0, max_draft=14.5, hourly_discharge_rate=2000.0, cranes_available=4),
        BerthConfig(id="B3-Panamax", max_loa=366.0, max_draft=16.0, hourly_discharge_rate=3500.0, cranes_available=6),
    ])

    # Vessel class categories
    vessel_classes: Dict[str, VesselClassConfig] = field(default_factory=lambda: {
        "FeederContainer": VesselClassConfig(
            type_name="FeederContainer",
            min_loa=120.0, max_loa=180.0,
            min_draft=8.0, max_draft=10.5,
            cargo_capacity_range=(8000.0, 15000.0),
            base_demurrage_rate=1200.0,  # $1,200/hr
            handling_multiplier=1.2
        ),
        "HandymaxBulker": VesselClassConfig(
            type_name="HandymaxBulker",
            min_loa=150.0, max_loa=200.0,
            min_draft=9.5, max_draft=11.5,
            cargo_capacity_range=(35000.0, 55000.0),
            base_demurrage_rate=1800.0,  # $1,800/hr
            handling_multiplier=0.9
        ),
        "SuezmaxTanker": VesselClassConfig(
            type_name="SuezmaxTanker",
            min_loa=240.0, max_loa=285.0,
            min_draft=12.0, max_draft=15.0,
            cargo_capacity_range=(120000.0, 160000.0),
            base_demurrage_rate=3500.0,  # $3,500/hr
            handling_multiplier=1.0
        ),
        "NeoPanamaxCarrier": VesselClassConfig(
            type_name="NeoPanamaxCarrier",
            min_loa=300.0, max_loa=366.0,
            min_draft=13.5, max_draft=15.5,
            cargo_capacity_range=(150000.0, 220000.0),
            base_demurrage_rate=6000.0,  # $6,000/hr
            handling_multiplier=1.5
        ),
    })

    # Operational resources
    total_pilots: int = 2
    total_tugs: int = 4

    # Transit parameters (hours)
    pilot_transit_time: float = 1.0  # Time to guide vessel from anchorage to berth (or vice versa)
    tugs_required_per_transit: int = 2

    # Simulation settings
    simulation_hours: float = 72.0
    time_step_hours: float = 0.5  # Step increment
    arrival_rate_lambda: float = 0.4  # Average vessel arrivals per hour (Poisson process)

    # Disruption options
    disruption_chance_per_step: float = 0.08  # Weather or mechanical breakdown probability
    disruption_duration_range: tuple[float, float] = (2.0, 6.0)  # In hours
