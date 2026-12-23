# Central logging

Every server ships its logs to one store on Vincent. Grafana shows them and
sends alerts to Gotify. This runs next to Wazuh (see [security.md](security.md)):
Wazuh watches Suricata events; Loki keeps every host's logs for 30 days.

| Piece | Where | Port | Module |
|---|---|---|---|
| Loki (store) | Vincent, `192.168.1.185` | TCP 3100 from the LAN: pushes and `/ready` only, through nginx. Loki itself is on `127.0.0.1:3101` | `modules/nixos/services/logging/loki.nix` |
| Grafana (UI, alerts) | Vincent | TCP 3000, LAN only; `https://grafana.local.solivan.dev` through Rinoa's Traefik | `modules/nixos/services/logging/grafana.nix` |
| Alloy (agent), NixOS | Vincent, Rinoa, Aerith | 12345 on loopback (UI, `/-/ready`) | `modules/nixos/services/logging/alloy.nix` |
| Alloy (agent), Debian/Ubuntu | Terra, Barrett, Quistis | 12345 on loopback | `modules/linux/services/alloy.py` |
| UniFi syslog listener | Alloy on Vincent | UDP 514, only from `192.168.1.1` | `alloy.nix`, `ucgSyslog` |

Not covered: Mog (OpenMediaVault), Celes (Windows), the Macs, the hypervisors.

Reading logs needs Grafana: the LAN port answers 403 to every query path
(`/loki/api/v1/query*`, `labels`, `series`, `tail`). Grafana reads Loki over
loopback. Pushes are still open to the LAN with no login, so a LAN client could
write fake log lines; it cannot read them. For `logcli` or a raw query, run it on
Vincent against `http://127.0.0.1:3101`.

## What gets collected

| `source` | From | Hosts |
|---|---|---|
| `journald` | the systemd journal | all agents |
| `docker` | container logs: journald driver (`CONTAINER_NAME`) or the Docker API (json-file driver) | Vincent, Rinoa, Aerith (journald); Terra, Quistis (json-file) |
| `traefik-access` | Traefik's access log in the `traefik_traefik-logs` volume | Rinoa |
| `ucg-firewall` | syslog and SIEM (CEF) events from the UniFi gateway, `host="ucg"` | Vincent |

Raw volume is about 250 MB a day (Rinoa 155 MB journal and 70 MB Traefik,
Vincent 25 MB, Aerith 3 MB, Terra 1.5 MB), so 30 days stays well under 10 GiB.

### Labels

Only these labels are stored: `host`, `source`, `unit`, `container`, `level`
(journal priority). Loki adds `service_name`, and the file source adds a fixed
`filename`. Keep it that way: a label with many values (status code, client
address, path, user) makes a stream per value. Parse those at query time:

```logql
{source="traefik-access"} | pattern `<client> - <_> [<_>] "<method> <path> <_>" <status> <_>` | status >= 500
```

Instance units are folded to their template (`sshd@12-1.2.3.4:22-...service`
becomes `sshd@.service`), session scopes to `session.scope`, transient units to
`transient.<type>`, and kernel messages get `unit="kernel"`.

The fragments in `shared/alloy/` are shared by both agent modules. Validate a
change with `alloy validate` (the NixOS build runs it too) and
`ALLOY_BIN=$(which alloy) uv run python -m unittest tests.test_alloy_module`.

## Retention and size

Loki's compactor deletes chunks older than 30 days (`retentionDays`). Loki has
no size cap; at this volume none is needed. Vincent's hourly Gotify disk alert
(85 % of `/`) catches runaway growth. Check usage with
`sudo du -sh /var/lib/loki`. Agents replay at most 12 hours after an outage,
and Loki rejects lines older than 7 days.

## Alerts

Rules are files: `modules/nixos/services/logging/alerts/log-rules.yaml`, plus a
"host silent" rule generated from `grafana.expectedHosts`. They are read-only
in the UI. All go to the `gotify` contact point (a webhook to Gotify on
Vincent, application `grafana-alerts`), grouped by alert and host, repeating
every 12 hours while firing.

| Rule | Fires when |
|---|---|
| Host silent for 30 minutes | a host in `expectedHosts` sent no lines for 30 min |
| systemd unit failed | `init.scope` or a user manager logs `<unit>: Failed with result` |
| OOM kill | the kernel or systemd-oomd kills a process |
| sshd failure burst | more than 10 failed SSH logins on a host in 10 min |
| Traefik 5xx spike | more than 25 5xx responses in 5 min, for 5 min |

After deploying Terra, Barrett or Quistis, add it to `expectedHosts` in
`hosts/nixos/vincent/default.nix`.

## Deploy runbook

Order: secrets, Vincent, the Traefik route, Rinoa and Aerith, the pyinfra
hosts, then UniFi. Vincent's build fails its sops check until the secrets exist.

### 1. Secrets

Add three keys to `modules/nixos/security/sops/common.yaml`
(`sops modules/nixos/security/sops/common.yaml`):

```yaml
services:
    grafana:
        admin_password: "<a new password for user admin>"
        secret_key: "<openssl rand -hex 32>"
        gotify_token: "<token of Gotify application grafana-alerts>"
```

`secret_key` signs data source secrets; never change it once Grafana has
started. For `gotify_token`: the Vincent rebuild also creates the Gotify
application `grafana-alerts`. Until you have its token, put any placeholder in;
after the first switch, read the real one with
`sudo cat /var/lib/docker-containers/gotify/tokens/grafana-alerts.token`, put it
in sops and run `flake-rebuild vincent` again.

Check: `nix build .#nixosConfigurations.vincent.config.system.build.sops-nix-manifest`
succeeds.

### 2. Vincent (P1 store, P4 syslog, P5 alerts)

```sh
flake-rebuild vincent
systemctl status loki grafana alloy --no-pager
curl -s http://192.168.1.185:3100/ready
curl -s http://192.168.1.185:3000/api/health
curl -s http://192.168.1.185:3002/health   # includes Loki, Grafana, Alloy
```

In Grafana (Explore, data source Loki), this should return Vincent's journal
and its containers (gotify, uptimekuma, forgejo runners):

```logql
sum by (source, container) (count_over_time({host="vincent"}[5m]))
```

Alerting > Alert rules shows the folder `Logging` with five rules. Test the
contact point under Alerting > Contact points > gotify > Test; a message
reaches the Gotify app.

### 3. Traefik route and DNS

The Grafana router and service are in `traefik/config/config.yml` (LAN only, `secured`).

Pi-hole: Local DNS > DNS Records, `grafana.local.solivan.dev` to
`192.168.1.110`. Then `flake-rebuild rinoa` (step 4 does it).

### 4. Rinoa and Aerith (P1 agents, P2 Traefik log)

```sh
flake-rebuild rinoa
flake-rebuild aerith
```

Checks in Grafana:

```logql
sum by (host, source) (count_over_time({host=~"rinoa|aerith"}[5m]))
{host="rinoa", source="traefik-access"}
```

The second should show requests from the last minutes only. The agent starts
at the end of the 15 GB access log; if it shows lines from weeks ago, stop
`alloy` on Rinoa at once. If the access-log stream is empty, check
`journalctl -u alloy` on Rinoa for a permission error: the log must be
readable by others (`sudo ls -l /var/lib/docker/volumes/traefik_traefik-logs/_data`).

### 5. Terra, Barrett, Quistis (P3)

```sh
flake-rebuild terra
flake-rebuild barrett
flake-rebuild quistis
```

Each run adds Grafana's apt repository and installs `alloy`. Check on the host:
`systemctl status alloy` and `curl -s 127.0.0.1:12345/-/ready`. Then in Grafana:

```logql
sum by (host, source) (count_over_time({host=~"terra|barrett|quistis"}[5m]))
```

Terra and Quistis also show `source="docker"`. Add the hosts to
`expectedHosts` and rebuild Vincent.

### 6. UniFi gateway (P4)

UniFi Network 9.x. Menus move between releases; these match Network 9.3.

1. Settings > CyberSecure > Traffic Logging. Next to **Activity Logging
   (Syslog)**, choose **SIEM Server**. Server `192.168.1.185`, port `514`.
   Pick the categories (Firewall default policy, Triggers, Security
   detections, Admin activity, Clients, Devices). Apply.
2. Settings > Control Plane > Integrations may show the same **Activity
   Logging (Syslog)** setting on other releases; set the same server there if
   the first menu is missing. Those events come in CEF.
3. Firewall hits: Settings > Policy Engine (or Firewall & Security >
   Zone-Based Firewall), edit each policy to record and turn on **Syslog
   Logging**. Logging every allow rule is loud; start with block rules.

Check:

```logql
{source="ucg-firewall"}
```

The gateway sends CEF lines that start with the date (`Dec 22 19:14:30 Home-Gateway
CEF:0|Ubiquiti|...`), with no syslog priority header. Neither RFC 5424 nor RFC 3164 accepts
that, so the listener uses Alloy's `raw` format, which stores each line as it arrives. `raw`
is experimental, so the module starts Alloy with `--stability.level=experimental` when
`ucgSyslog` is on. Useful filters: `{source="ucg-firewall"} |= "Threat"` for IPS events
and `|= "Wired Client"` for connects and disconnects.

If nothing arrives: `sudo journalctl -u alloy | grep -i syslog` on Vincent,
and `sudo tcpdump -ni ens18 udp port 514` to see whether the gateway sends.

### Rollback

Disable the module options on the host and rebuild. Loki's data stays in
`/var/lib/loki`, Grafana's in `/var/lib/grafana`; delete them only when you
are done with the history. On a pyinfra host: `sudo systemctl disable --now alloy`.

## P6: daily log digest (not built)

Idea: a daily job asks a local model on Terra to summarise the last 24 hours
of `level=~"err|crit|alert|emerg"` lines and unit failures per host, and sends
the summary to Gotify. Open questions: which model and context size, how to
cap the input (top N distinct messages per host via `topk` on
`count_over_time`), and whether it runs on Vincent or Terra. Not scheduled.
