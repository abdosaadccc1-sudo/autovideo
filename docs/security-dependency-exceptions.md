# Security scan exception register

## Pillow — CVE-2026-137940

- Reviewed: 2026-12-28.
- Installed version: Pillow 13.0.0.
- Status: temporary, narrowly scoped pip-audit exception because no fixed PyPI release was available at review time.
- Scope: the issue is in Pillow `ImageMath` integer division/modulo. Repository code search found no `ImageMath` usage.
- Residual risk: a future code path that evaluates untrusted images through `ImageMath` could be affected. Do not introduce that API without re-review.
- Action: keep Pillow at 13.0.0 (which resolves the other reported Pillow advisories), ignore only this exact CVE in CI, and remove the exception as soon as a fixed upstream release is available.
- References: Pillow advisory GHSA-rr9w-vmjp-9cg9; CVE-2026-137940.

This is not a blanket suppression. All other dependency findings continue to fail the audit.