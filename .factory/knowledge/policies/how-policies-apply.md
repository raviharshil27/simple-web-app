---
type: Policy
title: How Team Policies Apply to the Agents
description: Where the Simple Web App team's own policies and procedures for agents live (this folder), which roles read them and when, and what happens when a policy conflicts with a factory contract or setting. Read it before you add or change a policy.
tags: [policy, factory, worker, intake, ops, context]
generated:
  by: software-factory/factory-init
  at: "2026-12-23T08:47:41-08:00"
sources:
  - id: plugin
    title: "software-factory plugin 0.6.1: workspace contract and role skills"
    resource: "software-factory plugin, templates/workspace/CLAUDE.md and skills/"
---

# How Team Policies Apply to the Agents

A team policy is a rule or procedure that the Simple Web App team wants every agent to follow, for example "a change to authentication needs a security reviewer on the PR" or "don't deploy on Fridays"[^plugin]. Each policy is one `Policy` concept in `knowledge/policies/`. A step-by-step procedure can be a `Playbook` concept in `knowledge/playbooks/` that a policy links to.

## Who reads them

The worker, intake, Ops, and context agents read every concept in `knowledge/policies/` before they act[^plugin]. An agent follows each policy whose scope covers its task. Write the scope in the policy's `description` (when it applies), and name the roles it covers in `tags`.

## Precedence

1. The settings that `factory.json` enforces come first. A policy can't loosen them: no PR merges until the human merges it or tells their own session to, a background agent never merges, and the context agent's sandbox stays on.
2. The workspace contracts come next: `CLAUDE.md` and `Tasks/CLAUDE.md`.
3. Team policies come last. A policy can add a step or a check to a contract, but it can't remove one.

If an agent can't follow a policy and a contract at the same time, it stops and asks the human. It doesn't choose between them.

## Adding or changing a policy

Only a person decides what a policy says. Add or change one yourself with the `software-factory:okf-new` skill, or ask an agent to draft it. An agent writes a policy only when a human asks for it or approves its plan. A worker that finds a policy is missing or wrong proposes the change in its message to the human; it doesn't edit the policy.

Coding conventions for the code itself (style, test layout, lint rules) belong in the code repo's own `CLAUDE.md` or `AGENTS.md`, not here: the worker already follows those.

[^plugin]: software-factory plugin 0.6.1: the workspace contract (`CLAUDE.md`) and the role skills.
