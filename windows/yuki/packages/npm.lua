-- Claude Code is not here: its native installer keeps it in ~/.local/bin and updates it.
yuki.packages {
  npm = {
    "@google/gemini-cli",
    "@openai/codex",
    "@earendil-works/pi-coding-agent",
    "@openrig/cli",
    "mcp-chrome-bridge",
    "npm-check-updates",
    "t3", -- T3 Code: the server runs as a service, see docs/windows-desktop.md "T3 Code"
  },
}
