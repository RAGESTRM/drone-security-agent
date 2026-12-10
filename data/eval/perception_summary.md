# Perception results (Block 3, Thu 10 Dec 2026)

Object-level precision and recall against answer labels. "Tuned" means the parser was
changed after seeing that data, so its score there is not an honest measure.

| Test set | Who wrote the wording | Parser | Precision | Recall | Honest? |
| --- | --- | --- | --- | --- | --- |
| Incident day (1,144 frames) | same author as parser | rules | 1.00 | 1.00 | no, tuned |
| 7 normal days (~8,000 frames) | same author | rules | 1.00 | 1.00 | partly |
| Held-out day (1,151 frames) | same author, frozen before parser | rules | 1.00 | 1.00 | partly (shared vocabulary) |
| Stress round 1 (53 lines) | Gemini, operator English | rules v1 | 1.00 | 0.79 | yes |
| Stress round 1 | Gemini | rules v2 | 1.00 | 1.00 | no, tuned on round 1 |
| Stress round 2 (53 lines) | Gemini, Hinglish WhatsApp | rules v2 | 0.95 | 0.53 | yes |
| Stress round 2 | Gemini | rules v2 + Gemini fallback (31 lines escalated) | 0.97 | 0.84 | yes |

On round 2 the LLM got all 13 objects in the escalated lines right and invented nothing in the
18 escalated empty lines. All 6 remaining misses were lines the rules partly understood
(one car found, a second missed), which were not escalated. Fix: escalate when a clause shows
more colours or known models than detections. With that fix 36 of 53 round-2 lines escalate,
including all 5 two-car lines. The effect on recall is NOT measured (it would need a round 3).

Cost: on all 9 simulated days (~10,300 frames) the hybrid parser escalates 0 frames, so the
deployed app makes no LLM calls for perception on its own data.
