# Code Review Checklist — simple-web-app

Stack: html-spa

- [ ] Changes stay strictly within `02-spec.md` `allowed_paths`.
- [ ] Error handling is explicit; no swallowed exceptions or silent fallbacks.
- [ ] Functions are concise, cohesive, and follow existing repository idioms.
- [ ] Unit/regression tests cover every acceptance criterion (`AC-*`).
- [ ] Zero test tampering (no added `.skip`, `@pytest.mark.skip`, `t.Skip()`, or deleted assertions).
