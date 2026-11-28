set -eu

repo=$1
status=$(curl --silent --show-error --max-time 60 --output /dev/null \
  --write-out '%{http_code}' \
  --header "@$CREDENTIALS_DIRECTORY/authorization" \
  --header 'Accept: application/vnd.github+json' \
  --header 'X-GitHub-Api-Version: 2022-11-28' \
  --json '{"ref":"main","return_run_details":false}' \
  "https://api.github.com/repos/ponylang/$repo/actions/workflows/nightlies.yml/dispatches")
if [ "$status" != 204 ]; then
  echo "Nightly dispatch for ponylang/$repo returned HTTP $status" >&2
  exit 1
fi
echo "Dispatched nightlies for ponylang/$repo"
