# Change Check

A local preflight helper for Git changes, with a command-line interface and an optional interface for AI coding agents.

Change Check creates a Markdown report from a Git diff and optional JUnit and coverage reports. It summarizes changed files, records test results, and shows which added lines appear in the supplied coverage data. Findings are tied to local Git data or artifacts that you provide.

The tool does not run project test or build commands, contact a service, upload source code, post comments, or approve changes. The agent interface is an optional MCP server; an AI host such as a coding assistant supplies the model.

## Why this exists

Individual developers often prepare changes without a teammate immediately available to review them. Change Check gives them a compact record of what changed and what evidence they have before they commit or open a pull request. The same report can be shared with an open-source maintainer.

## How it works

    Git diff + test/coverage artifacts
                    |
             shared analysis core
                /          \
        local CLI       MCP server
                \          /
             Markdown report

The analysis core is independent of GitHub and GitLab. It uses common report formats so it can work across programming languages and CI providers.

## Install the command-line tool

Requirements: Python 3.10 or newer and Git.

From the project directory:

    python3 -m venv .venv
    . .venv/bin/activate
    python -m pip install -e .

You can also run from a source checkout without installing:

    PYTHONPATH=src python -m changecheck --help

## Use the command line

From any Git repository, inspect tracked changes against the current commit and include untracked files in the report:

    changecheck

Compare the working tree with a target branch:

    changecheck --base origin/main

Include test and coverage reports produced by your own workflow:

    changecheck --junit reports/junit.xml --coverage coverage.xml

LCOV is also supported:

    changecheck --junit reports/junit.xml --coverage coverage/lcov.info

Save a report for yourself or a reviewer:

    changecheck --junit reports/junit.xml --coverage coverage.xml --output review.md

Supported evidence formats:

- JUnit XML for test counts, failures, errors, and skipped cases.
- Cobertura XML for changed-line coverage.
- LCOV text reports for changed-line coverage.

Many language and CI tools can produce one or more of these formats. For example, pytest can write JUnit XML and coverage.py can write Cobertura XML; JavaScript and TypeScript tools commonly produce LCOV.

## Connect an AI coding assistant

MCP support is optional and requires Python 3.11 or newer. Install it with:

    python -m pip install -e ".[agent]"

Start the read-only server for a specific repository:

    changecheck-mcp /absolute/path/to/your/repository

Configure an MCP-compatible host to launch that command. A common configuration shape is:

    {
      "mcpServers": {
        "change-check": {
          "command": "/absolute/path/to/changecheck-mcp",
          "args": ["/absolute/path/to/your/repository"]
        }
      }
    }

Host configuration details vary. The server exposes two read-only tools:

- inspect_worktree returns changed paths and Git line counts.
- build_preflight_report returns a Markdown report and can read JUnit or coverage files inside the configured repository.

The server is scoped to one repository at startup. MCP evidence paths must be relative to that repository and resolve inside it. It does not execute tests, read files outside the repository, modify files, or make network calls. The connected AI host can explain the returned evidence, but Change Check itself does not include or select a model.

## What the report means

- A missing test report means test execution could not be confirmed.
- Coverage shows whether an added line appeared as executed in the supplied report; it does not prove that a test was meaningful or that the change is correct.
- A line absent from the coverage artifact is reported as absent from that artifact, not automatically as a failing test.
- The tool does not produce an unexplained quality or risk score.

## Project boundaries

- Local operation; no external network calls.
- No required AI provider or API key.
- No automatic test execution or repository changes.
- No GitHub or GitLab token is required.
- The same core can serve terminal users and MCP-compatible coding assistants.

## Current scope

This is an early project checkpoint. It supports Git diffs, untracked files, JUnit XML, Cobertura XML, LCOV, and Markdown reports. It does not infer code ownership, test-to-code relationships, security findings, or overall readiness.

See [CONTRIBUTING.md](CONTRIBUTING.md) for contribution guidelines and [examples/review-report.md](examples/review-report.md) for an illustrative report.
