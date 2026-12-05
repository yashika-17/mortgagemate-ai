# Interview Preparation

Model answers are added only after I have attempted each question myself.

## Sprint 0

### Fundamentals
1. What is the difference between Git and GitHub?
2. What does the staging area (`git add`) do, and why does it exist?
3. What problem does a Python virtual environment solve?
4. What is an environment variable, and why are API keys stored in one?
5. What does `.gitignore` do? Does it remove a file that is already committed?

### About this project
1. Why is `.env` ignored but `.env.example` committed?
2. Why does each sprint get its own branch?
3. Why does the plan keep LLMs away from final lending decisions?
4. Which parts of MortgageMate are deterministic, and which are probabilistic?
5. Why are dependencies pinned and added only when needed?

### Practical
1. Write the commands to create a venv, activate it and install `requirements.txt`.
2. You committed a file with an API key by mistake. List the steps to fix it.
3. Show how to see what changed since your last commit.

### Scenarios
1. A teammate says "it works on my machine" but fails on yours. Where do you look first?
2. `pip install` put a package in the wrong Python. How do you diagnose it?
3. You need to try a risky change without breaking working code. What do you do in Git?

### Architecture / trade-offs
1. `venv` + `requirements.txt` vs. `uv`/Poetry: when would you switch?
2. One repository for backend and frontend (monorepo) vs. two repos?

## My answers
(Write yours here, then ask for review.)

## How I explain the project (draft, grows each sprint)
> "MortgageMate AI is a learning project simulating mortgage document operations.
> So far I've set up the repository, environment and architecture..."
