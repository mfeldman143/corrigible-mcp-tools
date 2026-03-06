# Contributing

This is early-stage, exploratory work. The patterns are simple by
design — the interesting part is what happens when they meet real
systems with real data.

## What's Most Useful

**Try the patterns.** Apply `@with_confidence` to a tool in your
pipeline. See if the confidence signal changes how you route results.
Apply `@circuit_breaker` to a data ingestion path. See what it catches.

**Share what you find.** Open an issue with what you tried, what
happened, and what surprised you. A single observation from production
is worth more than a dozen theoretical improvements.

**Propose new patterns.** The four patterns here are a starting point.
If you discover a fifth pattern that belongs at the tool boundary —
something that makes agents simpler by making tools smarter — that's
exactly the kind of contribution this project is built for.

## How to Contribute

1. Fork the repository
2. Create a feature branch (`git checkout -b my-experiment`)
3. Make your changes
4. Run the tests: `pip install -e ".[dev]" && pytest`
5. Open a pull request

## What Makes a Good PR

- **Examples from practice.** If you applied a pattern to a real tool,
  include the example (sanitized if needed). Show the before and after.

- **New experiments.** Each pattern doc has an "Experiments to Try"
  section. If you ran one of those experiments, share the results.

- **Better heuristics.** The default confidence computation is a starting
  point. If you found a better scoring function for your domain, propose it.

- **New backends.** `CloudLoggingAuditLogger`, `FirestoreAuditLogger`,
  `SlackCheckpointHandler` — the pluggable architecture is designed for this.

## Code Style

- Python 3.10+
- Type hints throughout
- `async`/`await` for I/O operations
- Tests for new functionality (`pytest` + `pytest-asyncio`)

## The Spirit of the Thing

The best ideas in this space will come from practitioners building in
production. If you're experimenting with tool-layer intelligence and
learning something — share it. Open an issue. Write a post. The
patterns get better when more people build with them.