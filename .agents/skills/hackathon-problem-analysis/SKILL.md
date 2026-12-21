---
name: hackathon-problem-analysis
description: >-
  Break down a hackathon problem statement into an MVP scope, judging-criteria alignment,
  tech stack, locked API contract, and phased execution plan for a 4+ person team.
  Use at the start of any hackathon or when scoping a new project idea.
---

# Hackathon Problem Analysis

## Steps
1. **Extract Core Requirements**: Identify target user, primary pain point, required deliverables, constraints, and judging criteria.
2. **Define the MVP Cut-Line**: Separate 2–3 must-have demo features from stretch goals. Everything must be demoable end-to-end.
3. **Select a Fast, Proven Stack**: Prefer tools the team already knows (e.g., FastAPI/Flask + React/Vite or Streamlit, SQLite for rapid local dev).
4. **Lock the Data & API Contract**: Write request/response JSON schemas before parallel frontend/backend coding.
5. **Assign Non-Overlapping Ownership**: Split work cleanly across Frontend, Backend, ML/AI, and QA branches.
6. **Plan Checkpoints**: Define T+25% (skeleton wired), T+60% (core MVP working), T+85% (feature freeze + polish), T+100% (demo-ready tag).

## Verification
- Every judging criterion maps to at least one visible MVP feature.
- No two teammates are blocked waiting on an undefined API schema.
