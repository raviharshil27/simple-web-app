---
name: deploy-health-analyzer
description: Dual-runtime shim pointing Claude Code to this repository's standalone deploy-health-analyzer skill.
---

# Deploy Health Analyzer (Claude Code Shim)

Read `.agents/skills/deploy-health-analyzer/SKILL.md` and `.agents/skills/deploy-health-analyzer/references/slo-guide.md`.
Run the read-only analyzer script:

```bash
python3 .agents/skills/deploy-health-analyzer/scripts/analyze_deploy.py --help
```

Never mutate traffic, deploy, roll back, or print GCP access tokens.
