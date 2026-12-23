const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {execFileSync} = require('node:child_process');
const path = require('node:path');

const source = execFileSync('nix', ['build', '--no-link', '--print-out-paths', '--impure', '--expr', `
  let
    dolly = (builtins.getFlake (toString ./.)).nixosConfigurations.dolly;
  in dolly.config.programs.dux-shell.package.overrideAttrs {
    phases = [ "unpackPhase" "patchPhase" "installPhase" ];
    installPhase = "cp -r ../quickshell/Modals/DLauncherV2 $out";
    postInstall = "";
  }
`], {cwd: path.resolve(__dirname, '..'), encoding: 'utf8'}).trim();
const controller = fs.readFileSync(source + '/Controller.qml', 'utf8');
const utils = fs.readFileSync(source + '/ControllerUtils.js', 'utf8');
const file = {id: 'downloads.txt', locations: {doc_type: {file: [{}]}}};
const dir = {id: 'downloads', locations: {doc_type: {dir: [{}]}}};
const results = {
  all: {hits: [file], directory_hits: [dir]},
  file: {hits: [file]},
  dir: {hits: [dir]},
};
const launcher = {
  active: true, _searchVersion: 0, searchMode: 'all', autoSwitchedToFiles: false,
  fileSearchType: 'all', fileSearchSort: '', fileSearchExt: '', fileSearchFolder: '',
  SettingsData: {}, SessionData: {
    launcherLastFileSearchType: 'all',
    setLauncherLastFileSearchType(type) { this.launcherLastFileSearchType = type; },
  },
  requestSearch() {}, fileSearchDebounce: {restart() {}},
  setMode(mode, auto, type) { launcher.searchMode = mode; launcher.fileSearchType = type; },
  DSearchService: {
    dsearchAvailable: true, supportsTypeFilter: true,
    search(term, params, done) { done({result: results[params.type]}); },
  },
  transformFileResult: item => item,
  _applyFileSearchResults(items) { launcher.items = Array.from(items, x => [x.path, x.is_dir]); },
};
launcher.root = launcher;
vm.createContext(launcher);
vm.runInContext(utils.replace('.pragma library', '') + '\nvar Utils = {parseFileSearchPrefix};', launcher);
for (const name of ['setSearchQuery', 'setFileSearchType', 'performFileSearch']) {
  const start = controller.indexOf('    function ' + name + '(');
  const end = controller.indexOf('\n    }', start);
  vm.runInContext(controller.slice(start, end + 6), launcher);
}

function check(query, expected) {
  launcher.searchMode = 'all';
  launcher.items = [];
  for (let i = 1; i <= query.length; i++) launcher.setSearchQuery(query.slice(0, i));
  launcher.performFileSearch();
  assert.deepEqual(launcher.items, expected, query);
}

const files = [file.id, false];
const folders = [dir.id, true];
check('downloads', []);
check('/downloads', [files, folders]);
check('/f downloads', [files]);
check('/folder', [files, folders]);
check('/d downloads', [folders]);
check('/notes', [files, folders]);
launcher.setFileSearchType('dir');
check('/f downloads', [files]);
check('/notes', [folders]);
