# Public extraction scope

This repository contains an explicit-order accounting and execution simulator,
an offline JSON CLI, fabricated examples, and synthetic tests. The caller supplies
every discretionary entry, exit, order type, date, quantity, and limit price.

No signal generator, security selector, predictive model, ranking policy,
automatic position-sizing policy, or discretionary exit policy is distributed.
The public API and tests were rebuilt for explicit orders rather than retaining
the strategy-oriented research API. Accounting and risk-control concepts were
adapted from the private research project; this is not a byte-identical copy.

The private project's code, historical strategies, Git history, datasets, trained
models, account records, operational automation, and credentials are not part of
this repository. The earlier private extraction remains a separate private archive.

The public repository starts with a fresh root commit. The team story in README
is owner-reported background, not a package benchmark or a disclosed strategy.
