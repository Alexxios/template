# Instructions for agents working in the generated project

Read `CONTRIBUTING.md`, `docs/repository-workflow.md`, `TEAM.md`, and any nested
`AGENTS.md` before changing the project. These instructions describe this generated
repository, not the Cookiecutter collection that produced it.

- Associate each independent feature, substantial fix, or engineering improvement
  with an Issue containing the assignee, subsystem, expected outcome, and acceptance
  criteria. Small fixes may use an existing Issue. If none is provided, prepare an
  Issue draft and identify the missing link; never invent an Issue, review, or evidence.
- Work from current `main` on `feature/…`, `fix/…`, `docs/…`, or `test/…` branches.
  Deliver changes through PRs. Do not push directly or force-push to `main`, rewrite
  shared history after review, delete/recreate the repository, bypass protections,
  approve your own changes, or represent a human review as completed.
- Preserve the configured human author's identity. Do not set another person's
  Git identity, impersonate a teammate, or attribute unverified work to someone.
  Commits represent complete working stages, using English Conventional Commits
  (`feat`, `fix`, `test`, `docs`, `refactor`, `chore`). Group small fixes by stage.
- Keep dependencies on the member that uses them. Add services/libraries with
  `just new-service` / `just new-lib`; preserve isolation of member tests.
  Include `uv.lock` with dependency changes.
- Update architecture, data model, API, environment documentation, and tests with
  code. Schema changes require committed, reproducible migrations and validation
  on an empty database and an upgrade from the previous schema. Never change only
  a local database schema. Never commit secrets; document keys in `.env.example`.
- Root `README.md` and `TEAM.md` are generated: edit `templates/readme/*.jinja`
  and `templates/team/TEAM.md.jinja`, then run `just codegen` for README or
  `just team-sync OWNER/REPO` for TEAM. Member READMEs are
  editable. Run scoped `just check <scope>` during work and `just check` before
  handing off; report actual results and anything you could not run.
- Preserve names, accounts, ownership, responsibilities and manual evidence in
  the team template. `just team-sync OWNER/REPO` fetches current contributions
  from GitHub and renders TEAM.md. Never manufacture evidence.
- PR descriptions must give the Issue, behavior, checks and results, acceptance
  criteria, migration/docs changes, sources/licenses for reused code, and which
  AI tool assisted with which work and how a human verified it. Update
  `docs/ai-usage.md` for the final submission; do not claim independent human work.
- Merging requires successful checks and at least one approval from another team
  member. Prefer Merge commit or Rebase and merge; Squash is limited to small
  single-author PRs. Keep attribution and remove the branch after merging.
- Repository settings and mentor access require the owner's setup checklist.
  Do not claim that generating these files enabled GitHub branch protection.

- Privileged report workflows must never execute PR code or report artifacts.
