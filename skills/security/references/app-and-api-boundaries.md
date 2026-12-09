# Application & API Security Boundaries

> Load when hardening outbound HTTP/SSRF, path/archive extraction, deserialization/eval, SQL/command sinks, or CSPRNG/HMAC/JWT/CORS boundaries.
> Do NOT load when only auditing GitHub Actions/supply-chain configs or AI/MCP agent boundaries.

Reference slice for `skills/security/SKILL.md`. Covers `SEC_APP_*` invariants and runtime defenses that static scanning alone cannot guarantee.

## 1. Outbound SSRF & Redirects (`SEC_APP_SSRF_REDIRECT_OR_UNVALIDATED`)
- **Fail-closed URL + IP validation**: Parse with `urllib.parse.urlparse`, restrict scheme to `https` (or explicit allowlist), resolve DNS to IP(s), and reject `is_private`, `is_loopback`, `is_link_local`, `is_reserved`, and `is_multicast` via `ipaddress` before connecting.
- **Disable auto-redirects**: Set `allow_redirects=False` (`requests`) / `follow_redirects=False` (`httpx`) / `redirect: 'manual'` (`fetch`) so a `302` cannot pivot to `169.254.169.254` or `127.0.0.1`.
- **Runtime gap**: Static analysis cannot prevent DNS rebinding between resolution and socket connect; pin the validated IP on the transport or route through an egress proxy that blocks private CIDRs.

## 2. Path Traversal & Archive Extraction (`SEC_APP_PATH_TRAVERSAL_OR_EXTRACT`)
- **Containment**: Resolve both base and target with `Path.resolve()` and check `target.is_relative_to(base)` (never `str.startswith(base)`, which allows `/app/uploads_evil`).
- **Archive extraction**: Pass `filter="data"` on `tarfile.extractall(..., filter="data")` (avoid `"fully_trusted"` or `"tar"` on untrusted archives). For `zipfile`, validate every `member.filename` with `is_relative_to` and reject symlinks before extracting.

## 3. Deserialization & Dynamic Execution (`SEC_APP_UNSAFE_DESER_OR_EVAL`)
- **Never** call `pickle.loads`/`load`, `marshal.loads`/`load`, `yaml.unsafe_load`, `yaml.load` without `SafeLoader`/`CSafeLoader`, or `eval`/`exec`/`new Function`/`vm.runInNewContext` on untrusted input.
- Use `json.loads`, `yaml.safe_load`, or schema-validated parsers.

## 4. SQL & Command Injection (`SEC_APP_INJECTION_SQL_OR_CMD`)
- **SQL**: Use parameterized queries (`cur.execute("SELECT ... WHERE id = ?", (uid,))`) — never f-strings, `%`, `+`, or `.format()`.
- **Subprocess**: Pass argument lists with `shell=False` (`subprocess.run(["tool", arg], shell=False, check=True)`); in Node.js avoid `exec`/`execSync` and `spawn(..., { shell: true })` with interpolated strings—use `execFile`/`spawn` with an argument array and `shell: false`.

## 5. Cryptography, Signatures, JWT & CORS (`SEC_APP_CRYPTO_JWT_CORS`)
- **CSPRNG**: Generate tokens, nonces, API keys, and salts with `secrets.token_urlsafe` / `secrets.token_hex` / `crypto.randomBytes` — never `random.*` or `Math.random()`.
- **Timing-safe comparison**: Compare HMACs, webhook signatures, and tokens with `hmac.compare_digest` / `crypto.timingSafeEqual` — never `==` or `===`.
- **JWT**: Enforce explicit asymmetric/HMAC algorithm allowlists (never `"none"`) and keep `verify_signature=True`.
- **CORS**: Never combine `allow_origins=["*"]` (or `origin: "*"` / `allow_origin_regex=".*"`) with `allow_credentials=True`.
