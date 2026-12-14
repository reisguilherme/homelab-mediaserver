# Build from docker/jellyfin-abyss after running prepare.py --check.
FROM jellyfin/jellyfin:12.4@sha256:fea863d0cd9ec445985d9c75fc6ed64e38a1d2766cf0c250a33d553f4fc1b771

LABEL org.opencontainers.image.title="HomeServer Jellyfin with Abyss" \
      org.opencontainers.image.source="https://github.com/reisguilherme/homelab-mediaserver" \
      io.homeserver.abyss.upstream="2f809171ed7f3a34b5e78297608b5f2b63dd3f0f" \
      io.homeserver.abyss.revision="r6"

COPY runtime/ /jellyfin/jellyfin-web/ui/

# Fail closed if the exact reviewed Jellyfin index or prepared assets changed.
# No package installation, external download, or change to the server entrypoint.
RUN set -eu; \
    cd /jellyfin/jellyfin-web/ui; \
    sha256sum -c SHA256SUMS; \
    cd /jellyfin/jellyfin-web; \
    printf '%s  index.html\n' 'f8d7c4eb88b794b9e1de05dfe68da51283ebbdaf70717462400d17d47a186373' | sha256sum -c -; \
    test "$(grep -o '</body>' index.html | wc -l)" -eq 1; \
    test "$(grep -o '<head>' index.html | wc -l)" -eq 1; \
    if grep -q 'data-abyss-spotlight' index.html; then exit 1; fi; \
    sed -i 's#<head>#<head><script src="ui/abyss-defaults.js?v=2f809171-r5" data-abyss-defaults></script>#' index.html; \
    sed -i 's#</body>#<script src="ui/spotlight-loader.js" data-abyss-spotlight></script></body>#' index.html; \
    test "$(grep -o 'data-abyss-spotlight' index.html | wc -l)" -eq 1
