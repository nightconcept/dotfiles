# Image-scan ignore list (docs/docker.md, "Image scanning").
#
# One entry per vulnerability ID. Every entry needs a reason and an expiry
# date (YYYY-MM-DD). The scanner renders this file to .trivyignore.yaml; Trivy
# stops applying an entry after its date, and the next scan reports the entry
# as expired once in Gotify and every night in the journal.
#
# Optional: `purls` or `paths` narrow an entry to one package or file, as in
# Trivy's .trivyignore.yaml.
#
#   "CVE-2026-12345" = {
#     reason = "Only the admin UI reaches the parser, and it is LAN only.";
#     expires = "2027-03-01";
#     purls = ["pkg:golang/example.com/parser"];
#   };
#
# Terra reads this file too: its pyinfra deploy runs `nix eval --json --file`.
{
}
