# site-monitor

Checks the VPS sites every 5 minutes from GitHub Actions and emails when a site
goes down, every hour while it stays down, and when it comes back.

- Sites: `sites.json`
- Run a test email: Actions → Site monitor → Run workflow → tick "Send a test email".
- Secrets: `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASS`, `ALERT_TO`.
