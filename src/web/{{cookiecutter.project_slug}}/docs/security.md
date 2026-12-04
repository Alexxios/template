# Security tools

Bandit and Semgrep are available in the `security` dependency group in
`pyproject.toml`, using the project Python and shared `uv.lock`:

```sh
uv run --only-group security bandit --help
uv run --only-group security semgrep --help
```

The group excludes application dependencies because Semgrep pins an older
OpenTelemetry version. `security/semgrep/` contains example rules and fixtures.
The project author chooses scan targets, commands, policies, report locations
and CI integration. The template supplies no security runner or automatic scan.
ZAP can be added separately when the application has suitable test fixtures.

## Infrastructure validation

`tests/infra/test_compose.py` checks the supplied Compose combinations without
starting containers. It runs with `just test integration` and skips when the
Docker CLI is unavailable. Extend these tests with your infrastructure.

Generate with `https=yes` to include an nginx example for `services/api`.
Create that service with `just new-service api`, run `uv lock`, and provide
`fullchain.pem` and `privkey.pem` in the directory selected by `TLS_CERT_DIR`.
Then start the example:

```sh
docker compose --env-file .env -p local-api \
  -f infra/docker-compose.yml -f infra/docker-compose.dev.yml \
  -f infra/docker-compose.https.yml up --build -d
```

Only nginx publishes loopback ports (`HTTP_PORT=8080`, `HTTPS_PORT=8443`).
It reaches the API through a shared Unix socket; the API has no TCP listener in
this example. Adapt the Compose files and certificate management to your project.

## Property testing

Hypothesis has `local` (50 examples), `ci` (100) and `fuzz` (1000) profiles.
CI selects `ci` automatically. `just fuzz [scope]` selects the larger profile;
the manual Deep property tests workflow does the same. Add properties to your
own tests; the service template contains only a smoke test.
