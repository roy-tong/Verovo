# Verovo 1.12.3

Verovo 1.12.3 fixes the legacy `verovo-buyer-ledger` 1.9.0 migration path and adds a doctor check for incomplete installs.

On pip 21, one `pip install --upgrade verovo verovo-buyer-ledger` installs the new `verovo` first and then removes `buyer_ledger/__init__.py` while uninstalling the legacy alias. The supported migration is:

```bash
pip uninstall -y verovo-buyer-ledger
pip install --upgrade verovo verovo-buyer-ledger
```

`verovo-ledger doctor` checks that `buyer_ledger.__file__` exists and that the `verovo` distribution version matches `buyer_ledger.__version__`; it reports the repair command instead of treating a namespace package as a working install.

The `verovo-buyer-ledger` PyPI project and pending publisher are now configured. The 1.12.2 compatibility alias is available on PyPI; the v1.12.3 tag predates the re-enabled `buyer-ledger/.pypi-ready` marker, so a 1.12.3 alias was not uploaded. The 1.12.2 alias depends on `verovo>=1.9.1` and remains compatible with verovo 1.12.3. Future tags publish the alias, and the release workflow checks that the PyPI project exists before the compatibility upload.

Verification: 455 buyer-ledger tests and 921 healthcheck tests pass. No supplier bill, buyer acceptance or economic value is claimed.
