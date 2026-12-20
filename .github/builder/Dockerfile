FROM scratch

COPY --chmod=0755 rattlex /usr/local/bin/rattlex
COPY COMMIT LICENSE NOTICE /usr/share/doc/rattlex/
COPY licenses/ /usr/share/doc/rattlex/licenses/
WORKDIR /work
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/rattlex"]
CMD ["--help"]
