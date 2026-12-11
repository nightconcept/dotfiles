# Forgejo Actions health: an HTTP endpoint for Uptime Kuma.
#
# Container checks see a runner container that is up but cannot run jobs (a
# wedged docker-in-docker kept Linux CI down for days in December 2026). This
# endpoint asks Forgejo's database what actually matters: are the expected
# runners polling, and is any job waiting for a runner. It answers 503 with the
# reasons, so Uptime Kuma's Gotify alert says what is starved.
{
  config,
  lib,
  pkgs,
  ...
}: let
  forgejo = config.modules.nixos.docker.containers.forgejo;
  cfg = forgejo.ciHealth;
  endpoint = pkgs.writeText "forgejo-ci-health.py" ''
    import http.server
    import subprocess
    import time

    DOCKER = "${pkgs.docker}/bin/docker"
    EXPECTED = ${builtins.toJSON cfg.expectedRunners}
    MAX_WAIT = ${toString cfg.maxWaitMinutes} * 60
    OFFLINE_AFTER = ${toString cfg.offlineAfterMinutes} * 60

    # Status 5 is "waiting": runnable, with every dependency done, but no task yet.
    WAITING_SQL = (
        "select runs_on, count(*), min(created) from action_run_job "
        "where status = 5 group by runs_on"
    )
    RUNNERS_SQL = (
        "select name, max(last_online) from action_runner "
        "where coalesce(deleted, 0) = 0 group by name"
    )


    def query(sql):
        out = subprocess.run(
            [DOCKER, "exec", "forgejo-db", "psql", "-U", "forgejo", "-d", "forgejo",
             "-At", "-F", "|", "-c", sql],
            capture_output=True, check=True, text=True, timeout=20,
        ).stdout
        return [line.split("|") for line in out.splitlines() if line]


    def check():
        now = time.time()
        problems = []
        for runs_on, count, oldest in query(WAITING_SQL):
            waited = now - int(oldest)
            if waited > MAX_WAIT:
                problems.append(
                    f"{count} job(s) waiting for runs-on {runs_on}, oldest {waited / 60:.0f} min"
                )
        seen = {name: int(last or 0) for name, last in query(RUNNERS_SQL)}
        for name in EXPECTED:
            if name not in seen:
                problems.append(f"runner {name} is not registered")
            elif now - seen[name] > OFFLINE_AFTER:
                problems.append(f"runner {name} offline for {(now - seen[name]) / 60:.0f} min")
        return problems


    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path != "/health":
                self.send_error(404)
                return
            try:
                problems = check()
            except Exception as error:  # noqa: BLE001 - report any failure as unhealthy
                problems = [f"check failed: {error}"]
            body = ("\n".join(problems) or "all runners online, no starved jobs").encode()
            self.send_response(503 if problems else 200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format, *args):
            return


    http.server.ThreadingHTTPServer(("${cfg.listenAddress}", ${toString cfg.port}), Handler).serve_forever()
  '';
in {
  options.modules.nixos.docker.containers.forgejo.ciHealth = {
    enable = lib.mkEnableOption "the Forgejo Actions runner and queue health endpoint";

    listenAddress = lib.mkOption {
      type = lib.types.str;
      default = "127.0.0.1";
      description = "Address for the /health endpoint.";
    };

    port = lib.mkOption {
      type = lib.types.port;
      default = 3003;
      description = "Port for the /health endpoint.";
    };

    expectedRunners = lib.mkOption {
      type = lib.types.listOf lib.types.str;
      default = [];
      description = "Runner names that must be polling Forgejo.";
      example = ["vincent-runner-1" "quistis-windows"];
    };

    maxWaitMinutes = lib.mkOption {
      type = lib.types.ints.positive;
      default = 15;
      description = "A runnable job waiting longer than this is reported as starved.";
    };

    offlineAfterMinutes = lib.mkOption {
      type = lib.types.ints.positive;
      default = 10;
      description = "An expected runner silent for longer than this is reported offline.";
    };
  };

  config = lib.mkIf (forgejo.enable && cfg.enable) {
    systemd.services.forgejo-ci-health = {
      description = "Forgejo Actions runner and queue health endpoint";
      after = ["docker.service" "docker-container-forgejo.service"];
      requires = ["docker.service"];
      wantedBy = ["multi-user.target"];
      serviceConfig = {
        ExecStart = "${pkgs.python3}/bin/python ${endpoint}";
        Restart = "on-failure";
        RestartSec = 5;
      };
    };

    networking.firewall.allowedTCPPorts = [cfg.port];
  };
}
