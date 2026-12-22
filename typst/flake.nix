{
  description = "Edit and export a Typst résumé on Linux";

  inputs.nixpkgs.url = "github:NixOS/nixpkgs/nixos-unstable";

  outputs =
    { nixpkgs, ... }:
    let
      system = "x86_64-linux";
      pkgs = nixpkgs.legacyPackages.${system};

      robotoZip = pkgs.fetchurl {
        url = "https://github.com/googlefonts/roboto-3-classic/releases/download/v3.015/Roboto_v3.015.zip";
        hash = "sha256-vuPpM06obdY+GEWY8x+xZ1CIHC2hpvCXpm4PZqlbPVQ=";
      };
      sourceSans =
        weight: hash:
        pkgs.fetchurl {
          url = "https://raw.githubusercontent.com/google/fonts/a4f3deeca2d7547351ff746f7bf3b51f5528dbcf/ofl/sourcesanspro/SourceSansPro-${weight}.ttf";
          inherit hash;
        };
      awesome =
        face: hash:
        pkgs.fetchurl {
          name = "FontAwesome-${face}.otf";
          url = "https://raw.githubusercontent.com/FortAwesome/Font-Awesome/7.1.0/otfs/Font%20Awesome%207%20${face}.otf";
          inherit hash;
        };
      fonts = pkgs.runCommand "resume-fonts" { nativeBuildInputs = [ pkgs.unzip ]; } ''
        mkdir -p "$out/semibold" "$out/other"
        unzip -j ${robotoZip} 'web/split/*.ttf' -d "$out/other"
        cp ${sourceSans "SemiBold" "sha256-N7tHL0fTOgT1YWxukSByPtlEwxMGg47NaS/rfGkITaI="} "$out/semibold/"
        cp \
          ${sourceSans "Regular" "sha256-PS6WJZnUvYO3l6uBPyAX8sf35+Di6OOkl/TnE6Czyck="} \
          ${sourceSans "Light" "sha256-cZMZ5/4e0GprxeZqHP6oxSJQ7v7lAtF1eAz0Vx3cW/A="} \
          ${sourceSans "Bold" "sha256-4ayXHntisq0LC7n1W8FfYhXfivW/aeiUkFNBz9+lGuo="} \
          ${awesome "Brands-Regular-400" "sha256-vS+oQL9rcmg26QBA7ZfMGPJQFxwbI7aEC5SMIvbbP3U="} \
          ${awesome "Free-Regular-400" "sha256-zkg1HfpKDU0z9F8dTPIAYAwkyBgLKeYneolkToByFR8="} \
          ${awesome "Free-Solid-900" "sha256-Mfimk/T2qj2UXxKbEmqPgIxFTsrVoNueSgYKp9HpCk0="} \
          "$out/other/"
      '';

      # modern-cv requests medium. Semibold and regular are equally close.
      # Search semibold first to match the web editor.
      fontPaths = "${fonts}/semibold:${fonts}/other:${pkgs.source-sans}";
      typst = pkgs.typst.withPackages (ps: [ ps.modern-cv_0_9_0 ]);
      packages = "${typst}/lib/typst/packages";
      # Katvan searches system fonts before TYPST_FONT_PATHS. Keep user
      # fonts out of that search but provide a font for the editor itself.
      uiFonts = pkgs.writeText "fonts.conf" ''
        <fontconfig>
          <dir>${pkgs.dejavu_fonts}/share/fonts</dir>
          <cachedir prefix="xdg">fontconfig</cachedir>
        </fontconfig>
      '';

      edit = pkgs.writeShellApplication {
        name = "resume-edit";
        runtimeInputs = [ pkgs.coreutils ];
        runtimeEnv = {
          TYPST_FONT_PATHS = fontPaths;
          FONTCONFIG_FILE = uiFonts;
        };
        text = ''
          # Katvan creates a lock beside the packages, even when all are local.
          cache=$(mktemp -d)
          trap 'rm -r -- "$cache"' EXIT
          preview="$cache/Katvan/Katvan/typst/preview"
          mkdir -p "$preview"
          ln -s ${packages}/preview/* "$preview/"
          XDG_CACHE_HOME="$cache" ${pkgs.katvan}/bin/katvan "$@"
        '';
      };
      pdf = pkgs.writeShellApplication {
        name = "resume-pdf";
        runtimeEnv.TYPST_FONT_PATHS = fontPaths;
        text = ''
          exec ${typst}/bin/typst compile --ignore-system-fonts --package-path ${packages} "$@"
        '';
      };
    in
    {
      packages.${system} = { inherit edit pdf; };
      checks.${system} = {
        editor = pkgs.runCommand "check-resume-editor" { } ''
          export HOME=$TMPDIR LC_ALL=C.UTF-8
          export QT_QPA_PLATFORM=offscreen QT_QPA_PLATFORMTHEME=generic
          ${edit}/bin/resume-edit --version | grep Katvan
          touch "$out"
        '';
        export =
          pkgs.runCommand "check-resume-export"
            {
              nativeBuildInputs = [
                pdf
                pkgs.poppler-utils
              ];
            }
            ''
              mkdir input
              cat > "input/example document.typ" <<'DOC'
              #import "@preview/modern-cv:0.9.0": github-link
              #set page(paper: "us-letter")
              #set text(font: "Source Sans Pro", weight: "medium")
              #github-link("example")
              #text(font: "Roboto")[Example]
              DOC
              echo placeholder > "input/example document.pdf"
              resume-pdf "input/example document.typ"
              pdfinfo "input/example document.pdf" | grep -E '^Pages: +1$'
              resume-pdf "input/example document.typ" result.pdf
              pdfinfo result.pdf | grep -E '^Pages: +1$'
              pdffonts result.pdf > fonts
              grep -F 'SourceSansPro-SemiBold' fonts
              grep -F 'FontAwesome7Brands' fonts
              grep -F 'Roboto' fonts
              touch "$out"
            '';
      };
    };
}
