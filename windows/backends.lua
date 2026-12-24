yuki.backends {
  scoop = {
    enabled = true,
    cleanup = "zap",
    buckets = { "extras", "nerd-fonts", "versions", "nonportable" },
  },
  npm = { enabled = true },
  -- upgrade = false: winget upgrade --all would update every app on the machine.
  winget = { enabled = true, upgrade = false },
}
