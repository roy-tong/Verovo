# Verovo 1.12.2

Verovo 1.12.2 publishes the unified `verovo` distribution to PyPI. The `verovo-buyer-ledger` compatibility distribution keeps the same version so an upgrade from the legacy 1.9.0 overlapping wheel replaces `buyer_ledger` files instead of leaving two distributions owning the same module.

The compatibility distribution is **not published yet**. Its 1.12.2 upload was rejected by PyPI with `400 Non-user identities cannot create new projects`, because the project and its trusted publisher are not configured. The `buyer-ledger/.pypi-ready` gate was removed after that run, so a later tag skips the compatibility upload rather than failing the unified release. Re-open the gate only after the PyPI project and pending publisher exist.

Verification: 919 healthcheck and 454 buyer-ledger tests pass; the clean-install check (Python 3.12) covers the compatibility version, family install, module ownership, uninstall and runtime integration. These are local checks; they do not prove that `verovo-buyer-ledger` is installable from PyPI. No supplier bill, buyer acceptance or economic value is claimed.

## Legacy 1.9.0 migration

`verovo-buyer-ledger` 1.9.0 owned `buyer_ledger/__init__.py`. On pip 21, a single
`pip install --upgrade verovo verovo-buyer-ledger` installs the new `verovo`
first and then removes that file while uninstalling the legacy alias, leaving
`buyer_ledger` as a namespace package. The supported migration is:

```bash
pip uninstall -y verovo-buyer-ledger
pip install --upgrade verovo verovo-buyer-ledger
```

`verovo-ledger doctor` checks that `buyer_ledger.__file__` exists and that the
`verovo` distribution version matches `buyer_ledger.__version__`; it reports the
repair command instead of treating a namespace package as a working install.
