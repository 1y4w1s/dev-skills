# RAG Retrieval, Pre-Retrieval ACL & Embedding Versioning

> **Load when**: designing chunking, hybrid BM25+dense+rerank pipelines, multi-tenant vector ACL filtering, or embedding model upgrades.
> **Do NOT load when**: tuning agent loop iteration caps or writing RAGAS CI eval thresholds.

## 1. Hybrid Search, Contextual Retrieval & Late Chunking
- **Contextual Retrieval**: Prepend a 50-100 token LLM-generated situational header (doc title, section, entity) to each chunk before dense embedding and BM25 indexing (cuts top-20 retrieval failure rate up to 67% with reranking).
- **Late Chunking**: For long-context encoders (<= 8192 tokens), encode the full document before mean-pooling chunk boundaries when preserving cross-chunk anaphora (dense-only; pair with contextual headers for BM25).
- **Rank/Distribution Fusion**: Never alpha-blend raw cosine and unbounded BM25 scores. Default to Reciprocal Rank Fusion (RRF, k=60) or 3-sigma DBSF when calibrated on held-out queries.
- **Reranker Verification**: Benchmark cross-encoders (top-50..200 -> top-10..20) against tuned fusion on held-out queries before shipping; use ColBERT late interaction under tight CPU latency budgets.

## 2. Pre-Retrieval ACL & Tenant Filtering (Hard Security Invariant)
- **Restricted Context Must Never Touch the Prompt**: Never post-filter ANN top-k results. Enforce tenant_id and acl_principals inside vector index traversal.
- **Prevent HNSW Graph Disconnection**: Index tenant_id before ingestion (Filterable HNSW / is_tenant: true), enable exact full-scan fallback below threshold, or enable ACORN for multi-condition ACL filters.
- **No Shared Static Filters & No Sync Lag**: Never store default filters on shared/static class state (prevents cross-worker leaks); propagate source permission revocations via event-driven index updates rather than nightly batches.

## 3. Embedding Version Pinning & Blue-Green Migration
- **Never Mix Embedding Spaces**: Store embedding_model_id, model_version, dimensions, normalization, distance_metric, and chunk_content_hash on every vector. Never swap models or Matryoshka dimensions in place.
- **4-Step Blue-Green Swap**: (1) Pin reads to v1; (2) Provision parallel v2 collection/named-vector slot; (3) Dual-write new docs + backfill v2 skipping unchanged chunk_content_hash; (4) Validate v2 recall/nDCG on golden queries, flip read alias atomically, then drop v1.
