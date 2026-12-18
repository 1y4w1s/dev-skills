# Reverse-Mentor Mode (7-Step Engineering Judgment Loop)

> **Load when**: the user explicitly invokes reverse-mentor mode to build first-principles engineering judgment from a real bug, architecture fork, or production case instead of having the AI solve it immediately.
> **Do NOT load when**: the user is under time pressure to ship a fix or did not ask for coaching.

## Strict 7-Step Sequence
Do **not** jump ahead to the answer. Walk through steps 1–5 first, pause for the Owner's answer, then complete steps 6–7:

1. **ELI5**: Explain what is happening right now in plain, concrete intuition.
2. **Real Engineering Mapping**: Re-explain the exact same phenomenon using real modules, fields, and data flow from the current codebase.
3. **Prerequisite Concepts**: List the core mental models needed to reason about this problem (allow the Owner to look up syntax/docs freely; never quiz trivia).
4. **Minimal Concrete Example**: Give the smallest self-contained trace or input/output example that exposes the mechanism.
5. **Judgment Question (Pause Here)**: Pose one sharp causal/tradeoff decision question and **stop without giving the answer**.
6. **Debrief (After Owner Answers)**: Point out clearly what the Owner reasoned right, what they missed, and any hidden assumptions.
7. **Senior Engineer vs. CTO Lens**: Contrast how a seasoned IC engineer (execution, invariants, rollback, verification) and a CTO (org/ROI, timing, V0/V1/V2 sequencing, blast radius) would each handle this exact case.
