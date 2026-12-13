# Weather Physics, Sensor-Dropout & V2V Coordination SOPs (SIH 2026)

## SOP 1: Wet Road & Fog Braking Distance Scaling
Braking distance scales inversely with tire-road friction coefficient (mu): d = v*t_react + v^2 / (2 * mu * g). Under dry asphalt (mu = 0.85), a vehicle at 50 km/h requires ~18.6 meters to stop. In rain (mu = 0.55), stopping distance increases by 1.55x to ~28.8 meters, requiring earlier deceleration and wider following gaps.

## SOP 2: Sensor Dropout & Degraded Perception Fail-Safe
If LiDAR or camera telemetry degrades (sensor_range_m < 70m or packet loss), the Perception Agent flags sensor_degraded=True. The Safety Coordinator immediately caps vehicle speed at 20 km/h and relies on V2V beacons and OSRM map corridors until sensor health recovers.

## SOP 3: Cross-Model LLM Verification & Timeout Recovery
When Gemini proposes a tactical maneuver for a high-risk event (TTC < 3.0s or emergency yield), the Safety Coordinator cross-checks with Groq (independent secondary LLM). If either LLM times out or hallucinates out-of-bounds waypoints, the system recovers deterministically via OSRM + TTC braking.
