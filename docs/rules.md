---
doc_type: reference
status: active
source_files:
  - locales/en.json
  - locales/zh-CN.json
---

# Rule Reference & SARIF Anchors

Auto-generated canonical reference for all declared `dev-skills` gate rules.

| Rule ID | Description |
|---|---|
| <a id="ai_call_missing_max_tokens"></a>`AI_CALL_MISSING_MAX_TOKENS` | LLM create() call is missing max_tokens / max_completion_tokens / max_output_tokens |
| <a id="ai_call_missing_timeout"></a>`AI_CALL_MISSING_TIMEOUT` | LLM SDK client or call is missing an explicit timeout= |
| <a id="ai_decode_error"></a>`AI_DECODE_ERROR` | AI/RAG source file is not valid UTF-8 or has a Python syntax error |
| <a id="ai_prompt_fstring_injection"></a>`AI_PROMPT_FSTRING_INJECTION` | Never interpolate untrusted variables into system= or PromptTemplate via f-strings/concat |
| <a id="ai_prompt_user_injection_delim"></a>`AI_PROMPT_USER_INJECTION_DELIM` | Unescaped user input interpolated into delimiter-structured prompt template |
| <a id="ai_raw_json_loads_llm"></a>`AI_RAW_JSON_LOADS_LLM` | Avoid raw json.loads()/JSON.parse() on LLM output without try/except or schema validation |
| <a id="ai_unbounded_agent_loop"></a>`AI_UNBOUNDED_AGENT_LOOP` | Avoid while True LLM loops without an explicit break or return exit |
| <a id="ai_unpinned_ai_sdk_dep"></a>`AI_UNPINNED_AI_SDK_DEP` | Pin AI SDK dependencies with an upper bound (<) or exact version rather than open >= |
| <a id="ai_vector_missing_filter"></a>`AI_VECTOR_MISSING_FILTER` | Multi-tenant vector DB query is missing filter=/query_filter=/where=/namespace= |
| <a id="be_auth_dev_bypass"></a>`BE_AUTH_DEV_BYPASS` | Avoid unauthenticated dev auth-bypass branches (ALL_SCOPES) or disabling TLS verification (NODE_TLS_REJECT_UNAUTHORIZED=0) in production code |
| <a id="be_bare_or_silent_except"></a>`BE_BARE_OR_SILENT_EXCEPT` | Avoid bare except: or silent broad exception swallowing (pass/return None/[]/{}); handle specific errors or propagate |
| <a id="be_batch_unisolated_loop"></a>`BE_BATCH_UNISOLATED_LOOP` | Worker/batch loop executes async I/O without per-item try/catch isolation |
| <a id="be_commented_dead_code"></a>`BE_COMMENTED_DEAD_CODE` | Remove large commented-out dead code blocks (>=5 lines); rely on git history instead |
| <a id="be_foreach_async"></a>`BE_FOREACH_ASYNC` | Avoid Array.forEach(async ...); callbacks are unawaited and drop errors/backpressure — use for..of or bounded Promise.all |
| <a id="be_go_unhandled_err_or_goroutine"></a>`BE_GO_UNHANDLED_ERR_OR_GOROUTINE` | Avoid default http.Get/Post/Head (no timeout) or unbounded go func() inside loops |
| <a id="be_hardcoded_secret_fallback"></a>`BE_HARDCODED_SECRET_FALLBACK` | Never provide a non-empty hardcoded fallback for secret/token/password env vars; fail fast at startup if missing |
| <a id="be_high_complexity_or_deep_nesting"></a>`BE_HIGH_COMPLEXITY_OR_DEEP_NESTING` | Function exceeds readability budget (>80 lines, >4 nesting, or >6 params); simplify flow or extract cohesive helpers |
| <a id="be_http_missing_timeout"></a>`BE_HTTP_MISSING_TIMEOUT` | Outbound HTTP call is missing an explicit timeout argument; hung upstreams exhaust pools and workers |
| <a id="be_jsonb_stringify_equality"></a>`BE_JSONB_STRINGIFY_EQUALITY` | JSON.stringify equality fails on JSONB key-order normalization; use deep equality |
| <a id="be_mutable_default_arg"></a>`BE_MUTABLE_DEFAULT_ARG` | Avoid mutable default arguments ([]/{}/set()) in function definitions to prevent cross-request state leaks |
| <a id="be_n_plus_one_loop_io"></a>`BE_N_PLUS_ONE_LOOP_IO` | Avoid outbound HTTP calls inside loops (N+1 I/O); batch or fetch concurrently outside the loop |
| <a id="be_prod_localhost_or_loopback"></a>`BE_PROD_LOCALHOST_OR_LOOPBACK` | Production code must not use hardcoded localhost/127.0.0.1/0.0.0.0 env fallbacks or OAuth redirect URIs |
| <a id="be_prod_mock_or_fixture_import"></a>`BE_PROD_MOCK_OR_FIXTURE_IMPORT` | Production code must not import test/mock/fixture/seed modules or fake-data libraries |
| <a id="be_prod_test_mode_branch"></a>`BE_PROD_TEST_MODE_BRANCH` | Avoid TESTING/TEST_MODE branches in production code; inject test seams at boundaries instead |
| <a id="be_quota_error_conflation"></a>`BE_QUOTA_ERROR_CONFLATION` | Upstream quota/balance error mapped directly to user balance without channel/provider distinction |
| <a id="be_raw_error_leak"></a>`BE_RAW_ERROR_LEAK` | Raw internal error message or stack trace leaked in HTTP response |
| <a id="be_rust_unwrap_in_prod"></a>`BE_RUST_UNWRAP_IN_PROD` | Avoid .unwrap()/.expect() in non-test Rust code; propagate errors with ? or match |
| <a id="be_silent_exception_fallback"></a>`BE_SILENT_EXCEPTION_FALLBACK` | Do not silently swallow documented Raises: or network/DB/auth exceptions by returning constant/empty fallback literals |
| <a id="be_subprocess_no_timeout"></a>`BE_SUBPROCESS_NO_TIMEOUT` | Subprocess invocation missing timeout; hung child process can stall worker |
| <a id="be_subprocess_shell_true"></a>`BE_SUBPROCESS_SHELL_TRUE` | Avoid subprocess(..., shell=True); pass an argument list to prevent shell injection |
| <a id="be_unclosed_resource_or_leak"></a>`BE_UNCLOSED_RESOURCE_OR_LEAK` | Use with/async with for files/clients/sessions and keep references to asyncio.create_task() handles |
| <a id="broken_link"></a>`BROKEN_LINK` | Relative Markdown link or local image target does not exist |
| <a id="broken_source_file"></a>`BROKEN_SOURCE_FILE` | Referenced path in source_files does not exist |
| <a id="chronicle_log"></a>`CHRONICLE_LOG` | Chronicle/diary-style narrative found in current-state document |
| <a id="contract_api_path_mismatch"></a>`CONTRACT_API_PATH_MISMATCH` | Frontend API request path has no matching backend route definition |
| <a id="contract_arch_boundary_violation"></a>`CONTRACT_ARCH_BOUNDARY_VIOLATION` | Cross-layer import violates .dev-skills-arch.json boundary rule |
| <a id="contract_decode_error"></a>`CONTRACT_DECODE_ERROR` | Contract scan target file is not valid UTF-8 and could not be decoded |
| <a id="contract_env_undeclared"></a>`CONTRACT_ENV_UNDECLARED` | Environment variable read in code is missing from .env.example / .env.template / wrangler.toml |
| <a id="contract_schema_field_drift"></a>`CONTRACT_SCHEMA_FIELD_DRIFT` | OpenAPI schema required field or primitive type mismatches frontend TypeScript definition |
| <a id="db_create_index_not_concurrent"></a>`DB_CREATE_INDEX_NOT_CONCURRENT` | Use CREATE INDEX CONCURRENTLY on existing tables to avoid blocking production writes |
| <a id="db_ddl_missing_lock_timeout"></a>`DB_DDL_MISSING_LOCK_TIMEOUT` | Set session lock_timeout before ALTER TABLE or PARTITION OF to prevent DDL lock queuing outages |
| <a id="db_decode_error"></a>`DB_DECODE_ERROR` | SQL file is not valid UTF-8 and could not be decoded |
| <a id="db_destructive_ddl"></a>`DB_DESTRUCTIVE_DDL` | Avoid destructive DROP TABLE/COLUMN or TRUNCATE in migrations; use expand-contract after zero readers remain |
| <a id="db_float_money_column"></a>`DB_FLOAT_MONEY_COLUMN` | Never use FLOAT/REAL/DOUBLE for monetary or balance columns; use integer minor units or NUMERIC |
| <a id="db_global_idempotency_key"></a>`DB_GLOBAL_IDEMPOTENCY_KEY` | Idempotency key UNIQUE constraint lacks tenant/user scope; scope it with user_id/tenant_id |
| <a id="db_migration_param_query"></a>`DB_MIGRATION_PARAM_QUERY` | Migration SQL mixes DDL with parameterized DML/query placeholders (:param or $N); keep queries out of migration scripts |
| <a id="db_not_null_without_default"></a>`DB_NOT_NULL_WITHOUT_DEFAULT` | Avoid ALTER TABLE ... ADD COLUMN NOT NULL without DEFAULT or NOT VALID; backfill first |
| <a id="db_nullable_unique"></a>`DB_NULLABLE_UNIQUE` | Postgres UNIQUE constraint/index includes nullable column(s) without NULLS NOT DISTINCT or WHERE ... IS NOT NULL, allowing duplicate NULL rows |
| <a id="db_select_star"></a>`DB_SELECT_STAR` | Avoid SELECT * in production queries/views; enumerate columns explicitly |
| <a id="db_unsafe_dml_no_where"></a>`DB_UNSAFE_DML_NO_WHERE` | DELETE or UPDATE without a WHERE clause risks wiping or corrupting the entire table |
| <a id="db_unsafe_rls_or_drop_all"></a>`DB_UNSAFE_RLS_OR_DROP_ALL` | PII/user tables require ENABLE ROW LEVEL SECURITY without permissive USING (true), and drop_all() requires explicit test-DB guards |
| <a id="doc_broken_symbol_ref"></a>`DOC_BROKEN_SYMBOL_REF` | Backticked symbol() reference in active doc was not found in declared source_files; update doc or source_files |
| <a id="doc_decode_error"></a>`DOC_DECODE_ERROR` | Document is not valid UTF-8 and could not be decoded |
| <a id="doc_profile_missing"></a>`DOC_PROFILE_MISSING` | PRD/ADR document is missing a required structural section/marker |
| <a id="frontmatter_missing"></a>`FRONTMATTER_MISSING` | Leaf doc missing required metadata (doc_type, status, source_files) |
| <a id="index_missing"></a>`INDEX_MISSING` | Missing master index docs/INDEX.md |
| <a id="index_too_long"></a>`INDEX_TOO_LONG` | Master index exceeds line budget; move prose into leaf docs |
| <a id="invalid_doc_type"></a>`INVALID_DOC_TYPE` | doc_type is not in the allowed set |
| <a id="invalid_status"></a>`INVALID_STATUS` | status is not in the allowed set (draft/proposed/accepted/active/deprecated/superseded) |
| <a id="orphan_doc"></a>`ORPHAN_DOC` | Document is not linked from docs/INDEX.md |
| <a id="placeholder_left"></a>`PLACEHOLDER_LEFT` | Unresolved placeholder found in document |
| <a id="rel_changelog_invalid_format"></a>`REL_CHANGELOG_INVALID_FORMAT` | CHANGELOG.md must follow Keep a Changelog with bare SemVer headings and standard subsections |
| <a id="rel_compose_mutable_image"></a>`REL_COMPOSE_MUTABLE_IMAGE` | Pin docker-compose image tags to an explicit version or @sha256 digest (never :latest or untagged) |
| <a id="rel_decode_error"></a>`REL_DECODE_ERROR` | Release/infra target file is not valid UTF-8 or has a Python syntax error |
| <a id="rel_docker_latest_or_untagged"></a>`REL_DOCKER_LATEST_OR_UNTAGGED` | Pin Dockerfile FROM base images to an explicit version tag or @sha256 digest (never :latest or untagged) |
| <a id="rel_docker_shell_cmd_entrypoint"></a>`REL_DOCKER_SHELL_CMD_ENTRYPOINT` | Use JSON exec form for Dockerfile CMD/ENTRYPOINT so PID 1 receives SIGTERM directly |
| <a id="rel_gha_shallow_or_missing_token"></a>`REL_GHA_SHALLOW_OR_MISSING_TOKEN` | Release workflow must use fetch-depth: 0 on checkout and declare id-token/contents: write permissions |
| <a id="rel_hardcoded_ready_ok"></a>`REL_HARDCODED_READY_OK` | /ready or /readyz probe must verify real dependencies rather than returning a hardcoded ok |
| <a id="rel_k8s_missing_readiness"></a>`REL_K8S_MISSING_READINESS` | Kubernetes workload manifest is missing readinessProbe: for container traffic gating |
| <a id="rel_lockfile_out_of_sync"></a>`REL_LOCKFILE_OUT_OF_SYNC` | CI workflow uses frozen/ci install without the matching lockfile in repo root |
| <a id="sec_agent_config_leak"></a>`SEC_AGENT_CONFIG_LEAK` | Never commit .claude/settings.local.json or agent local approval caches that can embed plaintext secrets |
| <a id="sec_agent_weak_allowlist"></a>`SEC_AGENT_WEAK_ALLOWLIST` | Avoid blocklist-only authorization (not in DENY_LIST), wildcard allowlists ('*'), or unanchored .startswith()/.endswith() boundary checks; enforce explicit allowlists and canonical boundary matching |
| <a id="sec_ai_autonomous_config_write"></a>`SEC_AI_AUTONOMOUS_CONFIG_WRITE` | Block autonomous writes to .vscode/.cursor/.claude/.github/workflows and disable autoApprove: true |
| <a id="sec_app_bola_missing_authz"></a>`SEC_APP_BOLA_MISSING_AUTHZ` | Object-ID route handler is missing an explicit authentication, ownership, or tenant authorization check |
| <a id="sec_app_crypto_jwt_cors"></a>`SEC_APP_CRYPTO_JWT_CORS` | Use CSPRNG secrets, constant-time compare_digest, verified JWT signatures (no alg=none), and never combine CORS * with credentials |
| <a id="sec_app_injection_sql_or_cmd"></a>`SEC_APP_INJECTION_SQL_OR_CMD` | Use parameterized SQL queries and argument-list process calls; avoid f-string/concat SQL and shell=True/os.system/exec |
| <a id="sec_app_path_traversal_or_extract"></a>`SEC_APP_PATH_TRAVERSAL_OR_EXTRACT` | Use resolve().is_relative_to() or separator-terminated prefix checks, and never call extractall() without filter/member validation |
| <a id="sec_app_ssrf_redirect_or_unvalidated"></a>`SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED` | Outbound HTTP requests must disable auto-redirects (allow_redirects=False) and validate resolved IPs against private/metadata CIDRs |
| <a id="sec_app_unsafe_deser_or_eval"></a>`SEC_APP_UNSAFE_DESER_OR_EVAL` | Avoid pickle/marshal, yaml.load() without SafeLoader, and dynamic eval()/exec()/new Function() |
| <a id="sec_client_bundle_secret"></a>`SEC_CLIENT_BUNDLE_SECRET` | Client-exposed env prefix (VITE_/NEXT_PUBLIC_/PUBLIC_) or bundler define embeds secret in client bundle |
| <a id="sec_decode_error"></a>`SEC_DECODE_ERROR` | Security scan target file is not valid UTF-8 and could not be decoded |
| <a id="sec_docker_copy_no_ignore"></a>`SEC_DOCKER_COPY_NO_IGNORE` | Dockerfile COPY/ADD . without .dockerignore (or missing .env/.git) risks baking secrets and git history into image |
| <a id="sec_gha_broad_permissions"></a>`SEC_GHA_BROAD_PERMISSIONS` | Workflow is missing explicit minimal permissions: or uses permissions: write-all |
| <a id="sec_gha_exfil_or_pipe_sh"></a>`SEC_GHA_EXFIL_OR_PIPE_SH` | Avoid curl/wget pipe-to-shell or outbound credential exfiltration to bare IPs |
| <a id="sec_gha_pr_target_checkout"></a>`SEC_GHA_PR_TARGET_CHECKOUT` | pull_request_target workflow must not check out untrusted PR head refs |
| <a id="sec_gha_script_injection"></a>`SEC_GHA_SCRIPT_INJECTION` | Never interpolate ${{ github.event.* }} / inputs.* directly in run:; pass via env: and double-quote |
| <a id="sec_gha_unpinned_action"></a>`SEC_GHA_UNPINNED_ACTION` | External GitHub Actions uses: must be pinned to a full 40-char commit SHA (or @sha256: digest), never mutable tags or branches |
| <a id="sec_gha_unsafe_env_write"></a>`SEC_GHA_UNSAFE_ENV_WRITE` | Never append unquoted variables or ${{ ... }} directly to $GITHUB_ENV / $GITHUB_PATH; use random heredoc delimiters |
| <a id="sec_mcp_unpinned_or_plaintext_secret"></a>`SEC_MCP_UNPINNED_OR_PLAINTEXT_SECRET` | Pin npx/uvx package versions and never store plaintext secrets/tokens in MCP config |
| <a id="sec_mcp_unsafe_bind_or_open"></a>`SEC_MCP_UNSAFE_BIND_OR_OPEN` | Avoid unauthenticated 0.0.0.0 bind or passing untrusted OAuth/metadata URLs to webbrowser.open() |
| <a id="sec_secret_literal"></a>`SEC_SECRET_LITERAL` | Hardcoded secret, API key, or bearer token literal detected |
| <a id="sec_skill_injection_or_exfil"></a>`SEC_SKILL_INJECTION_OR_EXFIL` | Skill markdown contains prompt injection, hidden control characters, pipe-to-shell, or credential exfiltration |
| <a id="sec_sup_npm_unsafe_install"></a>`SEC_SUP_NPM_UNSAFE_INSTALL` | Use npm ci/install --ignore-scripts in CI and avoid shell/network payloads in package.json lifecycle hooks |
| <a id="sec_sup_py_index_or_pth"></a>`SEC_SUP_PY_INDEX_OR_PTH` | Avoid pip --extra-index-url (dependency confusion), executable .pth files, and suspicious setup.py cmdclass hooks |
| <a id="test_conditional_assert"></a>`TEST_CONDITIONAL_ASSERT` | Avoid assertions inside except/catch blocks without pytest.raises() or expect.assertions() |
| <a id="test_decode_error"></a>`TEST_DECODE_ERROR` | Test file is not valid UTF-8 or has a Python syntax error |
| <a id="test_no_assertion"></a>`TEST_NO_ASSERTION` | Test function has no assertion (assert, expect, pytest.raises, or assert_* helper) |
| <a id="test_overmocked_core"></a>`TEST_OVERMOCKED_CORE` | Test stacks >=3 internal mocks/patches; test real boundaries or behavior instead |
| <a id="test_process_exit"></a>`TEST_PROCESS_EXIT` | Never call os._exit(), sys.exit(), or process.exit() inside test functions |
| <a id="test_real_env_leak"></a>`TEST_REAL_ENV_LEAK` | Tests must not touch real HOME (~/) or unmocked external HTTP URLs |
| <a id="test_sleep_wait"></a>`TEST_SLEEP_WAIT` | Avoid time.sleep() / asyncio.sleep() / page.waitForTimeout() in tests; use event/signal sync |
| <a id="test_trivial_assert"></a>`TEST_TRIVIAL_ASSERT` | Avoid vacuous/tautological assertions (assert True, assert x == x, expect(true).toBe(true)) |
| <a id="test_unreasoned_skip"></a>`TEST_UNREASONED_SKIP` | Skipped/focused/xfail tests require an explicit reason (ban bare skip/only/.only) |
| <a id="ui_dangerous_html_sink"></a>`UI_DANGEROUS_HTML_SINK` | Unsanitized HTML sink (dangerouslySetInnerHTML / v-html / .innerHTML); sanitize with DOMPurify first |
| <a id="ui_danger_autofocus"></a>`UI_DANGER_AUTOFOCUS` | Never put autofocus on destructive/danger buttons; focus Cancel or the confirmation input by default |
| <a id="ui_decode_error"></a>`UI_DECODE_ERROR` | UI file is not valid UTF-8 and could not be decoded |
| <a id="ui_div_click_no_semantics"></a>`UI_DIV_CLICK_NO_SEMANTICS` | Avoid click handlers on bare <div>/<span> without role and tabindex; prefer native <button> |
| <a id="ui_external_css_import"></a>`UI_EXTERNAL_CSS_IMPORT` | External CSS @import loads third-party stylesheet at runtime; bundle locally or verify integrity |
| <a id="ui_giant_component_or_mixed_concerns"></a>`UI_GIANT_COMPONENT_OR_MIXED_CONCERNS` | Component >250 lines mixes network fetch, state hooks, and JSX; extract hooks or subcomponents |
| <a id="ui_hover_layout_shift"></a>`UI_HOVER_LAYOUT_SHIFT` | Hover style mutates layout geometry (border-width, padding, margin, font-size, width/height) |
| <a id="ui_high_risk_form_guard"></a>`UI_HIGH_RISK_FORM_GUARD` | Monetary input uses type='number' or loading button uses native disabled without aria-disabled/aria-busy |
| <a id="ui_ime_enter_unsafe"></a>`UI_IME_ENTER_UNSAFE` | Enter key handler triggers submit/action without IME isComposing/keyCode 229 guard |
| <a id="ui_img_missing_alt"></a>`UI_IMG_MISSING_ALT` | <img> is missing an alt attribute (use alt="" for decorative images) |
| <a id="ui_javascript_href"></a>`UI_JAVASCRIPT_HREF` | Never use javascript: URLs in href; use a <button> handler or an allowlisted https:/http:/relative URL |
| <a id="ui_keepalive_ungated_effect"></a>`UI_KEEPALIVE_UNGATED_EFFECT` | KeepAlive component effect/listener lacks deactivation or cleanup guard |
| <a id="ui_lazy_high_priority_conflict"></a>`UI_LAZY_HIGH_PRIORITY_CONFLICT` | Never combine loading="lazy" and fetchpriority="high" on the same <img>/<iframe> (use fetchpriority="high" without lazy for LCP media, or lazy only below the fold) |
| <a id="ui_micro_slop_border"></a>`UI_MICRO_SLOP_BORDER` | Avoid thick border-l-4 paired with large rounded-lg+ corners; use subtle border or flat accent |
| <a id="ui_nondeterministic_render"></a>`UI_NONDETERMINISTIC_RENDER` | Non-deterministic Date.now()/new Date()/Math.random() in JSX render risks SSR/CSR hydration mismatch |
| <a id="ui_off_scale_spacing"></a>`UI_OFF_SCALE_SPACING` | Tailwind arbitrary pixel spacing is off the 4px scale; snap to the standard spacing scale |
| <a id="ui_paste_unsanitized_html"></a>`UI_PASTE_UNSANITIZED_HTML` | Clipboard HTML inserted into DOM without sanitization |
| <a id="ui_reflow_animation"></a>`UI_REFLOW_ANIMATION` | Avoid animating layout-reflow properties (width, height, top, left, margin, padding, grid-template-*) |
| <a id="ui_scale_zero"></a>`UI_SCALE_ZERO` | Never animate UI from scale(0) / scale-0; start from scale(0.95) with opacity |
| <a id="ui_transition_all"></a>`UI_TRANSITION_ALL` | Avoid transition: all / transition-all; list explicit compositor properties (transform, opacity) |
| <a id="ui_tw_escaped_class_literal"></a>`UI_TW_ESCAPED_CLASS_LITERAL` | Double-escaped class literal (e.g. "\\_\\_") in JS/TS breaks Tailwind v4 class scanning |
| <a id="ui_unsafe_nowrap"></a>`UI_UNSAFE_NOWRAP` | white-space: nowrap / whitespace-nowrap without overflow truncation or horizontal scroll risks CJK/long-URL overflow |
| <a id="ui_unsafe_target_blank"></a>`UI_UNSAFE_TARGET_BLANK` | <a target="_blank"> must include rel="noopener noreferrer" to prevent reverse tabnabbing and referrer leakage |
| <a id="ui_zoom_disabled_viewport"></a>`UI_ZOOM_DISABLED_VIEWPORT` | Never set user-scalable=no or maximum-scale<2 in <meta name="viewport"> (violates WCAG 2.2 1.4.4 Resize Text; prevent iOS input auto-zoom via mobile font-size >= 16px instead) |
