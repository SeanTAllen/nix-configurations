set -euo pipefail

text=$(
  dms screenshot region --stdout --no-confirm --no-notify |
    ifne tesseract stdin stdout -l eng --psm 6
)
if [[ $text =~ [^[:space:]] ]]; then
  printf '%s' "$text" | wl-copy --type 'text/plain;charset=utf-8'
fi
