# Third-party components

Our Days source is [MIT licensed](LICENSE). Each dependency and model keeps its own terms. This repository includes setup instructions and checks, with no server wheels, OCR data or learned model files. Households install the software they choose. The standalone Windows download includes Microsoft runtime components.

## Home album

The [base requirements](album/hosting/requirements.txt) install the two Python packages below. The temporary demo installs the same two if you choose `--install`. Python packaging tools may fetch additional dependencies. Review the notices included in the versions you install.

| Component | Purpose | Publisher terms |
| --- | --- | --- |
| [Pillow](https://pypi.org/project/pillow/) | Reading, resizing and exporting pictures | MIT-CMU. The bundled binary wheels also include permissive libraries listed in `pillow-*.dist-info/licenses/LICENSE`, including FreeType under the FreeType License: portions of this software are copyright The FreeType Project. |
| [pillow-heif](https://pypi.org/project/pillow-heif/) | Reading HEIF | BSD-3-Clause for the wrapper. Its prebuilt binary wheels bundle [libheif](https://github.com/strukturag/libheif/blob/master/COPYING) (LGPL-3.0-or-later), [libde265](https://github.com/strukturag/libde265/blob/master/COPYING) (LGPL-3.0-or-later), and [x265](https://github.com/Multicorewareinc/x265/blob/master/COPYING) (GPL-2.0-or-later); see `pillow_heif-*.dist-info/licenses/LICENSES_bundled.txt`. |
| [Python image](https://hub.docker.com/_/python), [Debian](https://www.debian.org/legal/licenses/) and Debian's [FFmpeg](https://packages.debian.org/trixie/ffmpeg) | Only in the Docker image built from the [Dockerfile](Dockerfile) | Python: PSF-2.0. Debian packages keep their own terms in `/usr/share/doc/*/copyright` and full licence texts in `/usr/share/common-licenses/` inside the image. This FFmpeg build uses the GPL. |
| [Tesseract](https://github.com/tesseract-ocr/tesseract/blob/main/LICENSE) and [tessdata](https://github.com/tesseract-ocr/tessdata/blob/main/LICENSE) | Optional local document checks | Apache-2.0 for the linked projects. Check any additional language data you obtain. |

### Docker image source code

Ready-made images are published on GitHub Container Registry (`ghcr.io/nixvvk/ourdays:<version>`), from Preview 6 on. Families can also build the image themselves from [Dockerfile](Dockerfile). Each published tag is accompanied by a companion Corresponding Source image at `ghcr.io/nixvvk/ourdays:<version>-source` containing the exact Debian source packages, CPython tarball, PyPI source distributions, `pillow-heif` native codec tarballs, Our Days source, and licence notices from the same build. Each `-source` image is published before its runtime image and kept for as long as the runtime image can be downloaded, plus three years after it is retired. The [Docker guide](docs/guides/docker.md#licences-and-source-code) has the commands that download it.

### Place names

| Component | Purpose | Publisher terms |
| --- | --- | --- |
| [GeoNames](https://www.geonames.org/) | `album/locales/places.json.gz`: cities with 15 000 people or more, first-level regions and their English and Ukrainian names, used offline to name trips. Built by `scripts/build-places.py`. A short list of large islands with rough boxes was added by hand. | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Contains data from GeoNames, changed in form: selected fields only. |

## People and screening tools

Before activating either tool, review the following sources and obtain the household's permission. The [People guide](album/recognition/README.md) and [screening guide](album/hosting/README.md#restore-or-install-local-upload-screening) describe the separate environments. Model integrity checks establish which bytes are loaded. They cannot establish redistribution rights.

| Component | Used by | Publisher terms |
| --- | --- | --- |
| [NumPy](https://github.com/numpy/numpy/blob/main/LICENSE.txt) | Both tools | BSD-3-Clause for the core. The [distribution](https://pypi.org/project/numpy/) also lists other licenses. |
| [opencv-python-headless](https://github.com/opencv/opencv-python#licensing) | Both tools | MIT packaging, [OpenCV](https://github.com/opencv/opencv/blob/4.x/LICENSE) Apache-2.0 for current versions. The wheels include FFmpeg under LGPL-2.1. |
| [OpenCV YuNet](https://huggingface.co/opencv/face_detection_yunet/blob/main/LICENSE) | Face detector, March 2023 export | MIT |
| [OpenCV SFace](https://github.com/opencv/opencv_zoo/blob/main/models/face_recognition_sface/README.md#license) | Face comparison, December 2021 export | Apache-2.0 |
| [ONNX Runtime](https://pypi.org/project/onnxruntime/) | Screening inference | MIT |
| [Hugging Face Tokenizers](https://github.com/huggingface/tokenizers/blob/main/LICENSE) | Screening text input | Apache-2.0 |
| [Xenova CLIP export](https://huggingface.co/Xenova/clip-vit-base-patch32) | Vision and text ONNX models and tokenizer | The model card lists MIT. See also [OpenAI CLIP](https://github.com/openai/CLIP/blob/main/LICENSE). |
| [NudeNet 3.4.2](https://pypi.org/project/nudenet/3.4.2/) | Screening detector and its packaged 320n model | **Conflicting declarations.** Read the note below before choosing this component. |

### Separate offline privacy experiment

The [comparison tool](album/screening/README.md) uses NumPy, OpenCV, ONNX Runtime and Tokenizers as above. It loads the following separate files only for a requested experiment. Nothing is bundled. Review each model card and the upstream terms before use.

| Model source | Purpose | License listed by the export |
| --- | --- | --- |
| [SigLIP 2 ONNX](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX) from [Google](https://huggingface.co/google/siglip2-base-patch16-224) | Image and text encoders and tokenizer | Apache-2.0 |
| [OwenElliott image safety classifier S](https://huggingface.co/OwenElliott/image-safety-classifier-s) | Whole image and detail views | MIT |
| [Marqo ONNX export](https://huggingface.co/kasimtmc/nsfw-image-detection-384-onnx) from [Marqo](https://huggingface.co/Marqo/nsfw-image-detection-384) | Independent image classification | Apache-2.0 |

### Screening detector

The publisher's [3.4.2 packaging file](https://github.com/notAI-tech/NudeNet/blob/v3/setup.py) states MIT, while its [v3 license file](https://github.com/notAI-tech/NudeNet/blob/v3/LICENSE) contains GNU AGPL version 3. The [model description](https://github.com/notAI-tech/NudeNet/blob/v3/README.md) identifies 320n as based on Ultralytics YOLOv8n. See [Ultralytics' licensing information](https://www.ultralytics.com/license). We have no separate verified permissive grant for the bundled weights.

Standard setup downloads the detector directly from PyPI. Use `--manual-readers` on a new installation if you do not accept the terms. The AGPL permits running an unmodified program. Section 13 addresses providing source to network users of a modified program. Redistribution and integration into a service require separate review. Do not bundle this detector or assume it is covered by the album's MIT license. Seek clarification from the publisher before shipping it or offering hosted screening.

For the LGPL libraries above, a household can use the installed libraries locally. Repackaging or modifying them may require notices, corresponding source and a way to replace or relink libraries. Check the actual distribution before sharing a bundle. Keep all upstream licenses and notices when redistributing.

## Importers and television

The standalone Windows importer uses the [Microsoft .NET runtime](https://github.com/dotnet/runtime/blob/main/LICENSE.TXT) and [WPF](https://github.com/dotnet/wpf/blob/main/LICENSE.TXT), both with MIT source code, plus the runtime's [third-party components](https://github.com/dotnet/runtime/blob/main/THIRD-PARTY-NOTICES.TXT). Microsoft's ready-made files are not all MIT. The runtime inside a single-file program, `PresentationNative_cor3.dll`, `wpfgfx_cor3.dll` and `vcruntime140_cor3.dll` are under the [.NET Library License](https://dotnet.microsoft.com/dotnet_library_license.htm), and `D3DCompiler_47_cor3.dll` is under the [Windows SDK License](https://learn.microsoft.com/legal/windows-sdk/license). Microsoft keeps [the full list](https://github.com/dotnet/core/blob/main/license-information-windows.md). Release maintainers should include the license and notice files from the exact published runtime packs in the Windows ZIP.

The Mac importer uses system frameworks on the owner's Mac. The optional [Samsung launcher](tv/README.md) uses the developer's separately installed Tizen and Samsung tools. These tools, accounts and signing certificates are outside this repository. Review the vendor terms during installation.
