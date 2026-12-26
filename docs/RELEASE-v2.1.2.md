# Verovo 2.1.2

Build compatibility patch over 2.1.1. Offline `--no-isolation` wheel builds work without `wheel` metadata or Cargo and fall back to pure Python. Platform release jobs with Cargo still build, smoke-test and publish wheels containing `verovo-kernel`.
