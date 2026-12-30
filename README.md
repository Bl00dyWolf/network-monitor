# Network Monitoring Dashboard

Checks network devices for uptime, delay and packet loss, stores the history in
PostgreSQL, shows it in Grafana, and sends a Telegram message when a device goes
down or recovers. Then it investigates **why** the device is down, and sends the
likely cause with the evidence for it.

![Dashboard](docs/dashboard.png)

![Telegram alerts](docs/TelegramBot.png)

## How it works

```
devices.yml -> monitor (Python) -> PostgreSQL -> Grafana dashboard
                     |
                     +-> Telegram alerts
                     |
                     +-> investigator -> cause and evidence in Telegram
```

Every 30 seconds the monitor checks all devices at the same time. It sends 4 pings
to each one, or connects to a port if you set one. It saves the results, and alerts after 3 failed checks in a row, so one lost check
doesn't cause a false alarm.

| File | Purpose |
|---|---|
| `monitor/checker.py` | Runs the ping and port checks |
| `monitor/alerts.py` | Decides when to alert, sends Telegram messages |
| `monitor/database.py` | Creates the tables and saves results |
| `monitor/main.py` | Runs the check loop |
| `investigator/` | Finds the cause of an outage |
| `lab/` | A virtual network with 17 faults, for testing the investigator |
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

## Check a port instead of ping (optional)

Add `port` to a device in `devices.yml` to check whether a service accepts
connections. This also helps with devices that block ping.

```yaml
devices:
  - name: GitHub website
    host: github.com
    port: 443
```

Devices without a `port` are checked with ping. Common ports are 443 (HTTPS),
80 (HTTP) and 22 (SSH).

For port checks, delay is the time taken to connect, including looking up the
name. Packet loss is 0% when the connection works and 100% when it fails.

## Find the cause of an outage

"Down" can mean many things: a stopped service, a wrong DNS record, a missing
route, a firewall. The investigator runs five read-only checks (DNS, ping, TCP,
HTTP and route) and names one of 12 causes. If the results fit none of them, it
says "unknown" and shows everything it found.

```
🔎 Lab web shop: router_down
A router on the way doesn't answer.
• ping: 10.10.1.2 reports that the next machine doesn't answer.
• route: The path does not reach the server: 10.10.1.2.
Next step: Check the power, cable and interface of the router that doesn't answer.
```

To get this for your own device, tell the monitor what a healthy network looks
like. All of these fields are needed, together with `host` and `port`:

```yaml
devices:
  - name: Web shop
    host: shop.example
    port: 80
    expected_ip: 192.0.2.80           # the address the name should have
    dns_server: 192.0.2.53            # the DNS server that knows the name
    path: [192.0.2.1, 198.51.100.1]   # routers on the way, nearest first
```

### Try it in the lab

The lab is a small company network in Docker: an office, two routers and a web
server. You break it on purpose and see whether the cause is found.

```
docker compose -f lab/docker-compose.yml up -d --build
python -m lab.faults break router2_unplugged
docker compose -f lab/docker-compose.yml exec probe python3 -m investigator
python -m lab.faults repair router2_unplugged
```

To see the whole chain, from the alert to the cause, start the monitor inside the
lab and break something in a second terminal. Without a Telegram token the
messages appear in the log:

```
docker compose -f lab/docker-compose.yml exec probe python3 -m monitor.main
```

The lab has no database, so "Could not save results" is normal there.

### Accuracy

`python -m lab.evaluate` makes every fault in turn, asks the investigator, which
isn't told what was broken, and compares the answers.

| Mode | Correct | Measured |
|---|---|---|
| Rules | **34 of 36** | 30 December 2026, 17 faults and a healthy network, two rounds |
| AI (Claude Opus 5.6) | **17 of 18** | 30 December 2026, the same faults, one round |

The full answers with evidence are in [rules.json](lab/results/rules.json) and
[ai.json](lab/results/ai.json). Every miss is the same fault: a firewall that fakes
the server's own "nothing is listening" reply. No check can see the difference, so
the AI misses it too. Two of the faults are not in the list of causes, and there the
correct answer is "unknown".

Read these numbers with care. The rules were written with these faults in mind, and
the lab has one fault at a time, so a real network will be harder.

### AI mode (optional)

With `--ai`, Claude chooses which checks to run and explains the cause. It can
only run the same five checks on the configured device, and its answer is
accepted only if it cites checks that really ran. You need an
[API key](https://platform.claude.com/), and each investigation costs money. Put
the key in a file named `lab/.env`, which Git ignores:

```
ANTHROPIC_API_KEY=your-key
```

Then restart the lab, so that it reads the key:

```
docker compose -f lab/docker-compose.yml up -d
docker compose -f lab/docker-compose.yml exec probe python3 -m investigator --ai
python -m lab.evaluate --ai
```

In the lab the AI did as well as the rules, but not better, and it took longer.
Alerts therefore always use the rules, which are free and give the same answer
every time. The unit tests use a scripted stand-in for Claude, so they need no key.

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

- Some devices block ping, so they look down even when they work. If the device
  has an open port, check that instead.
- A port check only shows that a service accepts connections. A website that
  returns an error page still counts as up.
- Outage state is kept in memory. If the monitor restarts during an outage, it
  sends the alert again.
- Old checks are never deleted, so the database keeps growing.
- The investigator reports one cause. If two things break at once, it names the
  first one on the way from the name to the service.
- A firewall that answers with a reset looks exactly like a stopped service.
