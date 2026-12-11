# ARGUS PANOPTES: Drone Security Analyst Agent

Named after the hundred-eyed watchman of Greek myth, who fell when every eye closed at once; rule R9 alerts on exactly that.

A prototype agent that watches a property through a docked drone. It reads the drone's
telemetry and video frames (simulated as text descriptions), recognises objects and activity,
remembers entities across the day, raises evidence-graded security and safety alerts, and
indexes every frame so it can be queried by time, object, zone or entity.

Built by Kristen Cyril for the FlytBase Agentic AI Engineer assignment, December 2026.

## Run it

```bash
pip install -r requirements.txt
streamlit run app.py
```

The frame index (`data/index.db`) is included. To rebuild everything from scratch:

```bash
python -m agent.generate_data      # simulate the 9 days and their ground truth
python -m agent.build_index        # run the agent over every day, write data/index.db
python -m agent.evaluate_alerts    # score alerts against ground truth
python -m pytest -q tests          # 69 checks
```

Optional: set `GEMINI_API_KEY` (and `GEMINI_MODEL`, default `gemini-4-hydrogen`) to enable the
LLM fallback for frames the rule parser can't understand, and LLM answers in "Ask the agent".

## How it works

`agent/simulator.py` → `perception.py` (rules + LLM fallback) → `tracker.py` (memory) →
`rules.py` (alerts R1–R9, config in `config/rules.yaml`) → `index.py` (SQLite) → `app.py` (dashboard)
and `qa.py` (questions answered from the index, citing frame IDs).
