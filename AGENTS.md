# Andaaz maintenance

Use Python 3.12, uv sync --locked --extra media, Node 22.14+ (22.x), npm ci in frontend.
Run python scripts/check.py before release. Keep sample fixtures public and clearly synthetic.
Run private work through owner checks. Preserve raw evidence and conditional writes.
Never commit local credentials, real recordings, weights or .andaaz. Never log signed URLs.
Check git rev-list --count HEAD before committing. The initial hackathon release has a
16-commit ceiling including deployment, real verification and release notes. Inspect staged
changes and run python scripts/scan.py before ordinary pushes. Never rewrite published history.
