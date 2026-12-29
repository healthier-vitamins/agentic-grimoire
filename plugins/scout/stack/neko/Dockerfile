# Neko with Google Chrome, plus socat so the host can reach Chrome's DevTools port: Chrome
# binds it to the container's loopback only, and published ports never reach loopback.
# The base image is multi-arch (amd64 and arm64), so it builds natively on Apple chips.
ARG NEKO_BASE=ghcr.io/m1k1o/neko/google-chrome:latest
FROM ${NEKO_BASE}
RUN apt-get update \
 && apt-get install -y --no-install-recommends socat \
 && rm -rf /var/lib/apt/lists/*
# The profile lives in a named volume, which takes this folder's owner when first created.
RUN mkdir -p /home/neko/chrome-profile && chown neko:neko /home/neko/chrome-profile
# Built in rather than mounted from the plugin's folder, whose path changes with each plugin update
# and is removed later. Readable by the neko user whatever the files' mode in the checkout.
COPY --chmod=644 google-chrome.conf /etc/neko/supervisord/google-chrome.conf
COPY --chmod=644 policies.json /etc/opt/chrome/policies/managed/policies.json
# A crash or a kill leaves lock files behind, the X server's in /tmp and Chrome's in the profile
# volume, and either stops Chrome from starting. Clear them at start, while nothing is running.
CMD ["sh", "-c", "rm -f /tmp/.X99-lock /tmp/.X11-unix/X99 /home/neko/chrome-profile/Singleton*; exec /usr/bin/supervisord -c /etc/neko/supervisord.conf"]
