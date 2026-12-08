# CI and GitHub Pages reports

## Checks

`checks.yml` is shared by default-branch and pull-request workflows. It discovers
`services/*/pyproject.toml` and `libs/*/pyproject.toml` for a dynamic job matrix,
including an independent `monorepo` job even when there are no members.
`fail-fast: false` lets healthy members finish when another fails collection.
A separate tooling job checks the generated README and builds documentation.

Pants owns the dependency graph and CI target selection. Each member scaffold
includes a `BUILD` file covering its Python sources, tests, and other files.
Pants infers first-party dependencies from Python imports. uv continues to own
package installation and its lockfile; Just runs lint, type checks, and tests.
For runtime relationships that cannot be inferred from imports, add an explicit
dependency such as `libs/common:member` to the consumer's `python_sources` target
in its `BUILD` file. Manifest declarations alone do not create Pants graph edges.

PR discovery runs `pants --changed-since=<merge-base> --changed-dependents=transitive list`
and converts its target addresses into unique member paths with `jq`. The `monorepo` scope
always runs. Member metadata/assets are dependencies of that member's Python
targets; shared configuration, lockfiles, and tooling are dependencies of all
members. Deletions and renames run the full matrix because a removed import may
no longer have an owner in the current graph. Default-branch publication also
checks every member, keeping published reports and Allure history complete.

Install the [Pants launcher](https://www.pantsbuild.org/stable/docs/getting-started/installing-pants)
for local queries; `pants.toml` pins the engine version. CI installs it in discovery.
There is no generated dependency graph or dependency regeneration command:

```bash
pants dependencies --transitive services/api:member
pants dependents --transitive libs/common::
pants --changed-since=HEAD --changed-dependents=transitive list
```

See [Pants target selection](https://www.pantsbuild.org/stable/docs/using-pants/advanced-target-selection)
for native filters and changed-file options. PRs build Allure reports for selected
scopes only; unselected members have unavailable results in the combined artifact.

The same Just commands run locally and in CI:

```bash
just check services/api
just test libs/common
just lint monorepo
just typecheck services/api
just check
just reports
```

Each member's pytest invocation runs from its directory, installs its declared
workspace/runtime dependencies and shared dev tools into `.venvs/<group>/<name>`,
and measures only its own `src/`. The shared uv lockfile still resolves the whole
workspace. Separate environments expose imports of unrelated workspace packages;
they do not prevent access to transitive or tooling dependencies.

Integration tests use a separate environment with all members installed. Their
coverage does not contribute to member badges. Empty integration suites are
allowed; empty member suites fail.

`just lint`, `just format`, and `just typecheck` discover code throughout each
member, including `src/`, tests, migrations, scripts, and member-root Python files.
The `monorepo` scope discovers shared code from the repository root, excluding
registered members, which have their own checks and reports. Root Python files
and new directories such as `tools/` or `infra/` are included automatically.
All three commands accept the same scopes; omitting the scope processes each
member, then `monorepo`. Lint and formatting use the same file selection.

Cookiecutter `templates/`, Semgrep fixtures in `security/semgrep/`, environments,
caches, build output, `site/`, and root `reports/` artifacts are excluded.
`scripts/reports/` remains checked. Standard ignore files also apply. Check
rendered template code in generated projects; exclude any future fully generated
Python code by its specific path in both Ruff and ty configuration.

ty runs in the same scope environments as pytest. `just typecheck [scope]` is
included in `just check` and each CI matrix job. Type errors fail the check;
diagnostics appear in the command output and CI logs.

Native Ruff, pytest, coverage, and Allure outputs go directly to each scope's
report directory. `scripts/reports/build.py` only summarizes those outputs; it neither
runs checks nor partitions workspace-wide results. Missing results/tool errors
show unavailable, empty suites show no tests, and skipped suites show skipped.
Reports are published after failing checks when report generation succeeds;
the checks keep their failure status. PRs retain artifacts and receive a result summary; hosted previews are optional.

## Browser failure videos

Integration, service, and library pytest configurations enable
`--video=retain-on-failure`. Tests using pytest-playwright's managed browser
fixtures record videos; passing-test recordings are discarded. Install the
browser before running UI tests, for example
`uv run --group dev python -m playwright install chromium`. Linux CI also needs
`playwright install --with-deps chromium` and the application under test running.
Tests that do not use a browser do not launch one.

Raw videos live under `reports/<scope>/playwright/<test>/`. The root `conftest.py`
attaches finalized WebM files to the corresponding failed Allure test, including
setup or teardown failures when a recording exists. Member pytest configurations
set `--confcutdir=../..` to load this shared hook while retaining their own test
and coverage settings. No per-test attachment code is needed.

Allure copies attachments into `reports/<scope>/allure-results/`; the existing
artifact and Allure report jobs retain them. `just test <scope>` clears that
scope's old videos and Allure results before running. Override recording when
needed with `PYTEST_ADDOPTS='--video=off' just test <scope>`. Contexts created
manually outside the pytest-playwright fixtures need their own recording setup.

This follows the [Allure pytest-playwright video guide](https://allurereport.org/docs/guides/pytest-playwright-video/),
with attachment after the teardown report so pytest-playwright has finished
retaining its artifacts. Attachment errors are logged without replacing the
test's original failure.

## One-time badge setup

Cookiecutter and local scaffolding require no repository name or URL. READMEs
initially contain neutral **not published** Shields badges.

1. Create the GitHub repository and select **GitHub Actions** as its Pages source.
2. Under Settings → Actions → General → Workflow permissions, enable **Allow
   GitHub Actions to create and approve pull requests**. Organization policy must
   permit this setting.
3. Create a maintenance Issue and set the Actions repository variable
   `REPOSITORY_MAINTENANCE_ISSUE` to its number; see [repository setup](repository-setup.md).
4. Push the project. After a successful Pages deployment, `bootstrap-badges.yml`
   reads the actual Pages URL from GitHub (including custom domains) and opens
   a `docs/bootstrap-badges-<run>-<attempt>` PR. If PR creation was disabled, enable it
   and rerun the failed setup workflow from Actions.
5. If the PR's checks await approval, select **Approve workflows to run**. Review
   and merge the PR. It binds badge links in existing member READMEs and in the
   service, library, and workspace README templates, then regenerates the workspace
   README. It deletes both its workflow and `scripts/codegen/bind_badges.py` in that PR.

The setup uses the built-in `GITHUB_TOKEN` with `contents: write` and
`pull-requests: write`; no custom token or secret is required. The workflow file
change is a deletion only. The PR does not create or modify workflow YAML.
GitHub can require approval before running checks on token-created PRs; see
[GitHub's workflow-triggering rules](https://docs.github.com/en/actions/how-tos/write-workflows/choose-when-workflows-run/trigger-a-workflow#triggering-a-workflow-from-a-workflow).

Reruns leave an existing open proposal unchanged to preserve its history during
review. If it needs updating from `main`, use a merge commit; after closing it,
rerunning may create a fresh proposal. Automated commits use the GitHub Actions
bot identity. The workflow only responds to default-branch
publication from this repository and checks that the deployment job succeeded,
even when some member checks failed. It never uses PR artifacts or code.

Future `just new-service` and `just new-lib` commands render direct links from
the bound templates without Git/network access or a saved URL configuration.
Running Cookiecutter directly on either member template works the same way.
The setup preserves member prose and updates only standalone Shields lint,
tests, and coverage badge lines. Normal codegen never rewrites member READMEs.

After a Pages/domain move, update the plain report URLs and URL-encoded Shields
endpoints in existing member READMEs, `templates/service/*/README.md`,
`templates/lib/*/README.md`, and `templates/readme/header.md.jinja`, then run
`just codegen`. Shields needs public access to the endpoint JSON.

## Published layout

```text
/
├── index.html                         MkDocs documentation
├── ci-reports/                        This guide
└── reports/
    ├── index.html                     Links and status for every scope
    ├── services/<name>/
    │   ├── index.html                 Only this service's check results
    │   ├── badges/{lint,tests,coverage}.json
    │   ├── coverage/                  Only its source, from its tests
    │   ├── allure/                    Its Allure report and trends
    │   ├── allure-results/            Native results and attachments
    │   ├── playwright/                Retained browser failure videos
    │   ├── history.jsonl              Published Allure history snapshot
    │   ├── junit.xml
    │   ├── coverage.xml, coverage.json
    │   ├── ruff.json, ruff-format.json
    │   ├── lint.exit, format.exit, test.exit
    │   └── summary.json
    ├── libs/<name>/                   Same layout for each library
    └── monorepo/                      Separate cross-member results
```

Pages deployment uses an Actions artifact; no `gh-pages` Git branch is needed.
Coverage pages exist only when data is available. Every badge opens its own
member's report, which links to its coverage and Allure pages.

## Allure history

The reporting job restores `.allure-history/` from a default-branch cache and
builds an Allure report for each scope using a separate `<scope>.jsonl` history
file. It then saves the histories using a unique run/attempt key. Failed test
runs still enter history. Default-branch workflows are serialized to avoid
competing history updates. Cache eviction starts new history.

PRs restore history from their base branch (`github.base_ref`) but never save it back. Each scope's
artifact is uploaded even if its checks fail; the reporting job collects them
into `check-reports` and, on the default branch, the Pages artifact.


## PR summaries and optional hosted previews

[The official Allure action](https://github.com/allure-framework/allure-action)
(`allure-framework/allure-action@v0.9.0`) creates and updates the PR's
**Allure Report Summary** comment directly from `pull-request.yml`. This version
preserves one row per scope, including empty suites, with Name, Duration, Stats,
New, Flaky, Retry, and Report columns. Allure owns the Markdown rendering and
comment updates. The Tests/Lint table and failed-test list remain in the checks
job summary.

The summary job downloads `check-reports` from the current run and collects only
native `<scope>/allure/` directories into `allure-reports/`. This excludes the
workspace's custom `summary.json` files from the action's recursive scan while
preserving the paths needed for report links. The job does not check out PR code.
It runs whenever Allure generation and artifact upload succeed, including after
failed tests. PR runs are serialized so reports and comments stay in order.

Set `pr_previews=yes` at generation to enable hosted previews. The PR workflow
calls `publish-previews.yml` with its run ID and waits for deployment before
running Allure action. A successful deployment supplies `remote-href`; a failed
deployment still allows a summary without hosted links. The action updates the
same PR comment on later runs and retries. Fork and Dependabot PRs retain their
artifacts and job summaries; they skip publication and PR comments because their
tokens cannot write those comments. Raw reports are retained for 14 days.

The publisher checks out only default-branch scripts, consumes report files as
data, rejects archive traversal and links, and never executes them. Generated
HTML is active content: use previews only for collaborators whose report content
you trust on the Pages origin.

One concurrency group serializes **all** Pages deployments. The default-branch
workflow supplies a site artifact; the publisher merges it with recent previews.
It restores the latest deployed snapshot from a `hosted-site` artifact, including
snapshots saved by reusable calls in PR runs,
with 7-day retention refreshed by its daily cleanup. If that artifact expires or
is deleted, the next publication starts a new snapshot; run default-branch CI to
restore documentation. Previews are capped at 20, expire after 14 days, and closed
PR directories are removed on close, daily cleanup, or any publication. A close
trigger uses default-branch code, never the closing PR's checkout.

The publisher returns the actual URL from `actions/deploy-pages`, including
custom domains, to the calling PR workflow only after deployment succeeds.
The workflow passes it to the action's `remote-href` input. **View** opens each scope's Allure report;
New/Flaky/Retry counts link to its corresponding filters. No repository URL is
hardcoded. Summary publication requires `pull-requests: write` and `checks: write`;
artifact access requires `actions: read`. Deployment requires Pages write and
OIDC. There is no contents write permission in the publisher.
Configure the `github-pages` environment to permit default-branch deployment and,
when previews are enabled, deployment from same-repository PR workflows.
The one-time badge setup waits for successful publication of default-branch reports.
