#!/usr/bin/env python3
import math
from dataclasses import dataclass
from typing import List

# --- Configuration ---
REINFORCEMENT_FACTOR = 1.5
MAX_STRENGTH = 365.0  # Max half-life in days
ARCHIVE_THRESHOLD = 0.2
DELETE_THRESHOLD = 0.05

@dataclass
class Memory:
    name: str
    importance: float  # I
    strength: float    # S (Half-life in days)
    last_accessed: float = 0.0 # Day
    
    def retention(self, current_time: float) -> float:
        """Calculate current retention score R(t) = I * e^(-dt/S)"""
        dt = current_time - self.last_accessed
        if dt < 0: return self.importance # Should not happen in causal simulation
        return self.importance * math.exp(-dt / self.strength)

    def access(self, current_time: float):
        """Reinforce memory: update time and increase strength"""
        self.last_accessed = current_time
        self.strength = min(self.strength * REINFORCEMENT_FACTOR, MAX_STRENGTH)
        print(f"  [ACCESS] '{self.name}' accessed at Day {current_time}. New Strength: {self.strength:.2f} days")

def simulate():
    print(f"=== Memory Forgetting Simulation (Ebbinghaus Model) ===")
    print(f"Formula: R = I * exp(-dt / S)")
    print(f"Reinforcement: S_new = S_old * {REINFORCEMENT_FACTOR}")
    print(f"Thresholds: Archive < {ARCHIVE_THRESHOLD}, Delete < {DELETE_THRESHOLD}\n")

    # Initial State
    memories: List[Memory] = [
        Memory(name="A (Trivia)", importance=0.2, strength=1.0),  # Low I, Low S
        Memory(name="B (Work)",   importance=0.6, strength=3.0),  # Med I, Med S
        Memory(name="C (Core)",   importance=0.9, strength=7.0),  # High I, High S
    ]

    # Simulation Schedule: (Day, Action)
    # Action: None or list of names to access
    schedule = {
        1: ["B (Work)"],       # Review work next day
        3: ["B (Work)"],       # Review work again
        7: [],                 # One week check
        14: ["C (Core)"],      # Review core after 2 weeks
        30: [],                # One month check
    }

    days = sorted(schedule.keys())
    current_day = 0.0
    
    # Print Header
    print(f"{'Day':<5} | {'Name':<12} | {'Imp (I)':<7} | {'Str (S)':<7} | {'Ret (R)':<7} | {'Status'}")
    print("-" * 65)

    # Initial status
    for m in memories:
        print(f"{0:<5} | {m.name:<12} | {m.importance:<7.2f} | {m.strength:<7.2f} | {m.importance:<7.2f} | New")

    for day in range(1, 31):
        # Check status at start of day
        if day in schedule:
            print("-" * 65)
            for m in memories:
                r = m.retention(day)
                status = "Active"
                if r < DELETE_THRESHOLD: status = "DELETED"
                elif r < ARCHIVE_THRESHOLD: status = "Archived"
                
                print(f"{day:<5} | {m.name:<12} | {m.importance:<7.2f} | {m.strength:<7.2f} | {r:<7.3f} | {status}")

            # Perform accesses
            access_list = schedule.get(day, [])
            for name in access_list:
                for m in memories:
                    if m.name == name:
                        m.access(day)

if __name__ == "__main__":
    simulate()
