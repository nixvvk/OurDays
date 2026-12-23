# Security Policy and Threat Model

## Reporting a Vulnerability

Keep suspected security vulnerabilities, authentication or visibility bypasses, and any potential exposure of family data **out of public GitHub issues, discussions and pull requests**.

1. **Private disclosure channel:** Use **Security → Report a vulnerability** on [`nixvvk/OurDays`](https://github.com/nixvvk/OurDays/security) if private vulnerability reporting is available. If it is unavailable, contact the maintainer through an existing private channel or request one with a neutral message containing zero incident details, and wait for the private channel before describing the issue.
2. **No real family data:** Even in a private report, never attach real family photos, SQLite databases, face indexes, names, addresses, certificates, passwords, session cookies or live server hostnames. Reproduce the finding against the fictional demo (`python3 scripts/try-demo.py`) and include the commit SHA or checkout version, the expected trust boundary and minimal reproduction steps.
3. **Immediate containment:** If a live household installation may have been exposed to an untrusted network, instruct the owner immediately to disconnect port forwarding or untrusted network access, stop the service, rotate administrator passwords, inspect `admin_log`, and preserve existing verified backups before investigating. Do not publish a proof-of-concept exploit against a live album.

---

## Threat Model & Trust Boundaries

Our Days is designed for **one household running an album on its own trusted home network**, not as a multi-tenant cloud service or public website.

| Boundary | Trusted / Allowed | Untrusted / Refused |
| --- | --- | --- |
| **Internet vs. Home LAN** | Loopback and private LAN ranges (`127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.0.0/16`, `::1/128`, `fc00::/7`, `fe80::/10`) reaching an explicitly configured `Host` | Any public IP address (`403`), unrecognized `Host` headers (`403`, blocking DNS rebinding), or cross-origin browser requests where `Origin` does not match `Host` (`403`) |
| **Household Viewer (LAN)** | Browsing visible events/photos, `/tv.html`, marking favourites, downloading metadata-stripped print copies, editing event titles/notes, hiding photos, and uploading new batches (with private continuation IDs) | Viewing hidden photos, viewing photos held by privacy/document screening, unhiding photos, restoring removed events, permanently deleting photos, reading originals, or reading home coordinates and birth dates |
| **Signed-in Administrator (LAN)** | Reviewing held imports and privacy/document flags, returning hidden photos, deleting photos permanently, configuring backups, running Training rounds, and managing members, settings and administrator accounts | Unauthenticated `/api/admin/*` requests (`401`), non-LAN forwarded client addresses (`403`), or password-protected account changes without re-entering the acting administrator's current password |
| **Local ML & OCR Workers** | Separate local child processes reading resampled album JPEGs and SHA-256-verified model files on disk with offline flags set | Outbound network access at runtime, telemetry, direct access to `album.sqlite3`, access to `uploads/originals/`, or failing open once privacy screening is enabled |

### Data & Visibility Isolation

- **Hidden, held and deleted photos:** Hidden photos, removed events and uploads awaiting privacy or document review are excluded from `/api/library`, `/api/library/year/*`, `/api/upload-media/*` and `/tv.html`. Permanent deletion (`POST /api/admin/delete`) erases the uploaded display JPEGs, the stored original, favourites, cover votes, face confirmations and active/rollback sidecar rows, keeping only a non-reversible hash and perceptual fingerprint in `removed_photos` so deleted images are not re-imported accidentally.
- **Originals and metadata stripping:** Uploaded originals (`uploads/originals/`) are never served directly by any route. Display copies (`2000`, `800`, `400` px) are freshly encoded JPEGs with EXIF, GPS, ICC comments and XMP removed; print downloads strip location, camera and descriptive metadata before serving.
- **Private household context:** Home coordinates (`grouping.homes`) and member birth dates (`person_birthday`) stay inside `album.sqlite3` and are never sent to album pages, `/tv.html` or import apps.

---

## Administrator Authentication & Sessions

- **Password hashing:** Administrator passwords (10 to 1,000 characters) are hashed with `PBKDF2-HMAC-SHA256` using **600,000 iterations** and a 16-byte cryptographic random salt (`album/hosting/shared_edits.py`). Verification uses constant-time `hmac.compare_digest`, and sign-in attempts for unknown usernames run a dummy hash check to avoid timing side channels. Passwords are typed interactively in a terminal (`add-admin`) or over the sign-in form and are never written to logs, command-line arguments or environment variables.
- **Brute-force lockout:** Five wrong password attempts within 15 minutes across sign-in or password-reconfirmation endpoints trigger a global 15-minute `429` lockout, with a 1-second delay on every failed check.
- **Session cookies:** `POST /api/admin/login` and `POST /api/admin/setup` issue a 32-byte random token in a per-album cookie (`album_admin_<port>` or `album_admin_<port>_<id>`) scoped strictly to `Path=/api/admin/; HttpOnly; SameSite=Strict; Max-Age=43200` (12 hours), adding `Secure` whenever served over HTTPS or an authorized local HTTPS proxy, so two albums on one computer do not sign each other out. The same token is also sent in `album_admin` for compatibility with import apps up to Preview 4.4; each album reads its own cookie first, and sign-out clears `album_admin` only when it holds that session's token. Only the SHA-256 digest of the session token is stored (in `album.sqlite3.sign-ins.sqlite3` for named accounts so sign-ins survive restarts; changing a password, signing out, removing an account or restoring a backup invalidates sessions). Every `/api/admin/*` response sets `X-Robots-Tag: noindex, nofollow` and `X-Content-Type-Options: nosniff`.

---

## Transport Security & Reverse Proxy (`X-Forwarded-*`) Rules

Plain HTTP leaves LAN traffic (including sign-in passwords) unencrypted. Native macOS and Windows importers accept plain `http://` **only** for loopback or private IPv4 literals, never follow HTTP redirects, and require `https://` for hostnames, member creation (`POST /api/admin/import/members`) and exact-hash **Check for changes** (`POST /api/admin/import/update/*`).

For encrypted LAN operation, choose one of three modes (mutually exclusive):

1. **Built-in private CA (`home_album.py --https` / `album-service.py install --lan --https`):** Generates an album-specific 366-day root CA (`https/ca.crt`) and 365-day leaf certificate (`https/server.crt`, `https/server.key` mode `0600`), then immediately deletes the CA signing key (`album/home_tls.py`). Household device owners verify the printed SHA-256 fingerprint out-of-band before trusting `ca.crt`. Once `https/` exists, the server refuses to start in plain HTTP mode.
2. **User-supplied certificate (`--https --address https://... --cert-file fullchain.pem --key-file private.pem`):** Serves TLS directly using PEM files stored outside the album folder with owner-only key permissions.
3. **Same-host reverse proxy (`--proxy-url https://photos.example.org`):** Binds the Python HTTP listener strictly to `127.0.0.1` and enforces single-hop forwarding in `home_album.proxy_request`:
   - Accepts requests **only** from peer `127.0.0.1`.
   - Requires a single `X-Forwarded-Proto: https` header.
   - Requires a single `X-Forwarded-For` header containing one valid private home-network IP, matching `X-Real-IP` if present (the proxy must overwrite, never append, client headers).
   - Requires `Host` to match `X-Forwarded-Host` (if sent) and the album's configured host list.
   - Rejects any request carrying a `Forwarded` header.
   - **Spoofing protection when `--proxy-url` is NOT set:** Direct listeners reject any request containing `X-Forwarded-For`, `X-Forwarded-Proto` or `X-Real-IP` with `403`, preventing LAN callers from spoofing proxy headers. The reverse proxy itself must also restrict access to the home network and keep private upload batch URLs out of shared access logs.

---

## Offline Pinned SHA-256 ML Workers

- **Verified one-time provisioning:** Only `album/setup_readers.py` (and `scripts/album-service.py install` / `update`) contacts PyPI and Hugging Face over HTTPS (`SecureRedirect` refuses any `http://` downgrade), verifying exact `--require-hashes` wheel digests (`album/workers.lock`, `scripts/home_service/requirements.lock`) and pinned model byte lengths + SHA-256 digests (`CLIP_FILES` / `prompts.f32`, `REGION_FILE`, `YUNET`, `SFACE`) inside an owner-only `~/.ourdays-readers` directory (`0700`).
- **Offline, sandboxed runtime:** The server and worker subprocesses run with `-I -B`, `ORT_DISABLE_TELEMETRY=1` (plus `onnxruntime.disable_telemetry_events()`), `HF_HUB_OFFLINE=1`, `HF_HUB_DISABLE_TELEMETRY=1` and `DO_NOT_TRACK=1`. `privacy_worker.py` communicates over a length-prefixed pipe receiving only resampled JPEGs and returning nine bounded numeric scores — it never opens `album.sqlite3`, never sees original files or filenames, and makes zero network calls.
- **Fail-closed privacy gate:** Once privacy screening is activated (`privacy_gate` table), any missing worker file, checksum mismatch, subprocess crash or 30-second timeout marks the upload `unavailable` and holds it privately for an administrator; it never fails open to public publication.

---

## Diagnostic Privacy (`scripts/support-report.py`)

When troubleshooting a setup issue publicly, [`scripts/support-report.py`](PRIVACY.md#reporting-a-problem) produces a sanitized JSON summary without making network calls:

- **Without `--database`:** Reports only the OS family (`Linux`, `macOS`, `Windows`), Python/SQLite versions, installed `pillow` / `pillow-heif` release strings (validated against a strict version regex), and the `ALBUM_VERSION` literal from the checkout.
- **With `--database PATH`:** Opens the SQLite file strictly read-only (`?mode=ro`, `PRAGMA query_only=ON`, `PRAGMA trusted_schema=OFF`) and adds only the integer `schema` number, aggregate `upload_rows`, `published_uploads` and `upload_errors` counts, up to three mapped fixed upload error tokens (`DATE_MISSING`, `READ_OR_OCR`, `FORMAT`, `ANIMATION`, `PROCESSING`), and (when background queue tables exist) `processingFailed` plus allowlisted background failure codes.
- **Never collected:** Photo bytes, photo or event IDs, person names, aliases, birthdays, home locations, file paths, hostnames, credentials or raw exception messages. Always inspect the printed JSON before pasting it into an issue.
