# Jyansou agent guidance

## Production deployment

- Never deploy merely because code was changed or committed. Deploy only after the user explicitly requests a production deployment.
- On this Windows workstation, use Alibaba Cloud Workbench CLI directly for production access. Do not try `ssh jyansou-ecs` first, wait on an SSH passphrase prompt, or troubleshoot `ssh-agent` unless the user specifically asks to use SSH.
- The Workbench executable is `C:\Program Files\workbench\workbench.exe`; the ECS instance is `i-2vc4gganv4h6dhkf93cy` in `cn-chengdu`. The first connectivity check should be an `exec` call running `whoami`, as documented in `docs/deployment.md`.
- The production deployment entry point is `deploy/scripts/deploy-production.ps1`. Run it from Windows PowerShell with Alibaba Cloud Workbench CLI credentials already configured.
- Before deployment, run the relevant local tests, commit the intended changes, and push them to `origin/main`.
- Prefer a full target SHA: `powershell -ExecutionPolicy Bypass -File .\deploy\scripts\deploy-production.ps1 -TargetCommit <full-sha>`.
- The script validates local `main`, `origin/main`, the clean production checkout, service health, and the target commit. It then creates a timestamped PostgreSQL backup, performs a fast-forward-only pull, installs locked production dependencies, checks and applies migrations, collects static files, restarts Gunicorn, and verifies all three HTTPS endpoints.
- If any phase fails, stop. Do not force-reset the production checkout, discard server changes, bypass a failed check, or automatically restore the database. Report the failed phase and its output to the user.
- Never print, copy, request, or store SSH private keys, database passwords, Django secrets, WeChat AppSecret values, or `/etc/jyansou/jyansou.env` contents.
- A successful server deployment does not publish Mini Program UI changes. Uploading a WeChat development version, submitting it for review, and releasing it are separate user-authorized actions.

The manual recovery and first-install runbook remains in `docs/deployment.md`.

## Bot Windows access

- Before doing any work on the dedicated Bot Windows machine, read the repository-root `AGENTS.local.md` if it exists. It contains workstation-specific Tailscale and SSH connection details.
- `AGENTS.local.md` is local-only operational documentation and must never be committed.
- Never read, print, copy, or commit SSH private-key contents, access tokens, passwords, or other secrets. A private-key path may be used by SSH without inspecting the key itself.
- The Bot Windows machine is only the WeChat relay/runtime. It is not the Django production server; production access and deployment must continue to follow the Alibaba Cloud Workbench instructions above.
