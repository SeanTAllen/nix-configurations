{
  # The laptop's own age key, created at install. sops-nix decrypts secrets
  # with it at boot. Declaring a secret also needs sops.defaultSopsFile; see
  # AGENTS.md.
  sops.age.keyFile = "/var/lib/sops-nix/key.txt";
}
