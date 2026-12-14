# Visible Worker: paired release provisioning

The Console checkout is engineering source only. The system attachment
worker (8793, CDP 9224) runs as console-mcp-visible from a reviewed paired
Console and Browser release. No smartresponse supplementary group or read
ACL on either repository is required. Existing desktop IPC and private
review-image state permissions are separate from repository ownership.

The installer is provision/install-visible-runtime.sh in a reviewed,
root-owned Infrastructure package containing service/console-mcp-visible-worker.service.
Do not execute a mutable engineering checkout as root. The caller must
already have a qualified, installed pair and explicitly authorize the
deployment. Invoke the packaged installer with the exact 40-character
Console and Browser SHA, in that order. It does not qualify a candidate
or create a release. The Console release must contain the wrapper's
paired-release contract and --check-release preflight; older releases
do not satisfy this contract. It verifies root custody of entrypoints
and checks readability as the worker identity before publishing.

The installer replaces 99-release-worker.conf with the selected wrapper,
Console root, and worker entry. The service executes the wrapper directly
from the protected Console release. It preserves existing desktop setup,
copies only the worker token, restarts the visible attachment worker,
and does not exchange checkout dist or restart Console/isolated Browser.
Desktop IPC group changes apply on a separately authorized Console restart.
Retain the existing release and prior unit/drop-in/config for rollback
before running the installer; restore them and restart only the affected
visible worker if health or native acceptance fails. Never replay a
historical deployment transaction.

Offline regression: python3 -I -B qualification/visible-worker-release-regression.py.
This does not establish live installation or native browser acceptance.
The already working emergency /opt/console-mcp-deploy/visible-worker wrapper
may remain until an explicitly authorized paired release rollout; remove
that unused artifact only after verifying no runtime refers to it.


M9: Both graphical-session units are now sourced from the same protected
Infrastructure package at service/user/. The installer checks their root
custody before publishing, with no fallback to Console copies. The former
flat desktop-agent duplicate is removed. Their contents are unchanged:
the user monitor and desktop agent still reference the legacy engineering
checkout. Migrating those entrypoints to a sealed Console release requires
separate desktop session compatibility and native acceptance. This source
migration alone does not authorize running the installer.
