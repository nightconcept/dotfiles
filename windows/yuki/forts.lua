yuki.forts {
  {
    repo = "https://forge.solivan.dev/nightconcept/snowfort",
    -- Read-only forge login: Ember's release files are private. Needs yuki newer than 0.3.2.
    token_file = "~/.config/dgl/forge-read-token",
  },
  -- Private: Yuki reuses the git credential for this host to clone it and to download its
  -- release assets, so the first rebuild on a new machine prompts once.
  { repo = "https://forge.solivan.dev/nightconcept/snowfort-private" },
}
