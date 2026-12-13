#!/usr/bin/env bash
set -euo pipefail
mode=$1
bin=$HOME/.local/bin
pony=$HOME/.local/share/ponyup/bin
export PATH="$bin:$pony:$PATH"

for path in "$bin"/{codex,agy,claude,actionlint,gitleaks} "$pony"/{ponyup,ponyc,corral}; do
  if [[ -e $path || -L $path ]] && [[ ! -f $path || ! -x $path ]]; then
    echo "Expected an executable at $path" >&2
    exit 1
  fi
done

fetch() {
  curl -fsSL --retry 3 --max-time 300 "$1" -o "$work/download"
  echo "$2  $work/download" | "sha${3:-256}sum" --check
}

corral=$pony/corral
if [[ -L $bin/corral && ! -e $bin/corral ]]; then
  echo "Resolve the dangling link at $bin/corral before provisioning." >&2
  exit 1
fi
if [[ -f $bin/corral && -x $bin/corral && ! $bin/corral -ef $corral ]]; then
  echo "$bin/corral would override the ponyup selection. Move it before provisioning." >&2
  exit 1
fi

new_corral=false
cleanup() {
  if [[ $new_corral == true && -L $corral ]]; then rm -- "$corral"; fi
  if [[ -f $work/download ]]; then rm -- "$work/download"; fi
  if [[ -f $work/actionlint ]]; then rm -- "$work/actionlint"; fi
  if [[ -f $work/gitleaks ]]; then rm -- "$work/gitleaks"; fi
  rmdir "$work"
}

if [[ $mode == apply ]]; then
  mkdir -p "$bin"
  work=$(mktemp -d)
  trap cleanup EXIT
fi

if [[ ! -x $bin/codex ]]; then
  echo changed
  if [[ $mode == apply ]]; then
    fetch https://github.com/openai/codex/releases/download/rust-v0.177.4/codex-x86_64-unknown-linux-musl.tar.gz \
      ce7f935d57c42f85e579062da33705e99bd1f88dd174d2abd866db077e63d22c
    tar xzf "$work/download" -C "$work" codex-x86_64-unknown-linux-musl
    mv "$work/codex-x86_64-unknown-linux-musl" "$bin/codex"
  fi
fi

if [[ ! -x $bin/agy ]]; then
  echo changed
  if [[ $mode == apply ]]; then
    fetch https://storage.googleapis.com/antigravity-public/antigravity-cli/1.5.30-6546581994995712/linux-x64/cli_linux_x64.tar.gz \
      de52a594377781005cf96e28736e15f9e198abec6c473a366ada3c96072798d37a6327c8af4e6297e9bada5f3a1419c686588d85d09ac59a38335525d99dc868 512
    tar xzf "$work/download" -C "$work" antigravity
    chmod 755 "$work/antigravity"
    mv "$work/antigravity" "$bin/agy"
  fi
fi

if [[ ! -x $bin/claude ]]; then
  echo changed
  if [[ $mode == apply ]]; then
    fetch https://downloads.claude.ai/claude-code-releases/2.1.346/linux-x64/claude \
      b76dfbed1b73751a5485bb8d44ea15325854909ac82010a77143b6210c220d06
    chmod 755 "$work/download"
    mv "$work/download" "$bin/claude"
  fi
fi

install_linter() {
  local name=$1
  if [[ ! -x $bin/$name ]]; then
    echo changed
    if [[ $mode == apply ]]; then
      fetch "$2" "$3"
      tar xzf "$work/download" -C "$work" "$name"
      mv "$work/$name" "$bin/$name"
    fi
  fi
}

install_linter actionlint \
  https://github.com/rhysd/actionlint/releases/download/v1.7.12/actionlint_1.7.12_linux_amd64.tar.gz \
  8aca8db96f1b94770f1b0d72b6dddcb1ebb8123cb3712530b08cc387b349a3d8
install_linter gitleaks \
  https://github.com/gitleaks/gitleaks/releases/download/v8.30.1/gitleaks_8.30.1_linux_x64.tar.gz \
  551f6fc83ea457d62a0d98237cbad105af8d557003051f41f3e7ca7b3f2470eb

if [[ ! -x $pony/ponyup ]]; then
  echo changed
  if [[ $mode == apply ]]; then
    fetch https://raw.githubusercontent.com/ponylang/ponyup/0.17.1/ponyup-init.sh \
      b651f604bb4f4c1e17297955b437292aaab78b1d20d9e0655289e9257fd4f28b
    sh "$work/download"
  fi
fi

if [[ ! -x $pony/ponyc ]]; then
  echo changed
  if [[ $mode == apply ]]; then
    ponyup default x86_64-unknown-linux-debian13
    ponyup update ponyc nightly
  fi
fi

release=0.9.2
target=$pony/../corral-release-$release-x86_64-linux/bin/corral
pending=$pony/../.corral-install-pending
if [[ ! -x $corral || -d $pending ]]; then
  echo changed
  if [[ $mode == apply && ! -x $corral ]]; then
    mkdir -p "$pending"
    new_corral=true
    "$pony/ponyup" update corral release "$release"
    if [[ ! -e $corral && ! -L $corral ]]; then
      "$pony/ponyup" select corral release "$release"
    fi
  fi
fi

if [[ $mode == apply ]]; then
  if [[ -d $pending || $corral -ef $target ]]; then
    [[ $corral -ef $target ]] ||
      { echo "Expected ponyup to select Corral $release." >&2; exit 1; }
    digest=08f15182b28ff8267c5b8b184e2eb8fc5141099882373978902cf87c375caa2c
    echo "$digest  $corral" | sha256sum --check
    version=$("$corral" version)
    [[ $version == "version: $release" ]] ||
      { echo "Expected Corral $release." >&2; exit 1; }
    if [[ -d $pending ]]; then rmdir "$pending"; fi
    new_corral=false
    echo "$version"
  else
    "$corral" version
  fi
  codex --version
  claude --version
  agy --version
  actionlint -version
  gitleaks version
  gitleaks git --help >/dev/null
  ponyc --version
fi
