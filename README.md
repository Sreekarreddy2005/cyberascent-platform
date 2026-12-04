# CyberAscent platform

Approval portal, background jobs, AI model gateway, knowledge base and analytics for cyberascent.com.
Agents propose, people approve, the platform publishes. It never states a price.

## Start

```bash
cp .env.example .env
docker compose up -d --build
docker compose exec web python -m app.cli create-user you@example.com "Your Name" admin
```

Open http://localhost:8000, sign in, and scan the QR code with an authenticator app.

Development rules, layout and status: [CLAUDE.md](CLAUDE.md).
