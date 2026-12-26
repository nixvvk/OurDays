# The Our Days album server. compose.yaml starts it; docs/reference/commands.md explains it.
# Pinned: the image changes only when this line does. Python 3.12 has a package for every reader (album/workers.lock).
FROM python:3.12-slim-trixie@sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14

RUN apt-get update \
 && apt-get install -y --no-install-recommends ffmpeg tesseract-ocr tesseract-ocr-eng \
 && rm -rf /var/lib/apt/lists/*

COPY scripts/home_service/requirements.lock /opt/ourdays/scripts/home_service/requirements.lock
RUN pip install --no-cache-dir --disable-pip-version-check --root-user-action=ignore \
    -r /opt/ourdays/scripts/home_service/requirements.lock

COPY LICENSE THIRD-PARTY-NOTICES.md /opt/ourdays/
COPY scripts/tell_us.py /opt/ourdays/scripts/tell_us.py
COPY album /opt/ourdays/album

# The system is read-only while the album runs. The record of the installed readers is therefore a link into their volume.
RUN python -m compileall -q /opt/ourdays/album \
 && ln -s /data/readers/ourdays-readers.json "$(python -c 'import sys; print(sys.prefix)')/ourdays-readers.json" \
 && useradd --uid 1000 --user-group --no-create-home --home-dir /data/readers --shell /usr/sbin/nologin ourdays \
 && install -d -m 0700 -o ourdays -g ourdays /data/album /data/readers /data/backup

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/ourdays/album
USER ourdays
EXPOSE 8770 8780

# "starting" while the readers download, "healthy" as soon as the album answers.
HEALTHCHECK --interval=60s --timeout=10s --retries=3 --start-period=60m --start-interval=10s \
    CMD ["python", "container.py", "--health"]

# Labels sit last so a new VERSION or REVISION reuses every package layer above.
# No org.opencontainers.image.licenses label: Our Days is MIT, while the image also carries
# Debian, FFmpeg (GPL), Tesseract (Apache-2.0) and Python packages; see /opt/ourdays/THIRD-PARTY-NOTICES.md
# and /usr/share/doc/*/copyright.
ARG VERSION=local
ARG REVISION=unknown
ARG CREATED=unknown
LABEL org.opencontainers.image.title="Our Days" \
      org.opencontainers.image.description="Private family photo and video album for your home network" \
      org.opencontainers.image.source="https://github.com/nixvvk/OurDays" \
      org.opencontainers.image.documentation="https://github.com/nixvvk/OurDays/blob/main/THIRD-PARTY-NOTICES.md" \
      org.opencontainers.image.version="${VERSION}" \
      org.opencontainers.image.revision="${REVISION}" \
      org.opencontainers.image.created="${CREATED}"

ENTRYPOINT ["python", "container.py"]
