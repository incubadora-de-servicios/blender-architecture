#!/bin/sh
# Entrypoint of the development containers (docker-compose.yml). It makes the gRPC stubs of
# service/proto/chat.proto in service/app/ (they are not versioned), then runs the command as
# the owner of the repository, so the files in ./out and the stubs are not owned by root.
set -eu
cd /src
if [ -w service/app ]; then
stubs=$(mktemp -d)
sh service/gen_proto.sh "$stubs" >/dev/null
for f in chat_pb2.py chat_pb2_grpc.py; do
    cp "$stubs/$f" "service/app/.$f.tmp" && mv -f "service/app/.$f.tmp" "service/app/$f"
done
rm -rf "$stubs"
fi
owner=$(stat -c %u /src):$(stat -c %g /src)
mkdir -p /out
[ "$(id -u)" = 0 ] && chown "$owner" /out service/app/chat_pb2.py service/app/chat_pb2_grpc.py 2>/dev/null || true
export HOME=/tmp/home
mkdir -p "$HOME" && chmod 0777 "$HOME"
if [ "$(id -u)" = 0 ] && [ "${owner%%:*}" != 0 ]; then
    exec setpriv --reuid "${owner%%:*}" --regid "${owner##*:}" --clear-groups "$@"
fi
exec "$@"
