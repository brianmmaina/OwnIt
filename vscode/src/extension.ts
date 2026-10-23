// Explain VS Code extension. Holds no state: it watches the ledger and calls the CLI.
// Sprint 2: plan tree (TreeDataProvider) from a sample `explain status --json`.
// Sprint 5: batch diff (vscode.diff), notes (CommentController), overview webview, live ledger watch.
// Sprint 6: verdict buttons (they run `explain verdict`).
import * as vscode from "vscode";

const COMMANDS = ["init", "verify", "patch", "reject", "steer", "openPlan"];

export function activate(context: vscode.ExtensionContext): void {
  for (const name of COMMANDS) {
    context.subscriptions.push(
      vscode.commands.registerCommand(`explain.${name}`, () =>
        vscode.window.showInformationMessage(`Explain: ${name} is not implemented yet.`),
      ),
    );
  }
}

export function deactivate(): void {}
