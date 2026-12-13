# Verovo 1.12.3

Verovo 1.12.3 fixes the legacy `verovo-buyer-ledger` 1.9.0 migration path and adds a doctor check for incomplete installs.

On pip 21, one `pip install --upgrade verovo verovo-buyer-ledger` installs the new `verovo` first and then removes `buyer_ledger/__init__.py` while uninstalling the legacy alias. The supported migration is:

```bash
pip uninstall -y verovo-buyer-ledger
pip install --upgrade verovo verovo-buyer-ledger
```

`verovo-ledger doctor` checks that `buyer_ledger.__file__` exists and that the `verovo` distribution version matches `buyer_ledger.__version__`; it reports the repair command instead of treating a namespace package as a working install.

The release workflow also checks that the `verovo-buyer-ledger` PyPI project exists before attempting the compatibility upload. The project and its trusted publisher are still external setup; the unified `verovo` package publishes normally.

Verification: 455 buyer-ledger tests and 921 healthcheck tests pass. No supplier bill, buyer acceptance or economic value is claimed.
