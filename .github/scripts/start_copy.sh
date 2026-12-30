#!/usr/bin/env bash
# Start a throwaway copy of Bookend for the quality checks that need one
# running (.github/workflows/quality.yml), from the image the image job built.
#
#   .github/scripts/start_copy.sh
#
# 1. Loads the image (bookend-image.tar.gz in the working folder).
# 2. Shuts the copy in: anything it starts toward the internet is refused, so
#    nothing a check makes it do can reach Audiobookshelf, Open Library, a
#    BookLore address someone typed, or anyone else. It can still answer this
#    runner. A test connection proves the wall is up.
# 3. Runs the image's own server and website with the demo's made-up library
#    (scripts/demo_server.py): the tests' stand-in Audiobookshelf, Kavita and
#    Navidrome, invented books, comics, podcasts and songs with drawn covers,
#    and silence to play, in an empty data folder. With
#    BOOKEND_DEMO_HOSTILE=1 it adds books whose names and notes are HTML, to
#    prove they show as text. It runs as this runner's user on
#    http://127.0.0.1:7991.
# 4. Signs in the stand-in's two made-up people (backend/tests/fake_abs.py):
#    Robin, the admin, and kid, who isn't one. Their keys go to
#    BOOKEND_ADMIN_TOKEN and BOOKEND_MEMBER_TOKEN, masked in the log.
set -euo pipefail

url="http://127.0.0.1:7991"

docker load --input bookend-image.tar.gz

subnet="$(docker network inspect bridge --format '{{(index .IPAM.Config 0).Subnet}}')"
sudo iptables -I DOCKER-USER -s "$subnet" ! -d "$subnet" -m conntrack --ctstate NEW -j REJECT
echo "The copy's network ($subnet) can't start connections outside itself"

docker run --detach --name bookend \
  --publish 127.0.0.1:7991:7991 \
  --user "$(id -u):$(id -g)" \
  --env HOME=/tmp \
  --env PYTHONPATH=/app \
  --env BOOKEND_DEMO_HOST=0.0.0.0 \
  --env BOOKEND_DEMO_HOSTILE=1 \
  --volume "$PWD/backend/tests:/app/tests:ro" \
  --volume "$PWD/scripts/demo_server.py:/ci/demo_server.py:ro" \
  --entrypoint python \
  bookend-ci:test /ci/demo_server.py

for _ in $(seq 1 90); do
  if curl --silent --fail "$url/api/system/health" > /dev/null; then break; fi
  sleep 1
done
if ! curl --silent --fail "$url/api/system/health"; then
  docker logs bookend
  exit 1
fi
echo

if docker exec bookend python -c "import socket; socket.create_connection(('1.1.1.1', 443), timeout=5)" 2> /dev/null; then
  echo "The copy reached the internet: the wall isn't up" >&2
  exit 1
fi
echo "Checked: the copy can't reach the internet"

sign_in() {
  curl --silent --fail --header 'Content-Type: application/json' \
    --data "{\"username\": \"$1\", \"password\": \"$2\", \"device\": \"Quality checks\", \"want_token\": true}" \
    "$url/api/auth/login" | python3 -c 'import json, sys; print(json.load(sys.stdin)["token"])'
}
# The stand-in's made-up people, as written in backend/tests/fake_abs.py.
admin="$(sign_in Robin 'root password 1')"
member="$(sign_in kid 'kid password 1')"
echo "::add-mask::$admin"
echo "::add-mask::$member"
{
  echo "BOOKEND_URL=$url"
  echo "BOOKEND_ADMIN_TOKEN=$admin"
  echo "BOOKEND_MEMBER_TOKEN=$member"
} >> "${GITHUB_ENV:-/dev/null}"
echo "Signed in Robin (admin) and kid"
