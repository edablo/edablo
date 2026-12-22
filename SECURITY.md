# Security

**Do not report a vulnerability in a public issue.** Write privately to
**security@edablo.com**.

Please include:

- the version (`docker compose exec panel edablo check`);
- the steps to reproduce;
- what an attacker gains.

Test only on your own installation, never on somebody else's. Please do not tell anyone
else about the problem until a fix is released.

## What to expect

We confirm your report, fix the problem, publish a release and then tell the public, with
credit to you if you want it. There is no bounty programme.

## Supported versions

Only the newest release gets security fixes. Update as described in
[selfhosted/README.md](selfhosted/README.md).

## What to keep in mind when you host edablo

- Put it behind HTTPS; see section 4 of the self-hosting guide.
- `.env` and the backups hold every secret of the installation. Keep them private.
- The Baserow container is the data store. Do not publish its port to the internet.

Other questions: see "Support and contact" in the [manual](docs/manual/en/support.md).
