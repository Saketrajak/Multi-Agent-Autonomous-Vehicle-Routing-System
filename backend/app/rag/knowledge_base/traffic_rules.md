# Autonomous Mobility Traffic Rules & Safety SOPs (SIH 2026 - SIH26037)

## Rule 1: Emergency Vehicle Right-of-Way (MVA Section 194E)
All autonomous vehicles must immediately yield right-of-way when an emergency vehicle (ambulance, fire tender, police) approaches within 160 pixels or broadcasts a V2V emergency alert. Vehicles must decelerate to <= 15 km/h or pull to the outer lane until the emergency corridor clears.

## Rule 2: Time-To-Collision (TTC) & Safe Braking Distance
Minimum acceptable Time-To-Collision (TTC) is 2.2 seconds under dry conditions (friction >= 0.80). In rain or wet pavement (friction < 0.65), minimum TTC increases to 3.2 seconds and maximum cruise speed is capped at 50 km/h. In fog (visibility < 1500 meters), speed is capped at 40 km/h.

## Rule 3: Pedestrian Crosswalk Priority (IRC:103-2012)
When a pedestrian is detected within 120 pixels of a marked crosswalk or moving across an active lane, the Path Planner and Safety Coordinator must enforce a full stop (0 km/h) until the crosswalk is clear.

## Rule 4: Four-Way Intersection Deadlock & V2V Coordination
At unsignalized four-way intersections, vehicles arriving simultaneously must negotiate via the Fleet & V2V Coordinator. Priority order: (1) Emergency vehicles, (2) Vehicles already inside the intersection box, (3) Vehicle on the right / higher arterial priority.

## Rule 5: Highway Merge Protocol
Merging vehicles from an on-ramp must match main-corridor speed within +/- 10 km/h and verify a minimum longitudinal gap of 90 pixels before lane-change execution. Express-lane cooperative AVs should modulate speed by -10 km/h if a safe merge gap is unavailable.

## Rule 6: Hallucination & Sensor-Dropout Fail-Safe
If an LLM-proposed trajectory contains out-of-bounds coordinates, discontinuous jumps (> 160 px), or conflicts with a detected obstacle, the Safety Coordinator vetoes the plan and falls back to deterministic A* rerouting or an immediate controlled stop.
