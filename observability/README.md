# Observability stack

Prometheus + Grafana for the FiberLab agent. Reasoning in
[ADR-0003](../docs/adr/0003-observability.md).

## Run

```bash
cd observability
docker compose up -d
```

| Service | URL | Notes |
|---|---|---|
| Grafana | http://localhost:3000 | `admin` / `admin`; the dashboard is provisioned, nothing to click |
| Prometheus | http://localhost:9090 | `/targets` shows whether the agent is being scraped |

Then start the agent, which serves its metrics on `:8000/metrics` while it runs:

```bash
python -m fiberlab.agent.cli --offline
```

Stop with `docker compose down`, or `docker compose down -v` to also delete the
stored metrics.

## Everything here is configuration, not clicks

```
docker-compose.yml                       the two services
prometheus/prometheus.yml                who to scrape and how often
grafana/provisioning/datasources/        connects Grafana to Prometheus on startup
grafana/provisioning/dashboards/         tells Grafana where the dashboards live
grafana/dashboards/fiberlab.json         the dashboard itself
```

Grafana reads `provisioning/` every time it starts, so a fresh clone of this
repo comes up with the datasource connected and the dashboard loaded. Dashboards
built by clicking in the UI live only in that one Grafana; these are in git.

## Known limitations

- **Counters reset when the agent restarts.** The metrics live in the agent
  process, and the CLI is short-lived. One CLI run can hold several
  conversations in a row, but closing it clears the counters. Stage 7 removes
  this by making the agent a long-running web service.
- **`host.docker.internal`** is how a container reaches the host on Docker
  Desktop. `localhost` inside the Prometheus container means the container
  itself, not your machine.

## When the dashboard looks wrong

Check http://localhost:9090/targets first. It shows `UP`/`DOWN`, the time of the
last scrape and the exact error. A panel reading `No data` almost always means
the agent is not running, not that the value is zero — which is why the stat
panels use `or vector(0)`: a green panel showing "No data" is how real incidents
get missed.
