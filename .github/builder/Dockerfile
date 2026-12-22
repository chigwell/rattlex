FROM alpine:3.23@sha256:469c9ea410b9215eaee7976ba6c0639039b444be8e5d638f7abbada189971eb2

COPY --chmod=0755 rattlex /usr/local/bin/rattlex
COPY COMMIT LICENSE NOTICE /usr/share/doc/rattlex/
COPY licenses/ /usr/share/doc/rattlex/licenses/
COPY library/ /opt/rattlex/library/
ENV RATTLEX_LIBRARY=/opt/rattlex/library
COPY --chmod=0755 entrypoint.sh /usr/local/bin/rattlex-entrypoint
WORKDIR /work
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/rattlex-entrypoint"]
CMD ["--help"]
