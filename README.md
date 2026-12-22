# Network Monitoring Dashboard

Checks network devices for uptime, delay and packet loss, stores the history in
PostgreSQL, shows it in Grafana, and sends a Telegram message when a device goes
down or recovers.

<!-- Add a screenshot of your dashboard here: ![Dashboard](docs/dashboard.png) -->

## How it works

```
devices.yml -> monitor (Python) -> PostgreSQL -> Grafana dashboard
                     |
                     +-> Telegram alerts
```

Every 30 seconds the monitor sends 4 pings to each device at the same time. It
saves the results, and alerts after 3 failed checks in a row, so one lost check
doesn't cause a false alarm.

| File | Purpose |
|---|---|
| `monitor/checker.py` | Runs ping and reads the result |
| `monitor/alerts.py` | Decides when to alert, sends Telegram messages |
| `monitor/database.py` | Creates the tables and saves results |
| `monitor/main.py` | Runs the check loop |
| `grafana/` | Data source and dashboard, loaded automatically |

## Run it

You need [Docker](https://docs.docker.com/get-docker/) with Docker Compose.

1. Copy `.env.example` to `.env` and set both passwords.
2. Edit `devices.yml` with the devices you want to monitor. Only monitor devices
   that are yours or that you have permission to check.
3. Start everything:

   ```
   docker compose up -d --build
   ```

4. Open http://localhost:3000, log in as `admin` with your `GRAFANA_PASSWORD`,
   and open **Dashboards > Network monitor**.

After changing `devices.yml`, run `docker compose restart monitor`.
After changing `.env`, run `docker compose up -d`. The two passwords are only
read the first time, so choose them before the first start.

To see the monitor's log, run `docker compose logs -f monitor`.
To stop, run `docker compose down`. Your data is kept.

## Telegram alerts (optional)

1. In Telegram, message **@BotFather**, send `/newbot`, and copy the token.
2. Send any message to your new bot.
3. Open `https://api.telegram.org/bot<TOKEN>/getUpdates` and copy the number
   after `"chat":{"id":`.
4. Put both values in `.env` and run `docker compose up -d`.

## Run the tests

```
pip install -r requirements-dev.txt
python -m pytest
```

## Known limits

- Some devices block ping, so they look down even when they work.
- Outage state is kept in memory. If the monitor restarts during an outage, it
  sends the alert again.
- Old checks are never deleted, so the database keeps growing.
