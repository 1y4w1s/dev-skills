# RAG & Agent Evaluation Standards & CI Gates

> **Load when**: building golden eval datasets, configuring RAGAS/DeepEval/TruLens CI gates, or running Promptfoo/Garak red-teaming.
> **Do NOT load when**: debugging HNSW pre-filtering or static AST linter traps.

## 1. Golden Datasets & Outcome Grading
- **Start with 20-50 Real Tasks**: Seed golden datasets from production failures and bug trackers rather than waiting for hundreds of synthetic examples.
- **Positive + Negative Balance**: Test both when to retrieve/act and when to abstain/refuse to prevent over-triggering.
- **Grade Outcomes, Not Rigid Paths**: Assert final environment state or factual entailment rather than brittle tool-call ordering unless policy mandates a step.

## 2. Core Metrics & Indicative CI Thresholds
- **RAG Triad & Groundedness**: Faithfulness (supported claims / total claims >= 0.75), Answer Relevancy (>= 0.80), Context Precision (>= 0.70), and Context Recall.
- **Deterministic Gates First**: Prefer zero-variance deterministic graders (IDBasedContextPrecision, IDBasedContextRecall, Pydantic schema checks) in PR CI; isolate high-variance LLM-as-judge runs or use multi-judge juries.
- **Reliability vs. Capability (`pass@k` vs `pass^k`)**: Use `pass@k` (>=1 success in k trials) for coding/search tools and `pass^k` (all k trials succeed) for customer-facing agents.
- **Automated Red-Teaming**: Run Promptfoo (OWASP LLM/Agentic probes) or NVIDIA Garak on prompt/tool changes before production rollout.
