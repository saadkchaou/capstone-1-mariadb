# AI-use record

**Constructor University Capstone Project I — MariaDB**

This record covers the starter project, **SQL Features That Save Code**, and the main project, **System-versioned Tables — Wikipedia Time Machine**.

## Roles and responsibility

- **ChatGPT (OpenAI)** is the advisory tool for guidance, project planning, explanations, prompt preparation, and review assistance. The original starter record documents assistance with explanations, documentation review, and SQL. References for any separate main-project ChatGPT sessions remain to be supplied by the student.
- **OpenAI Codex** implemented code, tests, and documentation and ran checks for the main-project tasks recorded below. The supplied Codex task conversation supports the tool attribution. The commits and PRs identify the corresponding repository changes.
- **Student responsibility.** AI output can contain mistakes. The student is responsible for reviewing proposed changes, reproducing tests independently, deciding which changes to accept, and verifying the final submission and its claims. A merge records repository acceptance. Independent verification is attributed below only where the available record describes it.

## Starter project — SQL Features That Save Code

The original AI-use record documents ChatGPT assistance with checking the correctness and readability of the README, verifying the explanations of MariaDB features, and reviewing and correcting SQL. It also records troubleshooting errors, query optimization, and syntax checks for [INSERT ... RETURNING](starter/sql/01_returning.sql), the [native UUID comparison](starter/sql/02_uuid_comparison.sql), and the [UUID storage benchmark](starter/sql/03_uuid_benchmark.sql). [Original starter AI-use record](https://github.com/saadkchaou/capstone-1-mariadb/commit/2576934c07ca55e19bc18d396bb98b0b0b80f3c9) · [UUID benchmark documentation commit](https://github.com/saadkchaou/capstone-1-mariadb/commit/fa67788)

The starter record states that AI-assisted suggestions, code, and documentation were thoroughly reviewed and tested during development. It reports running the SQL in **HeidiSQL** against **MariaDB Server 11.8.10** to check runtime behavior and expected outputs.

**Prompt reference:** Original prompt reference to be supplied by student.

## Main project — System-versioned Tables — Wikipedia Time Machine

The prompt excerpts below come from the supplied Codex task conversation, with line breaks normalized. Some requests were supplied as attached briefs. The excerpts identify those requests without requiring a conversation URL. The verification column distinguishes checks reported by Codex from checks reported in PR descriptions. The available GitHub records showed merges for PRs #1–#7 and no submitted review entries. PR #6 was available as a PR record and merge commit, with no description returned by the connector.

| Milestone and repository record | Evidenced AI assistance | Prompt excerpt | Recorded verification |
| --- | --- | --- | --- |
| Initial system-versioning demo · [PR #1](https://github.com/saadkchaou/capstone-1-mariadb/pull/1) | **Codex** created the Berlin system-time demo, its SQL verifier, setup documentation, and `AGENTS.md`. | “Please implement only the first development milestone.” | Codex reported all three checks passing on two MariaDB 11.8.10 CLI runs. The PR description reports the initial experiment running in HeidiSQL. |
| Wikipedia API importer and replay · [PR #2](https://github.com/saadkchaou/capstone-1-mariadb/pull/2) | **Codex** implemented API retrieval, UTF-8 JSON output, revision-ID replay, offline tests, and provenance documentation. | “create a small, reproducible Wikipedia revision importer and document candidate historical time models.” | The PR description records 12 passing offline tests and a live replay that matched the five revision IDs, timestamps, and content. |
| Temporal model experiments · [PR #3](https://github.com/saadkchaou/capstone-1-mariadb/pull/3) | **Codex** implemented the import-time, bitemporal, and explicit-history SQL experiments, their checks, and the time-model comparison. | “Investigate and verify how to represent real Wikipedia revision timestamps in MariaDB.” | The PR records 7 passing A checks and 13 passing B checks. Codex reported all 32 A/B/C checks passing with `secure_timestamp=NO` on isolated 11.8.10 and C blocked with error `1290` under `YES`. |
| Load real revisions into MariaDB · [PR #4](https://github.com/saadkchaou/capstone-1-mariadb/pull/4) | **Codex** added the bitemporal schema, transactional loader, historical queries, SQL checks, and Python tests. | “import REAL Wikipedia revisions into MariaDB and support accurate historical-date queries.” | The PR description reports independent local verification of 27 Python tests, the five-row Berlin import and idempotent reimport, historical queries, 15 snapshot SQL checks, and 3 constraint checks. |
| Local Flask viewer · [PR #5](https://github.com/saadkchaou/capstone-1-mariadb/pull/5) | **Codex** implemented the read-only viewer, escaped revision display, coverage feedback, Flask tests, and setup documentation. | “Implement Milestone 3A: a local, browser-based Wikipedia Time Machine interface.” | Codex reported 40 passing offline tests and localhost HTTP checks against isolated 11.8.10. The PR description separately reports a local browser walkthrough with Berlin boundary checks. |
| Multi-article import · [PR #6](https://github.com/saadkchaou/capstone-1-mariadb/pull/6) · [implementation commit](https://github.com/saadkchaou/capstone-1-mariadb/commit/f5b67e8) | **Codex** implemented batch retrieval with revision-chain validation, repeat-safe imports, the article list, and verification tests. | “Implement Milestone 3B.1” | Codex reported 52 passing offline tests in a temporary checkout with the Flask code. The isolated MariaDB integration verified 14 pages and 70 revisions, unchanged Berlin history, a repeat with no API requests or writes, and the new article options through the Flask test client. |
| System-time storage benchmark · [PR #7](https://github.com/saadkchaou/capstone-1-mariadb/pull/7) | **Codex** implemented the isolated benchmark schema, workload runner, reset safeguards, tests, and methodology. | “Implement Milestone 4A: a reproducible experiment measuring” | Codex reported 65 passing offline tests, isolated 11.8.10 repetitions, and MariaDB CLI verification of history, partition counts, and query plans. The PR description separately reports a local benchmark and HeidiSQL verification. |

### Follow-up work in the supplied conversation

- **Experiment A repair.** Codex restored the accidentally emptied [import-time experiment](main-project/sql/02_import_time_demo.sql) in response to “Please restore main-project/sql/02_import_time_demo.sql using the complete Experiment A script from our earlier work.” Codex reported seven passing checks on each of two isolated MariaDB CLI runs. [Restoration commit](https://github.com/saadkchaou/capstone-1-mariadb/commit/fc0d247f76ece8b80eb1a934e49c30d0c372acaa)
- **Batch-branch README conflict.** The request was a GitHub Desktop conflict screenshot in the supplied conversation. Codex combined the viewer and batch documentation. Git reported that staging the README resolved the conflict. [Merge commit](https://github.com/saadkchaou/capstone-1-mariadb/commit/c4caa38)
- **Final submission documentation.** The supplied conversation includes the requests “Improve the root README.md for the final capstone submission” and “Update the time-model documentation and AI-use record.” Codex edited the [root README](README.md), this record, and the [time-model guide](main-project/docs/time-model-options.md), and documented the student's recorded benchmark measurements in the [benchmark guide](main-project/docs/system-time-storage-benchmark.md). In the documentation review follow-up, Codex restored the [starter guide](starter/README.md) from the original root README on `main` and added links to the starter guide and this record. [PR #8](https://github.com/saadkchaou/capstone-1-mariadb/pull/8) tracks the final submission documentation.

## References still to supply

- **Starter ChatGPT prompts or conversation reference.** Original prompt reference to be supplied by student.
- **Any separately used ChatGPT guidance, planning, explanations, prompt preparation, or review for the main project.** Original prompt reference to be supplied by student.
- **Supervisor-accessible references for the cited Codex requests**, if required for submission. The excerpts above identify the available tasks. The student can supply an approved conversation reference or provide the relevant excerpt directly.
- **Any additional independent test or acceptance records the student wants to cite**, with the checks performed and their actual results. The records above distinguish PR-reported checks and Codex execution.
