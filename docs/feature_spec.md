# Feature spec: Drone Security Analyst Agent

Draft v1, Thu 10 Dec 2026. Written from Kristen's decisions in Block 1.

## User and value

**Primary user:** a security monitoring company (surveillance outfit) that watches a client's property with a docked drone, for example a warehouse yard or a gated compound. A homeowner mode is a later setting.

**Their problem:** an operator cannot watch hours of drone footage live, and most of what the drone sees is routine. Simple motion alarms fire constantly, so operators start ignoring them, and the one real incident gets missed.

**What the agent gives them:**

- A searchable record of everything the drone saw, by time, object, zone or vehicle.
- Alerts that arrive only when something needs a human, each one showing its evidence, a confidence level and a recommended action, so the operator can judge a false alarm in seconds instead of re-watching footage.
- Memory across the day: "blue Ford F150, 2nd entry today, first seen 09:05", not just "vehicle at gate".

## Key requirements

1. **Real-time, evidence-graded alerts.** An alert fires within seconds of the frame that triggers it. Every alert states what was observed (with frame IDs), what is inferred, a confidence level (high, moderate or low, by how many frames agree), and a recommended action.
2. **Context and memory across the whole feed.** The agent tracks each vehicle and person across frames, counts visits and dwell time, and judges new events against known entities (site manager's car, night guard, supply van), expected schedules and what a normal day looks like. A known entity at night is logged as info, not hidden.
3. **A frame-by-frame index.** Every frame, detection, entity and alert is stored with its timestamp and can be queried by time range, object type, zone, entity or free text, for example "show all truck events".

## Out of scope for the prototype

- Real video and real object detection: frames are simulated as text descriptions, as the brief allows.
- Live drone control: the agent recommends actions such as "return to dock" but does not send them.
- Multiple drones and sites: covered in the report's scaling section, not built.
