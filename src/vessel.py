"""
Vessel class representing cargo vessels in the port simulation.
Tracks physical specifications, state transitions, and demurrage metrics.
"""

from __future__ import annotations
from enum import Enum
from typing import Optional


class VesselState(Enum):
    ANCHORED = "Anchored"       # Waiting at anchorage
    TRANSIT_IN = "Transit In"   # Guiding into berth (requires Pilot + Tugs)
    BERTHED = "Berthed"         # Loading/Discharging cargo at assigned berth
    TRANSIT_OUT = "Transit Out" # Leaving berth (requires Pilot + Tugs)
    DEPARTED = "Departed"       # Out of port boundaries


class Vessel:
    def __init__(
        self,
        vessel_id: str,
        name: str,
        type_name: str,
        loa: float,
        draft: float,
        cargo_tonnage: float,
        demurrage_rate: float,
        arrival_time: float,
    ) -> None:
        self.vessel_id = vessel_id
        self.name = name
        self.type_name = type_name
        self.loa = loa
        self.draft = draft
        self.cargo_tonnage = cargo_tonnage
        self.demurrage_rate = demurrage_rate  # Cost per hour of delay ($)
        
        # State tracking
        self.state: VesselState = VesselState.ANCHORED
        self.assigned_berth_id: Optional[str] = None
        
        # Simulation timestamps
        self.arrival_time: float = arrival_time
        self.transit_in_start: Optional[float] = None
        self.berth_time: Optional[float] = None
        self.cargo_complete_time: Optional[float] = None
        self.transit_out_start: Optional[float] = None
        self.departure_time: Optional[float] = None
        
        # Performance metrics
        self.demurrage_cost_incurred: float = 0.0

    @property
    def turnaround_time(self) -> Optional[float]:
        """Total time spent in port (hours)."""
        if self.departure_time is not None:
            return self.departure_time - self.arrival_time
        return None

    @property
    def waiting_time(self) -> float:
        """Total time spent waiting at anchorage (hours)."""
        if self.transit_in_start is not None:
            return self.transit_in_start - self.arrival_time
        return 0.0

    def update_demurrage(self, current_time: float) -> float:
        """
        Calculate accumulated demurrage cost up to current_time.
        Demurrage accumulates while the vessel is waiting in anchorage or transit.
        Once berthed and operations begin, demurrage rules stop accumulating 
        (depending on Charterparty laytime terms, modelled here as waiting in anchorage/transit).
        """
        if self.state in (VesselState.ANCHORED, VesselState.TRANSIT_IN):
            duration = current_time - self.arrival_time
            self.demurrage_cost_incurred = duration * self.demurrage_rate
        elif self.transit_in_start is not None:
            # Demurrage is locked at the moment of berthing commencement
            duration = self.transit_in_start - self.arrival_time
            self.demurrage_cost_incurred = duration * self.demurrage_rate
        return self.demurrage_cost_incurred

    def __repr__(self) -> str:
        return (
            f"Vessel({self.vessel_id}, {self.type_name}, State={self.state.value}, "
            f"LOA={self.loa}m, Draft={self.draft}m, Cargo={self.cargo_tonnage}t, "
            f"Arrival={self.arrival_time:.1f}h)"
        )
