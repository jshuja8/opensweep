# CS445 Project Guide: OpenSweep

OpenSweep is a small but real product. Software that *deletes users' files* makes
every software-engineering practice matter: requirements, risk analysis, design for
safety, testing, code review, release engineering and ethics. Use it as either:

- **Option A – Extend:** teams start from v0.1 and deliver features from the backlog.
- **Option B – Rebuild:** teams get only the requirements below and build their own;
  v0.1 is the instructor reference / test oracle.

## 1. Requirements starter (for elicitation & user-story exercises)

| ID | User story | Acceptance criteria |
|---|---|---|
| US-1 | As a user, I want to see how much space I can free before anything is deleted. | `scan` deletes nothing; shows per-category file count and size. |
| US-2 | As a user, I want to choose which categories to clean. | Per-rule selection in CLI (`--only`) and GUI checkboxes. |
| US-3 | As a user, I must never lose personal files. | Protected-path, symlink and containment tests pass (NFR-Safety). |
| US-4 | As a user, I want proof of what was removed. | `--report` JSON lists every deleted path. |
| US-5 | As a power user, I want to add my own cleaning targets. | JSON rules load, validate, and are rejected if malformed. |
| US-6 | As a user, I don't want a cleaner to break my open browser. | Browser rules skip while the browser runs unless forced. |

Non-functional: cross-platform (Win/macOS/Linux), no third-party dependencies,
scan of 100k files < 10 s on SSD, GUI never freezes (work off the UI thread).

## 2. Suggested milestones (≈ 6 sprints)

1. **Requirements & risk:** stakeholder analysis, user stories, a *hazard analysis* (what deleting the wrong file costs), threat model (symlink attacks, TOCTOU).
2. **Design:** UML class + sequence diagrams for scan → confirm → clean. Discuss why rules are *data* (Open/Closed principle) and why safety is a separate module.
3. **Core engine + unit tests:** TDD the safety rules first. Coverage target ≥ 90% for `safety.py`, `scanner.py`, `cleaner.py`.
4. **Front-ends:** CLI and GUI over the same engine (layered architecture / MVC discussion).
5. **CI/CD & release:** GitHub Actions matrix (ubuntu, windows, macos × Python 3.9–3.13), packaging with PyInstaller, semantic versioning, changelog.
6. **Validation & demo:** usability test with 3 users, a performance benchmark, retrospective.

## 3. Feature backlog (pick by team size)

| Feature | SE concept practiced | Size |
|---|---|---|
| Duplicate file finder (size → partial hash → full hash) | algorithms, performance testing | M |
| Large-file / disk-usage treemap view | UI design, visualization | M |
| Scheduled cleaning (Task Scheduler / launchd / systemd timer) | platform integration, config | M |
| "Move to Trash instead of delete" mode | reversible operations, safety design | S |
| Startup-apps manager (read-only first) | requirements negotiation, risk | M |
| Browser cookie cleaner with allow-list | privacy requirements, data handling | L |
| Plugin rules from a signed community repository | supply-chain security, trust | L |
| Internationalisation (i18n) | maintainability | S |
| Accessibility pass on GUI (keyboard, screen readers) | NFRs, inclusive design | S |
| Property-based tests (Hypothesis) for path safety | advanced testing | S |

## 4. Discussion topics

- **Ethics & dark patterns:** "PC optimizer" vendors have been fined by regulators for scare
  tactics (fake "1,284 problems found!" alarms). How does an honest product show value?
- **Why no registry cleaner?** There is little evidence it helps, and it can break software.
  This is a good case study in saying no to a requirement.
- **Supply-chain risk:** CCleaner itself shipped a compromised build in 2017. What controls (code signing, reproducible builds, 2FA on release accounts) would have helped?

## 5. Grading hooks

- Tests in `tests/test_opensweep.py` are the baseline acceptance suite; teams must keep them green.
- Require each PR to include a test and a reviewer approval (branch protection).
- Bonus: a mutation-testing score (e.g., `mutmut`) on `safety.py`.
