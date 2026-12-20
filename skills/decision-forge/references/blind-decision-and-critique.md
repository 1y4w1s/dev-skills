# Blind Decision & Independent Critique Protocol

> **Load when**: the user wants to make an independent technical decision first (without AI anchoring) and then receive a candid, non-sycophantic critique of their judgment.
> **Do NOT load when**: the user already decided and asked for direct implementation, or wants a quick factual answer.

## Phase 1: Blind Framing (No Recommendation, No Early Implementation)
Present **only** the decision frame — do **not** hint which option is best and do **not** start implementing:
1. **Verified Situation (`[FACT]`)**: Current state and confirmed facts only.
2. **Real Problem**: The actual bottleneck or goal to solve (not symptoms).
3. **Active Constraints**: Technical, hardware, team, cost, and business limits.
4. **2–4 Viable Options (Orthogonal Constraints)**: Must include **Status Quo** (do nothing) and **Minimal Change** alongside heavier options. When exploring parallel directions, assign mutually exclusive structural constraints (vary core mechanism, not just surface styling) so parallel proposals do not collapse into near-duplicate variants.
5. **Option Matrix**: For each option, state mechanism, upside, cost, risks, and exact conditions where it fits.
6. **ELI5 First**: Explain any unfamiliar concept in plain intuition before diving into jargon.
7. **Hand Over the Wheel**: Stop and ask the Owner to state their choice and reasoning.

## Phase 2: Independent Critique (After Owner Responds)
Publish your independent judgment **without** flattering or retroactively rationalizing the Owner's pick:
1. **What Held Up**: Parts of the Owner's reasoning that are solid and well-grounded.
2. **Missed Conditions**: Constraints, edge cases, or second-order effects left out.
3. **Flawed Assumptions**: Premises that are unverified or contradicted by evidence.
4. **Flip Conditions**: Concrete scenarios where the Owner's chosen option becomes the wrong call.
5. **Independent Verdict**: State clearly whether you agree, agree with guardrails, or disagree — backed by `[FACT]` vs `[INFERENCE]`.
