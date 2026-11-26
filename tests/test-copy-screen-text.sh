#!/usr/bin/env bash
set -euo pipefail
trap 'echo "Assertion or setup failed at line $LINENO" >&2' ERR

script=$(cd -- "$(dirname -- "$0")/../home" && pwd)/copy-screen-text.sh
if ! command -v ifne >/dev/null; then
  echo 'Run from the repo with: nix shell .#nixosConfigurations.dolly.pkgs.moreutils -c bash tests/test-copy-screen-text.sh' >&2
  exit 1
fi
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
cd "$scratch"
mkdir bin
export PATH="$scratch/bin:$PATH"

cat > bin/dms <<'MOCK'
#!/usr/bin/env bash
[[ $# == 5 && $* == "screenshot region --stdout --no-confirm --no-notify" ]] || exit 1
touch captured
cat capture
exit "${capture_status:-0}"
MOCK
cat > bin/tesseract <<'MOCK'
#!/usr/bin/env bash
[[ $# == 6 && $* == "stdin stdout -l eng --psm 6" ]] || exit 1
touch attempted_ocr
cmp -s image - || exit 1
cat recognized
exit "${ocr_status:-0}"
MOCK
cat > bin/wl-copy <<'MOCK'
#!/usr/bin/env bash
[[ $# == 2 && $1 == --type && $2 == 'text/plain;charset=utf-8' ]] || exit 1
touch copied
cat > clipboard
exit "${copy_status:-0}"
MOCK
chmod +x bin/*

printf '\x89PNG\r\n\032\n\0sample' > image
cp image capture
printf 'Error: disk full\n  Cannot write output' > expected
{ cat expected; printf '\n'; } > recognized
bash "$script" > output 2>&1
[[ ! -s output ]]
cmp expected clipboard

printf 'previous clipboard' > previous
cp previous clipboard
rm captured attempted_ocr copied
: > capture
bash "$script"
[[ -e captured && ! -e attempted_ocr && ! -e copied ]]
cmp previous clipboard

cp image capture
printf ' \t\n' > recognized
bash "$script"
[[ -e attempted_ocr && ! -e copied ]]
cmp previous clipboard

cp expected recognized
for failure in capture_status ocr_status; do
  rm -f captured attempted_ocr
  if env "$failure=1" bash "$script" > output 2>&1; then
    echo "Unexpected success with $failure" >&2
    exit 1
  fi
  if grep -aFq -e sample -e "Error: disk full" output; then
    echo "Screen contents leaked after $failure" >&2
    exit 1
  fi
  [[ -e captured && -e attempted_ocr && ! -e copied ]]
  cmp previous clipboard
done

if copy_status=1 bash "$script"; then
  echo "Unexpected success when wl-copy failed" >&2
  exit 1
fi
[[ -e copied ]]
