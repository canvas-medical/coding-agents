---
name: analyze-instance
description: Analyze a Canvas instance's configuration to understand the target environment.
---

# Analyze Instance

Analyze a Canvas instance's configuration to understand the target environment.

## Instructions

The analysis reads the instance from Canvas Platform with the person's `canvas login` sign-in.

1. Follow Steps 1 to 3 of the **instance-analyze** skill yourself: ask what plugin the user intends to build, list the instances, and ask which one to analyze. A subagent has no AskUserQuestion tool, so these questions belong here. If the user provides an instance name with the command (e.g., `/analyze-instance plugin-testing`), use it without asking.
2. Start the **instance-analyzer** agent with the instance slug and the user's answer about the plugin. It reads the instance's configuration and writes the report, following the rest of the skill.
3. Show the user the report's path and the agent's key findings, and offer to explain any section in detail. If the agent's report ends with `Needs answer: instance`, ask which instance to analyze and start it again with the slug.
