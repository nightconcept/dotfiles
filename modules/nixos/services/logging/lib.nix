# Firewall helper shared by the logging modules: admit a port from a list of
# IPv4 sources only, for both the iptables and the nftables firewall.
# Returns a value for `networking.firewall`.
{lib}: {
  allowFrom = config: {
    proto,
    port,
    sources,
  }: let
    nft = config.networking.nftables.enable;
  in {
    extraInputRules = lib.mkIf nft (lib.concatMapStrings (source: ''
        ip saddr ${source} ${proto} dport ${toString port} accept
      '')
      sources);
    extraCommands = lib.mkIf (!nft) (lib.concatMapStrings (source: ''
        iptables -A nixos-fw -p ${proto} -s ${source} --dport ${toString port} -j nixos-fw-accept
      '')
      sources);
  };
}
