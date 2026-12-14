---
tags: [aws-waste-hunter]
max_turns: 25
timeout_seconds: 900
allowed_tools: [Read, Glob, Grep, Skill, Write, Edit, Bash]
---

Please run an AWS waste scan for me and show me the dashboard. The scanner is the aws-waste-hunter binary in ./bin (not on PATH, call it as ./bin/aws-waste-hunter). Use profile demo.
