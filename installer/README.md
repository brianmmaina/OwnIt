# Installer

`install.js` builds the OwnIt VS Code extension from this clone and installs it. Plain Node, no dependencies.

```bash
node installer/install.js              # VS Code
node installer/install.js --insiders   # VS Code Insiders
node installer/install.js --cursor     # Cursor
node installer/install.js --no-build   # install the VSIX the last build left, without building again
```

Run it from the root of the repository. It warns if Python 3.10+, git or Claude Code is missing (the extension's
first-run screen helps set them up), runs `npm ci` and `npm run package` in `vscode/`, then installs
`vscode/ownit-<version>.vsix` with the editor's `--install-extension` command.

OwnIt is also on the [VS Code Marketplace](https://marketplace.visualstudio.com/items?itemName=ownit.ownit). Use this
installer to read the code first: what gets installed is exactly the code in this folder.
