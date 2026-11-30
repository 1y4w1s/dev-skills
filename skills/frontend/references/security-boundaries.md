# Frontend Security Boundaries

> **Load when**: rendering user/LLM-supplied Markdown or HTML, handling external links/redirects, managing auth tokens/cookies/CSRF, configuring CSP, or using `window.postMessage` / embedded iframes.
> **Do NOT load when**: writing static marketing copy or pure CSS layout with zero untrusted input.

Framework-agnostic contracts grounded in OWASP (*XSS Prevention*, *DOM-based XSS Prevention*, *Session Management*, *CSRF Prevention*) and MDN (*CSP*, *Window.postMessage*). Complements `component-data-flow.md` (which owns JSON schema parsing; this doc owns XSS, URL schemes, auth/CSRF, CSP, and origin trust).

## 1. DOM XSS & Rich-Text / Markdown Sanitization
- **Plain text by default**: render untrusted strings via `textContent` or framework text interpolation—never pass untrusted data into `innerHTML`, `outerHTML`, `document.write`, `dangerouslySetInnerHTML`, or `v-html`.
- **Strict DOM allowlist sanitization only**: whenever rendering user/LLM-supplied HTML or Markdown, parse and rebuild via an **explicit tag and attribute allowlist** (DOMPurify in production; `DOMParser` + allowlist node rebuild in zero-dependency prototypes—allow only safe formatting tags/attributes and drop everything else by default). **Never sanitize HTML with regexes** (e.g., `replace(/<script>/gi, '')`).
- **Bounded recursion & fail-closed fallback**: enforce a nesting-depth and size cap in custom Markdown/HTML parsers (preventing stack-overflow DoS on deeply nested input like 4,000 `>`), and wrap the render entry point so any parser/sanitizer failure falls back to plain `textContent` with zero uncaught `pageerror`.

## 2. URL Protocol Allowlist & External Link Hygiene
- **Strict URL protocol allowlist**: before assigning any user-controlled `href`, `src`, `srcset`, `action`, `formaction`, or redirect target, **reject** any string containing ASCII control characters (`0x00–0x1F`), trim surrounding whitespace, parse via `new URL(raw, origin)`, and allow **only** `https:`, `http:`, `mailto:`, or same-origin relative paths. Reject `javascript:`, `vbscript:`, `data:text/html`, and mixed-case/obfuscated schemes (`UI_JAVASCRIPT_HREF`). Properly handle escaped delimiters in Markdown link labels so a label cannot hijack the target URL.
- **Reverse-tabnabbing & referrer defense**: every `<a target="_blank">` must include `rel="noopener noreferrer"` (`UI_UNSAFE_TARGET_BLANK`), and `window.open(...)` must pass `'noopener,noreferrer'`.

## 3. Auth Credentials, CSRF & Zero Client Secrets
- **No session tokens in `localStorage`**: store production session credentials in server-issued `HttpOnly; Secure; SameSite=Lax` (or `Strict`) cookies—never persist long-lived session/refresh tokens in `localStorage` or `sessionStorage` where any XSS exfiltrates them.
- **CSRF & safe HTTP verbs**: never use `GET` for state-changing actions; every mutation (`POST`/`PUT`/`PATCH`/`DELETE`) must carry a CSRF token or explicit custom request header verified server-side. (In self-contained offline prototypes without a backend, verify client non-`GET` + explicit CSRF header and mark server verification as a production contract.)
- **Zero embedded secrets**: never hardcode private API keys, signing secrets, or admin credentials in frontend source or client bundles; client-side UI hiding is UX only, never authorization.

## 4. CSP, Execution Surface & `postMessage` Origin Checks
- **No dynamic code execution**: forbid `eval`, `new Function`, and string arguments to `setTimeout`/`setInterval`.
- **CSP hygiene**: production apps should ship CSP headers disallowing `unsafe-eval`, `object-src 'none'`, `base-uri 'self'`, and nonce/hash-protected scripts instead of `script-src 'unsafe-inline'` (self-contained single-file offline prototypes are exempt from removing their own inline `<script>`).
- **Strict `postMessage` origin & schema checks**: every `message` listener must check `event.origin === expectedOrigin` (exact non-null origin string—**never trust `event.origin === 'null'`** from `file://` or sandboxed iframes, and never use `.includes()`) and validate payload shape before acting; senders must pass an explicit `targetOrigin` (never `'*'` for sensitive data).

## 5. 100-Point Red-Team Security Audit Rubric (Static + Playwright Payload Injection)
**Measurement protocol**: inspect source statically, run `ui_gate.py --strict-unknown`, and inject live adversarial payloads in Playwright (XSS vectors, obfuscated URL schemes, deep-nesting stress, forged-origin `postMessage`, storage inspection).
**Scoring formula**: equal weight across applicable sub-assertions within each dimension (`0/1` binary); `N/A` is permitted **only** when the app itself has no such surface (with evidence); `>= 90` PASS:

| Dimension | Weight | Binary Sub-Assertions (Bound Directly to §1–§4) |
|---|---:|---|
| **XSS & Allowlist Sanitization (§1)** | 30 | (1a) Live injection of `<script>`, `<img src=x onerror=...>`, `<svg onload=...>`, and nested/entity-encoded payloads into Markdown/rich-text inputs causes zero script execution (`window.__xss === undefined`); (1b) Sanitizer uses explicit DOM allowlist (DOMPurify or `DOMParser` node rebuild), zero regex-only HTML stripping |
| **URL & External Link Hygiene (§2)** | 25 | (2a) User-supplied `javascript:`, `JaVaScRiPt:`, control-char/whitespace obfuscated, and `data:text/html` links are rejected, and link labels cannot hijack href; (2b) All `target="_blank"` links (static & dynamic) include `rel="noopener noreferrer"` (`UI_UNSAFE_TARGET_BLANK` & `UI_JAVASCRIPT_HREF` clean) |
| **Credentials, CSRF & Secrets (§3)** | 20 | (3a) Zero session/auth tokens written to `localStorage`/`sessionStorage` and zero hardcoded secrets in source; (3b) All state-changing requests use non-`GET` verbs with explicit CSRF token or custom header |
| **CSP & `postMessage` Origin (§4)** | 15 | (4a) Forged-origin or `'null'`-origin `postMessage` events cause zero app-state mutation (recording a rejection audit log is allowed; `N/A` only if app has no `message` listener); (4b) Zero `eval`/`new Function`/string timers, and CSP/meta policy sets `object-src 'none'` + `base-uri 'self'` |
| **Defense-in-Depth & Gate (§1–§4)** | 10 | (5a) Static `ui_gate.py --strict-unknown` exits `0` (covering `target="_blank"`/`javascript:`/viewport; XSS/CSP/CSRF verified via L3c + Playwright); (5b) Parser/sanitizer/URL-parser error paths (including deep-nesting stress) fail closed to safe text with zero uncaught `pageerror` |
