---
title: "Ready Docker image: licences and source code"
summary: Decision page before publishing ready Our Days Docker images. Lists what is inside the image, quotes licence duties, compares ways to provide source code, covers pillow-heif and PyPI wheels, and names questions for a lawyer.
type: overview
audience: [developer, agent]
sources: [Dockerfile, THIRD-PARTY-NOTICES.md, scripts/home_service/requirements.lock, .github/workflows/docker-image.yml]
verified: 09458bd
---

# Ready Docker image: licences and source code

**Decision page, not legal advice.** Before Our Days publishes ready-made Docker images on GitHub Container Registry (GHCR), we have to put the licences and source code for everything inside the image in order. Today families build the image themselves from `Dockerfile`, so they download Debian, Python, FFmpeg, Tesseract and the Python wheels directly. Once we publish a built image, *we* are distributing all of those binaries.

This page does not change code or publishing settings. It states what is in the image built by the `docker-image.yml` dry run (`51234880531`, commit `03caf5b`), quotes the licence terms that create duties, compares ways to provide the source code, examines `pillow-heif` and PyPI wheels, and names the questions that still need a lawyer.

## 1. What is in the image

The dry-run build from `Dockerfile` produces two architectures with **no AI models or reader packages bundled** (`0` ONNX files, `/data/readers` empty):

- `linux/amd64`: **669.6 MiB** unpacked (**243.6 MiB** gzip), **309** Debian binary packages.
- `linux/arm64`: **649.5 MiB** unpacked (**236.3 MiB** gzip), **306** Debian binary packages.

The only Debian package differences between architectures are three Intel/x86 graphics libraries present on `amd64` only (`libdrm-intel1`, `libpciaccess0`, `libvpl2`) and a binary-rebuild suffix on `grep` (`3.11-4` on `amd64`, `3.11-4+b1` on `arm64`, from the same Debian source package `grep 3.11-4`).

Every file in the image belongs to one of four groups:

| Group | What is installed | Licences found | Main duties when we distribute binaries |
|---|---|---|---|
| **Our Days + place names** | `/opt/ourdays/album`, `LICENSE`, `THIRD-PARTY-NOTICES.md`, `album/locales/places.json.gz` (derived from GeoNames) | MIT; GeoNames data under **CC BY 4.0** | Keep MIT copyright and permission notice; keep CC BY 4.0 attribution, link, licence notice, and note of changes. |
| **CPython 3.12 + `pip`** | `/usr/local/` from `python:3.12-slim-trixie` (compiled from python.org source, outside `dpkg`) and `pip==25.0.1` | **PSF-2.0** (CPython); **MIT** (`pip` and its vendored permissive libraries) | Keep PSF licence and copyright notice; keep `pip` notices. No copyleft source duty, though shipping the tarballs is small (~21.7 MiB). |
| **PyPI packages** | `Pillow==13.0.0` (18 bundled `.so` libs) and `pillow-heif==1.9.0` (3 bundled `.so` libs: `libheif`, `libde265`, **`libx265`**) | MIT-CMU + permissive/FTL (`Pillow`); BSD-3-Clause + **LGPLv3** + **GPL-2.0-or-later** (`pillow-heif` wheel) | Notice + licence texts + **Corresponding Source** for `pillow-heif`'s bundled C/C++ libraries (see Section 3). FreeType FTL requires documentation credit. |
| **Debian 13 (`trixie`) packages** | 309 binary `.deb` packages on `amd64` / 306 on `arm64`, from **223 unique Debian source packages** (`ffmpeg`, `tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-osd`, base OS, transitive libs) | Mix of **GPLv2 / GPLv2+**, **GPLv3 / GPLv3+**, **LGPLv2.1 / LGPLv3**, **MPL-2.0**, **Apache-2.0**, **MIT / BSD / Zlib / FTL / Public Domain** | Keep copyright notices, licence texts, and Apache `NOTICE` texts; provide **Corresponding Source** for all GPL, LGPL and MPL packages at the same place or with guaranteed availability. |

### Exact licence clauses and what they ask of us

Below are the clauses that govern the image. Every quote is verbatim from the upstream licence text.

#### GNU GPL version 2 (examples: `dpkg`, `apt`, Debian's GPL `ffmpeg` build, `libx264-164`, `libx265-215`, `libxvidcore4`, `libvidstab1.1`, `librubberband2`, `libdvdnav4`, `libdvdread8t64`, `mawk`; plus `libx265` inside the `pillow-heif` wheel)

**Duty 1 — Keep notices and supply the licence text** (GPLv2 §1, applied to binaries via §3):

> "You may copy and distribute verbatim copies of the Program's source code as you receive it, in any medium, provided that you conspicuously and appropriately publish on each copy an appropriate copyright notice and disclaimer of warranty; keep intact all the notices that refer to this License and to the absence of any warranty; and give any other recipients of the Program a copy of this License along with the Program."

**Duty 2 — Provide complete corresponding machine-readable source code** (GPLv2 §3):

> "You may copy and distribute the Program (or a work based on it, under Section 2) in object code or executable form under the terms of Sections 1 and 2 above provided that you also do one of the following:
>
> a) Accompany it with the complete corresponding machine-readable source code, which must be distributed under the terms of Sections 1 and 2 above on a medium customarily used for software interchange; or,
>
> b) Accompany it with a written offer, valid for at least three years, to give any third party, for a charge no more than your cost of physically performing source distribution, a complete machine-readable copy of the corresponding source code, to be distributed under the terms of Sections 1 and 2 above on a medium customarily used for software interchange; or,
>
> c) Accompany it with the information you received as to the offer to distribute corresponding source code. (This alternative is allowed only for noncommercial distribution and only if you received the program in object code or executable form with such an offer, in accord with Subsection b above.)"

And the download clause at the end of **GPLv2 §3**:

> "If distribution of executable or object code is made by offering access to copy from a designated place, then offering equivalent access to copy the source code from the same place counts as distribution of the source code, even though third parties are not compelled to copy the source along with the object code."

Because we distribute the image over the network (not with a §3(b) written offer received from Debian or Docker Hub), **§3(c) does not apply to us**. Offering equivalent access to the exact matching source code **from the same place** (GPLv2 §3(a) + final paragraph) avoids managing 3-year physical-media written offers under §3(b).

#### GNU GPL version 3 (examples: `bash`, `coreutils`, `tar`, `gzip`, `sed`, `grep`, `findutils`, `diffutils`, `libcdio*`, `libreadline8t64`, `libgcc-s1` and `libstdc++6` with GCC Runtime Library Exception)

**Duty — Keep notices, supply the licence text, and provide Corresponding Source** (GPLv3 §6(d)):

> "d) Convey the object code by offering access from a designated place (gratis or for a charge), and offer equivalent access to the Corresponding Source in the same way through the same place at no further charge. You need not require recipients to copy the Corresponding Source along with the object code. If the place to copy the object code is a network server, the Corresponding Source may be on a different server (operated by you or a third party) that supports equivalent copying facilities, provided you maintain clear directions next to the object code saying where to find the Corresponding Source. Regardless of what server hosts the Corresponding Source, you remain obligated to ensure that it is available for as long as needed to satisfy these requirements."

Notice the two extra details in GPLv3 §6(d): we must place **clear directions next to the object code** (for example in the GHCR package description and GitHub Release notes), and **we remain obligated to keep the source available** even if it sits on another server.

#### GNU LGPL version 2.1 and version 3 (examples: `libc6`/glibc, `libgnutls30t64`, `libglib2.0-0t64`, `libmp3lame0`, `libpulse0`, `libsndfile1`, `libzvbi0t64`, `librsvg2-2`, `cairo`; plus `libheif` and `libde265` in `pillow-heif`)

When redistributing standalone LGPL libraries (Debian `.so` packages in the image), **LGPLv2.1 §4** requires complete corresponding source from the same place:

> "If distribution of object code is made by offering access to copy from a designated place, then offering equivalent access to copy the source code from the same place satisfies the requirement to distribute the source code, even though third parties are not compelled to copy the source along with the object code."

When an application is combined or linked with an LGPL library, **LGPLv2.1 §6** requires prominent notice, a copy of the licence, and either corresponding source + relinkable application (§6(a)) or a suitable shared library mechanism (§6(b)):

> "You must give prominent notice with each copy of the work that the Library is used in it and that the Library and its use are covered by this License. You must supply a copy of this License."
>
> "a) Accompany the work with the complete corresponding machine-readable source code for the Library including whatever changes were used in the work..."
>
> "b) Use a suitable shared library mechanism for linking with the Library. A suitable mechanism is one that (1) uses at run time a copy of the library already present on the user's computer system, rather than copying library functions into the executable, and (2) will operate properly with a modified version of the library, if the user installs one, as long as the modified version is interface-compatible with the version that the work was made with."

**LGPLv3 §4** adds the explicit requirement to accompany a Combined Work with **both** the GNU GPL and the GNU LGPL texts (§4(b)):

> "a) Give prominent notice with each copy of the Combined Work that the Library is used in it and that the Library and its use are covered by this License.
>
> b) Accompany the Combined Work with a copy of the GNU GPL and this license document.
>
> ...
>
> d) Do one of the following:
> 0) Convey the Minimal Corresponding Source under the terms of this License, and the Corresponding Application Code in a form suitable for, and under terms that permit, the user to recombine or relink the Application with a modified version of the Linked Version to produce a modified Combined Work, in the manner specified by section 6 of the GNU GPL for conveying Corresponding Source.
> 1) Use a suitable shared library mechanism for linking with the Library."

#### Mozilla Public License 2.0 (example: `libsrt1.5-gnutls`, pulled in by Debian `ffmpeg`)

**Duty — Make source available and tell recipients how to get it** (MPL-2.0 §3.2(a)):

> "If You distribute Covered Software in Executable Form then:
> (a) such Covered Software must also be made available in Source Code Form, as described in Section 3.1, and You must inform recipients of the Executable Form how they can obtain a copy of such Source Code Form by reasonable means in a timely manner, at a charge no more than the cost of distribution to the recipient;"

#### Apache License 2.0 (examples: `tesseract-ocr`, `tesseract-ocr-eng`, `tesseract-ocr-osd`, `openssl` / `libssl3t64`, `libllvm19` under Apache-2.0 with LLVM exception)

**Duty — Supply the licence text and preserve any `NOTICE` file** (Apache-2.0 §4(a), §4(d)):

> "(a) You must give any other recipients of the Work or Derivative Works a copy of this License;"
>
> "(d) If the Work includes a 'NOTICE' text file as part of its distribution, then any Derivative Works that You distribute must include a readable copy of the attribution notices contained within such NOTICE file, excluding those notices that do not pertain to any part of the Derivative Works, in at least one of the following places: within a NOTICE text file distributed as part of the Derivative Works; within the Source form or documentation, if provided along with the Derivative Works; or, within a display generated by the Derivative Works, if and wherever such third-party notices normally appear."

#### Permissive licences (MIT, BSD-2/3-Clause, Zlib, ISC, PSF-2.0, FreeType License) and CC BY 4.0

- **MIT** (Our Days, `pip`, `mesa`, and many Debian libs): *"The above copyright notice and this permission notice shall be included in all copies or substantial portions of the Software."*
- **PSF-2.0 §2** (CPython 3.12): *"provided, however, that PSF's License Agreement and PSF's notice of copyright ... are retained in Python alone or in any derivative version prepared by Licensee."*
- **FreeType License (FTL)** (used in `Pillow`'s bundled `libfreetype` if chosen over GPLv2): requires an explicit credit in documentation ("Portions of this software are copyright The FreeType Project").
- **CC BY 4.0 §3(a)** (`album/locales/places.json.gz` from GeoNames): *"retain ... identification of the creator(s) ... a copyright notice ... a notice that refers to this Public License ... a URI or hyperlink to the Licensed Material ... indicate if You modified the Licensed Material ... and include the text of, or the URI or hyperlink to, this Public License."* (Already present in `THIRD-PARTY-NOTICES.md`.)

### Where we are unsure (and what needs a lawyer)

We should not guess on any of the items below:

1. **Exhaustive licence list for all 309 Debian packages.** We have verified the major copyleft and Apache-2.0 packages above, but we have not yet parsed every `/usr/share/doc/<pkg>/copyright` file inside the built image. Some Debian packages are dual-licensed or contain mixed-licence files. Our Phase 2 script should read every `/usr/share/doc/*/copyright` directly from the built image and fail if any package lacks one. By shipping source for **all 223** Debian source packages rather than trying to filter out permissive ones, we avoid any risk of misclassifying a copyleft package as permissive.
2. **Patent exposure from redistributing video and image codecs (needs a lawyer).** Debian's `ffmpeg` includes `libx264`, `libx265`, and `libxvidcore`; the PyPI `pillow-heif` wheel also bundles `libde265` and `libx265`. Copyright licences (GPL/LGPL) do **not** automatically clear third-party H.264 / H.265 (HEVC) / MPEG-4 patents. Whether a non-commercial open-source project publishing prebuilt container images containing those codecs has patent risk in the jurisdictions where users download them is a question for a lawyer.
3. **GPLv2 vs LGPLv3 combination inside the `pillow-heif` binary wheel (needs a lawyer if we keep that wheel).** As documented in Section 3, `pillow-heif`'s `LICENSES_bundled.txt` declares the binary wheel "GPLv2" while bundling `libheif` (LGPLv3), `libde265` (LGPLv3), and `x265` (whose `source/x265.h` grants GPLv2-or-later while `COPYING` is GPLv2). LGPLv3 is compatible with GPLv3 (via x265's "or any later version"), not GPLv2-only. Switching `Dockerfile` to Debian's `libheif` without `x265` (Section 3, Choice P1) removes this question for `pillow-heif` completely.
4. **Whether a container image is "mere aggregation" or a combined work (needs a lawyer).** Standard industry practice treats unrelated programs installed in a Linux container filesystem (`bash`, `ffmpeg`, `python`, `ourdays`) as an aggregate, so MIT code calling `ffmpeg` as a separate subprocess does not change Our Days' licence. Confirming that assumption — and whether shipping all sources plus relinkable shared libraries is sufficient for LGPL inside a read-only container — is a question for a lawyer.
5. **How long to keep source archives after an old image tag is retired (needs a lawyer).** GPLv2 §3 (final paragraph) and GPLv3 §6(d) require source availability for as long as the binary is offered; if we ever delete an old binary tag from GHCR, a lawyer should confirm whether we can delete its companion source immediately or should keep it for 3 years.
6. **CPython build modifications inside `python:3.12-slim-trixie`.** We verified that CPython is compiled into `/usr/local/` from upstream `Python-3.12.x.tar.xz` (PSF-2.0) rather than installed via `apt`. We have not yet checked whether the official `docker-library/python` build applies any extra patches or installs non-Debian files in `/usr/local/`; Phase 2 should record the exact `python --version` and pin the matching upstream tarball and `docker-library/python` commit.

---

## 2. Ways to offer the sources

### First: is a link to `snapshot.debian.org` enough by itself?

**No.** Pointing users to `snapshot.debian.org` (plus PyPI and python.org) without hosting the matching sources ourselves does **not** satisfy our licence obligations:

1. **Under GPLv2 §3, it is not "the same place".** GPLv2 §3 (final paragraph) permits online source distribution instead of bundling source in the download only when *"offering equivalent access to copy the source code **from the same place**."* `snapshot.debian.org` is a third-party Debian server, not GHCR or GitHub. Nor can we rely on GPLv2 §3(c) (passing on a written offer), because §3(c) applies *"only if you received the program in object code or executable form with such an offer, in accord with Subsection b above"* — and neither Debian nor Docker Hub gives a §3(b) written offer.
2. **Under GPLv3 §6(d), we stay on the hook if `snapshot.debian.org` fails.** GPLv3 §6(d) does allow a different server operated by a third party, **but** ends with: *"Regardless of what server hosts the Corresponding Source, you remain obligated to ensure that it is available for as long as needed to satisfy these requirements."* `snapshot.debian.org` is a volunteer-run archive with strict rate limits and periodic outages. If a user tries to fetch source for a package in our image and `snapshot.debian.org` is down, throttled, or missing a file, **we** are out of compliance.
3. **It misses everything outside Debian.** `snapshot.debian.org` has none of CPython 3.12, `Pillow`, `pillow-heif` (or its bundled `libheif`/`libde265`/`x265`), `pip`, or Our Days itself.

`snapshot.debian.org` is still useful **at build time** (as a fallback if a pinned base image holds a Debian package version that live `deb.debian.org` has already superseded), so our CI can download the exact `.dsc` and `.tar.*` files once and mirror them to our own release storage.

### Measured size of the complete source bundle

We mapped every one of the 309 `amd64` and 306 `arm64` Debian binary packages from dry run `51234880531` against the live Debian 13 (`trixie`, `trixie-updates`, `trixie-security`) `Packages.xz` and `Sources.xz` indices (all 615 binary entries matched with zero unmatched packages), and measured the upstream Python and C/C++ tarballs:

| Component | Exact count | Measured compressed size |
|---|---|---|
| All Debian `trixie` source packages (`.dsc` + `.orig.tar.*` + `.debian.tar.*`, union of `amd64` + `arm64`) | **223** unique source packages | **1,122.4 MiB** (1.10 GiB) |
| CPython `3.12.x` upstream tarball (`Python-3.12.13.tar.xz`) | 1 | **19.8 MiB** |
| PyPI sdists (`Pillow==13.0.0` 44.9 MiB, `pillow_heif==1.9.0` 16.6 MiB, `pip==25.0.1` 1.9 MiB) | 3 | **63.4 MiB** |
| Upstream C/C++ tarballs bundled by `pillow-heif` wheel (`libheif` 2.3 MiB, `libde265` 0.3 MiB, `x265` 2.0 MiB) — *only if keeping PyPI wheel* | 3 (or 0 under Choice P1) | **4.6 MiB** (or **0 MiB**) |
| Our Days source snapshot + generated licence texts + manifest + `SHA256SUMS` | — | **~2–5 MiB** |
| **Total complete source bundle** | **230 archives** | **~1,215 MiB (~1.19 GiB)** |

*Why is the Debian part 1.10 GiB?* Nearly half (**492.8 MiB**, 44%) comes from just two Apache-2.0 source packages: `tesseract-lang` (**335.9 MiB**, because Debian's source tarball holds traineddata for every language even though we install only English + OSD) and `llvm-toolchain-19` (**156.9 MiB**, pulled in transitively by `ffmpeg` → `mesa-libgallium` → `libllvm19`). The next largest are `libmysofa` (77.4 MiB), `mesa` (44.8 MiB), `cairo` (31.1 MiB), `codec2` (30.5 MiB), `pocketsphinx` (29.9 MiB), and `icu` (26.2 MiB). Even keeping all 223 Debian source packages without trying to filter out permissive ones stays around **1.19 GiB** — small enough to automate cleanly and completely immune to licence-classification mistakes.

### Three options compared

| Option | How it works | Size per release | GPLv2 §3 & GPLv3 §6(d) fit | Per-release work | Trade-offs |
|---|---|---|---|---|---|
| **Option A: Companion OCI source image on GHCR** *(recommended)* | Publish `ghcr.io/nixvvk/ourdays:<version>-source` (`FROM scratch`) holding `/sources/debian/`, `/sources/python/`, `/sources/pypi/`, `/notices/`, `/manifest.json`, `/SHA256SUMS`. Add OCI label and GHCR/Release instructions pointing to it. | **~1.19 GiB** in GHCR (public GHCR storage and bandwidth are free; no 2 GiB single-file cap). | **Strongest.** Literally **"the same place"** as `ghcr.io/nixvvk/ourdays:<version>` (satisfies GPLv2 §3 verbatim and GPLv3 §6(d)). Stays tied to the image lifecycle. | **Automated** in `docker-image.yml` (~2–4 min extra CI time). Zero manual steps per release. | Needs `docker` or `oras` (one documented command) to extract rather than a browser click. (Layering Debian sources separately from Our Days sources can also deduplicate unchanged base layers across releases.) |
| **Option B: Source archive attached to the GitHub Release** | Attach `ourdays-docker-sources-<version>.tar` (uncompressed tar of the already-compressed source archives) + `SHA256SUMS.txt` to the GitHub Release for that tag. | **~1.19 GiB** per release today. GitHub Releases caps each individual asset file at **2 GiB** (~0.8 GiB headroom before we would need to split into `.part1.tar` / `.part2.tar`). | **Good under GPLv3 §6(d)** (same GitHub operator, clear link next to the image). Slightly weaker than Option A under a strict reading of GPLv2 §3 "from the same place" because the binary is on `ghcr.io` while the archive is on `github.com`. | **Automated** in `docker-image.yml` (~3–5 min upload). Must watch the 2 GiB per-file cap when bumping Debian or FFmpeg. | **Easiest for a person to download** with a web browser or `curl` without Docker installed. Clutters the Release asset list with a 1.2 GiB file alongside Mac/Windows installers. |
| **Option C: Companion OCI source image (Option A) + GitHub Release archive (Option B)** | Publish `<version>-source` on GHCR **and** attach the `.tar` (or a split `.tar`) to the GitHub Release (or a dedicated `ourdays-image-sources` GitHub repo's Releases). | ~1.19 GiB in GHCR + ~1.19 GiB on GitHub Release. | **Strongest of all:** "same place" on GHCR for GPLv2 §3 **and** plain browser download for anyone without Docker. | **Automated** in `docker-image.yml` (~4–6 min CI time). Same 2 GiB asset-cap watch on the GitHub Release copy. | Duplicates 1.19 GiB across two GitHub services per release; still zero manual work once wired up. |

*(We do not recommend committing source tarballs into a git repository: git history bloats permanently and hits GitHub's 100 MiB file limit.)*

---

## 3. `pillow-heif`, `Pillow`, and PyPI packages in general

PyPI `manylinux` binary wheels are the biggest hidden trap in Python Docker images: `dpkg` never sees them, and PyPI package metadata often lists only the Python wrapper's permissive licence while `auditwheel` silently bundles C/C++ shared libraries inside `<pkg>.libs/`.

We downloaded and unpacked the exact wheels installed by `scripts/home_service/requirements.lock` for Python 3.12 (`linux/amd64` and checked `arm64` metadata) plus the `pillow_heif` source tarball. Here is what is actually inside them.

### `pillow-heif==1.9.0` (major finding)

- **Wheel size:** `5.75 MB` (`amd64`), `6.45 MB` (`arm64`).
- **Python/C wrapper (`pillow_heif/`):** BSD-3-Clause (`pillow_heif-1.9.0.dist-info/licenses/LICENSE.txt`).
- **Bundled native shared libraries inside `pillow_heif.libs/`:**
  1. `libheif-65decb9a.so.1.23.7` (**3.09 MB**) — **LGPL-3.0-or-later**
  2. `libde265-91206b2b.so.0.2.3` (**983 KB**) — **LGPL-3.0-or-later**
  3. **`libx265-4883ecb5.so.217` (22.9 MB!) — GPL-2.0-or-later**
- **What the wheel's own notice says (`LICENSES_bundled.txt`):**
  > `The "pillow-heif" source code is licensed under the BSD-3-Clause license, see LICENSE.txt.`
  > `License for "pillow-heif" binary wheels: GPLv2, due to base library licenses.`
  And it lists only GitHub links to `libheif` `v1.23.7`, `libde265` `v1.1.3`, and `x265` `4.3` — **it does not bundle the GPL or LGPL licence texts inside the wheel.**
- **What the PyPI sdist (`pillow_heif-1.9.0.tar.gz`, 17.4 MB) contains:** It does **not** include the C/C++ source code of `libheif`, `libde265`, or `x265`. Its `libheif/build_libs.py` downloads three external tarballs at build time (`libheif-1.23.7.tar.gz`, `libde265-1.1.3.tar.gz`, `x265_4.3.tar.gz`).
- **What Our Days actually uses:** Production server code (`album/hosting/uploads.py`, `album/hosting/shared_edits.py`) only calls `register_heif_opener()` to **read/decode** uploaded HEIC photos. It never writes/encodes HEIC (`libx265` is an HEVC encoder; only a unit test in `album/test_uploads.py` calls `pillow_heif.from_pillow(...).save(...)` to create a synthetic test file).

That gives us two clean choices for `pillow-heif` inside `Dockerfile`:

- **Choice P1 (Recommended): Build `pillow-heif==1.9.0` from its PyPI sdist against Debian `trixie`'s `libheif-dev` and `libheif-plugin-libde265` (multi-stage `Dockerfile`, decode-only — no `libheif-plugin-x265`).**
  - Debian `trixie` ships `libheif1` (`1.23.6-2~deb13u1`), `libheif-dev`, `libde265-0` (`1.0.15-1+deb13u2`), and `libheif-plugin-libde265` as standard Debian packages in `main`.
  - Why this is much cleaner:
    1. Drops the unused 22.9 MB `libx265` binary from `pillow-heif` (removing the GPLv2-vs-LGPLv3 wheel combination question entirely for `pillow-heif`).
    2. `libheif1` and `libde265-0` become normal Debian packages with `/usr/share/doc/*/copyright` and exact Debian source packages collected by the same mechanism as every other `.deb`.
    3. `pillow-heif` itself is compiled from the exact BSD-3-Clause sdist we archive (so there is zero gap between the binary we ship and the source we provide), and dynamically links Debian's system `libheif1` (directly satisfying LGPLv3 §4(d)(1) shared-library linking).
    4. Keeps `scripts/home_service/requirements.lock` untouched for Mac, Windows, and non-Docker Linux installs.
  - *Verification needed in Phase 2:* Confirm `pillow-heif==1.9.0` compiles cleanly against Debian `trixie`'s `libheif 1.23.6` (using a multi-stage builder so `gcc`/`libheif-dev` stay out of the final runtime image) and passes HEIC upload decoding tests. (Note: Debian `ffmpeg` already includes `libx265-215` via `libavcodec61`, so `x265` still exists in the Debian layer for FFmpeg, where Debian's exact `x265` source package covers it.)
- **Choice P2: Keep the PyPI `pillow-heif` wheel unchanged.**
  - We must ship: `pillow_heif-1.9.0.tar.gz` **plus** the three upstream tarballs pinned in `libheif/build_libs.py` (`libheif-1.23.7.tar.gz`, `libde265-1.1.3.tar.gz`, `x265_4.3.tar.gz` — 4.6 MiB total), **plus** the full texts of GPLv2, GPLv3, and LGPLv3 inside the image (since the wheel omits them).
  - Caveat: We did not build those `.so` binaries ourselves, so we rely on upstream's release wheel having been built strictly from those three tarballs, and the wheel's `GPLv2` vs `LGPLv3` notice should be cleared by a lawyer.

### `Pillow==13.0.0`

- **Wheel size:** `7.14 MB` (`amd64`), `6.52 MB` (`arm64`); sdist: `44.9 MiB`.
- **Wrapper:** MIT-CMU.
- **Bundled shared libraries (`pillow.libs/`, 18 `.so` files):** `libXau`, `libavif` (with `aom`/`dav1d`), `libbrotli*`, `libfreetype`, `libharfbuzz`, `libjpeg`, `liblcms2`, `liblzma`, `libopenjp2`, `libpng16`, `libsharpyuv`, `libtiff`, `libwebp*`, `libxcb`, `libzstd`.
- **Audited `pillow-13.0.0.dist-info/licenses/LICENSE` (70 KB, bundled inside the wheel):**
  - Every bundled library is permissive (MIT, BSD, Zlib, ISC, X11, public domain), with two details to note:
    - `liblzma` (XZ Utils) is in the **public domain** (the GPL pieces of XZ Utils are shell scripts not included in `liblzma`).
    - `libfreetype` is dual-licensed **FreeType License (FTL) or GPLv2+**. Choosing **FTL** avoids GPLv2 source duties, and requires one line of documentation credit (*"Portions of this software are copyright The FreeType Project"*), which we should add to `THIRD-PARTY-NOTICES.md`.
- **Needed for the source bundle:** Keep `pillow-13.0.0.dist-info/licenses/LICENSE` in the image (already there), add the FreeType credit to `THIRD-PARTY-NOTICES.md`, and include `pillow-13.0.0.tar.gz` (44.9 MiB) in the source bundle for completeness.

### `pip==25.0.1` and PyPI packages in general

- **`pip==25.0.1`:** MIT, with permissive vendored libraries whose notices live in `pip-25.0.1.dist-info/licenses/`. Include `pip-25.0.1.tar.gz` (1.9 MiB) in the source bundle.
- **Rule for any future PyPI package added to the image:** Do not trust PyPI's top-level `License` field alone. In Phase 2, our check script should inspect every installed `.dist-info` directory and **fail the build** if:
  1. any installed Python package has no matching sdist in our source bundle, or
  2. any wheel contains bundled native binaries (`*.libs/*.so*`) that are not explicitly listed in a reviewed allowlist with their upstream licence and source rule.

---

## 4. Where the family finds the licence texts

Families and auditors should be able to find every notice and licence text in **both** places without hunting:

### Inside the image

| Path | What it holds | Status |
|---|---|---|
| `/opt/ourdays/LICENSE` | Our Days MIT licence | Already in `Dockerfile` |
| `/opt/ourdays/THIRD-PARTY-NOTICES.md` | Plain-English summary of every major component (Debian, FFmpeg GPL, Tesseract Apache-2.0, CPython PSF-2.0, Pillow + FreeType credit, `pillow-heif` + `libheif`/`libde265`, GeoNames CC BY 4.0) **plus** the exact command and URL to fetch the matching Corresponding Source | Already copied; update text before publishing |
| `/opt/ourdays/LICENSES/` | Full verbatim texts of GPLv2, GPLv3, LGPLv2.1, LGPLv3, MPL-2.0, Apache-2.0, PSF-2.0, CC BY 4.0, collected Apache `NOTICE` files (Apache-2.0 §4(d)), and the generated `image-manifest.json` listing every Debian and Python package version in that image | **Add in Phase 2** (fixes missing GPL/LGPL texts in wheels and guarantees Apache `NOTICE` preservation) |
| `/usr/share/doc/*/copyright` | Debian's per-package copyright and licence files for all 309 / 306 installed `.deb` packages | Already present; Phase 2 check ensures none are stripped |
| `/usr/local/lib/python3.12/site-packages/*.dist-info/licenses/` | Upstream licence files for `Pillow`, `pillow-heif`, and `pip` | Already present; Phase 2 check ensures none are stripped |

The existing OCI label `org.opencontainers.image.documentation` already points to `THIRD-PARTY-NOTICES.md`. We should keep no single SPDX string in `org.opencontainers.image.licenses` (because the image holds many licences, as `Dockerfile` already notes) and add a clear pointer to the matching source tag/archive in the GHCR package description and image labels.

### In the guide and on GitHub / GHCR

1. **GHCR package description and GitHub Release notes (required by GPLv3 §6(d) "next to the object code"):** Two lines right below the `docker pull` command stating that the image includes GPL, LGPL, MPL, Apache-2.0, PSF and permissive software, linking to `THIRD-PARTY-NOTICES.md`, and giving the exact one-line command (or link) to download the matching Corresponding Source for that version.
2. **`THIRD-PARTY-NOTICES.md`:** Update the `pillow-heif` and Docker rows to reflect the actual bundled libraries (including `libde265`, `libx265` if kept, FreeType credit, and the companion source image/archive instructions).
3. **Docker guide (`docs/guides/docker.md`):** One short paragraph in the ready-image section (once publishing turns on) pointing families to `THIRD-PARTY-NOTICES.md` and the matching release's source download — plain, calm, no jargon.

---

## 5. Recommendation

To move cleanly to Phase 2 (the source-collection script and the `docker-image.yml` gate) without over-engineering or leaving compliance gaps, we recommend:

1. **Source delivery — Option A (Companion OCI source image `ghcr.io/nixvvk/ourdays:<version>-source`)**, with clear directions next to the runtime image on GHCR and in the GitHub Release notes.
   - It is literally **"the same place"** as the binary image (cleanest match for GPLv2 §3 and GPLv3 §6(d)), has no 2 GiB file-size cap, adds zero manual release steps, and is ~1.19 GiB.
   - *Decision for ODlead:* **Option A only** (smallest, one place), or **Option C (Option A + GitHub Release `.tar`)** if you also want a plain browser click without Docker?
2. **Scope of collected sources — Collect all 223 Debian source packages + CPython + all PyPI sdists (no licence-based exclusion).**
   - Total is ~1.19 GiB. Including permissive Debian packages avoids ever shipping a missing source due to a misparsed `copyright` file.
3. **`pillow-heif` — Choice P1 (build `pillow-heif==1.9.0` from sdist against Debian `trixie`'s `libheif-dev` + `libheif-plugin-libde265`, without `libx265`).**
   - Removes the 22.9 MB unused GPL-2+ encoder blob from `pillow-heif`, removes the third-party binary provenance gap, and lets Debian's own source packages cover `libheif` and `libde265`.
   - *Decision for ODlead:* Approve **Choice P1** (multi-stage `Dockerfile` tweak, keeping `requirements.lock` unchanged for non-Docker installs), or stay on **Choice P2** (keep the PyPI wheel and archive the three upstream C/C++ tarballs)?
4. **Phase 2 implementation (only after ODlead decides):**
   - Add one script (`scripts/collect-image-sources.py`) that inspects the built `amd64` and `arm64` images, collects exact-version Debian sources (`deb.debian.org` with `snapshot.debian.org` fallback), CPython tarball, and PyPI sdists, verifies checksums, builds `/opt/ourdays/LICENSES/` + `manifest.json`, and **fails the build** if:
     - any installed Debian package has no `/usr/share/doc/<pkg>/copyright` or no exact-version Debian source package;
     - any installed Python package has no sdist, or bundles native `*.libs/*.so*` files outside an explicit reviewed list;
     - any Apache-2.0 package's `NOTICE` file or required copyleft licence text is missing.
   - Add that check to `.github/workflows/docker-image.yml` (still dry-run only; no publishing enabled).
5. **Before the owner turns publishing on:** Review the lawyer questions in Section 1 — especially **H.264 / H.265 codec patent exposure** from redistributing `ffmpeg` (`libx264`, `libx265`) and `libde265` binaries, and **how long to retain source tags** if old binary tags are ever removed.
