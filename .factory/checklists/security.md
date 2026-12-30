# Security Review Checklist — simple-web-app

Stack: html-spa

- [ ] Zero hardcoded secrets, tokens, API keys, or PEM keys.
- [ ] External inputs are validated and sanitized (no SQLi, command injection, XSS, SSRF).
- [ ] AuthN/AuthZ checks enforced on every new/modified endpoint or action.
- [ ] Money/quantity calculations avoid floating-point rounding drift.
- [ ] No new dependencies with unreviewed lockfile mutations.
