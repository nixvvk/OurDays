# What stays private

Our Days runs on the computer your household chooses. You decide which libraries to read and when to send photos. The importers keep local selections and progress. A cloud photo library may download originals to your computer. A folder synced by another app can be copied elsewhere. Choose a private, unsynced folder for an export or a backup.

**Before sending**, check the album address, the people and the dates. A missed or wrongly labelled face can get past a rule. The album receives original files with their embedded metadata, including location when available. Photos can become visible as batches finish. Review and screening tools can make mistakes.

**At home**, treat anyone who can reach the album as a viewer. The administrator password protects management functions. Plain HTTP leaves network traffic unencrypted. Keep the service on a trusted network. Protect the database, settings, photos, optional face index and backups together. A copy someone saved elsewhere can outlive a deletion.

## Local readers

Standard setup downloads the packages and four pinned models (~660 MB total) before starting the album:

- **OpenCV YuNet** (`233 kB`, MIT) and **OpenCV SFace** (`38.7 MB`, Apache-2.0) from Hugging Face for local face detection and comparison;
- **Xenova CLIP ViT-B/32** (`608 MB`, MIT; see OpenAI CLIP terms) from Hugging Face for local scene, document and screenshot cues;
- **NudeNet 3.4.2** (`320n.onnx`, `12.2 MB`, inside the publisher’s PyPI wheel) for local exposure checks, plus pinned Python wheels (`Pillow`, `pillow-heif`, `NumPy`, `opencv-python-headless`, `onnxruntime`, `tokenizers`) from PyPI. **Tesseract OCR** with English data (`eng`, Apache-2.0) is installed locally from your operating system package manager or official installer.

PyPI and Hugging Face see those setup download requests. **The album service is offline afterwards.** Only the setup step downloads packages or weights; the running server and both reader workers execute locally in a separate private environment (`~/.ourdays-readers`) and never send photos, face vectors or decisions off your computer. Treat the local face index and any restored copies of it as private. Starting a reader does not turn on automatic naming or automatic hiding.

**Built-in starting parameters are aggregate numbers only.** Default thresholds and weights for privacy holds, documents, series grouping, covers and face review are shipped as numeric parameters so screening and grouping work from the first import. No family photos, face prints, names, locations or identifiers are ever included in the repository. Who is who comes solely from your household’s own imported library tags and explicit confirmations, and your Training rounds fine-tune the parameters locally.

The terms of NudeNet 3.4.2 are unclear. Its PyPI packaging says MIT and the repository says AGPL-3. Setup downloads the 320n weights directly in the publisher’s PyPI wheel. See the [component notices](THIRD-PARTY-NOTICES.md#screening-detector) and the [manual alternative](album/SETUP.md#1-get-the-code) before installing.

## Reporting a problem

GitHub issues are public. Use the fictional demo when possible. Keep screenshots, logs, names, locations, dates of birth, addresses, identifiers, private paths, files and credentials out of issues. For a security concern follow [the private reporting guide](SECURITY.md).

Run the following from the repository root using the same Python environment as the server. On Windows use `python` if needed.

```sh
python3 -I scripts/support-report.py
```

This prints the operating system family and tool versions. The checkout version describes the source here. It can differ from the running album. A missing version appears as `null`.

Optionally add `--database PATH` using the local album database. The quick start stores `album.sqlite3` inside the chosen album folder. This opens it read-only and adds the schema number, upload row counts and up to three error categories from the most recent failed upload rows. These counts include upload history and can differ from the visible album. Missing or incompatible data produces a fixed code.

Review the output before you share it. You can omit any field, especially counts. The command sends nothing. Paste only the JSON output you have checked. Do not copy the command line, terminal prompt, file path or other terminal text.
