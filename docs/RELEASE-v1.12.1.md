# Verovo 1.12.1

Verovo 1.12.1 fixes the `verovo-buyer-ledger` compatibility distribution. Its version now tracks the unified `verovo` release, so upgrading from the legacy 1.9.0 overlapping wheel replaces `buyer_ledger` files instead of leaving two distributions owning the same module. The ownership tests upgrade from every historical overlapping wheel with an isolated virtual environment, and the shared floor is `ovo-lab>=1.1.1`.

Verification: 919 healthcheck and 454 buyer-ledger tests pass; the clean-install check (Python 3.12) covers the compatibility version, family install, module ownership, uninstall and runtime integration. No supplier bill, buyer acceptance or economic value is claimed.
