# Typst résumé

On Dolly, run `edit-resume` from any directory to open `~/Documents/resume/resume.typ` in Katvan. Home Manager installs the shortcut. Nix fetches the editor and fonts on first use.

Katvan updates the preview as you type. Press Ctrl+Shift+E to export a PDF. Leave **Allow download and use of @preview packages** enabled in Katvan. Katvan checks this setting even for packages already in its cache.

You can also run these commands from the root of this repository on x86_64 Linux without Home Manager. Pass the path to a document outside this repository. The source file stays at the path you pass.

```sh
nix run ./typst#edit -- ~/Documents/resume/resume.typ
nix run ./typst#pdf -- ~/Documents/resume/resume.typ
```

The second command compiles the saved file. It writes `resume.pdf` next to the source and replaces any previous export at that path. To choose a different destination, pass the output path after the input path.

Both commands use the same pinned résumé fonts and the same copy of `modern-cv` 0.9.0. After Nix downloads the dependencies, you can use both commands offline for this template. Katvan uses a temporary package cache for each session.

This flake has its own lock file so you can update the machine configurations independently. Run `nix flake check ./typst` after changing the tools or fonts. Compare both exports with a reference PDF before adopting a new pin.
