# Worktrunk (`wt`): git worktree manager for parallel agent work.
# https://worktrunk.dev
#
# Harness integration (Claude Code, Codex, Pi, OpenCode) is NOT set here.
# Home Manager's claudeCodeIntegration writes programs.claude-code.settings,
# which would fight the mutable ~/.claude/settings.json that claude-code.nix
# seeds. Agents install their own plugin per harness with
# `wt config plugins <harness> install` (see the home repo's orchestrate skill).
{
  config,
  lib,
  ...
}: let
  moduleLib = import ../../../lib/module {inherit lib;};
  inherit (moduleLib) mkBoolOpt;
in {
  options.modules.home.programs.worktrunk = {
    enable = mkBoolOpt false "Enable Worktrunk (wt) git worktree manager";
  };

  config = lib.mkIf config.modules.home.programs.worktrunk.enable {
    programs.worktrunk = {
      enable = true;
      # Shell integration (fish/zsh/bash) follows home.shell.* defaults.
      settings = {
        # Home Manager owns the shell init; skip wt's own prompt to install it.
        skip-shell-integration-prompt = true;
        # Default layout: sibling dir `<repo>.<branch>` next to the repo.
        # Copy gitignored files into a new worktree only when the repo opts in
        # with a .worktreeinclude file, so big build dirs are not copied by accident.
        post-start = {
          copy = "wt step copy-ignored --require-include";
        };
      };
    };
  };
}
