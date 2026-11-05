# explain-vscode

Installs **Explain** (alpha) into VS Code: review code an AI agent writes, one commit at a time, and understand
each one before it goes in.

```bash
npx ./explain-vscode-0.1.0.tgz              # VS Code
npx ./explain-vscode-0.1.0.tgz --insiders   # VS Code Insiders
npx ./explain-vscode-0.1.0.tgz --cursor     # Cursor
```

Run it in the folder where you saved the file you were sent. It is not on npm: Explain is private.

Then reload the editor and click the Explain icon. Explain also needs Python 3.10+, git and Claude Code (signed in);
the installer warns if any is missing, and the extension's first-run screen helps set them up.

Questions or problems: use Report a Problem in the extension, or ask the person who sent you this file.
