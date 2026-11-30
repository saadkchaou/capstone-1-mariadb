# AI-use record

**Constructor University Capstone Project I — MariaDB**

## How I used AI

- **Starter project — SQL Features That Save Code.** I used ChatGPT to understand MariaDB features, review the README and SQL, and troubleshoot the `INSERT ... RETURNING` and UUID exercises. I ran the starter SQL in HeidiSQL with MariaDB 11.8.10 to check the outputs. [Starter guide](starter/README.md) · [Original starter AI-use record](https://github.com/saadkchaou/capstone-1-mariadb/commit/2576934c07ca55e19bc18d396bb98b0b0b80f3c9)
- **Main project — System-versioned Tables: Wikipedia Time Machine.** I used ChatGPT for guidance, planning, explanations, drafting prompts, and review. I gave OpenAI Codex the milestone requirements. Codex implemented substantial parts of the project, including the temporal SQL experiments, the Wikipedia importer and loader, the Flask viewer, the benchmark harness, tests, and documentation.

## My verification and responsibility

I ran and recorded a local storage benchmark on MariaDB 11.8.10 with 1,000 rows per table, five update rounds, and a 512-byte payload. The benchmark guide identifies that single local run and the separate Codex test runs. The project PRs also record local Berlin import and reimport checks and a browser walkthrough at revision boundaries. [My benchmark results](main-project/docs/system-time-storage-benchmark.md#measured-results) · [Berlin import checks](https://github.com/saadkchaou/capstone-1-mariadb/pull/4) · [Browser walkthrough](https://github.com/saadkchaou/capstone-1-mariadb/pull/5)

AI output can contain mistakes. I am responsible for reviewing AI-assisted changes, verifying the results and claims, and deciding what I submit.

## Supporting record

| Milestone | Codex contribution |
| --- | --- |
| [PR #1](https://github.com/saadkchaou/capstone-1-mariadb/pull/1) | Initial system-versioning demo and SQL checks |
| [PR #2](https://github.com/saadkchaou/capstone-1-mariadb/pull/2) | Wikipedia API importer, pinned revision replay, and offline tests |
| [PR #3](https://github.com/saadkchaou/capstone-1-mariadb/pull/3) | Temporal model experiments, SQL verification, and design comparison |
| [PR #4](https://github.com/saadkchaou/capstone-1-mariadb/pull/4) | Bitemporal schema, transactional loader, historical queries, and tests |
| [PR #5](https://github.com/saadkchaou/capstone-1-mariadb/pull/5) | Read-only Flask viewer and route tests |
| [PR #6](https://github.com/saadkchaou/capstone-1-mariadb/pull/6) | Multi-article importer and batch verification |
| [PR #7](https://github.com/saadkchaou/capstone-1-mariadb/pull/7) | Storage benchmark harness, safeguards, tests, and methodology |
| [PR #8](https://github.com/saadkchaou/capstone-1-mariadb/pull/8) | Final documentation and write-up of the recorded local benchmark |

The earlier record retains the available prompt excerpts, per-milestone verification details, and follow-up fixes. [Detailed AI-use record](https://github.com/saadkchaou/capstone-1-mariadb/blob/190456774693d7bc9d2737703067f6803c12935c/AI-usage.md)

**Original prompt reference to be supplied by student.** This applies to the starter ChatGPT prompts, any separate main-project ChatGPT sessions, and supervisor-accessible links to the original Codex sessions if the course requires them.
