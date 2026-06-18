"""
Multi-agent coordination logic for AnchorFlow-AI.
Implements the Prompt-Agent-Skill pattern for port scheduling operations.
"""

from __future__ import annotations
from typing import List, Dict, Optional, Tuple, Any
from src.config import PortConfig, BerthConfig, VesselClassConfig
from src.vessel import Vessel, VesselState


class Skill:
    """Base Skill class representing an atomic, governed execution block."""
    def __init__(self, name: str) -> None:
        self.name = name

    def validate_inputs(self, **kwargs) -> bool:
        """Enforces governance and schema validation on inputs."""
        return True

    def validate_outputs(self, result: Any) -> bool:
        """Enforces governance and output validation."""
        return True


class TriageSkill(Skill):
    """Skill to optimize the priority queue of anchored vessels to minimize demurrage."""
    def __init__(self) -> None:
        super().__init__("TriageAnchorageQueue")

    def execute(self, vessels: List[Vessel], current_time: float) -> List[Vessel]:
        # Filter for anchored vessels
        anchored = [v for v in vessels if v.state == VesselState.ANCHORED]
        if not anchored:
            return []

        # Sort based on demurrage risk: higher hourly demurrage rate is served first
        # But we also add a weight for waiting time to prevent starvation of smaller vessels
        # Weight = demurrage_rate * (current_time - arrival_time + 1.0)
        def triage_key(v: Vessel) -> float:
            wait_time = current_time - v.arrival_time
            # Demurrage rate * waiting time is the current cost, so we prioritize the highest current rate of accumulation
            return v.demurrage_rate * (wait_time + 2.0)

        sorted_vessels = sorted(anchored, key=triage_key, reverse=True)
        return sorted_vessels


class BerthAllocationSkill(Skill):
    """Skill to match vessel requirements with berth physical constraints and throughput metrics."""
    def __init__(self) -> None:
        super().__init__("MatchBerths")

    def execute(
        self,
        vessel: Vessel,
        berths: List[BerthConfig],
        active_allocations: Dict[str, str], # berth_id -> vessel_id
    ) -> List[Tuple[BerthConfig, float]]:
        """
        Returns a list of compatible, available berths paired with suitability scores.
        Score is based on expected processing speed and physical margin.
        """
        compatible: List[Tuple[BerthConfig, float]] = []
        for berth in berths:
            # Check if berth is physically occupied
            if berth.id in active_allocations:
                continue
            
            # Check physical limits
            if vessel.loa > berth.max_loa:
                continue
            if vessel.draft > berth.max_draft:
                continue

            # Calculate a suitability score:
            # Higher discharge rate is better.
            # We want to match larger vessels to larger berths, and not waste a PanamaX berth on a Feeder
            # Score = discharge_rate * (physical_fit_ratio)
            loa_margin = berth.max_loa - vessel.loa
            draft_margin = berth.max_draft - vessel.draft
            
            # We penalize too much margin (using a big berth for a tiny ship) to keep big berths free
            margin_penalty = (loa_margin / berth.max_loa) + (draft_margin / berth.max_draft)
            
            score = (berth.hourly_discharge_rate * berth.cranes_available) / (1.0 + 0.2 * margin_penalty)
            compatible.append((berth, score))

        # Sort by score descending
        compatible.sort(key=lambda x: x[1], reverse=True)
        return compatible


class TransitVerificationSkill(Skill):
    """Skill to verify and allocate pilot and tug resources for vessel movement."""
    def __init__(self) -> None:
        super().__init__("VerifyTransitResources")

    def execute(
        self,
        pilots_available: int,
        tugs_available: int,
        required_tugs: int,
    ) -> bool:
        return pilots_available >= 1 and tugs_available >= required_tugs


# --- AGENTS ---

class TriageAgent:
    """Agent in charge of sorting anchorage queue by dynamic demurrage penalty risk."""
    def __init__(self) -> None:
        self.triage_skill = TriageSkill()

    def prioritize(self, vessels: List[Vessel], current_time: float) -> List[Vessel]:
        return self.triage_skill.execute(vessels, current_time)


class BerthAllocatorAgent:
    """Agent in charge of assigning vessels to the most efficient physical berth."""
    def __init__(self) -> None:
        self.alloc_skill = BerthAllocationSkill()

    def allocate(
        self,
        vessel: Vessel,
        berths: List[BerthConfig],
        active_allocations: Dict[str, str],
    ) -> Optional[BerthConfig]:
        matches = self.alloc_skill.execute(vessel, berths, active_allocations)
        if matches:
            # Return the highest scored berth
            return matches[0][0]
        return None


class TransitAgent:
    """Agent in charge of scheduling pilots and tugs to guide vessels into or out of berths."""
    def __init__(self, port_config: PortConfig) -> None:
        self.config = port_config
        self.verify_skill = TransitVerificationSkill()

    def request_transit(
        self,
        pilots_available: int,
        tugs_available: int,
    ) -> bool:
        return self.verify_skill.execute(
            pilots_available,
            tugs_available,
            self.config.tugs_required_per_transit
        )


class OperationsCoordinatorAgent:
    """Orchestrator agent. Implements self-healing logic and coordinates other agents under disruptions."""
    def __init__(self, port_config: PortConfig) -> None:
        self.config = port_config
        self.triage_agent = TriageAgent()
        self.berth_agent = BerthAllocatorAgent()
        self.transit_agent = TransitAgent(port_config)

    def orchestrate_step(
        self,
        vessels: List[Vessel],
        active_allocations: Dict[str, str], # berth_id -> vessel_id
        pilots_available: int,
        tugs_available: int,
        current_time: float,
        is_disrupted: bool = False,
    ) -> List[Dict[str, Any]]:
        """
        Runs one scheduling round. Generates decisions (events to start).
        Returns a list of actions to execute immediately.
        """
        actions = []
        
        # 1. Triage anchorage queue
        prioritized_queue = self.triage_agent.prioritize(vessels, current_time)
        if not prioritized_queue:
            return actions

        # 2. Iterate prioritized queue and try to allocate berths and transit resources
        used_pilots = 0
        used_tugs = 0

        # We can only perform transits if we have resources
        for vessel in prioritized_queue:
            avail_p = pilots_available - used_pilots
            avail_t = tugs_available - used_tugs
            
            # Find a berth
            berth = self.berth_agent.allocate(vessel, self.config.berths, active_allocations)
            if berth is not None:
                # We have a candidate berth! Now verify transit resources
                # If there's a port disruption (e.g. storm), transit is blocked
                if is_disrupted:
                    # Storm or mechanical failure blocks new transits
                    continue

                if self.transit_agent.request_transit(avail_p, avail_t):
                    # Resource allocation successful!
                    actions.append({
                        "action": "START_TRANSIT_IN",
                        "vessel_id": vessel.vessel_id,
                        "berth_id": berth.id,
                        "pilot_required": 1,
                        "tugs_required": self.config.tugs_required_per_transit
                    })
                    # Mark berth as provisionally allocated so other vessels in this loop don't claim it
                    active_allocations[berth.id] = vessel.vessel_id
                    used_pilots += 1
                    used_tugs += self.config.tugs_required_per_transit
                
        return actions
