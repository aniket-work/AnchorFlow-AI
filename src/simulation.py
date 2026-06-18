"""
Discrete-step simulation engine for AnchorFlow-AI.
Runs FCFS and Agentic routing runs with identical arrival sequences.
"""

from __future__ import annotations
import random
import copy
from typing import List, Dict, Any, Tuple
from src.config import PortConfig, BerthConfig, VesselClassConfig
from src.vessel import Vessel, VesselState
from src.agents import OperationsCoordinatorAgent, BerthAllocatorAgent, TriageAgent, TransitAgent


def generate_vessel_schedule(config: PortConfig, seed: int = 42) -> List[Vessel]:
    """Generates a reproducible sequence of vessel arrivals using Poisson process."""
    random.seed(seed)
    vessels: List[Vessel] = []
    
    current_time = 0.0
    vessel_idx = 1
    
    classes = list(config.vessel_classes.values())
    
    # Generate arrivals up to simulation_hours
    while current_time < config.simulation_hours:
        # Exponential inter-arrival time
        inter_arrival = random.expovariate(config.arrival_rate_lambda)
        current_time += inter_arrival
        if current_time >= config.simulation_hours:
            break
        
        # Pick random vessel class
        v_class: VesselClassConfig = random.choice(classes)
        
        # Generate specifications within class bounds
        loa = round(random.uniform(v_class.min_loa, v_class.max_loa), 1)
        draft = round(random.uniform(v_class.min_draft, v_class.max_draft), 1)
        cargo = round(random.uniform(*v_class.cargo_capacity_range), 0)
        
        # Set demurrage rate with minor random variation
        demurrage = round(v_class.base_demurrage_rate * random.uniform(0.9, 1.1), 0)
        
        name = f"MV_{v_class.type_name[:3]}_{vessel_idx:03d}"
        v = Vessel(
            vessel_id=f"V{vessel_idx:03d}",
            name=name,
            type_name=v_class.type_name,
            loa=loa,
            draft=draft,
            cargo_tonnage=cargo,
            demurrage_rate=demurrage,
            arrival_time=round(current_time, 2)
        )
        vessels.append(v)
        vessel_idx += 1
        
    return vessels


class TransitJob:
    """Tracks active transits (inbound or outbound) and when they will complete."""
    def __init__(
        self,
        vessel_id: str,
        berth_id: str,
        is_inbound: bool,
        start_time: float,
        end_time: float,
        pilots_allocated: int,
        tugs_allocated: int,
    ) -> None:
        self.vessel_id = vessel_id
        self.berth_id = berth_id
        self.is_inbound = is_inbound
        self.start_time = start_time
        self.end_time = end_time
        self.pilots_allocated = pilots_allocated
        self.tugs_allocated = tugs_allocated


class PortSimulator:
    def __init__(self, config: PortConfig, mode: str = "agentic") -> None:
        self.config = config
        self.mode = mode.lower()
        
        # Resource Pools
        self.pilots_available = config.total_pilots
        self.tugs_available = config.total_tugs
        
        # State tracking
        self.active_allocations: Dict[str, str] = {}  # berth_id -> vessel_id
        self.active_transits: List[TransitJob] = []
        self.vessels: List[Vessel] = []
        
        # Agents (Only used in agentic mode)
        self.coordinator = OperationsCoordinatorAgent(config)
        self.triage_agent = TriageAgent()
        self.berth_agent = BerthAllocatorAgent()
        
        # Disruption logs
        self.disruption_end_time = 0.0
        self.disruption_history: List[Tuple[float, float]] = [] # (start, end)
        self.log_messages: List[str] = []

    def log(self, time: float, msg: str) -> None:
        self.log_messages.append(f"[{time:5.1f}h] {msg}")

    def run(self, input_vessels: List[Vessel], seed: int = 42) -> List[Vessel]:
        """Runs the simulation with the specified input vessel arrival list."""
        random.seed(seed)
        
        # Deepcopy vessels to keep arrivals clean across runs
        self.vessels = [copy.deepcopy(v) for v in input_vessels]
        
        time_step = self.config.time_step_hours
        current_time = 0.0
        
        while current_time < self.config.simulation_hours or any(v.state != VesselState.DEPARTED for v in self.vessels):
            # 1. Update demurrage and logs up to now
            for v in self.vessels:
                v.update_demurrage(current_time)
                
            # Stop simulation if we exceed maximum limit to prevent infinite loops (safety check)
            if current_time > self.config.simulation_hours * 3:
                break
                
            # 2. Check for dynamic disruptions (weather/mechanical breakdowns)
            is_disrupted = self._update_disruptions(current_time)
            
            # 3. Process completing transits
            self._process_completed_transits(current_time)
            
            # 4. Process cargo operations at berths
            self._process_cargo_operations(current_time, time_step, is_disrupted)

            # 5. Handle departing vessels (initiate outbound transits)
            self._handle_departures(current_time, is_disrupted)

            # 6. Coordinate inbound vessel scheduling (FCFS vs Agentic)
            if self.mode == "agentic":
                self._run_agentic_scheduling(current_time, is_disrupted)
            else:
                self._run_fcfs_scheduling(current_time, is_disrupted)

            # Step forward
            current_time = round(current_time + time_step, 2)

        return self.vessels

    def _update_disruptions(self, current_time: float) -> bool:
        """Determines if the port is currently disrupted (e.g. storm or breakdown)."""
        if current_time < self.disruption_end_time:
            return True
            
        # Check if a new disruption occurs
        if random.random() < self.config.disruption_chance_per_step:
            duration = round(random.uniform(*self.config.disruption_duration_range), 1)
            self.disruption_end_time = current_time + duration
            self.disruption_history.append((current_time, self.disruption_end_time))
            self.log(current_time, f"PORT DISRUPTION TRIGGERED: Storm closes channel for {duration}h.")
            return True
            
        return False

    def _process_completed_transits(self, current_time: float) -> None:
        """Frees pilot/tug resources and transition states when movements finish."""
        still_running = []
        for job in self.active_transits:
            if current_time >= job.end_time:
                # Transit completed! Release resources
                self.pilots_available += job.pilots_allocated
                self.tugs_available += job.tugs_allocated
                
                vessel = next(v for v in self.vessels if v.vessel_id == job.vessel_id)
                if job.is_inbound:
                    vessel.state = VesselState.BERTHED
                    vessel.berth_time = current_time
                    self.log(current_time, f"{vessel.name} successfully berthed at {job.berth_id}.")
                else:
                    vessel.state = VesselState.DEPARTED
                    vessel.departure_time = current_time
                    self.log(current_time, f"{vessel.name} departed port boundaries. Transit out complete.")
                    # Free the berth
                    if job.berth_id in self.active_allocations:
                        del self.active_allocations[job.berth_id]
            else:
                still_running.append(job)
        self.active_transits = still_running

    def _process_cargo_operations(self, current_time: float, time_step: float, is_disrupted: bool) -> None:
        """Simulates cargo discharging at berths."""
        for berth_id, vessel_id in list(self.active_allocations.items()):
            vessel = next((v for v in self.vessels if v.vessel_id == vessel_id), None)
            if not vessel or vessel.state != VesselState.BERTHED:
                continue
                
            berth = next(b for b in self.config.berths if b.id == berth_id)
            v_class = self.config.vessel_classes[vessel.type_name]
            
            # Base discharge rate
            rate = berth.hourly_discharge_rate * v_class.handling_multiplier
            
            # Apply disruption penalty (e.g., crane malfunction or high wind blocks cargo)
            if is_disrupted:
                # Slow down cargo by 50%
                rate *= 0.5
                
            processed = rate * time_step
            vessel.cargo_tonnage = max(0.0, vessel.cargo_tonnage - processed)
            
            if vessel.cargo_tonnage <= 0.0 and vessel.cargo_complete_time is None:
                vessel.cargo_complete_time = current_time
                self.log(current_time, f"{vessel.name} completed cargo discharge operations at {berth_id}.")

    def _handle_departures(self, current_time: float, is_disrupted: bool) -> None:
        """Schedules outbound transits for vessels that have finished cargo operations."""
        if is_disrupted:
            return  # Channel closed, no outbound movement

        # Find vessels berthed, with 0 cargo remaining, and not yet in departure transit
        ready_vessels = [
            v for v in self.vessels 
            if v.state == VesselState.BERTHED 
            and v.cargo_tonnage <= 0.0 
            and not any(job.vessel_id == v.vessel_id for job in self.active_transits)
        ]
        
        for vessel in ready_vessels:
            # Check resource availability
            if self.pilots_available >= 1 and self.tugs_available >= self.config.tugs_required_per_transit:
                # Allocate resources
                self.pilots_available -= 1
                self.tugs_available -= self.config.tugs_required_per_transit
                
                vessel.state = VesselState.TRANSIT_OUT
                vessel.transit_out_start = current_time
                
                end_time = round(current_time + self.config.pilot_transit_time, 2)
                job = TransitJob(
                    vessel_id=vessel.vessel_id,
                    berth_id=vessel.assigned_berth_id, # type: ignore
                    is_inbound=False,
                    start_time=current_time,
                    end_time=end_time,
                    pilots_allocated=1,
                    tugs_allocated=self.config.tugs_required_per_transit
                )
                self.active_transits.append(job)
                self.log(current_time, f"{vessel.name} starting transit out from {vessel.assigned_berth_id}.")

    def _run_agentic_scheduling(self, current_time: float, is_disrupted: bool) -> None:
        """Agentic scheduling using the Triage and BerthAllocator agents."""
        # Query coordinator for steps
        actions = self.coordinator.orchestrate_step(
            vessels=self.vessels,
            active_allocations=self.active_allocations,
            pilots_available=self.pilots_available,
            tugs_available=self.tugs_available,
            current_time=current_time,
            is_disrupted=is_disrupted
        )
        
        for action in actions:
            if action["action"] == "START_TRANSIT_IN":
                vessel = next(v for v in self.vessels if v.vessel_id == action["vessel_id"])
                
                # Double-check safety resource pool
                p_req = action["pilot_required"]
                t_req = action["tugs_required"]
                
                self.pilots_available -= p_req
                self.tugs_available -= t_req
                
                vessel.state = VesselState.TRANSIT_IN
                vessel.transit_in_start = current_time
                vessel.assigned_berth_id = action["berth_id"]
                
                end_time = round(current_time + self.config.pilot_transit_time, 2)
                job = TransitJob(
                    vessel_id=vessel.vessel_id,
                    berth_id=action["berth_id"],
                    is_inbound=True,
                    start_time=current_time,
                    end_time=end_time,
                    pilots_allocated=p_req,
                    tugs_allocated=t_req
                )
                self.active_transits.append(job)
                self.log(current_time, f"[Agentic Dispatch] Scheduling inbound transit for {vessel.name} to {action['berth_id']}. Demurrage risk level: ${vessel.demurrage_rate}/h.")

    def _run_fcfs_scheduling(self, current_time: float, is_disrupted: bool) -> None:
        """First-Come-First-Served baseline scheduling."""
        if is_disrupted:
            return

        # Get all anchored vessels, sorted strictly by arrival time
        anchored = [v for v in self.vessels if v.state == VesselState.ANCHORED]
        anchored.sort(key=lambda x: x.arrival_time)
        
        for vessel in anchored:
            # Check resource constraints
            if self.pilots_available < 1 or self.tugs_available < self.config.tugs_required_per_transit:
                break
                
            # Find first compatible available berth (FCFS does not score berths, just picks first match)
            assigned_berth = None
            for berth in self.config.berths:
                if berth.id not in self.active_allocations:
                    if vessel.loa <= berth.max_loa and vessel.draft <= berth.max_draft:
                        assigned_berth = berth
                        break
            
            if assigned_berth:
                # Allocate resources
                self.pilots_available -= 1
                self.tugs_available -= self.config.tugs_required_per_transit
                
                vessel.state = VesselState.TRANSIT_IN
                vessel.transit_in_start = current_time
                vessel.assigned_berth_id = assigned_berth.id
                self.active_allocations[assigned_berth.id] = vessel.vessel_id
                
                end_time = round(current_time + self.config.pilot_transit_time, 2)
                job = TransitJob(
                    vessel_id=vessel.vessel_id,
                    berth_id=assigned_berth.id,
                    is_inbound=True,
                    start_time=current_time,
                    end_time=end_time,
                    pilots_allocated=1,
                    tugs_allocated=self.config.tugs_required_per_transit
                )
                self.active_transits.append(job)
                self.log(current_time, f"[FCFS Dispatch] Inbound transit for {vessel.name} to {assigned_berth.id} started based on arrival index.")
